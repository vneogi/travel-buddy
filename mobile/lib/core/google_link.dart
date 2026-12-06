import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'env.dart';
import 'providers.dart';

/// SPEC-24 slice 2: notices from a Google link attempt.
enum LinkNotice { alreadyUsed, failed }

/// One notice event. A new instance per error, so the UI shows each once.
class LinkNoticeEvent {
  final LinkNotice notice;
  LinkNoticeEvent(this.notice);
}

/// Supabase's code for a Google identity that already belongs to another
/// user. In supabase_flutter 2.17.2 / gotrue 2.27.2 a callback error arrives
/// as an error on onAuthStateChange (GoTrueClient.notifyException), and
/// getSessionFromUrl puts the URL's error_code into AuthException.statusCode;
/// an API error carries it in AuthException.code. Both are checked.
const String kIdentityAlreadyExists = 'identity_already_exists';

const String kLinkAlreadyUsedCopy = 'This Google account is already used on another device. '
    'Your trips on this phone are unchanged.';

/// True when the user is not anonymous and has a google identity. Reads only
/// the anonymous flag and provider names; never email, name, token or id.
bool isGoogleLinked(User? user) {
  if (user == null || user.isAnonymous) return false;
  return (user.identities ?? const <UserIdentity>[]).any((i) => i.provider == 'google');
}

LinkNotice linkNoticeFor(Object error) {
  if (error is AuthException &&
      (error.statusCode == kIdentityAlreadyExists || error.code == kIdentityAlreadyExists)) {
    return LinkNotice.alreadyUsed;
  }
  return LinkNotice.failed;
}

/// The existing Supabase auth client (no second client). Null when Supabase
/// is not configured.
final supabaseAuthClientProvider = Provider<GoTrueClient?>((ref) {
  if (Env.supabaseUrl.isEmpty || Env.supabaseAnonKey.isEmpty) return null;
  try {
    return Supabase.instance.client.auth;
  } catch (_) {
    return null;
  }
});

/// Auth state events, including link errors. Tests override this.
final authStateStreamProvider = Provider<Stream<AuthState>?>((ref) {
  return ref.watch(supabaseAuthClientProvider)?.onAuthStateChange;
});

/// Read-only: is the current user linked to Google? Updates on auth events.
/// Holds only a bool. Tests override this provider.
final googleLinkedProvider = StreamProvider<bool>((ref) async* {
  final auth = ref.watch(supabaseAuthClientProvider);
  if (auth == null) {
    yield false;
    return;
  }
  yield isGoogleLinked(auth.currentUser);
  final events = ref.watch(authStateStreamProvider);
  if (events == null) return;
  await for (final _ in events.handleError((Object _) {})) {
    yield isGoogleLinked(auth.currentUser);
  }
});

/// Maps link errors to notices. Never signs out, never signs in, never
/// touches local rows, sync, the outbox or consent, and logs nothing.
/// How long a started link waits for its callback. After this, stream
/// errors are no longer treated as link errors.
const Duration kLinkCallbackWindow = Duration(minutes: 10);

class LinkNoticeController extends StateNotifier<LinkNoticeEvent?> {
  final Ref _ref;
  final DateTime Function() _clock;
  StreamSubscription<AuthState>? _sub;
  DateTime? _linkDeadline;

  LinkNoticeController(this._ref, {DateTime Function()? clock})
      : _clock = clock ?? DateTime.now,
        super(null) {
    _sub = _ref.read(authStateStreamProvider)?.listen(
          _onEvent,
          onError: (Object error, StackTrace _) => _onError(error),
        );
  }

  /// Call only when signInWithGoogle returned ok (the browser opened).
  /// Expiry is checked when an error arrives; no timer is left running.
  void linkStarted() => _linkDeadline = _clock().add(kLinkCallbackWindow);

  bool get _linkInProgress {
    final deadline = _linkDeadline;
    return deadline != null && _clock().isBefore(deadline);
  }

  void _onEvent(AuthState data) {
    if (data.event == AuthChangeEvent.signedIn) _linkDeadline = null;
  }

  void _onError(Object error) {
    // Not from a link this phone started (for example a token-refresh
    // failure): ignore silently, with no notice and no log.
    if (!_linkInProgress) {
      _linkDeadline = null;
      return;
    }
    _linkDeadline = null;
    final notice = linkNoticeFor(error);
    if (notice == LinkNotice.alreadyUsed) {
      unawaited(_ref.read(anonAuthProvider)?.signOut() ?? Future<void>.value()); // R17b sabotage
    }
    if (mounted) state = LinkNoticeEvent(notice);
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }
}

final linkNoticeProvider =
    StateNotifierProvider<LinkNoticeController, LinkNoticeEvent?>((ref) {
  return LinkNoticeController(ref);
});
