import 'package:flutter/foundation.dart' show debugPrint;
import 'package:supabase_flutter/supabase_flutter.dart';

/// SPEC-43 Gap 1: the minimal auth surface startup needs.
/// Abstracted so widget/unit tests never touch live Supabase Auth.
abstract class AnonAuth {
  bool get hasSession;
  Future<void> signInAnonymously();
  Future<void> signOut();
}

/// SPEC-24 slice 1: result of starting Google sign-in. Carries no token and
/// no user id.
enum AuthOutcome { ok, cancelled, failed }

/// SPEC-24 slice 1: the OAuth callback the owner allowed in Supabase.
const String kGoogleSignInRedirect = 'com.vneogi.travelbuddy://login-callback/';

/// SPEC-24 slice 1: Google sign-in. A separate interface so [AnonAuth] and
/// its existing test fakes stay unchanged (approved reading of brief 2.1).
abstract class GoogleSignInAuth {
  Future<AuthOutcome> signInWithGoogle();
}

/// SPEC-24 restore (fresh install): sign in to the Google account, switching
/// the session to it, so the account's trips load. No merge. A separate
/// interface so [GoogleSignInAuth], [AnonAuth] and their fakes stay unchanged.
abstract class GoogleRestoreAuth {
  Future<AuthOutcome> restoreWithGoogle();
}

/// Slice 1 mapping of the SDK launch result: the browser opened -> ok, the
/// browser did not open -> cancelled, an exception -> failed. Only the error
/// type is logged, never a token or user id.
Future<AuthOutcome> authOutcomeFromLaunch(Future<bool> Function() launch) async {
  try {
    final opened = await launch();
    return opened ? AuthOutcome.ok : AuthOutcome.cancelled;
  } catch (e) {
    debugPrint('Google sign-in failed: ${e.runtimeType}');
    return AuthOutcome.failed;
  }
}

/// SPEC-24 slice 2 test seam over the two SDK browser flows, so tests can
/// record which one runs without touching the network.
class GoTrueOAuthCalls {
  const GoTrueOAuthCalls(this._auth);
  final GoTrueClient _auth;

  Future<bool> linkIdentity(OAuthProvider provider, {String? redirectTo}) =>
      _auth.linkIdentity(provider, redirectTo: redirectTo);

  Future<bool> signInWithOAuth(OAuthProvider provider, {String? redirectTo}) =>
      _auth.signInWithOAuth(provider, redirectTo: redirectTo);
}

/// Production adapter over the Supabase GoTrue client.
class SupabaseAnonAuth implements AnonAuth, GoogleSignInAuth, GoogleRestoreAuth {
  final GoTrueClient _auth;
  final GoTrueOAuthCalls _oauth;
  SupabaseAnonAuth(this._auth, {GoTrueOAuthCalls? oauth})
      : _oauth = oauth ?? GoTrueOAuthCalls(_auth);

  @override
  bool get hasSession => _auth.currentSession != null;

  @override
  Future<void> signInAnonymously() async {
    await _auth.signInAnonymously();
  }

  @override
  Future<void> signOut() async {
    await _auth.signOut();
  }

  @override
  Future<AuthOutcome> signInWithGoogle() => authOutcomeFromLaunch(
        // SPEC-24 slice 2: link Google to the current anonymous user (same
        // user_id). Never signInWithOAuth, which switches to another user.
        () => _oauth.linkIdentity(
          OAuthProvider.google,
          redirectTo: kGoogleSignInRedirect,
        ),
      );

  @override
  Future<AuthOutcome> restoreWithGoogle() => authOutcomeFromLaunch(
        // SPEC-24 restore: only for a phone with no trips. Switches the session
        // to the Google account (a different user_id); nothing is merged.
        () => _oauth.signInWithOAuth(
          OAuthProvider.google,
          redirectTo: kGoogleSignInRedirect,
        ),
      );
}

/// Ensure a server-issued session exists before the first API call.
///
/// - Existing (persisted) session -> reuse it; never mint a second account.
/// - No session -> one `signInAnonymously()`; the SDK refreshes thereafter.
/// - Failure (offline, anonymous sign-ins disabled) -> returns false; API
///   calls then carry no Authorization and 401. Never falls back to the
///   device UUID. Tokens are never logged.
Future<bool> ensureAnonymousSession(AnonAuth auth) async {
  if (auth.hasSession) return true;
  try {
    await auth.signInAnonymously();
    return auth.hasSession;
  } catch (e) {
    debugPrint('Anonymous sign-in failed: ${e.runtimeType}');
    return false;
  }
}
