// SPEC-43 single-trip delete from Home (F1 to F4).
//
// A fake ApiClient records DELETE paths; a recording OfflineDatabase records
// local deletes. The Home snapshot is rebuilt from the fake server's trips.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:travel_buddy/core/api_client.dart';
import 'package:travel_buddy/core/api_exception.dart';
import 'package:travel_buddy/core/connectivity_helper.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/data/repositories.dart';
import 'package:travel_buddy/features/home/home_controller.dart';
import 'package:travel_buddy/features/home/home_screen.dart';
import 'package:travel_buddy/offline/offline_database.dart';

const _scope = 'account:trip-delete-test';

class _FakeConnectivity extends ConnectivityHelper {
  final bool online;
  _FakeConnectivity({this.online = true});
  @override
  Future<bool> checkConnectivity() async => online;
}

class _FakeApi extends Fake implements ApiClient {
  final trips = <String>['trip-1', 'trip-2'];
  final deletes = <String>[];
  Object? error;

  @override
  Future<dynamic> delete(String path) async {
    deletes.add(path);
    final err = error;
    if (err != null) throw err;
    trips.remove(path.split('/').last);
    return null;
  }
}

class _RecordingDb implements OfflineDatabase {
  final calls = <Invocation>[];

  @override
  dynamic noSuchMethod(Invocation invocation) {
    calls.add(invocation);
    return Future<void>.value();
  }

  bool called(Symbol name, String tripId) => calls.any((c) =>
      c.memberName == name &&
      c.namedArguments[#identityScope] == _scope &&
      c.namedArguments[#tripId] == tripId);
}

HomeSnapshot _snapshot(_FakeApi api) => HomeSnapshot(
      supportedRegions: const ['dubai_uae'],
      trips: [
        for (final id in api.trips)
          TripSummary(
            tripId: id,
            geoRegion: 'dubai_uae',
            nodeCount: 3,
            bookingCount: 0,
            updatedAt: DateTime.utc(2026, 11, 1),
          ),
      ],
    );

Future<void> _settle(WidgetTester t) async {
  for (var i = 0; i < 12; i++) {
    await t.pump(const Duration(milliseconds: 50));
  }
}

Future<void> _pump(WidgetTester tester, _FakeApi api, _RecordingDb db, {bool online = true}) async {
  await tester.pumpWidget(ProviderScope(
    overrides: [
      tripRepoProvider.overrideWithValue(TripRepository(api)),
      offlineDatabaseProvider.overrideWithValue(db),
      identityCacheScopeProvider.overrideWithValue(_scope),
      homeSnapshotProvider.overrideWith((ref) async => _snapshot(api)),
    ],
    child: MaterialApp(home: HomeScreen(connectivityOverride: _FakeConnectivity(online: online))),
  ));
  await _settle(tester);
}

Future<void> _openDeleteItem(WidgetTester tester, String tripId) async {
  await tester.ensureVisible(find.byKey(Key('trip_menu_$tripId')));
  await tester.tap(find.byKey(Key('trip_menu_$tripId')));
  await _settle(tester);
  expect(find.text('Delete trip'), findsOneWidget);
  await tester.tap(find.byKey(Key('trip_delete_$tripId')));
  await _settle(tester);
}

/// Confirms the dialog when it is shown (F2 to F4 test what Delete does).
Future<void> _confirmIfAsked(WidgetTester tester) async {
  final confirm = find.byKey(const Key('delete_trip_confirm'));
  if (confirm.evaluate().isNotEmpty) {
    await tester.tap(confirm);
    await _settle(tester);
  }
}

void main() {
  testWidgets('F1 menu shows Delete trip, opens the dialog, and Keep makes no API call',
      (tester) async {
    final api = _FakeApi();
    final db = _RecordingDb();
    await _pump(tester, api, db);
    await _openDeleteItem(tester, 'trip-1');
    expect(find.text(kDeleteTripTitle), findsOneWidget);
    expect(find.text(kDeleteTripBody), findsOneWidget);
    expect(find.text('Keep'), findsOneWidget);
    expect(find.text('Delete'), findsOneWidget);
    await tester.tap(find.byKey(const Key('delete_trip_keep')));
    await _settle(tester);
    expect(find.text(kDeleteTripTitle), findsNothing);
    expect(api.deletes, isEmpty);
    expect(db.calls, isEmpty);
    expect(find.byKey(const Key('trip_menu_trip-1')), findsOneWidget);
  });

  testWidgets('F2 Delete calls DELETE /trip/{id}, removes the card, clears local data',
      (tester) async {
    final api = _FakeApi();
    final db = _RecordingDb();
    await _pump(tester, api, db);
    await _openDeleteItem(tester, 'trip-1');
    await _confirmIfAsked(tester);
    expect(api.deletes, ['/trip/trip-1']);
    expect(find.byKey(const Key('trip_menu_trip-1')), findsNothing);
    expect(find.byKey(const Key('trip_menu_trip-2')), findsOneWidget);
    expect(db.called(#deleteLocalTripData, 'trip-1'), isTrue);
    expect(db.called(#deleteAskHistoryForTrip, 'trip-1'), isTrue);
    expect(db.calls.any((c) => c.namedArguments[#tripId] == 'trip-2'), isFalse);
  });

  testWidgets('F3 offline shows the offline copy and makes no API call', (tester) async {
    final api = _FakeApi();
    final db = _RecordingDb();
    await _pump(tester, api, db, online: false);
    await _openDeleteItem(tester, 'trip-1');
    await _confirmIfAsked(tester);
    expect(find.text(kDeleteTripOffline), findsOneWidget);
    expect(api.deletes, isEmpty);
    expect(db.calls, isEmpty);
    expect(find.byKey(const Key('trip_menu_trip-1')), findsOneWidget);
  });

  testWidgets('F4 a 500 keeps the card and shows the error copy', (tester) async {
    final api = _FakeApi()..error = const ServerException();
    final db = _RecordingDb();
    await _pump(tester, api, db);
    await _openDeleteItem(tester, 'trip-1');
    await _confirmIfAsked(tester);
    expect(api.deletes, ['/trip/trip-1']);
    expect(find.text(kDeleteTripFailed), findsOneWidget);
    expect(find.byKey(const Key('trip_menu_trip-1')), findsOneWidget);
    expect(db.calls, isEmpty);
  });
}
