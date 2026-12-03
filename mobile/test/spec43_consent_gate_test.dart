// SPEC-43 Gap 7: phone consent gate (DT1 to DT11).
// Fake HTTP client, fixed clock, in-memory SQLite outbox. No network.
// Written without a local Flutter SDK; CI is the first compile and run.

import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:sqflite/sqflite.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:travel_buddy/core/anon_session.dart';
import 'package:travel_buddy/core/api_client.dart';
import 'package:travel_buddy/core/api_exception.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/features/profile/sign_out_controller.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/offline/sync_engine.dart';
import 'package:travel_buddy/services/consent_repository.dart';
import 'package:travel_buddy/services/consent_state.dart';
import 'package:travel_buddy/services/signal_service.dart';

const _nv = '2026-12-02-1';
final _now = DateTime.utc(2026, 12, 3, 12);
DateTime _clock() => _now;

class _NoSync extends Fake implements SyncEngine {
  @override
  void triggerSync() {}
}

class _MockSyncEngine extends Mock implements SyncEngine {}

/// Records calls; answers GET /consent from [consentBody] and can fail POSTs.
class _FakeApi extends Fake implements ApiClient {
  Object? consentBody;
  Object? getError;
  Object? postError;
  final posts = <String>[];
  int gets = 0;

  @override
  Future<dynamic> get(String path, {Map<String, dynamic>? query}) async {
    gets++;
    final error = getError;
    if (error != null) throw error;
    return consentBody;
  }

  @override
  Future<dynamic> post(String path, {Object? body}) async {
    posts.add(path);
    final error = postError;
    if (error != null) throw error;
    return <String, dynamic>{};
  }
}

Map<String, dynamic> _body(Map<String, bool> granted, {bool current = true, String expires = '2027-12-02T12:00:00+00:00'}) => {
      'notice_version': _nv,
      'user_id': 'user-SECRET-DT11',
      'purposes': {
        for (final p in kOptionalPurposes)
          p: {
            'granted': granted[p] ?? false,
            'expires_at': (granted[p] ?? false) ? expires : null,
            'notice_version_current': (granted[p] ?? false) && current,
          },
      },
    };

int _dbCounter = 0;
Future<OfflineDatabase> _db() async {
  _dbCounter++;
  final db = OfflineDatabase(testPath: 'file:spec43_consent_$_dbCounter?mode=memory&cache=shared');
  await db.db;
  return db;
}

ConsentRepository _repo(_FakeApi api, ConsentState state, OfflineDatabase db, {bool online = true}) =>
    ConsentRepository(api: api, state: state, db: db, isOnline: () async => online);

Future<void> _emitType(SignalService service, String type) =>
    service.emit(signalType: type, placeRef: 'place-$type', tripId: 'trip-1');

Future<void> _enqueueRaw(OfflineDatabase db, String id, String type) =>
    db.enqueue(id, jsonEncode({'signal_id': id, 'signal_type': type, 'place_ref': 'p'}), _now.toIso8601String());

Future<List<String>> _outboxTypes(OfflineDatabase db) async {
  final database = await db.db;
  final rows = await database.query('outbox', columns: ['payload_json'], orderBy: 'signal_id');
  return [for (final r in rows) (jsonDecode(r['payload_json'] as String) as Map)['signal_type'] as String];
}

Future<List<String>> _outboxIds(OfflineDatabase db) async {
  final database = await db.db;
  final rows = await database.query('outbox', columns: ['signal_id'], orderBy: 'signal_id');
  return [for (final r in rows) r['signal_id'] as String];
}

class _FakeAnonAuth implements AnonAuth {
  bool _hasSession = true;

  @override
  bool get hasSession => _hasSession;

  @override
  Future<void> signInAnonymously() async {
    _hasSession = true;
  }

  @override
  Future<void> signOut() async {
    _hasSession = false;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;

  test('DT1 the Dart signal-to-purpose map equals the shared JSON fixture', () {
    final raw = File('test/fixtures/consent/signal_purposes.json').readAsStringSync();
    final fixture = (jsonDecode(raw) as Map).cast<String, String>();
    expect(kSignalPurposes, fixture);
  });

  test('DT2 cold start: no optional signal type is queued', () async {
    final db = await _db();
    addTearDown(db.close);
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: ConsentState(clock: _clock));
    for (final entry in kSignalPurposes.entries) {
      if (entry.value != kPurposeNecessary) await _emitType(service, entry.key);
    }
    for (final type in kOptionalSignalTypes) {
      await _emitType(service, type);
    }
    expect(await db.getOutboxSize(), 0);
  });

  test('DT3 a personalization grant queues personalization types; analytics needs its own grant', () async {
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock);
    final api = _FakeApi()..consentBody = _body({'personalization': true});
    final repo = _repo(api, state, db);
    expect(await repo.grant('personalization', _nv, 'en-GB'), isTrue);
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: state);
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    await service.emitRerouteAccepted(placeRef: 'a', replacementRef: 'b', tripId: 'trip-1');
    await _emitType(service, 'arrival_delta');
    expect(await _outboxTypes(db), unorderedEquals(['user_loved', 'reroute_accepted']));
    api.consentBody = _body({'personalization': true, 'analytics': true});
    expect(await repo.grant('analytics', _nv, 'en-GB'), isTrue);
    await _emitType(service, 'arrival_delta');
    expect(await _outboxTypes(db), unorderedEquals(['user_loved', 'reroute_accepted', 'arrival_delta']));
  });

  test('DT4 a grant under an older notice version does not queue', () async {
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock);
    expect(state.applyServer(_body({'personalization': true}, current: false)), isTrue);
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: state);
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(await db.getOutboxSize(), 0);
    state
      ..setNoticeVersion('2026-12-09-2')
      ..setGrant('personalization', PurposeGrant(granted: true, expiresAt: DateTime.utc(2027, 6, 1), noticeVersion: _nv));
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(await db.getOutboxSize(), 0);
  });

  test('DT5 an expired grant does not queue', () async {
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock)
      ..setNoticeVersion(_nv)
      ..setGrant('personalization', PurposeGrant(granted: true, expiresAt: DateTime.utc(2026, 12, 1), noticeVersion: _nv));
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: state);
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(await db.getOutboxSize(), 0);
  });

  test('DT6 necessary types queue with no consent state at all', () async {
    final db = await _db();
    addTearDown(db.close);
    final service = SignalService(db: db, syncEngine: _NoSync());
    final necessary = [for (final e in kSignalPurposes.entries) if (e.value == kPurposeNecessary) e.key];
    expect(necessary, isNotEmpty);
    for (final type in necessary) {
      await _emitType(service, type);
    }
    expect(await _outboxTypes(db), unorderedEquals(necessary));
  });

  test('DT7 withdraw deletes unsent personalization rows only and clears state even when the call fails', () async {
    final db = await _db();
    addTearDown(db.close);
    await _enqueueRaw(db, 'a-pending-loved', 'user_loved');
    await _enqueueRaw(db, 'b-failed-reroute', 'reroute_rejected');
    await db.markFailed(['b-failed-reroute'], 'gone');
    await _enqueueRaw(db, 'c-inflight-loved', 'user_loved');
    await db.markInflight(['c-inflight-loved']);
    await _enqueueRaw(db, 'd-pending-arrival', 'arrival_delta');
    await _enqueueRaw(db, 'e-pending-session', 'session_start');
    final state = ConsentState(clock: _clock);
    expect(state.applyServer(_body({'personalization': true})), isTrue);
    expect(state.allows('personalization'), isTrue);
    final api = _FakeApi()
      ..consentBody = _body({'personalization': true})
      ..postError = const ServerException();
    final repo = _repo(api, state, db);
    expect(await repo.withdraw('personalization'), isFalse);
    expect(state.allows('personalization'), isFalse);
    expect(await _outboxIds(db), ['c-inflight-loved', 'd-pending-arrival', 'e-pending-session']);
    // The server still says granted; the pending withdrawal keeps it denied.
    await repo.refresh();
    expect(state.allows('personalization'), isFalse);
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: state);
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(await db.getOutboxSize(), 3);
  });

  test('DT8 sign-out clears consent state and the next emit is blocked', () async {
    final db = await _db();
    final sync = _MockSyncEngine();
    when(() => sync.haltForAuthChange()).thenAnswer((_) {});
    when(() => sync.resetAuthHalted()).thenAnswer((_) {});
    when(() => sync.start()).thenAnswer((_) async {});
    when(() => sync.triggerSync()).thenAnswer((_) {});
    final container = ProviderContainer(overrides: [
      offlineDatabaseProvider.overrideWithValue(db),
      anonAuthProvider.overrideWithValue(_FakeAnonAuth()),
      syncEngineProvider.overrideWithValue(sync),
    ]);
    addTearDown(container.dispose);
    addTearDown(db.close);
    final before = container.read(consentStateProvider);
    expect(before.applyServer(_body({'personalization': true})), isTrue);
    expect(before.allows('personalization'), isTrue);
    final result = await container.read(signOutControllerProvider.notifier).run();
    expect(result.ok, isTrue);
    expect(before.allows('personalization'), isFalse);
    expect(container.read(consentStateProvider).allows('personalization'), isFalse);
    await container.read(signalServiceProvider).emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(await db.getOutboxSize(), 0);
  });

  test('DT9 a 403 on grant leaves state denied and grant is not retried in the session', () async {
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock);
    final api = _FakeApi()
      ..consentBody = _body({'personalization': true})
      ..postError = const ForbiddenException();
    final repo = _repo(api, state, db);
    expect(await repo.grant('personalization', _nv, 'en-GB'), isFalse);
    expect(state.allows('personalization'), isFalse);
    expect(repo.requiresAccount, isTrue);
    expect(await repo.grant('personalization', _nv, 'en-GB'), isFalse);
    expect(api.posts, ['/consent/grant']);
    expect(state.allows('personalization'), isFalse);
  });

  test('DT10 a failed refresh keeps the last good state and never grants', () async {
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock);
    final api = _FakeApi()..consentBody = _body({'personalization': true});
    final repo = _repo(api, state, db);
    expect(await repo.refresh(), isTrue);
    expect(state.allows('personalization'), isTrue);
    api.getError = const NetworkException();
    expect(await repo.refresh(), isFalse);
    expect(state.allows('personalization'), isTrue);
    api
      ..getError = null
      ..consentBody = {
        'notice_version': _nv,
        'purposes': {
          'marketing': {'granted': 'yes', 'expires_at': '2027-12-02T12:00:00+00:00', 'notice_version_current': true},
        },
      };
    expect(await repo.refresh(), isFalse);
    expect(state.allows('marketing'), isFalse);
    expect(state.allows('personalization'), isTrue);
    final offline = _repo(api, state, db, online: false);
    final getsBefore = api.gets;
    expect(await offline.refresh(), isFalse);
    expect(api.gets, getsBefore);
    expect(state.allows('personalization'), isTrue);
  });

  test('DT11 consent logs carry no user id, locale or notice text', () async {
    final logs = <String>[];
    final previous = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) logs.add(message);
    };
    addTearDown(() => debugPrint = previous);
    final db = await _db();
    addTearDown(db.close);
    final state = ConsentState(clock: _clock);
    final api = _FakeApi()..consentBody = _body({'personalization': true});
    final repo = _repo(api, state, db);
    const locale = 'zz-DT11q';
    const notice = 'notice-DT11-unique';
    await repo.grant('personalization', notice, locale);
    await repo.refresh();
    await repo.withdraw('personalization');
    api.postError = const ForbiddenException();
    await repo.grant('analytics', notice, locale);
    final service = SignalService(db: db, syncEngine: _NoSync(), consent: state);
    await service.emitUserLoved(placeRef: 'souk', tripId: 'trip-1');
    expect(logs.where((l) => l.startsWith('[Consent]')), isNotEmpty);
    for (final line in logs) {
      expect(line.contains('user-SECRET-DT11'), isFalse, reason: line);
      expect(line.contains(locale), isFalse, reason: line);
      expect(line.contains(notice), isFalse, reason: line);
      expect(line.contains(_nv), isFalse, reason: line);
    }
  });
}
