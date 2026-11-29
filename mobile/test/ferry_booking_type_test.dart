// SPEC-10 amendment 2026-11-29: ferry booking type (FF1 to FF5).

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/arrival_armor/arrival_hubs.dart';
import 'package:travel_buddy/features/booking/add_booking_sheet.dart';
import 'package:travel_buddy/features/booking/booking_parser.dart';
import 'package:travel_buddy/features/booking/booking_reflow_sheet.dart';
import 'package:travel_buddy/features/itinerary/itinerary_notifier.dart';
import 'package:travel_buddy/offline/offline_database.dart';
import 'package:travel_buddy/services/signal_service.dart';
import 'package:travel_buddy/widgets/activity_card.dart';

class _SheetDb implements OfflineDatabase {
  @override
  dynamic noSuchMethod(Invocation invocation) => Future<void>.value();
}

class _SheetSignals extends Fake implements SignalService {}

/// Records the add_booking preferences instead of sending them.
class _RecordingController extends StateNotifier<ItineraryState> implements ItineraryController {
  _RecordingController() : super(const ItineraryState());
  Map<String, dynamic>? preferences;

  @override
  Future<TripEventResult?> applyEvent({
    required EventType type,
    required String message,
    String? targetNodeId,
    Map<String, dynamic>? preferences,
  }) async {
    this.preferences = preferences;
    return null;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

TripNode _booking(String type, {String region = 'zanzibar_tanzania', int hour = 10}) => TripNode(
      nodeId: 'b-$type',
      venueName: '$type booking',
      scheduledStart: DateTime.utc(2026, 12, 26, hour - 3),
      durationMinutes: 120,
      isLocked: true,
      status: NodeStatus.pending,
      vibeTags: const [],
      geoRegion: region,
      nodeKind: 'booking',
      bookingType: type,
    );

Future<void> _pumpCard(WidgetTester tester, TripNode node, {List<ArrivalHub> hubs = const []}) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: ActivityCard(node: node, arrivalHubs: hubs, tripNodes: [node]),
      ),
    ),
  ));
  await tester.pump();
}

List<ArrivalHub> _realHubs() => parseArrivalHubs(File('assets/arrival_hubs.json').readAsStringSync());

void main() {
  testWidgets('FF1 the Add booking sheet has a Ferry chip with the boat icon and 120 min by default',
      (tester) async {
    tester.view.physicalSize = const Size(1200, 3000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final controller = _RecordingController();
    await tester.pumpWidget(ProviderScope(
      overrides: [
        signalServiceProvider.overrideWithValue(_SheetSignals()),
        offlineDatabaseProvider.overrideWithValue(_SheetDb()),
        itineraryControllerProvider.overrideWith((ref, tripId) => controller),
      ],
      child: const MaterialApp(home: Scaffold(body: AddBookingSheet(tripId: 'trip-ferry'))),
    ));
    await tester.pump();
    final chip = find.widgetWithText(ChoiceChip, 'Ferry');
    expect(chip, findsOneWidget);
    expect(find.descendant(of: chip, matching: find.byIcon(Icons.directions_boat)), findsOneWidget);
    await tester.ensureVisible(chip);
    await tester.tap(chip);
    await tester.pump();
    await tester.enterText(find.widgetWithText(TextField, 'Title / Venue'), 'Ferry to Stone Town');
    await tester.ensureVisible(find.byIcon(Icons.anchor));
    await tester.tap(find.byIcon(Icons.anchor));
    await tester.pump();
    expect(controller.preferences?['booking_type'], 'ferry');
    expect(controller.preferences?['duration_minutes'], 120);
  });

  test('FF2 the parser returns ferry before flight; Terminal alone is still a flight', () {
    expect(extractBookingFromText('Azam Marine ferry Dar es Salaam to Zanzibar').bookingType, 'ferry');
    expect(extractBookingFromText('Ferry terminal check in').bookingType, 'ferry');
    expect(extractBookingFromText('Terminal 2 boarding pass').bookingType, 'flight');
  });

  testWidgets('FF3 the activity card shows the Ferry label and boat icon', (tester) async {
    await _pumpCard(tester, _booking('ferry'));
    expect(find.text('Ferry'), findsWidgets);
    expect(find.byIcon(Icons.directions_boat), findsWidgets);
  });

  testWidgets('FF4 Arrival armor is offered for a Zanzibar ferry booking', (tester) async {
    await _pumpCard(tester, _booking('ferry'), hubs: _realHubs());
    await tester.tap(find.byTooltip('More actions'));
    await tester.pumpAndSettle();
    expect(find.text('Arrival armor'), findsOneWidget);
  });

  testWidgets('FF4 Arrival armor is still offered for a Zanzibar train booking', (tester) async {
    await _pumpCard(tester, _booking('train'), hubs: _realHubs());
    await tester.tap(find.byTooltip('More actions'));
    await tester.pumpAndSettle();
    expect(find.text('Arrival armor'), findsOneWidget);
  });

  test('FF5 the reflow sheet logic treats a ferry like a train', () {
    for (final hour in [15, 9, 12]) {
      final ferry = _booking('ferry', hour: hour);
      final train = _booking('train', hour: hour);
      expect(reflowDayKind(ferry, '2026-12-26'), reflowDayKind(train, '2026-12-26'), reason: '$hour');
    }
    expect(reflowDayKind(_booking('ferry', hour: 15), '2026-12-26'), ReflowDayKind.arrival);
    expect(reflowDayKind(_booking('ferry', hour: 9), '2026-12-26'), ReflowDayKind.morning);
  });
}
