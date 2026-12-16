// SPEC-24 restore on a fresh install (RS1 to RS12).
// See docs/briefs/GENIE_SPEC24_RESTORE_FRESH_INSTALL.md and the owner's
// decisions: the "no trips" check reads the cached Home list for the current
// identity and cache_trip only. Written without a local Flutter SDK; CI is the
// first compile and run. Sentinel values only: no real email, token, name or
// user id appears anywhere in this file.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:travel_buddy/core/anon_session.dart';
import 'package:travel_buddy/core/google_link.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/data/repositories.dart';
import 'package:travel_buddy/features/home/home_controller.dart';
import 'package:travel_buddy/features/profile/account_switch_controller.dart';
import 'package:travel_buddy/features/profile/profile_screen.dart';
import 'package:travel_buddy/features/profile/sign_in_controller.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/offline/sync_engine.dart';
import 'package:travel_buddy/routing/trip_route_auth.dart';
import 'package:travel_buddy/services/consent_state.dart';

class _MockSyncEngine extends Mock implements SyncEngine {}

class _MockTripRepository extends Mock implements TripRepository {}

class _MockOfflineDatabase extends Mock implements OfflineDatabase {}

class _MockGoTrue extends Mock implements GoTrueClient {}

const _userA = 'SENTINEL-user-a';
const _userB = 'SENTINEL-user-b';
const _secret = 'SENTINEL-token-email-name';
const _restoreFailedCopy = 'Sign-in did not finish. Nothing on this phone was changed.';
const _linkFailedCopy = 'Sign-in did not finish. Your trips on this phone are unchanged.';
const _redirect = 'com.vneogi.travelbuddy://login-callback/';
final _purpose = kOptionalPurposes.first;

const _localTables = [
  'outbox',
  'cache_trip',
  'cache_place',
  'cache_trip_list',
  'alert_cache',
  'alert_dismissals',
  'loved_places',
  'app_kv',
  'node_outcome',
  'ask_message',
  'ask_thread',
  'notification_cache',
  'notification_dismissals',
];

class _FakeLink implements GoogleSignInAuth {
  int calls = 0;
  AuthOutcome result = AuthOutcome.ok;
  @override
  Future<AuthOutcome> signInWithGoogle() async {
    calls++;
    return result;
  }
}

class _FakeRestore implements GoogleRestoreAuth {
  int calls = 0;
  AuthOutcome result = AuthOutcome.ok;
  @override
  Future<AuthOutcome> restoreWithGoogle() async {
    calls++;
    return result;
  }
}

/// Records which SDK browser flow runs; never hits the network.
class _RecordingOAuth implements GoTrueOAuthCalls {
  final List<String> calls = <String>[];
  final bool fail;
  _RecordingOAuth({this.fail = false});
  @override
  Future<bool> linkIdentity(OAuthProvider provider, {String? redirectTo}) async {
    calls.add('linkIdentity ${provider.name} $redirectTo');
    return true;
  }

  @override
  Future<bool> signInWithOAuth(OAuthProvider provider, {String? redirectTo}) async {
    calls.add('signInWithOAuth ${provider.name} $redirectTo');
    if (fail) throw Exception('$_secret $_userA');
    return true;
  }
}

class _RecordingDb extends OfflineDatabase {
  final List<String> events;
  bool failDelete = false;
  bool failRowsRead = false;
  _RecordingDb(this.events, String path) : super(testPath: path);

  @override
  Future<void> deleteAllLocalRows() async {
    events.add('db.deleteAll');
    if (failDelete) throw Exception('$_secret $_userB');
    await super.deleteAllLocalRows();
  }

  @override
  Future<bool> hasCachedTripRows() async {
    if (failRowsRead) throw Exception('rows unreadable');
    return super.hasCachedTripRows();
  }
}

class _RecordingConsent extends ConsentState {
  final List<String> events;
  _RecordingConsent(this.events);

  @override
  void clearAll() {
    events.add('consent.clear');
    super.clearAll();
  }
}

void _stubSync(_MockSyncEngine sync, List<String> events) {
  when(() => sync.haltForAuthChange()).thenAnswer((_) {
    events.add('sync.halt');
  });
  when(() => sync.resetAuthHalted()).thenAnswer((_) {
    events.add('sync.reset');
  });
  when(() => sync.start()).thenAnswer((_) async {
    events.add('sync.start');
  });
}

int _dbCounter = 0;

class _Harness {
  final events = <String>[];
  final sync = _MockSyncEngine();
  final link = _FakeLink();
  final restore = _FakeRestore();
  final repo = _MockTripRepository();
  final authEvents = StreamController<AuthState>.broadcast();
  String? currentUser = _userA;
  DateTime now = DateTime.utc(2026, 12, 16, 9);
  late final _RecordingDb db;
  late final _RecordingConsent consent;
  late final ProviderContainer container;

  static Future<_Harness> create() async {
    final h = _Harness();
    _dbCounter++;
    h.db = _RecordingDb(h.events, 'file:spec24_restore_$_dbCounter?mode=memory&cache=shared');
    await h.db.db;
    h.consent = _RecordingConsent(h.events);
    h.consent.setNoticeVersion('v1');
    h.consent.setGrant(
      _purpose,
      PurposeGrant(granted: true, expiresAt: DateTime.utc(2099), noticeVersion: 'v1'),
    );
    _stubSync(h.sync, h.events);
    when(() => h.repo.getHomeSnapshot()).thenAnswer((_) async => h.homeForCurrentUser());
    h.container = ProviderContainer(overrides: [
      offlineDatabaseProvider.overrideWithValue(h.db),
      syncEngineProvider.overrideWithValue(h.sync),
      consentStateProvider.overrideWith((ref) => h.consent),
      tripRepoProvider.overrideWithValue(h.repo),
      googleSignInAuthProvider.overrideWithValue(h.link),
      googleRestoreAuthProvider.overrideWithValue(h.restore),
      authStateStreamProvider.overrideWithValue(h.authEvents.stream),
      currentAuthUserIdProvider.overrideWithValue(() => h.currentUser),
      accountSwitchClockProvider.overrideWithValue(() => h.now),
      identityCacheScopeProvider.overrideWith((ref) => 'account:${h.currentUser}'),
      userStatusProvider.overrideWith(
        (ref) async => const UserStatus(
          userId: _userA,
          tier: 'free',
          used: 0,
          remaining: 3,
          max: 3,
        ),
      ),
    ]);
    addTearDown(h.container.dispose);
    addTearDown(h.db.close);
    addTearDown(h.authEvents.close);
    addTearDown(ownedTripCatalog.clear);
    return h;
  }

  HomeSnapshot homeForCurrentUser() => HomeSnapshot(
        supportedRegions: const ['zanzibar_tanzania'],
        trips: currentUser == _userB
            ? [
                TripSummary(
                  tripId: 'trip-b',
                  geoRegion: 'zanzibar_tanzania',
                  nodeCount: 2,
                  bookingCount: 1,
                  updatedAt: DateTime.utc(2026, 12, 16),
                ),
              ]
            : const [],
      );

  /// The cached Home list for user A, as homeSnapshotProvider writes it.
  Future<void> cacheHomeList({List<Object> trips = const [], Object? featured}) => db.cacheTripList(
        'account:$_userA',
        jsonEncode({
          'supported_regions': ['zanzibar_tanzania'],
          'trips': trips,
          'featured_trip': featured,
        }),
      );

  Future<void> cacheTripRow() => db.cacheTrip(
        'trip-local',
        jsonEncode({'trip_id': 'trip-local', 'nodes': []}),
        identityScope: 'account:$_userA',
      );

  Future<void> seedLocalRows() async {
    await db.enqueue(
      'sig-a',
      jsonEncode({
        'signal_id': 'sig-a',
        'signal_type': 'user_loved',
        'captured_at': DateTime.utc(2026, 12, 16).toIso8601String(),
      }),
      DateTime.utc(2026, 12, 16).toIso8601String(),
    );
    await db.cachePlace(
      'place-a',
      jsonEncode({'name': 'Place A'}),
      identityScope: 'account:$_userA',
    );
    await db.setAppValue('last_session_at', DateTime.utc(2026, 12, 16).toIso8601String());
  }

  Future<SignInResult> tap() => container.read(signInControllerProvider.notifier).run();

  AccountSwitchController get switcher => container.read(accountSwitchProvider.notifier);

  Future<void> emit(AuthChangeEvent event, {String? asUser}) async {
    currentUser = asUser;
    authEvents.add(AuthState(event, null));
    await Future<void>.delayed(Duration.zero);
    await switcher.idle;
  }

  Future<int> count(String table) async {
    final database = await db.db;
    final rows = await database.rawQuery('SELECT COUNT(*) AS c FROM $table');
    return (rows.single['c'] as int?) ?? (rows.single['c'] as num).toInt();
  }
}

/// Widget harness for RS8: a mocked database (no sqflite inside testWidgets).
class _WidgetHarness {
  final db = _MockOfflineDatabase();
  final sync = _MockSyncEngine();
  final consent = ConsentState();
  final link = _FakeLink();
  final restore = _FakeRestore();
  final authEvents = StreamController<AuthState>.broadcast();

  _WidgetHarness() {
    when(() => db.getCachedTripList(any())).thenAnswer(
      (_) async => (json: '{"trips":[],"featured_trip":null}', cachedAt: DateTime.utc(2026, 12, 16)),
    );
    when(() => db.hasCachedTripRows()).thenAnswer((_) async => false);
    addTearDown(authEvents.close);
  }

  List<Override> get overrides => [
        googleSignInAuthProvider.overrideWithValue(link),
        googleRestoreAuthProvider.overrideWithValue(restore),
        offlineDatabaseProvider.overrideWithValue(db),
        syncEngineProvider.overrideWithValue(sync),
        consentStateProvider.overrideWithValue(consent),
        authStateStreamProvider.overrideWithValue(authEvents.stream),
        currentAuthUserIdProvider.overrideWithValue(() => _userA),
        accountSwitchClockProvider.overrideWithValue(() => DateTime.utc(2026, 12, 16, 9)),
        identityCacheScopeProvider.overrideWith((ref) => 'account:$_userA'),
        googleLinkedProvider.overrideWith((ref) => Stream<bool>.value(false)),
        userStatusProvider.overrideWith(
          (ref) async => const UserStatus(
            userId: _userA,
            tier: 'free',
            used: 0,
            remaining: 3,
            max: 3,
          ),
        ),
        deviceIdProvider.overrideWith((ref) => 'device-rs'),
      ];
}

Future<void> _pumpProfile(WidgetTester tester, _WidgetHarness h) async {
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

Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 500));
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;

  test('RS1 no trips (cached list empty, no cache_trip rows): the tap restores and never links',
      () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    final result = await h.tap();
    expect(h.restore.calls, 1);
    expect(h.link.calls, 0);
    expect(result.path, SignInPath.restore);
    expect(result.outcome, AuthOutcome.ok);
    expect(result.message, isNull);
    // The production restore uses signInWithOAuth with the exact redirect.
    final oauth = _RecordingOAuth();
    final outcome = await SupabaseAnonAuth(_MockGoTrue(), oauth: oauth).restoreWithGoogle();
    expect(outcome, AuthOutcome.ok);
    expect(oauth.calls, ['signInWithOAuth google $_redirect']);
    expect(oauth.calls.where((c) => c.startsWith('linkIdentity')), isEmpty);
  });

  test('RS2 the phone has a trip: the tap links and never restores', () async {
    final h = await _Harness.create();
    await h.cacheHomeList(trips: [
      {'trip_id': 'trip-a'},
    ]);
    final result = await h.tap();
    expect(h.link.calls, 1);
    expect(h.restore.calls, 0);
    expect(result.path, SignInPath.link);
    // A featured trip alone also counts as a trip.
    await h.cacheHomeList(featured: {'trip_id': 'trip-f'});
    await h.tap();
    expect(h.link.calls, 2);
    expect(h.restore.calls, 0);
  });

  test('RS3 the cached list is unreadable or the row check fails: the link path runs', () async {
    final h = await _Harness.create();
    await h.db.cacheTripList('account:$_userA', 'not json');
    await h.tap();
    expect(h.link.calls, 1);
    expect(h.restore.calls, 0);
    await h.cacheHomeList();
    h.db.failRowsRead = true;
    await h.tap();
    expect(h.link.calls, 2);
    expect(h.restore.calls, 0);
  });

  test('RS4 the cached list is empty but a cache_trip row exists: the link path runs', () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    await h.cacheTripRow();
    final result = await h.tap();
    expect(h.link.calls, 1);
    expect(h.restore.calls, 0);
    expect(result.path, SignInPath.link);
  });

  test('RS5 signedIn with a different user inside the window runs the switch lifecycle in order',
      () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    await h.seedLocalRows();
    ownedTripCatalog.replaceAll(['trip-old']);
    await h.tap();
    expect(h.restore.calls, 1);
    await h.emit(AuthChangeEvent.signedIn, asUser: _userB);
    expect(h.events, ['sync.halt', 'consent.clear', 'db.deleteAll', 'sync.reset', 'sync.start']);
    // The refetch may write the NEW account's Home list; none may remain under
    // the previous identity's cache scope.
    final database = await h.db.db;
    final previous = await database.rawQuery(
      'SELECT COUNT(*) AS c FROM cache_trip_list WHERE cache_key = ?',
      ['account:$_userA'],
    );
    expect((previous.single['c'] as num).toInt(), 0, reason: 'previous identity list remains');
    expect(await h.count('cache_trip'), 0);
    expect(await h.count('outbox'), 0);
    expect(await h.db.getOutboxSize(), 0);
    for (final table in _localTables.where((t) => t != 'cache_trip_list')) {
      expect(await h.count(table), 0, reason: '$table should be empty');
    }
    expect(ownedTripCatalog.loaded, isFalse);
    expect(ownedTripCatalog.ids, isEmpty);
    expect(h.consent.allows(_purpose), isFalse);
    verify(() => h.sync.start()).called(1);
  });

  test('RS6 signedIn with the same user id, or any other auth event, changes nothing', () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    await h.seedLocalRows();
    await h.tap();
    await h.emit(AuthChangeEvent.tokenRefreshed, asUser: _userB);
    await h.emit(AuthChangeEvent.initialSession, asUser: _userB);
    await h.emit(AuthChangeEvent.userUpdated, asUser: _userB);
    await h.emit(AuthChangeEvent.signedIn, asUser: _userA);
    expect(h.events, isEmpty);
    expect(await h.db.getOutboxSize(), 1);
    expect(h.consent.allows(_purpose), isTrue);
  });

  test('RS7 signedIn with a different user after the window has expired changes nothing',
      () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    await h.seedLocalRows();
    await h.tap();
    h.now = h.now.add(kLinkCallbackWindow + const Duration(minutes: 1));
    await h.emit(AuthChangeEvent.signedIn, asUser: _userB);
    expect(h.events, isEmpty);
    expect(await h.db.getOutboxSize(), 1);
  });

  testWidgets('RS8 browser did not open: no lifecycle, sync never halted, the new copy shows',
      (tester) async {
    final h = _WidgetHarness();
    h.restore.result = AuthOutcome.cancelled;
    h.link.result = AuthOutcome.cancelled;
    await _pumpProfile(tester, h);
    await tester.tap(find.byKey(const Key('profile_sign_in')));
    await _settle(tester);
    expect(find.text(_restoreFailedCopy), findsOneWidget);
    expect(find.text(_linkFailedCopy), findsNothing);
    verifyNever(() => h.sync.haltForAuthChange());
    verifyNever(() => h.db.deleteAllLocalRows());
  });

  testWidgets('RS8 an error inside the restore window: no lifecycle, sync never halted, the new copy shows',
      (tester) async {
    final h = _WidgetHarness();
    await _pumpProfile(tester, h);
    await tester.tap(find.byKey(const Key('profile_sign_in')));
    await _settle(tester);
    expect(h.restore.calls, 1);
    h.authEvents.addError(const AuthException('Callback failed', statusCode: '500'));
    await _settle(tester);
    expect(find.text(_restoreFailedCopy), findsOneWidget);
    expect(find.text(_linkFailedCopy), findsNothing);
    verifyNever(() => h.sync.haltForAuthChange());
    verifyNever(() => h.db.deleteAllLocalRows());
  });

  test('RS9 after the switch the Home trip list is refetched and shows the account trips',
      () async {
    final h = await _Harness.create();
    await h.cacheHomeList();
    await h.tap();
    await h.emit(AuthChangeEvent.signedIn, asUser: _userB);
    final home = await h.container.read(homeSnapshotProvider.future);
    expect(home.trips.single.tripId, 'trip-b');
    expect(ownedTripCatalog.ids, contains('trip-b'));
    verify(() => h.repo.getHomeSnapshot()).called(1);
  });

  test('RS10 nothing logged contains a token, user id or email', () async {
    final logs = <String>[];
    final original = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) => logs.add(message ?? '');
    addTearDown(() => debugPrint = original);

    final failing = SupabaseAnonAuth(_MockGoTrue(), oauth: _RecordingOAuth(fail: true));
    expect(await failing.restoreWithGoogle(), AuthOutcome.failed);

    final ok = await _Harness.create();
    await ok.cacheHomeList();
    await ok.tap();
    await ok.emit(AuthChangeEvent.signedIn, asUser: _userB);

    final broken = await _Harness.create();
    await broken.cacheHomeList();
    broken.db.failDelete = true;
    await broken.tap();
    await broken.emit(AuthChangeEvent.signedIn, asUser: _userB);

    expect(logs, isNotEmpty);
    for (final line in logs) {
      expect(line, isNot(contains(_secret)));
      expect(line, isNot(contains(_userA)));
      expect(line, isNot(contains(_userB)));
      expect(line, isNot(contains('@')));
      expect(line, isNot(contains('access_token')));
    }
  });

  test('RS11 the link path never starts the switch lifecycle', () async {
    final h = await _Harness.create();
    await h.cacheHomeList(trips: [
      {'trip_id': 'trip-a'},
    ]);
    await h.seedLocalRows();
    final result = await h.tap();
    expect(result.path, SignInPath.link);
    expect(h.link.calls, 1);
    await h.emit(AuthChangeEvent.signedIn, asUser: _userA);
    await h.emit(AuthChangeEvent.signedIn, asUser: _userB);
    expect(h.events, isEmpty);
    expect(await h.db.getOutboxSize(), 1);
  });

  test('RS12 no cached Home list: the link path runs', () async {
    final h = await _Harness.create();
    final result = await h.tap();
    expect(h.link.calls, 1);
    expect(h.restore.calls, 0);
    expect(result.path, SignInPath.link);
  });
}
