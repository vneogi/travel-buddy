import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/anon_session.dart';
import '../../core/providers.dart';
import 'account_switch_controller.dart';
import 'restore_decision.dart';

/// SPEC-24 slice 1 failure copy (brief section 2.4). Shown only on failed.
const String kSignInFailedCopy =
    'Sign-in did not finish. Your trips on this phone are unchanged.';

/// SPEC-24 restore failure copy: the browser did not open, or the callback
/// came back as an error. The link path keeps [kSignInFailedCopy].
const String kRestoreFailedCopy = 'Sign-in did not finish. Nothing on this phone was changed.';

/// Which sign-in path ran: link Google to this user, or restore (switch to
/// the Google account on a phone with no trips).
enum SignInPath { link, restore }

/// Result of starting Google sign-in. No token and no user id.
class SignInResult {
  final AuthOutcome outcome;
  final String? message;
  final SignInPath path;
  const SignInResult._(this.outcome, this.message, this.path);

  factory SignInResult.from(AuthOutcome outcome, {SignInPath path = SignInPath.link}) {
    if (path == SignInPath.restore) {
      return SignInResult._(outcome, outcome == AuthOutcome.ok ? null : kRestoreFailedCopy, path);
    }
    return SignInResult._(outcome, outcome == AuthOutcome.failed ? kSignInFailedCopy : null, path);
  }
}

/// The Google sign-in surface, from the existing Supabase client (no second
/// client). Null when Supabase is not configured.
final googleSignInAuthProvider = Provider<GoogleSignInAuth?>((ref) {
  final Object? auth = ref.watch(anonAuthProvider);
  if (auth is GoogleSignInAuth) return auth;
  return null;
});

/// SPEC-24 restore surface, from the same Supabase client. Null when absent.
final googleRestoreAuthProvider = Provider<GoogleRestoreAuth?>((ref) {
  final Object? auth = ref.watch(anonAuthProvider);
  if (auth is GoogleRestoreAuth) return auth;
  return null;
});

/// SPEC-24 slice 1: starts Google sign-in and returns the outcome.
///
/// Mirrors SignOutController in shape. The link path does nothing else on ok.
/// The SPEC-24 restore path (no trips on the phone) only starts
/// AccountSwitchController on ok; this controller itself does not watch auth
/// state, delete local rows, clear consent, or touch sync or the outbox.
class SignInController extends StateNotifier<bool> {
  final Ref _ref;
  SignInController(this._ref) : super(false);

  Future<SignInResult> run() async {
    if (state) return SignInResult.from(AuthOutcome.cancelled);
    final auth = _ref.read(googleSignInAuthProvider);
    if (auth == null) return SignInResult.from(AuthOutcome.failed);
    state = true;
    try {
      // SPEC-24 restore: a phone known to hold no trips signs in to the
      // Google account (switches the session) so its trips load. Any doubt
      // keeps the link path below, unchanged.
      final restore = _ref.read(googleRestoreAuthProvider);
      if (restore != null && await readPhoneHasNoTrips(_ref)) {
        final restored = await auth.signInWithGoogle(); // R17a sabotage
        if (restored == AuthOutcome.ok) {
          _ref.read(accountSwitchProvider.notifier).restoreStarted();
        }
        return SignInResult.from(restored, path: SignInPath.restore);
      }
      final outcome = await auth.signInWithGoogle();
      return SignInResult.from(outcome);
    } finally {
      if (mounted) state = false;
    }
  }
}

final signInControllerProvider =
    StateNotifierProvider<SignInController, bool>((ref) {
  return SignInController(ref);
});
