// SPEC-10 HITL reflow: "Adjust this day" sheet shown after a booking save
// when the booking squeezes flexible stops. The would-skip preview is
// computed client-side from the proposal and the same intent table the
// server applies on confirm. Nothing changes until Confirm.

import 'package:flutter/material.dart';

import '../../core/destination_tz.dart' show toDestinationLocal;
import '../../data/models.dart';
import '../driver_card/driver_card_helpers.dart' show isTravelBookingType;
import '../../theme/spacing.dart';
import '../../theme/typography.dart';

const _slotOrder = ['morning_tour', 'lunch', 'afternoon_evening_tour', 'dinner'];
const _eveningSlots = ['afternoon_evening_tour', 'dinner'];

// Same slot labels as the Move and Add sheets.
const _slotLabels = <String, String>{
  'morning_tour': 'Morning',
  'lunch': 'Lunch',
  'afternoon_evening_tour': 'Afternoon',
  'dinner': 'Dinner',
};

const _intentLabels = <String, String>{
  'conservative': 'Lighter day',
  'restore_evening': 'Show and dinner',
  'restore_morning': 'Keep the morning',
  'keep_open': 'Keep it open',
  'move_next_day': 'Move to the next day',
};

/// Mirror of move_service.REFUSAL_COPY for the codes a move chain can return.
const kMoveRefusalCopy = <String, String>{
  'outside_span': 'That date is outside this trip.',
  'cross_city_date': 'That date is in a different city. Moves stay in the same city.',
  'slot_occupied': 'That slot already has an activity. Nothing was moved.',
  'closed_hours': "It isn't open long enough in that slot. Nothing was moved.",
  'neighbour_unreachable': "There isn't enough time to get there around the other stops that day.",
  'next_lock_unreachable': 'Moving it there would put your next booking at risk. Nothing was moved.',
  'slot_type_mismatch': 'Food stops go in lunch or dinner; sights go in morning or afternoon.',
  'unknown_venue_type': "I can't tell which slots this activity fits, so nothing was moved.",
  'window_node': 'This excursion covers a whole window. Remove it and add it again to change it.',
  'whole_day_excursion': 'Whole-day excursions cannot be moved yet.',
  'locked_target': 'Locked bookings cannot be moved.',
  'not_movable_status': 'Completed or skipped activities cannot be moved.',
};
const kMoveRefusalFallback = "It doesn't fit on later days.";

/// Reason copy for a skipped plan entry.
String moveRefusalCopy(String? code) => kMoveRefusalCopy[code] ?? kMoveRefusalFallback;

/// The only builder of confirm_booking_reflow preferences. move_next_day also
/// sends the reviewed plan as {node_id, to_date, outcome} entries.
Map<String, dynamic> bookingReflowConfirmPreferences(BookingReflow reflow, String intent) => {
      'intent': intent,
      if (intent == 'move_next_day')
        'expected_plan': [
          for (final e in reflow.movePlan)
            {'node_id': e.nodeId, 'to_date': e.toDate, 'outcome': e.outcome},
        ],
    };

/// Day kind for intent scoping (mirrors services/booking_reflow.py).
enum ReflowDayKind { arrival, morning, other }

String _dateKey(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

/// Arrival: flight/train/ferry at 14:00 or later, or the hotel check-in day at
/// 14:00 or later. Morning: early flight/train/ferry or a listed hotel checkout.
ReflowDayKind reflowDayKind(TripNode? booking, String localDate) {
  if (booking == null) return ReflowDayKind.other;
  final start = toDestinationLocal(booking.scheduledStart, booking.geoRegion);
  final type = booking.bookingType;
  if (type == 'hotel') {
    if (_dateKey(start) == localDate) {
      return start.hour >= 14 ? ReflowDayKind.arrival : ReflowDayKind.other;
    }
    return ReflowDayKind.morning;
  }
  final travel = isTravelBookingType(type); // flight, train, ferry
  if (travel && start.hour >= 14) return ReflowDayKind.arrival;
  if (travel && start.hour < 12) return ReflowDayKind.morning;
  return ReflowDayKind.other;
}

/// Remaining slots on [day] for [intent].
List<String> reflowRemaining(
  String intent,
  BookingReflowDay day,
  ReflowDayKind kind,
) {
  final conservative = day.conservativeSlots;
  switch (intent) {
    case 'restore_evening':
      return kind == ReflowDayKind.arrival ? _eveningSlots : conservative;
    case 'restore_morning':
      if (kind != ReflowDayKind.morning || conservative.contains('morning_tour')) {
        return conservative;
      }
      return _slotOrder
          .where((s) => s == 'morning_tour' || conservative.contains(s))
          .toList();
    case 'keep_open':
      return const [];
    default:
      return conservative;
  }
}

bool _isFlexible(TripNode n) =>
    !n.isLocked &&
    n.nodeKind != 'booking' &&
    n.status != NodeStatus.skipped &&
    n.status != NodeStatus.completed &&
    (n.slotName?.isNotEmpty ?? false);

/// Flexible nodes the chosen [intent] would skip, in itinerary order.
List<TripNode> reflowWouldSkip(
  BookingReflow reflow,
  List<TripNode> nodes,
  String intent,
) {
  final booking =
      nodes.where((n) => n.nodeId == reflow.bookingNodeId).firstOrNull;
  final out = <TripNode>[];
  for (final day in reflow.days) {
    final remaining =
        reflowRemaining(intent, day, reflowDayKind(booking, day.localDate));
    for (final n in nodes) {
      if (!_isFlexible(n)) continue;
      final local = toDestinationLocal(n.scheduledStart, n.geoRegion);
      if (_dateKey(local) != day.localDate) continue;
      if (!remaining.contains(n.slotName)) out.add(n);
    }
  }
  return out;
}

class BookingReflowSheet extends StatefulWidget {
  final BookingReflow reflow;
  final List<TripNode> nodes;
  final Future<void> Function(String intent) onConfirm;

  const BookingReflowSheet({
    super.key,
    required this.reflow,
    required this.nodes,
    required this.onConfirm,
  });

  @override
  State<BookingReflowSheet> createState() => _BookingReflowSheetState();
}

class _BookingReflowSheetState extends State<BookingReflowSheet> {
  late String _intent;
  bool _sending = false;

  @override
  void initState() {
    super.initState();
    final reflow = widget.reflow;
    _intent = reflow.intents.contains(reflow.defaultIntent)
        ? reflow.defaultIntent
        : reflow.intents.first;
  }

  String _summary() {
    final booking = widget.nodes
        .where((n) => n.nodeId == widget.reflow.bookingNodeId)
        .firstOrNull;
    final parts = <String>[];
    for (final day in widget.reflow.days) {
      final remaining = reflowRemaining(
        widget.reflow.defaultIntent,
        day,
        reflowDayKind(booking, day.localDate),
      );
      final labels = remaining.map((s) => _slotLabels[s] ?? s).join(', ');
      final shown = labels.isEmpty ? 'Nothing planned' : labels;
      parts.add('${day.localDate}: $shown');
    }
    return parts.join('; ');
  }

  Future<void> _confirm() async {
    setState(() => _sending = true);
    await widget.onConfirm(_intent);
    if (mounted) Navigator.of(context).pop();
  }

  String _nameOf(String nodeId) =>
      widget.nodes.where((n) => n.nodeId == nodeId).firstOrNull?.venueName ?? 'A stop';

  /// Plan entries for move_next_day: primary entries (squeezed stops) first,
  /// bumped holders under "Also moves".
  List<Widget> _planSection() {
    final extras = {
      for (final day in widget.reflow.days)
        for (final id in day.extraNodeIds) '${day.localDate}|$id',
    };
    final primary = <BookingReflowMove>[];
    final also = <BookingReflowMove>[];
    for (final e in widget.reflow.movePlan) {
      (extras.contains('${e.fromDate}|${e.nodeId}') ? primary : also).add(e);
    }
    Widget entry(BookingReflowMove e) {
      final name = _nameOf(e.nodeId);
      if (e.isMove) {
        return Padding(
          padding: const EdgeInsets.only(top: AppSpacing.xs),
          child: Text(
            '$name: ${e.fromDate} to ${e.toDate}, ${_slotLabels[e.slot] ?? e.slot}',
            key: Key('booking_reflow_move_${e.nodeId}'),
            style: AppTypography.body,
          ),
        );
      }
      return Padding(
        padding: const EdgeInsets.only(top: AppSpacing.xs),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              "$name: can't move, will be skipped",
              key: Key('booking_reflow_plan_skip_${e.nodeId}'),
              style: AppTypography.body,
            ),
            Text(
              moveRefusalCopy(e.reason),
              key: Key('booking_reflow_plan_reason_${e.nodeId}'),
              style: AppTypography.caption,
            ),
          ],
        ),
      );
    }

    return [
      for (final e in primary) entry(e),
      if (also.isNotEmpty) ...[
        const SizedBox(height: AppSpacing.sm),
        Text('Also moves', key: const Key('booking_reflow_also_moves'), style: AppTypography.label),
        for (final e in also) entry(e),
      ],
    ];
  }

  @override
  Widget build(BuildContext context) {
    final showPlan = _intent == 'move_next_day' && widget.reflow.movePlan.isNotEmpty;
    final skip = reflowWouldSkip(widget.reflow, widget.nodes, _intent);
    return SafeArea(
      child: Padding(
        key: const Key('booking_reflow_sheet'),
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Adjust this day', style: AppTypography.h2),
              const SizedBox(height: AppSpacing.sm),
              Text(_summary(), style: AppTypography.body),
              const SizedBox(height: AppSpacing.base),
              Wrap(
                spacing: AppSpacing.sm,
                runSpacing: AppSpacing.sm,
                children: [
                  for (final intent in widget.reflow.intents)
                    ChoiceChip(
                      key: Key('booking_reflow_intent_$intent'),
                      label: Text(_intentLabels[intent] ?? intent),
                      selected: _intent == intent,
                      onSelected: _sending
                          ? null
                          : (_) => setState(() => _intent = intent),
                    ),
                ],
              ),
              const SizedBox(height: AppSpacing.base),
              if (showPlan) ...[
                Text('The plan', style: AppTypography.label),
                ..._planSection(),
              ] else ...[
                Text(
                  skip.isEmpty ? 'Nothing would be skipped' : 'Would be skipped',
                  style: AppTypography.label,
                ),
                for (final node in skip)
                  Padding(
                    padding: const EdgeInsets.only(top: AppSpacing.xs),
                    child: Text(
                      node.venueName,
                      key: Key('booking_reflow_skip_${node.nodeId}'),
                      style: AppTypography.body,
                    ),
                  ),
              ],
              const SizedBox(height: AppSpacing.lg),
              Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  TextButton(
                    key: const Key('booking_reflow_dismiss'),
                    onPressed: _sending ? null : () => Navigator.of(context).pop(),
                    child: const Text('Not now'),
                  ),
                  const SizedBox(width: AppSpacing.sm),
                  FilledButton(
                    key: const Key('booking_reflow_confirm'),
                    onPressed: _sending ? null : _confirm,
                    child: const Text('Confirm'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
