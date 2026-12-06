// SPEC-24 slice 1: Google sign-in plumbing behind a flag (SI1 to SI5).
// See docs/briefs/GENIE_SPEC24_SLICE1_SIGNIN.md. The entry point is hidden;
// sign-in only starts the browser flow. No merge, no data moves.

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:travel_buddy/core/anon_session.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/profile/profile_screen.dart';
import 'package:travel_buddy/features/profile/sign_in_controller.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/offline/sync_engine.dart';
import 'package:travel_buddy/services/consent_state.dart';

class _MockSyncEngine extends Mock implements SyncEngine {}

class _MockOfflineDatabase extends Mock implements OfflineDatabase {}

class _FakeAnonAuth implements AnonAuth {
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
  _FakeGoogleAuth(this._launch);
  final Future<bool> Function() _launch;
  int calls = 0;

  @override
  Future<AuthOutcome> signInWithGoogle() {
    calls++;
    return authOutcomeFromLaunch(_launch);
  }
}

const _secret = 'SENTINEL-si-token-and-user';
const _failedCopy =
    'Sign-in did not finish. Your trips on this phone are unchanged.';
final _purpose = kOptionalPurposes.first;

Future<bool> _opened() async => true;
Future<bool> _notOpened() async => false;
Future<bool> _throws() async => throw Exception('access_token=$_secret sub=$_secret');

class _Harness {
  final db = _MockOfflineDatabase();
  final sync = _MockSyncEngine();
  final consent = ConsentState();
  final anon = _FakeAnonAuth();
  final _FakeGoogleAuth google;

  _Harness(Future<bool> Function() launch) : google = _FakeGoogleAuth(launch) {
    when(() => db.deleteAllLocalRows()).thenAnswer((_) async {});
    consent.setNoticeVersion('v1');
    consent.setGrant(
      _purpose,
      PurposeGrant(granted: true, expiresAt: DateTime.utc(2099), noticeVersion: 'v1'),
    );
  }

  List<Override> get overrides => [
        googleSignInAuthProvider.overrideWithValue(google),
        anonAuthProvider.overrideWithValue(anon),
        offlineDatabaseProvider.overrideWithValue(db),
        syncEngineProvider.overrideWithValue(sync),
        consentStateProvider.overrideWithValue(consent),
        userStatusProvider.overrideWith(
          (ref) async => const UserStatus(
            userId: 'profile-user',
            tier: 'free',
            used: 0,
            remaining: 3,
            max: 3,
          ),
        ),
        deviceIdProvider.overrideWith((ref) => 'device-si'),
      ];

  Future<SignInResult> runController() {
    final container = ProviderContainer(overrides: overrides);
    addTearDown(container.dispose);
    return container.read(signInControllerProvider.notifier).run();
  }

  /// No local row deleted (trip list unchanged), consent kept, sync untouched,
  /// and the anonymous session neither signed out nor re-minted.
  void expectNothingElseTouched() {
    verifyZeroInteractions(db);
    verifyZeroInteractions(sync);
    expect(consent.allows(_purpose), isTrue);
    expect(anon.signOutCalls, 0);
    expect(anon.signInCalls, 0);
  }
}

Future<void> _pumpProfile(WidgetTester tester, _Harness h, {bool? showSignIn}) async {
  // Same surface as the existing profile tests, to avoid the known overflow.
  tester.view.physicalSize = const Size(800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    ProviderScope(
      overrides: h.overrides,
      child: MaterialApp(
        home: showSignIn == null ? const ProfileScreen() : ProfileScreen(showSignIn: showSignIn),
      ),
    ),
  );
  await tester.pump();
}

void main() {
  testWidgets('SI1 kShowSignIn is true and Profile shows the sign-in button when not linked',
      (tester) async {
    // SPEC-24 slice 2 (owner approved 2026-12-06): the entry point is shown.
    expect(kShowSignIn, isTrue);
    await _pumpProfile(tester, _Harness(_opened));
    expect(find.byKey(const Key('profile_sign_in')), findsOneWidget);
    expect(find.text('Sign in with Google'), findsOneWidget);
  });

  group('SI2 the controller maps the SDK result', () {
    test('browser opened gives ok', () async {
      final result = await _Harness(_opened).runController();
      expect(result.outcome, AuthOutcome.ok);
    });

    test('browser did not open gives cancelled', () async {
      final result = await _Harness(_notOpened).runController();
      expect(result.outcome, AuthOutcome.cancelled);
    });

    test('any error gives failed, with no token or user id anywhere', () async {
      final logs = <String>[];
      final previous = debugPrint;
      debugPrint = (String? message, {int? wrapWidth}) {
        if (message != null) logs.add(message);
      };
      addTearDown(() => debugPrint = previous);
      final result = await _Harness(_throws).runController();
      expect(result.outcome, AuthOutcome.failed);
      final visible = '${result.outcome} ${result.message ?? ''} ${logs.join(' ')}';
      expect(visible, isNot(contains(_secret)));
      expect(visible, isNot(contains('access_token')));
    });
  });

  group('SI3 sign-in touches no local rows, consent or sync', () {
    final launches = <String, Future<bool> Function()>{
      'opened': _opened,
      'not opened': _notOpened,
      'throws': _throws,
    };
    for (final entry in launches.entries) {
      test(entry.key, () async {
        final h = _Harness(entry.value);
        await h.runController();
        h.expectNothingElseTouched();
      });
    }
  });

  testWidgets('SI4 with the seam on, the button shows and calls signInWithGoogle once',
      (tester) async {
    final h = _Harness(_opened);
    await _pumpProfile(tester, h, showSignIn: true);
    expect(find.byKey(const Key('profile_sign_in')), findsOneWidget);
    expect(find.text('Sign in with Google'), findsOneWidget);
    await tester.tap(find.byKey(const Key('profile_sign_in')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(h.google.calls, 1);
  });

  testWidgets('SI5 a failed sign-in shows the copy and leaves the trips unchanged',
      (tester) async {
    final h = _Harness(_throws);
    await _pumpProfile(tester, h, showSignIn: true);
    await tester.tap(find.byKey(const Key('profile_sign_in')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text(_failedCopy), findsOneWidget);
    expect(h.google.calls, 1);
    h.expectNothingElseTouched();
  });
}
