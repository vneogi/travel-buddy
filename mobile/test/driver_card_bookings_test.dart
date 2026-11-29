// SPEC-12 amendment 2026-11-29: Driver Card for bookings (DC1 to DC7).
//
// Menus: ActivityCard overflow. Cards: a real in-memory OfflineDatabase
// (sqflite FFI) seeded with cache JSON directly; the screen reads only the
// cache (no network).

import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:travel_buddy/core/disclaimers.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/driver_card/driver_card_helpers.dart';
import 'package:travel_buddy/features/driver_card/driver_card_screen.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/services/signal_service.dart';
import 'package:travel_buddy/widgets/activity_card.dart';

class _MockSignalService extends Mock implements SignalService {}

const _scope = 'account:dc-bookings-test';
const _tripId = 'trip-dc';
const _travelAid = 'Venue information is an offline travel aid.';
int _dbCounter = 0;

TripNode _node(String id, {String nodeKind = 'booking', String? bookingType}) => TripNode(
      nodeId: id,
      venueName: 'Venue $id',
      venueId: 'v-$id',
      scheduledStart: DateTime.utc(2026, 12, 26, 10),
      durationMinutes: 60,
      isLocked: nodeKind == 'booking',
      status: NodeStatus.pending,
      vibeTags: const [],
      geoRegion: 'zanzibar_tanzania',
      nodeKind: nodeKind,
      bookingType: bookingType,
    );

Future<void> _pumpCard(WidgetTester tester, TripNode node) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: ActivityCard(node: node, onTapCancel: () {}, onTapLoved: () {}),
      ),
    ),
  ));
  await tester.pump();
}

/// Opens the overflow menu when it exists (a menu with no items is hidden).
Future<void> _openMenu(WidgetTester tester) async {
  final more = find.byTooltip('More actions');
  if (more.evaluate().isEmpty) return;
  await tester.tap(more);
  await tester.pumpAndSettle();
}

Map<String, dynamic> _cacheJson(String placeRef, {String? bookingType}) => {
      'place_ref': placeRef,
      'venue_name': 'Venue $placeRef',
      'names_local': null,
      'nearest_landmark': null,
      'landmarks_local': null,
      'lat': -6.16194,
      'lng': 39.18832,
      'micro_location': null,
      'geo_region': 'zanzibar_tanzania',
      if (bookingType != null) 'booking_type': bookingType,
    };

typedef _Harness = ({ProviderContainer container, OfflineDatabase db, GlobalKey<NavigatorState> nav});

Future<_Harness> _harness(String placeRef, Map<String, dynamic> json) async {
  _dbCounter++;
  final db = OfflineDatabase(testPath: 'file:dc_bookings_$_dbCounter?mode=memory&cache=shared');
  await db.cachePlace(placeRef, jsonEncode(json), identityScope: _scope);
  final signals = _MockSignalService();
  when(() => signals.emitDriverCardShown(
        placeRef: any(named: 'placeRef'),
        wasOffline: any(named: 'wasOffline'),
        nameSource: any(named: 'nameSource'),
        tripId: any(named: 'tripId'),
      )).thenAnswer((_) async {});
  final container = ProviderContainer(overrides: [
    offlineDatabaseProvider.overrideWithValue(db),
    identityCacheScopeProvider.overrideWithValue(_scope),
    signalServiceProvider.overrideWithValue(signals),
  ]);
  return (container: container, db: db, nav: GlobalKey<NavigatorState>());
}

Future<void> _openDriverCard(WidgetTester tester, _Harness h, String placeRef) async {
  await tester.pumpWidget(UncontrolledProviderScope(
    container: h.container,
    child: MaterialApp(
      navigatorKey: h.nav,
      home: const Scaffold(body: Center(child: Text('Base screen'))),
    ),
  ));
  unawaited(h.nav.currentState!.push(MaterialPageRoute<void>(
    builder: (_) => DriverCardScreen(tripId: _tripId, nodeId: placeRef),
  )));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
  for (var i = 0; i < 40; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pump();
    if (tester.any(find.text(_travelAid))) return;
  }
  expect(find.text(_travelAid), findsOneWidget);
}

Future<void> _teardown(WidgetTester tester, _Harness h) async {
  await tester.pumpWidget(const SizedBox());
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
  h.container.dispose();
  await tester.runAsync(() => h.db.close());
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;

  // One testWidgets per type: a menu opened in one case never leaks into the next.
  for (final type in ['flight', 'train', 'ferry']) {
    testWidgets('DC1 $type booking menu does not list Driver card', (tester) async {
      await _pumpCard(tester, _node('b-$type', bookingType: type));
      await _openMenu(tester);
      expect(find.text('Driver card'), findsNothing);
    });
  }

  for (final type in ['hotel', 'tour']) {
    testWidgets('DC2 $type booking menu lists Driver card', (tester) async {
      await _pumpCard(tester, _node('b-$type', bookingType: type));
      await _openMenu(tester);
      expect(find.byTooltip('More actions'), findsOneWidget);
      expect(find.text('Driver card'), findsOneWidget);
    });
  }

  testWidgets('DC3 a non-booking node menu lists Driver card', (tester) async {
    await _pumpCard(tester, _node('a1', nodeKind: 'activity'));
    await _openMenu(tester);
    expect(find.text('Driver card'), findsOneWidget);
  });

  testWidgets(
    'DC4 a hotel booking card keeps the travel aid line and has no food footer',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final h = await tester.runAsync(() => _harness('hotel_ref', _cacheJson('hotel_ref', bookingType: 'hotel')));
      if (h == null) fail('harness null');
      await _openDriverCard(tester, h, 'hotel_ref');
      expect(find.text(_travelAid), findsOneWidget);
      expect(find.textContaining('Menus change'), findsNothing);
      expect(find.text(kFoodDisclaimerShort), findsNothing);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'DC5 a card with no booking_type still shows the food footer',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final h = await tester.runAsync(() => _harness('place_ref', _cacheJson('place_ref')));
      if (h == null) fail('harness null');
      await _openDriverCard(tester, h, 'place_ref');
      expect(find.text(_travelAid), findsOneWidget);
      expect(find.text(kFoodDisclaimerShort), findsOneWidget);
      await _teardown(tester, h);
    },
  );

  testWidgets(
    'DC6 an old cache entry without booking_type deserializes and renders; non-booking JSON is unchanged',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final old = _cacheJson('old_ref');
      expect(old.containsKey('booking_type'), isFalse);
      final restored = PlaceDriverCardData.deserialize(jsonEncode(old));
      expect(restored.bookingType, isNull);
      expect(restored.venueName, 'Venue old_ref');
      final reserialized = jsonDecode(restored.serialize()) as Map<String, dynamic>;
      expect(reserialized.containsKey('booking_type'), isFalse);
      expect(reserialized, old);
      final fromActivity = PlaceDriverCardData.fromTripNode(_node('a2', nodeKind: 'activity'));
      expect((jsonDecode(fromActivity.serialize()) as Map).containsKey('booking_type'), isFalse);
      final h = await tester.runAsync(() => _harness('old_ref', old));
      if (h == null) fail('harness null');
      await _openDriverCard(tester, h, 'old_ref');
      expect(find.text('Venue old_ref'), findsWidgets);
      expect(find.text(kFoodDisclaimerShort), findsOneWidget);
      await _teardown(tester, h);
    },
  );

  test('DC7 fromTripNode carries a booking type for bookings only and survives JSON', () {
    final hotel = PlaceDriverCardData.fromTripNode(_node('h1', bookingType: 'hotel'));
    expect(hotel.bookingType, 'hotel');
    final activity = PlaceDriverCardData.fromTripNode(_node('a3', nodeKind: 'activity', bookingType: 'hotel'));
    expect(activity.bookingType, isNull);
    final roundTrip = PlaceDriverCardData.deserialize(hotel.serialize());
    expect(roundTrip.bookingType, 'hotel');
    expect(isTravelBookingType('flight'), isTrue);
    expect(isTravelBookingType('train'), isTrue);
    expect(isTravelBookingType('ferry'), isTrue);
    expect(isTravelBookingType('hotel'), isFalse);
    expect(isTravelBookingType(null), isFalse);
  });
}
