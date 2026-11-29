// SPEC-10 amendment 2026-11-29: move_next_day in BookingReflowSheet (F1 to F3).

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/booking/booking_reflow_sheet.dart';

TripNode _node(String id, String name, int day, int hour, String slot) => TripNode(
      nodeId: id,
      venueName: name,
      scheduledStart: DateTime.utc(2026, 10, day, hour - 7),
      durationMinutes: 60,
      isLocked: false,
      status: NodeStatus.pending,
      vibeTags: const [],
      slotName: slot,
      geoRegion: 'vientiane_laos',
    );

final _nodes = [
  _node('e', 'Wat Si Saket', 12, 9, 'morning_tour'),
  _node('s', 'Khop Chai Deu', 12, 12, 'lunch'),
  _node('x', 'Night Market', 13, 9, 'morning_tour'),
];

const _plan = [
  BookingReflowMove(
    nodeId: 'e', fromDate: '2026-10-12', toDate: '2026-10-13', slot: 'morning_tour', outcome: 'move'),
  BookingReflowMove(
    nodeId: 'x', fromDate: '2026-10-13', toDate: '2026-10-14', slot: 'morning_tour', outcome: 'move'),
  BookingReflowMove(
    nodeId: 's', fromDate: '2026-10-12', slot: 'lunch', outcome: 'skip', reason: 'closed_hours'),
];

const _reflow = BookingReflow(
  bookingNodeId: 'fl',
  intents: ['move_next_day', 'conservative', 'restore_morning', 'keep_open'],
  defaultIntent: 'move_next_day',
  days: [
    BookingReflowDay(
      localDate: '2026-10-12',
      conservativeSlots: ['afternoon_evening_tour', 'dinner'],
      extraNodeIds: ['e', 's'],
    ),
  ],
  movePlan: _plan,
);

Future<void> _pump(WidgetTester tester, BookingReflow reflow) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: BookingReflowSheet(reflow: reflow, nodes: _nodes, onConfirm: (_) async {}),
    ),
  ));
  await tester.pump();
}

void main() {
  testWidgets('F1 Move to the next day is preselected and lists moves, skips and Also moves',
      (tester) async {
    await _pump(tester, _reflow);
    final chip = tester.widget<ChoiceChip>(find.byKey(const Key('booking_reflow_intent_move_next_day')));
    expect(chip.selected, isTrue);
    expect(find.text('Move to the next day'), findsOneWidget);
    expect(find.text('Wat Si Saket: 2026-10-12 to 2026-10-13, Morning'), findsOneWidget);
    expect(find.text("Khop Chai Deu: can't move, will be skipped"), findsOneWidget);
    expect(find.text('Also moves'), findsOneWidget);
    expect(find.text('Night Market: 2026-10-13 to 2026-10-14, Morning'), findsOneWidget);
    // The bumped stop is listed after the Also moves heading.
    final alsoY = tester.getTopLeft(find.text('Also moves')).dy;
    expect(tester.getTopLeft(find.byKey(const Key('booking_reflow_move_x'))).dy, greaterThan(alsoY));
    expect(tester.getTopLeft(find.byKey(const Key('booking_reflow_move_e'))).dy, lessThan(alsoY));
  });

  test('F2 confirm sends move_next_day with expected_plan of node_id, to_date, outcome only', () {
    expect(bookingReflowConfirmPreferences(_reflow, 'move_next_day'), {
      'intent': 'move_next_day',
      'expected_plan': [
        {'node_id': 'e', 'to_date': '2026-10-13', 'outcome': 'move'},
        {'node_id': 'x', 'to_date': '2026-10-14', 'outcome': 'move'},
        {'node_id': 's', 'to_date': null, 'outcome': 'skip'},
      ],
    });
    expect(bookingReflowConfirmPreferences(_reflow, 'conservative'), {'intent': 'conservative'});
    // The add-booking sheet confirms through this helper only (no inline map).
    final caller = File('lib/features/booking/add_booking_sheet.dart').readAsStringSync();
    expect(caller, contains('bookingReflowConfirmPreferences(reflow, intent)'));
    expect(caller.contains("{'intent': intent}"), isFalse);
  });

  testWidgets('F3 a skip entry shows its reason copy, or the generic copy', (tester) async {
    await _pump(tester, _reflow);
    expect(find.text("It isn't open long enough in that slot. Nothing was moved."), findsOneWidget);
    expect(moveRefusalCopy('not_a_code'), "It doesn't fit on later days.");
    expect(moveRefusalCopy(null), "It doesn't fit on later days.");
  });
}
