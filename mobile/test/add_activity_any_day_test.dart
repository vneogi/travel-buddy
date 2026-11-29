// SPEC-42 amendment 2026-11-29: Add activity on every day (AD1 to AD6).
//
// Harness copied from spec42_direct_add_test.dart (not imported): unique
// in-memory OfflineDatabase, mocked repository, FFI flush, one testWidgets
// per case. Opening the sheet makes no network call.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:travel_buddy/core/api_client.dart';
import 'package:travel_buddy/core/connectivity_helper.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/data/repositories.dart';
import 'package:travel_buddy/features/direct_add/direct_add_sheet.dart';
import 'package:travel_buddy/features/itinerary/itinerary_notifier.dart';
import 'package:travel_buddy/features/itinerary/itinerary_screen.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/render/render_strings.dart';
import 'package:travel_buddy/services/signal_service.dart';

class _MockTripRepository extends Mock implements TripRepository {}

class _MockApiClient extends Mock implements ApiClient {}

class _MockSignalService extends Mock implements SignalService {}

class _FakeConnectivity extends ConnectivityHelper {
  final bool online;
  _FakeConnectivity({this.online = true});
  @override
  Future<bool> checkConnectivity() async => online;
}

const _tripId = 'trip-aad';
const _region = 'vientiane_laos';
int _harnessCounter = 0;

DateTime _ictDay(int offset) {
  final ict = DateTime.now().toUtc().add(const Duration(hours: 7));
  return DateTime.utc(ict.year, ict.month, ict.day + offset);
}

String _iso(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

DateTime _at(DateTime day, int hour) =>
    DateTime.utc(day.year, day.month, day.day, hour).subtract(const Duration(hours: 7));

final _day1 = _iso(_ictDay(1));
final _day2 = _iso(_ictDay(2));

const _slotHours = {'morning_tour': 9, 'lunch': 12, 'afternoon_evening_tour': 14, 'dinner': 18};

TripNode _flex(String id, String slot, {int day = 1, NodeStatus status = NodeStatus.pending}) =>
    TripNode(
      nodeId: id,
      venueName: 'Stop $id',
      venueId: 'v-$id',
      scheduledStart: _at(_ictDay(day), _slotHours[slot]!),
      durationMinutes: 60,
      isLocked: false,
      status: status,
      vibeTags: const [],
      geoRegion: _region,
      slotName: slot,
    );

TripNode _booking(String id, {required String type, required DateTime start, int minutes = 120, String? slot}) =>
    TripNode(
      nodeId: id,
      venueName: 'Booking $id',
      scheduledStart: start,
      durationMinutes: minutes,
      isLocked: true,
      status: NodeStatus.pending,
      vibeTags: const [],
      geoRegion: _region,
      nodeKind: 'booking',
      bookingType: type,
      slotName: slot,
    );

TripState _trip(List<TripNode> nodes, {int days = 2}) => TripState(
      tripId: _tripId,
      userId: 'user-aad',
      geoRegion: _region,
      nodes: nodes,
      creationContext: CreationContext(
        destination: _region,
        startDateLocal: _iso(_ictDay(1)),
        endDateLocal: _iso(_ictDay(days)),
      ),
    );

typedef _Harness = ({ProviderContainer container, OfflineDatabase db, void Function() close});

Future<_Harness> _buildHarness(TripState trip) async {
  _harnessCounter++;
  final db = OfflineDatabase(testPath: 'file:aad_$_harnessCounter?mode=memory&cache=shared');
  final repo = _MockTripRepository();
  when(() => repo.getTrip(_tripId)).thenAnswer((_) async => trip);
  final api = _MockApiClient();
  when(() => api.get(any(), query: any(named: 'query'))).thenAnswer((inv) async {
    final path = inv.positionalArguments.first as String;
    if (path.endsWith('/alerts')) {
      return {
        'trip_id': _tripId,
        'status': 'unconfigured',
        'alerts': <Object>[],
        'refreshed_at': '2026-08-31T12:00:00.000Z',
      };
    }
    return {
      'user_id': 'user-aad',
      'tier': 'free',
      'daily_reroutes_used': 0,
      'daily_reroutes_remaining': 3,
      'max_daily_reroutes': 3,
    };
  });
  final container = ProviderContainer(overrides: [
    tripRepoProvider.overrideWithValue(repo),
    apiClientProvider.overrideWithValue(api),
    offlineDatabaseProvider.overrideWithValue(db),
    identityCacheScopeProvider.overrideWithValue('account:user-aad'),
    signalServiceProvider.overrideWithValue(_MockSignalService()),
  ]);
  final loaded = Completer<void>();
  final sub = container.listen(
    itineraryControllerProvider(_tripId),
    (_, next) {
      if (!next.loading && !loaded.isCompleted) loaded.complete();
    },
    fireImmediately: true,
  );
  await loaded.future;
  return (container: container, db: db, close: sub.close);
}

Future<void> _flushFfi(WidgetTester tester, {Finder? until, int maxRounds = 40}) async {
  for (var i = 0; i < maxRounds; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pump();
    if (until != null && tester.any(until)) return;
  }
  if (until != null) expect(until, findsWidgets);
}

Future<void> _pumpScreen(WidgetTester tester, _Harness h, Finder until, {bool online = true}) async {
  await tester.pumpWidget(UncontrolledProviderScope(
    container: h.container,
    child: MaterialApp(
      home: ItineraryScreen(tripId: _tripId, connectivityOverride: _FakeConnectivity(online: online)),
    ),
  ));
  await _flushFfi(tester, until: until);
}

Future<void> _tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(Key(key));
  await tester.ensureVisible(f);
  await tester.pump(const Duration(milliseconds: 100));
  await tester.tap(f);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 500));
}

Future<void> _teardown(WidgetTester tester, _Harness h) async {
  await tester.pumpWidget(const SizedBox());
  await _flushFfi(tester, maxRounds: 2);
  h.close();
  h.container.dispose();
  await tester.runAsync(() => h.db.close());
}

ChoiceChip _chip(WidgetTester tester, String slot) =>
    tester.widget<ChoiceChip>(find.byKey(Key('direct_add_slot_$slot')));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;

  testWidgets(
    'AD1 a day with a stop shows day_add; an empty day shows only empty_day_add',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final h = await tester.runAsync(() => _buildHarness(_trip([_flex('m1', 'morning_tour')])));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day1')));
      expect(find.byKey(Key('day_add_$_day1')), findsOneWidget);
      expect(find.byKey(Key('empty_day_add_$_day1')), findsNothing);
      expect(find.byKey(Key('empty_day_add_$_day2')), findsOneWidget);
      expect(find.byKey(Key('day_add_$_day2')), findsNothing);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'AD2 a day that holds only a hotel presentation shows day_add',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      // Check-in day 1 15:00 for 44 h: covers day 1 and day 2, checkout day 3.
      final hotel = _booking('h1', type: 'hotel', start: _at(_ictDay(1), 15), minutes: 44 * 60);
      final h = await tester.runAsync(() => _buildHarness(_trip([hotel], days: 3)));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day2')));
      expect(find.byKey(Key('day_add_$_day2')), findsOneWidget);
      expect(find.byKey(Key('empty_day_add_$_day2')), findsNothing);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'AD3 the row opens the sheet; the held slot is disabled and the Taken line names it',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final h = await tester.runAsync(() => _buildHarness(_trip([_flex('m1', 'morning_tour')])));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day1')));
      await _tapKey(tester, 'day_add_$_day1');
      expect(find.byType(DirectAddSheet), findsOneWidget);
      expect(tester.widget<DirectAddSheet>(find.byType(DirectAddSheet)).targetDate, _day1);
      expect(_chip(tester, 'morning_tour').onSelected, isNull);
      for (final s in ['lunch', 'afternoon_evening_tour', 'dinner']) {
        expect(_chip(tester, s).onSelected, isNotNull, reason: s);
      }
      expect(find.text('Taken: Morning.'), findsOneWidget);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'AD4 with all four slots held every chip is disabled and the all-taken copy shows',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final nodes = [for (final s in kDirectAddSlots) _flex('n-$s', s)];
      final h = await tester.runAsync(() => _buildHarness(_trip(nodes)));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day1')));
      await _tapKey(tester, 'day_add_$_day1');
      for (final s in kDirectAddSlots) {
        expect(_chip(tester, s).onSelected, isNull, reason: s);
      }
      expect(find.text(kDirectAddAllTaken), findsOneWidget);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'AD5 offline the row shows the offline banner and opens no sheet',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final h = await tester.runAsync(() => _buildHarness(_trip([_flex('m1', 'morning_tour')])));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day1')), online: false);
      await _tapKey(tester, 'day_add_$_day1');
      await _flushFfi(tester, maxRounds: 4);
      expect(find.byType(DirectAddSheet), findsNothing);
      expect(find.textContaining(RenderStrings.offlineUnavailable), findsWidgets);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'AD6 a skipped stop or a booking does not hold a slot',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final nodes = [
        _flex('skipped', 'morning_tour', status: NodeStatus.skipped),
        _booking('tour', type: 'tour', start: _at(_ictDay(1), 12), slot: 'lunch'),
        _flex('d1', 'dinner'),
      ];
      expect(directAddOccupiedSlots(nodes, _ictDay(1)), {'dinner'});
      final h = await tester.runAsync(() => _buildHarness(_trip(nodes)));
      if (h == null) fail('harness null');
      await _pumpScreen(tester, h, find.byKey(Key('day_add_$_day1')));
      await _tapKey(tester, 'day_add_$_day1');
      expect(_chip(tester, 'morning_tour').onSelected, isNotNull);
      expect(_chip(tester, 'lunch').onSelected, isNotNull);
      expect(_chip(tester, 'dinner').onSelected, isNull);
      expect(find.text('Taken: Dinner.'), findsOneWidget);
      await _teardown(tester, h);
    },
  );
}
