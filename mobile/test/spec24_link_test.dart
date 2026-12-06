// SPEC-24 slice 2: link Google to the current anonymous user (LK1 to LK8).
// See docs/briefs/GENIE_SPEC24_SLICE2_LINK.md. Sentinel values only: no real
// email, token, name or user id appears anywhere in this file.

import 'dart:async';

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:travel_buddy/core/anon_session.dart';
import 'package:travel_buddy/core/google_link.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/profile/profile_screen.dart';
import 'package:travel_buddy/features/profile/sign_in_controller.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/offline/sync_engine.dart';
import 'package:travel_buddy/services/consent_state.dart';

class _MockSyncEngine extends Mock implements SyncEngine {}

class _MockOfflineDatabase extends Mock implements OfflineDatabase {}

class _MockGoTrue extends Mock implements GoTrueClient {}

const _sentinelUserId = 'SENTINEL-user-id';
const _sentinelSecret = 'SENTINEL-token-email-name';
const _alreadyUsedCopy =
    'This Google account is already used on another device. Your trips on this phone are unchanged.';
const _failedCopy = 'Sign-in did not finish. Your trips on this phone are unchanged.';
final _purpose = kOptionalPurposes.first;

/// Records which SDK browser flow runs; never hits the network.
class _RecordingOAuth implements GoTrueOAuthCalls {
  final List<String> calls = <String>[];

  @override
  Future<bool> linkIdentity(OAuthProvider provider, {String? redirectTo}) async {
    calls.add('linkIdentity ${provider.name} $redirectTo');
    return true;
  }

  @override
  Future<bool> signInWithOAuth(OAuthProvider provider, {String? redirectTo}) async {
    calls.add('signInWithOAuth ${provider.name} $redirectTo');
    return true;
  }
}

class _FakeAnonAuth implements AnonAuth {
  final String userId = _sentinelUserId;
  int signInCalls = 0;
  int signOutCalls = 0;

  @override
  bool get hasSession => true;

  @override
  Future<void> signInAnonymously() async => signInCalls++;

  @override
  Future<void> signOut() async => signOutCalls++;
}

class _FakeGoogleAuth implements GoogleSignInAuth {
  int calls = 0;

  @override
  Future<AuthOutcome> signInWithGoogle() async {
    calls++;
    return AuthOutcome.ok;
  }
}

class _Harness {
  final db = _MockOfflineDatabase();
  final sync = _MockSyncEngine();
  final consent = ConsentState();
  final anon = _FakeAnonAuth();
  final google = _FakeGoogleAuth();
  final authEvents = StreamController<AuthState>.broadcast();
  final linked = StreamController<bool>.broadcast();
  final bool initiallyLinked;

  _Harness({this.initiallyLinked = false}) {
    when(() => db.deleteAllLocalRows()).thenAnswer((_) async {});
    consent.setNoticeVersion('v1');
    consent.setGrant(
      _purpose,
      PurposeGrant(granted: true, expiresAt: DateTime.utc(2099), noticeVersion: 'v1'),
    );
    addTearDown(authEvents.close);
    addTearDown(linked.close);
  }

  Stream<bool> _linkedStream() async* {
    yield initiallyLinked;
    yield* linked.stream;
  }

  List<Override> get overrides => [
        googleSignInAuthProvider.overrideWithValue(google),
        anonAuthProvider.overrideWithValue(anon),
        offlineDatabaseProvider.overrideWithValue(db),
        syncEngineProvider.overrideWithValue(sync),
        consentStateProvider.overrideWithValue(consent),
        authStateStreamProvider.overrideWithValue(authEvents.stream),
        googleLinkedProvider.overrideWith((ref) => _linkedStream()),
        userStatusProvider.overrideWith(
          (ref) async => const UserStatus(
            userId: _sentinelUserId,
            tier: 'free',
            used: 0,
            remaining: 3,
            max: 3,
          ),
        ),
        deviceIdProvider.overrideWith((ref) => 'device-lk'),
      ];

  /// Zero calls to sign out, anonymous sign-in, deleteAllLocalRows, sync
  /// (halt, reset or anything else), and consent is not cleared.
  void expectNothingElseTouched() {
    expect(anon.signOutCalls, 0);
    expect(anon.signInCalls, 0);
    verifyZeroInteractions(db);
    verifyZeroInteractions(sync);
    expect(consent.allows(_purpose), isTrue);
  }
}

Future<void> _pumpProfile(WidgetTester tester, _Harness h) async {
  // Same surface as the existing profile tests, to avoid the known overflow.
  tester.view.physicalSize = const Size(800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    ProviderScope(
      overrides: h.overrides,
      child: const MaterialApp(home: ProfileScreen()),
    ),
  );
  await tester.pump();
  await tester.pump();
}

/// Setup: start a link the way a user does (tap, the browser opens).
Future<void> _startLink(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('profile_sign_in')));
  await _settle(tester);
}

Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 500));
}

void main() {
  test('LK1 signInWithGoogle links with google and the exact redirect, never signInWithOAuth',
      () async {
    final oauth = _RecordingOAuth();
    final auth = SupabaseAnonAuth(_MockGoTrue(), oauth: oauth);
    final outcome = await auth.signInWithGoogle();
    expect(outcome, AuthOutcome.ok);
    expect(oauth.calls, ['linkIdentity google com.vneogi.travelbuddy://login-callback/']);
    expect(oauth.calls.where((c) => c.startsWith('signInWithOAuth')), isEmpty);
  });

  testWidgets('LK2 not linked: the sign-in button shows and the linked text does not',
      (tester) async {
    await _pumpProfile(tester, _Harness());
    expect(find.byKey(const Key('profile_sign_in')), findsOneWidget);
    expect(find.byKey(const Key('profile_signed_in')), findsNothing);
  });

  testWidgets('LK3 linked: no button, and the linked text reads exactly Signed in with Google',
      (tester) async {
    await _pumpProfile(tester, _Harness(initiallyLinked: true));
    expect(find.byKey(const Key('profile_sign_in')), findsNothing);
    final text = find.byKey(const Key('profile_signed_in'));
    expect(text, findsOneWidget);
    expect(tester.widget<Text>(text).data, 'Signed in with Google');
  });

  testWidgets('LK4 already linked to another user shows the already-used copy and touches nothing',
      (tester) async {
    final h = _Harness();
    await _pumpProfile(tester, h);
    await _startLink(tester);
    h.authEvents.addError(
      const AuthException('Identity is already linked', statusCode: kIdentityAlreadyExists, code: 'server_error'),
    );
    await _settle(tester);
    expect(find.text(_alreadyUsedCopy), findsOneWidget);
    h.expectNothingElseTouched();
  });

  testWidgets('LK5 across a successful link the user id is unchanged and no local row is deleted',
      (tester) async {
    final h = _Harness();
    await _pumpProfile(tester, h);
    final before = h.anon.userId;
    await tester.tap(find.byKey(const Key('profile_sign_in')));
    await _settle(tester);
    expect(h.google.calls, 1);
    h.linked.add(true);
    await _settle(tester);
    expect(find.byKey(const Key('profile_signed_in')), findsOneWidget);
    expect(h.anon.userId, before);
    h.expectNothingElseTouched();
  });

  testWidgets('LK6 any other link error shows the slice 1 failure copy', (tester) async {
    final h = _Harness();
    await _pumpProfile(tester, h);
    await _startLink(tester);
    h.authEvents.addError(const AuthException('Unexpected failure', statusCode: 'unexpected_failure'));
    await _settle(tester);
    expect(find.text(_failedCopy), findsOneWidget);
    expect(find.text(_alreadyUsedCopy), findsNothing);
  });

  testWidgets('LK7 no result, notice or log line carries a token, user id, email or name',
      (tester) async {
    final logs = <String>[];
    final previous = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) logs.add(message);
    };
    try {
      final h = _Harness();
      await _pumpProfile(tester, h);
      await _startLink(tester);
      h.authEvents.addError(AuthException(
        'access_token=$_sentinelSecret email=$_sentinelSecret sub=$_sentinelUserId',
        statusCode: kIdentityAlreadyExists,
      ));
      await _settle(tester);
      ScaffoldMessenger.of(tester.element(find.byType(ProfileScreen))).removeCurrentSnackBar();
      await _startLink(tester);
      h.authEvents.addError(AuthException('name=$_sentinelSecret', statusCode: 'other'));
      await _settle(tester);
      final failed = await authOutcomeFromLaunch(
        () async => throw AuthException('refresh_token=$_sentinelSecret'),
      );
      final result = SignInResult.from(failed);
      final shown = tester.widgetList<Text>(find.byType(Text)).map((t) => t.data ?? '').join(' ');
      final everything = '$shown ${result.outcome} ${result.message ?? ''} ${logs.join(' ')}';
      expect(everything, isNot(contains(_sentinelSecret)));
      expect(everything, isNot(contains(_sentinelUserId)));
    } finally {
      debugPrint = previous;
    }
  });

  testWidgets('LK8 kShowSignOut is still false and no Sign Out button is shown', (tester) async {
    expect(kShowSignOut, isFalse);
    await _pumpProfile(tester, _Harness());
    expect(find.byKey(const Key('profile_sign_out')), findsNothing);
    expect(find.text('Sign Out'), findsNothing);
  });

  testWidgets('LK9 a stream error with no link in progress shows no notice', (tester) async {
    final h = _Harness();
    await _pumpProfile(tester, h);
    final container = ProviderScope.containerOf(tester.element(find.byType(ProfileScreen)));
    h.authEvents.addError(
      const AuthException('Token refresh failed', statusCode: kIdentityAlreadyExists),
    );
    h.authEvents.addError(const AuthException('Token refresh failed', statusCode: '500'));
    await _settle(tester);
    expect(container.read(linkNoticeProvider), isNull);
    expect(find.byType(SnackBar), findsNothing);
    expect(find.text(_alreadyUsedCopy), findsNothing);
    expect(find.text(_failedCopy), findsNothing);
    h.expectNothingElseTouched();
  });

  testWidgets('LK10 after a link starts, the first error shows once and a second shows nothing',
      (tester) async {
    final h = _Harness();
    await _pumpProfile(tester, h);
    final container = ProviderScope.containerOf(tester.element(find.byType(ProfileScreen)));
    await _startLink(tester);
    h.authEvents.addError(const AuthException('Unexpected failure', statusCode: 'unexpected_failure'));
    await _settle(tester);
    final first = container.read(linkNoticeProvider);
    expect(first?.notice, LinkNotice.failed);
    expect(find.text(_failedCopy), findsOneWidget);
    h.authEvents.addError(
      const AuthException('Identity is already linked', statusCode: kIdentityAlreadyExists),
    );
    await _settle(tester);
    expect(identical(container.read(linkNoticeProvider), first), isTrue);
    // Let the first SnackBar time out; a queued second one would show now.
    for (var i = 0; i < 4; i++) {
      await tester.pump(const Duration(seconds: 2));
    }
    expect(find.text(_alreadyUsedCopy), findsNothing);
  });
}
