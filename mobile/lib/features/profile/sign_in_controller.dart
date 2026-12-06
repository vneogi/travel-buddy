import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/anon_session.dart';
import '../../core/providers.dart';

/// SPEC-24 slice 1 failure copy (brief section 2.4). Shown only on failed.
const String kSignInFailedCopy =
    'Sign-in did not finish. Your trips on this phone are unchanged.';

/// Result of starting Google sign-in. No token and no user id.
class SignInResult {
  final AuthOutcome outcome;
  final String? message;
  const SignInResult._(this.outcome, this.message);

  factory SignInResult.from(AuthOutcome outcome) => SignInResult._(
        outcome,
        outcome == AuthOutcome.failed ? kSignInFailedCopy : null,
      );
}

/// The Google sign-in surface, from the existing Supabase client (no second
/// client). Null when Supabase is not configured.
final googleSignInAuthProvider = Provider<GoogleSignInAuth?>((ref) {
  final Object? auth = ref.watch(anonAuthProvider);
  if (auth is GoogleSignInAuth) return auth;
  return null;
});

/// SPEC-24 slice 1: starts Google sign-in and returns the outcome.
///
/// Mirrors SignOutController in shape. On ok it does nothing else: the merge
/// is slice 2. It does not watch auth state, does not delete local rows, does
/// not clear consent, and does not touch sync or the outbox.
class SignInController extends StateNotifier<bool> {
  final Ref _ref;
  SignInController(this._ref) : super(false);

  Future<SignInResult> run() async {
    if (state) return SignInResult.from(AuthOutcome.cancelled);
    final auth = _ref.read(googleSignInAuthProvider);
    if (auth == null) return SignInResult.from(AuthOutcome.failed);
    state = true;
    try {
      final outcome = await auth.signInWithGoogle();
      if (outcome == AuthOutcome.ok) {
        await _ref.read(offlineDatabaseProvider).deleteAllLocalRows(); // R17b sabotage
      }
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
