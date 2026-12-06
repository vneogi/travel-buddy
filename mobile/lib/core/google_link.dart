import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'env.dart';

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
class LinkNoticeController extends StateNotifier<LinkNoticeEvent?> {
  final Ref _ref;
  StreamSubscription<AuthState>? _sub;

  LinkNoticeController(this._ref) : super(null) {
    _sub = _ref.read(authStateStreamProvider)?.listen(
          (_) {},
          onError: (Object error, StackTrace _) => _onError(error),
        );
  }

  void _onError(Object error) {
    final notice = linkNoticeFor(error);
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
