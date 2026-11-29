import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/connectivity_helper.dart';
import '../../core/providers.dart';
import '../../render/render_strings.dart';
import '../direct_add/direct_add_sheet.dart';
import '../direct_add/excursion_review_sheet.dart' show ExcursionSubmitOutcome;
import '../move/move_sheet.dart';
import 'warning_helpers.dart';
import '../../data/models.dart';
import '../../theme/colors.dart';
import '../../theme/typography.dart';
import '../../theme/spacing.dart';
import '../../widgets/activity_card.dart';
import '../booking/add_booking_sheet.dart';
import '../chat/ask_entry_bar.dart';
import '../swap_sheet/swap_sheet.dart';
import '../../widgets/reroute_badge.dart';
import '../../widgets/shimmer_card.dart';
import '../../widgets/error_view.dart';
import '../../routing/chat_route.dart';
import 'current_window.dart';
import '../../core/destination_tz.dart';
import 'date_scope.dart';
import '../../widgets/city_section.dart';
import 'itinerary_notifier.dart';
import '../arrival_armor/arrival_hubs.dart';
import 'offline_readiness.dart';
import 'now_next_strip.dart';
import '../activity_detail/activity_detail_screen.dart';
import 'replacement_ref.dart';
import '../alerts/alerts_notifier.dart';
import '../alerts/alert_policy.dart';
import '../../widgets/alert_card.dart';
import '../../widgets/departure_banner.dart';
import '../notifications/departure_notifier.dart';

/// Bottom padding for the itinerary list to clear the AskEntryBar composer
/// plus the system safe area. One value for both corridor and single-city
/// timelines.  Accounts for TextField height (~48) + vertical padding
/// (xs + sm = ~12) + SafeArea bottom (~34 on typical phone) + margin.
const kItineraryBottomInset = 120.0;


Map<String, dynamic> preferencesForConfirmedSwap(
  TripNode original,
  VenueSearchResult replacement,
) => {
  'replacement_venue_id': replacement.venueId,
  'vibe_tags': original.vibeTags,
};

/// The hero screen — live timeline of activity cards.
///
/// Reflow strategy: a keyed ListView driven directly by controller state.
/// Each row is keyed by a content-signature, so when the backend returns an
/// updated itinerary (swap / cancel / reroute / time-shift) Flutter rebuilds
/// exactly the changed rows. This is intentionally NOT a hand-rolled
/// AnimatedList diff — that approach had an index-desync crash on the in-place
/// swap/cancel path. Data is always correct here; slide choreography can be
/// layered on later (per-card AnimatedSwitcher / flutter_animate) once it can
/// be verified on a real device.
class ItineraryScreen extends ConsumerWidget {
  final String tripId;
  final String? focusNodeId;
  final ConnectivityHelper? connectivityOverride; // tests
  const ItineraryScreen({
    super.key,
    required this.tripId,
    this.focusNodeId,
    this.connectivityOverride,
  });

  String _sig(TripNode n) =>
      '${n.nodeId}|${n.venueId}|${n.venueName}|${n.scheduledStart.toIso8601String()}|${n.status.name}|${n.isLocked}|${n.bookingNotes}|${n.bookingType}';

  /// SPEC-07: Open the swap sheet. No swap_activity until the traveller
  /// confirms a suggestion. Dismiss emits reroute_rejected.
  Future<void> _swap(BuildContext context, WidgetRef ref, TripNode node) async {
    final state = ref.read(itineraryControllerProvider(tripId));
    final tripState = _tripStateForCoords(state, node);
    final sheet = SwapSheet(
      tripId: tripId,
      targetNodeId: node.nodeId,
      tripState: tripState,
      currentNode: node,
    );

    final venue = await showModalBottomSheet<VenueSearchResult>(
      context: context,
      isScrollControlled: true,
      builder: (_) => sheet,
    );

    if (!context.mounted) return;

    final placeRef = node.venueId ?? node.venueName;

    if (venue != null) {
      // --- Confirm path ---
      final result = await ref
          .read(itineraryControllerProvider(tripId).notifier)
          .applyEvent(
            type: EventType.swapActivity,
            message: 'Swap ${node.venueName} for ${venue.name}',
            targetNodeId: node.nodeId,
            preferences: preferencesForConfirmedSwap(node, venue),
          );
      if (result != null && result.updatedNodes.isNotEmpty) {
        final replacement = replacementRefForSwap(
          originalNodeId: node.nodeId,
          originalVenueKey: placeRef,
          updatedNodes: result.updatedNodes,
        );
        ref
            .read(signalServiceProvider)
            .emitRerouteAccepted(
              placeRef: placeRef,
              replacementRef: replacement,
              tripId: tripId,
            );
      }
    } else {
      // --- Dismiss path ---
      final offeredIds = sheet.offeredVenueIds;
      if (offeredIds.isNotEmpty) {
        ref
            .read(signalServiceProvider)
            .emitRerouteRejected(
              placeRef: placeRef,
              rejectedRefs: offeredIds,
              tripId: tripId,
            );
      }
    }
  }

  /// SPEC-42: empty-day catalog Add. Offline refuses before any sheet.
  Future<void> _addToDate(BuildContext context, WidgetRef ref, DateTime date) async {
    final controller = ref.read(itineraryControllerProvider(tripId).notifier);
    final repo = ref.read(tripRepoProvider);
    final connectivity = connectivityOverride ?? ConnectivityHelper();
    final targetDate = directAddIsoDate(date);

    final online = await connectivity.checkConnectivity();
    if (!online) {
      controller.showBanner(
        '${RenderStrings.offlineUnavailable}. ${RenderStrings.offlineRetry}.',
      );
      return;
    }
    if (!context.mounted) return;
    // Slots already held by a flexible stop on this date (server stays authority).
    final occupied = directAddOccupiedSlots(
      ref.read(itineraryControllerProvider(tripId)).nodes,
      date,
    );
    final choice = await showModalBottomSheet<EmptyDayAddChoice>(
      context: context,
      isScrollControlled: true,
      builder: (_) => DirectAddSheet(
        tripId: tripId,
        targetDate: targetDate,
        repo: repo,
        occupiedSlots: occupied,
        // SPEC-42: window Adds are sent from the sheet (review keeps it open).
        submitWindow: (prefs) async {
          final result = await controller.applyEvent(
            type: EventType.addActivity,
            message: 'Add ${prefs['name']}',
            preferences: prefs,
          );
          if (result != null) return ExcursionSubmitOutcome(result: result);
          return ExcursionSubmitOutcome(
            error: ref.read(itineraryControllerProvider(tripId)).banner ??
                'Could not add this. Please try again.',
          );
        },
      ),
    );
    if (choice == null) return;
    await controller.applyEvent(
      type: EventType.addActivity,
      message: 'Add ${choice.venueName}',
      preferences: choice.toPreferences(),
    );
  }

  /// SPEC-42: typed Move. Picker -> confirm -> one move_activity.
  /// Offline refuses with the existing unavailable copy; nothing enqueued.
  Future<void> _move(BuildContext context, WidgetRef ref, TripNode node) async {
    if (!nodeIsMovable(node)) return;
    final controller = ref.read(itineraryControllerProvider(tripId).notifier);
    final state = ref.read(itineraryControllerProvider(tripId));
    final options = moveOptionsFor(
      node: node,
      nodes: state.nodes,
      segments: state.segments,
      creationContext: state.creationContext,
    );
    final connectivity = connectivityOverride ?? ConnectivityHelper();

    final choice = await showModalBottomSheet<MoveChoice>(
      context: context,
      isScrollControlled: true,
      builder: (_) => MoveSheet(node: node, options: options),
    );
    if (choice == null) return;

    final online = await connectivity.checkConnectivity();
    if (!online) {
      controller.showBanner(
        '${RenderStrings.offlineUnavailable}. ${RenderStrings.offlineRetry}.',
      );
      return;
    }
    await controller.applyEvent(
      type: EventType.moveActivity,
      message: 'Move ${node.venueName}',
      targetNodeId: node.nodeId,
      preferences: choice.toPreferences(),
    );
  }

  /// Build a TripState with coords for SwapSheet venue search.
  ///
  /// Uses the [targetNode] coordinates so corridor swaps search the
  /// correct city, not the first segment location.
  TripState _tripStateForCoords(ItineraryState state, TripNode targetNode) {
    return TripState(
      tripId: tripId,
      userId: '',
      nodes: state.nodes,
      geoRegion: targetNode.geoRegion,
      locationLat: targetNode.lat,
      locationLng: targetNode.lng,
    );
  }

  Future<void> _cancel(
    BuildContext context,
    WidgetRef ref,
    TripNode node,
  ) async {
    if (node.isLocked) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Cancel this activity?'),
        content: Text('${node.venueName} will be marked as skipped.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Keep'),
          ),
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            style: TextButton.styleFrom(foregroundColor: AppColors.danger),
            child: const Text('Cancel activity'),
          ),
        ],
      ),
    );
    if (confirmed == true && context.mounted) {
      final reason = await showModalBottomSheet<String>(
        context: context,
        builder: (_) => const _SkipReasonSheet(),
      );
      if (reason == null || !context.mounted) return;
      await ref
          .read(itineraryControllerProvider(tripId).notifier)
          .applyEvent(
            type: EventType.cancelActivity,
            message: 'Cancel ${node.venueName} ($reason)',
            targetNodeId: node.nodeId,
          );
    }
  }

  void _editBooking(BuildContext context, TripNode node) {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (_) => AddBookingSheet(tripId: tripId, editNode: node),
    );
  }

  Future<void> _deleteBooking(
    BuildContext context,
    WidgetRef ref,
    TripNode node,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete booking?'),
        content: Text('Remove ${node.venueName} from your itinerary?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Keep'),
          ),
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            style: TextButton.styleFrom(foregroundColor: AppColors.danger),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed == true && context.mounted) {
      await ref
          .read(itineraryControllerProvider(tripId).notifier)
          .applyEvent(
            type: EventType.deleteBooking,
            message: 'Delete ${node.venueName}',
            targetNodeId: node.nodeId,
          );
    }
  }

  Future<void> _showOutcomePicker(
    BuildContext context,
    WidgetRef ref,
    TripNode node, {
    bool isLastHotelNight = false,
  }) async {
    final decision = await showModalBottomSheet<_OutcomeDecision>(
      context: context,
      builder: (_) => _OutcomeSheet(node: node, isLastHotelNight: isLastHotelNight),
    );
    if (decision == null || !context.mounted) return;

    final controller = ref.read(itineraryControllerProvider(tripId).notifier);
    if (decision == _OutcomeDecision.visited) {
      await controller.recordVisited(node);
      return;
    }

    final reason = await showModalBottomSheet<String>(
      context: context,
      builder: (_) => const _SkipReasonSheet(),
    );
    if (reason != null) {
      await controller.recordSkipped(node, reason);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // SPEC-57: bundled arrival hubs (asset only); empty until loaded.
    final arrivalHubs =
        ref.watch(arrivalHubsProvider).valueOrNull ?? const <ArrivalHub>[];
    // Reroute-limit → push upgrade once, then clear the flag.
    ref.listen<ItineraryState>(itineraryControllerProvider(tripId), (
      prev,
      next,
    ) {
      if (next.rerouteLimitHit) {
        ref
            .read(itineraryControllerProvider(tripId).notifier)
            .clearRerouteLimit();
        context.push('/upgrade');
      }
    });

    // SPEC-29: Refresh alerts on screen open (provider auto-fetches on build).
    // Manual refresh + app-resume handled via _AlertsSection.

    final state = ref.watch(itineraryControllerProvider(tripId));

    return Scaffold(
      appBar: AppBar(
        title: Text('Your Trip', style: AppTypography.h2),
        actions: [
          IconButton(
            icon: const Icon(Icons.bookmark_add_outlined),
            tooltip: 'Add Booking',
            onPressed: () {
              showModalBottomSheet(
                context: context,
                isScrollControlled: true,
                builder: (_) => AddBookingSheet(tripId: tripId),
              );
            },
          ),
          RerouteBadge(onUpgradeTap: () => context.push('/upgrade')),
          const SizedBox(width: AppSpacing.base),
        ],
      ),
      // SPEC-45 item 5: FAB removed; keep AskEntryBar as composer.
      bottomNavigationBar: AskEntryBar(
        enabled: !state.processing,
        // SPEC-43 Gap 12: question in typed extra, never in the URI.
        onSubmit: (question) => context.push(
          chatRoutePath(tripId),
          extra: ChatRouteExtra(initialQuestion: question),
        ),
      ),
      body: state.loading
          ? const ShimmerList(count: 5)
          : state.error != null
          ? ErrorView(
              error: state.error!,
              onRetry: () =>
                  ref.read(itineraryControllerProvider(tripId).notifier).load(),
            )
          : Column(
              children: [
                // SPEC-56: what is saved on this phone for this trip.
                OfflineStatusRow(tripId: tripId),
                NowNextStrip(
                  nodes: state.nodes,
                  onFocusNode: (nodeId) => context.go(
                    '/trip/$tripId?focus=${Uri.encodeQueryComponent(nodeId)}',
                  ),
                ),
                // Slim progress bar while an event is in flight (heavy calls).
                if (state.processing)
                  const LinearProgressIndicator(minHeight: 2),
                // "Heads up: ..." scheduler note from the last event.
                if (state.banner != null)
                  _HeadsUpBanner(
                    text: state.banner!,
                    onClose: () => ref
                        .read(itineraryControllerProvider(tripId).notifier)
                        .clearBanner(),
                  ),
                // SPEC-37 + SPEC-45 B5: Only today's schedule warnings.
                if (todayScheduleWarnings(
                      state.scheduleWarnings,
                      state.nodes,
                      DateTime.now().toUtc(),
                    ).isNotEmpty)
                  _ScheduleWarningsBanner(
                    warnings: todayScheduleWarnings(
                      state.scheduleWarnings,
                      state.nodes,
                      DateTime.now().toUtc(),
                    ),
                    nodes: state.nodes,
                    onFocusNode: (nodeId) => context.go(
                      '/trip/$tripId?focus=${Uri.encodeQueryComponent(nodeId)}',
                    ),
                    onDismiss: () => ref
                        .read(itineraryControllerProvider(tripId).notifier)
                        .clearScheduleWarnings(),
                  ),
                // SPEC-29: Context alerts above timeline.
                // Non-blocking: itinerary shows immediately; alerts
                // render when available (no spinner replacement).
                ItineraryAlertsSection(
                  tripId: tripId,
                  nodes: state.nodes,
                  onScrollToNode: (nodeId) => context.go(
                    '/trip/$tripId?focus=${Uri.encodeQueryComponent(nodeId)}',
                  ),
                  onReviewAlternatives: (nodeId) {
                    final node = state.nodes
                        .where((candidate) => candidate.nodeId == nodeId)
                        .firstOrNull;
                    if (node != null && !node.isLocked) {
                      _swap(context, ref, node);
                    }
                  },
                ),
                Expanded(
                  child: state.segments.isNotEmpty
                          ? _CorridorTimeline(
                              nodes: state.nodes,
                              segments: state.segments,
                              state: state,
                              focusNodeId: focusNodeId,
                              onSwap: (node) => _swap(context, ref, node),
                              onCancel: (node) => _cancel(context, ref, node),
                              onMove: (node) => _move(context, ref, node),
                              arrivalHubs: arrivalHubs,
                              onAddToDate: (date) => _addToDate(context, ref, date),
                              onOutcome: (node, {isLastHotelNight = false}) =>
                                  _showOutcomePicker(context, ref, node, isLastHotelNight: isLastHotelNight),
                              onLoved: (node) {
                                final placeRef =
                                    node.venueId ?? node.venueName;
                                ref
                                    .read(signalServiceProvider)
                                    .emitUserLoved(
                                      placeRef: placeRef,
                                      tripId: tripId,
                                    );
                                ref
                                    .read(
                                      itineraryControllerProvider(tripId)
                                          .notifier,
                                    )
                                    .markLoved(placeRef);
                              },
                              onEditBooking: (node) =>
                                  _editBooking(context, node),
                              onDeleteBooking: (node) =>
                                  _deleteBooking(context, ref, node),
                              sig: _sig,
                            )
                          : (state.nodes.isEmpty && state.creationContext == null)
                          ? Center(
                              child: Text(
                                'No activities yet.',
                                style: AppTypography.body.copyWith(
                                  color: AppColors.muted,
                                ),
                              ),
                            )
                          : _FocusedDateScopedTimeline(
                              nodes: state.nodes,
                              state: state,
                              creationContext: state.creationContext,
                              focusNodeId: focusNodeId,
                              onSwap: (node) => _swap(context, ref, node),
                              onCancel: (node) => _cancel(context, ref, node),
                              onMove: (node) => _move(context, ref, node),
                              arrivalHubs: arrivalHubs,
                              onAddToDate: (date) => _addToDate(context, ref, date),
                              onOutcome: (node, {isLastHotelNight = false}) =>
                                  _showOutcomePicker(context, ref, node, isLastHotelNight: isLastHotelNight),
                              onLoved: (node) {
                                final placeRef =
                                    node.venueId ?? node.venueName;
                                ref
                                    .read(signalServiceProvider)
                                    .emitUserLoved(
                                      placeRef: placeRef,
                                      tripId: tripId,
                                    );
                                ref
                                    .read(
                                      itineraryControllerProvider(tripId)
                                          .notifier,
                                    )
                                    .markLoved(placeRef);
                              },
                              onEditBooking: (node) =>
                                  _editBooking(context, node),
                              onDeleteBooking: (node) =>
                                  _deleteBooking(context, ref, node),
                              sig: _sig,
                            ),
                ),
              ],
            ),
    );
  }
}

/// SPEC-31: Flattened date-grouped timeline.
///
/// Builds a single ListView of date-header and ActivityCard items.
/// The `nextNode` spans across date boundaries so the last card in one day
/// still receives the first card of the next day.

/// SPEC-36: Corridor-aware timeline that groups nodes by city segment.
class _CorridorTimeline extends StatefulWidget {
  final List<TripNode> nodes;
  final List<TripSegment> segments;
  final ItineraryState state;
  final String? focusNodeId;
  final void Function(TripNode) onSwap;
  final void Function(TripNode) onCancel;
  final void Function(TripNode)? onMove;
  final List<ArrivalHub> arrivalHubs; // SPEC-57
  final void Function(DateTime)? onAddToDate;
  final void Function(TripNode, {bool isLastHotelNight}) onOutcome;
  final void Function(TripNode) onLoved;
  final void Function(TripNode) onEditBooking;
  final void Function(TripNode) onDeleteBooking;
  final String Function(TripNode) sig;

  const _CorridorTimeline({
    required this.nodes,
    required this.segments,
    required this.state,
    this.focusNodeId,
    required this.onSwap,
    required this.onCancel,
    this.onMove,
    this.arrivalHubs = const [],
    this.onAddToDate,
    required this.onOutcome,
    required this.onLoved,
    required this.onEditBooking,
    required this.onDeleteBooking,
    required this.sig,
  });

  @override
  State<_CorridorTimeline> createState() => _CorridorTimelineState();
}

class _CorridorTimelineState extends State<_CorridorTimeline> {
  final Map<String, GlobalKey> _nodeKeys = {};
  String? _lastFocusedNodeId;

  @override
  void initState() {
    super.initState();
    _scheduleFocus();
  }

  @override
  void didUpdateWidget(covariant _CorridorTimeline oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.focusNodeId != widget.focusNodeId ||
        oldWidget.nodes != widget.nodes) {
      _scheduleFocus();
    }
  }

  void _scheduleFocus([int attempt = 0]) {
    final nodeId = widget.focusNodeId;
    if (nodeId == null || nodeId == _lastFocusedNodeId) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final target = _nodeKeys[nodeId]?.currentContext;
      if (target == null) return;
      final renderObject = target.findRenderObject();
      if (renderObject is! RenderBox ||
          !renderObject.hasSize ||
          renderObject.size.height == 0) {
        if (attempt < 3) {
          _scheduleFocus(attempt + 1);
          WidgetsBinding.instance.scheduleFrame();
        }
        return;
      }
      _lastFocusedNodeId = nodeId;
      Scrollable.ensureVisible(
        target,
        duration: const Duration(milliseconds: 350),
        curve: Curves.easeOut,
        alignment: 0.08,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    // SPEC-42: use segment dates for full-span corridor rendering.
    final cityGroups = spanAwareCorridorGroups(
      nodes: widget.nodes,
      segments: widget.segments,
    );
    return SingleChildScrollView(
      // SPEC-45 item 5: bottom padding >= composer height + safe area.
      padding: const EdgeInsets.only(bottom: kItineraryBottomInset),
      child: Column(
        children: List.generate(
          cityGroups.length,
          (index) => _buildCitySection(
            cityGroups,
            index,
            widget.focusNodeId,
          ),
        ),
      ),
    );
  }

  Widget _buildCitySection(
    List<CorridorCityGroup> cityGroups,
    int index,
    String? focusedNodeId,
  ) {
    final group = cityGroups[index];
    final containsFocusedNode = focusedNodeId != null &&
        group.dayGroups
            .expand((dayGroup) => dayGroup.nodes)
            .any((node) => node.nodeId == focusedNodeId);
    TripNode? nextCityFirst;
    if (index + 1 < cityGroups.length) {
      final nextNodes = cityGroups[index + 1]
          .dayGroups
          .expand((dayGroup) => dayGroup.nodes)
          .toList();
      if (nextNodes.isNotEmpty) nextCityFirst = nextNodes.first;
    }
    return CitySection(
      key: ValueKey(group.geoRegion),
      cityGroup: group,
      forceExpanded: containsFocusedNode,
      childBuilder: (cityGroup) => _DateScopedTimeline(
        nodes: cityGroup.dayGroups.expand((dayGroup) => dayGroup.nodes).toList(),
        state: widget.state,
        onSwap: widget.onSwap,
        onCancel: widget.onCancel,
        onMove: widget.onMove,
        arrivalHubs: widget.arrivalHubs,
        onAddToDate: widget.onAddToDate,
        onOutcome: widget.onOutcome,
        onLoved: widget.onLoved,
        onEditBooking: widget.onEditBooking,
        onDeleteBooking: widget.onDeleteBooking,
        sig: widget.sig,
        isCorridor: true,
        globalNextNode: nextCityFirst,
        nodeKeys: _nodeKeys,
        dayGroupsOverride: cityGroup.dayGroups,
      ),
    );
  }
}

class _FocusedDateScopedTimeline extends StatefulWidget {
  final List<TripNode> nodes;
  final ItineraryState state;
  final CreationContext? creationContext;
  final String? focusNodeId;
  final void Function(TripNode) onSwap;
  final void Function(TripNode) onCancel;
  final void Function(TripNode)? onMove;
  final List<ArrivalHub> arrivalHubs; // SPEC-57
  final void Function(DateTime)? onAddToDate;
  final void Function(TripNode, {bool isLastHotelNight}) onOutcome;
  final void Function(TripNode) onLoved;
  final void Function(TripNode) onEditBooking;
  final void Function(TripNode) onDeleteBooking;
  final String Function(TripNode) sig;

  const _FocusedDateScopedTimeline({
    required this.nodes,
    required this.state,
    this.creationContext,
    this.focusNodeId,
    required this.onSwap,
    required this.onCancel,
    this.onMove,
    this.arrivalHubs = const [],
    this.onAddToDate,
    required this.onOutcome,
    required this.onLoved,
    required this.onEditBooking,
    required this.onDeleteBooking,
    required this.sig,
  });

  @override
  State<_FocusedDateScopedTimeline> createState() =>
      _FocusedDateScopedTimelineState();
}

class _FocusedDateScopedTimelineState
    extends State<_FocusedDateScopedTimeline> {
  final Map<String, GlobalKey> _nodeKeys = {};
  String? _lastFocusedNodeId;

  @override
  void initState() {
    super.initState();
    _scheduleFocus();
  }

  @override
  void didUpdateWidget(covariant _FocusedDateScopedTimeline oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.focusNodeId != widget.focusNodeId ||
        oldWidget.nodes != widget.nodes) {
      _scheduleFocus();
    }
  }

  void _scheduleFocus([int attempt = 0]) {
    final nodeId = widget.focusNodeId;
    if (nodeId == null || nodeId == _lastFocusedNodeId) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final target = _nodeKeys[nodeId]?.currentContext;
      if (target == null) return;
      final renderObject = target.findRenderObject();
      if (renderObject is! RenderBox ||
          !renderObject.hasSize ||
          renderObject.size.height == 0) {
        if (attempt < 3) {
          _scheduleFocus(attempt + 1);
          WidgetsBinding.instance.scheduleFrame();
        }
        return;
      }
      _lastFocusedNodeId = nodeId;
      Scrollable.ensureVisible(
        target,
        duration: const Duration(milliseconds: 350),
        curve: Curves.easeOut,
        alignment: 0.08,
      );
    });
  }

  @override
  Widget build(BuildContext context) => _DateScopedTimeline(
        nodes: widget.nodes,
        state: widget.state,
        creationContext: widget.creationContext,
        onSwap: widget.onSwap,
        onCancel: widget.onCancel,
        onMove: widget.onMove,
        arrivalHubs: widget.arrivalHubs,
        onAddToDate: widget.onAddToDate,
        onOutcome: widget.onOutcome,
        onLoved: widget.onLoved,
        onEditBooking: widget.onEditBooking,
        onDeleteBooking: widget.onDeleteBooking,
        sig: widget.sig,
        nodeKeys: _nodeKeys,
      );
}

class _DateScopedTimeline extends StatelessWidget {
  final List<TripNode> nodes;
  final ItineraryState state;
  final CreationContext? creationContext;
  final void Function(TripNode) onSwap;
  final void Function(TripNode) onCancel;
  final void Function(TripNode)? onMove;
  final List<ArrivalHub> arrivalHubs; // SPEC-57
  final void Function(DateTime)? onAddToDate;
  final void Function(TripNode, {bool isLastHotelNight}) onOutcome;
  final void Function(TripNode) onLoved;
  final void Function(TripNode) onEditBooking;
  final void Function(TripNode) onDeleteBooking;
  final String Function(TripNode) sig;
  final bool isCorridor;
  final TripNode? globalNextNode;
  final Map<String, GlobalKey>? nodeKeys;
  final List<ItineraryDayGroup>? dayGroupsOverride;

  const _DateScopedTimeline({
    required this.nodes,
    required this.state,
    this.creationContext,
    required this.onSwap,
    required this.onCancel,
    this.onMove,
    this.arrivalHubs = const [],
    this.onAddToDate,
    required this.onOutcome,
    required this.onLoved,
    required this.onEditBooking,
    required this.onDeleteBooking,
    required this.sig,
    this.isCorridor = false,
    this.globalNextNode,
    this.nodeKeys,
    this.dayGroupsOverride,
  });

  @override
  Widget build(BuildContext context) {
    // SPEC-42: render every date in the trip span, including empty days.
    final ctx = creationContext;
    final groups = resolveTimelineGroups(
      nodes: nodes,
      dayGroupsOverride: dayGroupsOverride,
      isCorridor: isCorridor,
      startDateLocal: ctx?.startDateLocal != null
          ? DateTime.parse(ctx!.startDateLocal!)
          : null,
      endDateLocal: ctx?.endDateLocal != null
          ? DateTime.parse(ctx!.endDateLocal!)
          : null,
    );

    // Build a flat list of view items: headers + cards.
    final items = <_TimelineItem>[];
    for (final group in groups) {
      items.add(_TimelineItem.header(group.date));
      if (group.nodes.isEmpty) {
        items.add(_TimelineItem.emptyDay(group.date));
        // R17b sabotage: add row on empty dates too.
        items.add(_TimelineItem.addRow(group.date));
      } else {
        for (final node in group.nodes) {
          items.add(_TimelineItem.card(node));
        }
        // SPEC-42 amendment 2026-11-29: add another stop to a non-empty day.
        items.add(_TimelineItem.addRow(group.date));
      }
    }

    final seenNodeIds = <String>{};
    // SPEC-45 R2: determine destination-local "today" for outcome restriction.
    final nowUtc = DateTime.now().toUtc();
    DateTime? currentHeaderDate;
    final children = List<Widget>.generate(items.length, (i) {
        final item = items[i];
        if (item.isHeader) currentHeaderDate = item.date;
        if (item.isHeader) {
          return _DateHeader(date: item.date!);
        }
        if (item.isEmptyDay) {
          final emptyDate = item.date!;
          return _EmptyDayCard(
            date: emptyDate,
            onAdd: (state.processing || onAddToDate == null)
                ? null
                : () => onAddToDate!(emptyDate),
          );
        }
        if (item.isAddRow) {
          final addDate = item.date!;
          return _DayAddRow(
            date: addDate,
            onAdd: (state.processing || onAddToDate == null)
                ? null
                : () => onAddToDate!(addDate),
          );
        }
        final node = item.node!;
        // nextNode: next card-type item in the flat list (skipping headers),
        // which crosses date boundaries.
        TripNode? next;
        for (var j = i + 1; j < items.length; j++) {
          if (items[j].isCard) {
            // SPEC-10: skip later presentations of the same hotel node.
            if (items[j].node!.nodeId == node.nodeId) continue;
            next = items[j].node;
            break;
          }
        }
        // Cross-city boundary: use globally-ordered next from corridor.
        next ??= globalNextNode;

        // SPEC-10: hotels appear on multiple dates.  Track which
        // node IDs we have already rendered so repeated hotel
        // presentations get a ValueKey instead of sharing one
        // GlobalKey.  Focus (scroll-to) stays on the first.
        final keys = nodeKeys;
        final bool isFirstOccurrence =
            seenNodeIds.add(node.nodeId); // true if newly added
        final Key widgetKey;
        if (keys != null && isFirstOccurrence) {
          widgetKey = keys.putIfAbsent(node.nodeId, () => GlobalKey());
        } else {
          widgetKey = ValueKey('${node.nodeId}_$i');
        }
        final isLastHotelNight = !isFirstOccurrence
            && node.nodeKind == 'booking'
            && node.bookingType == 'hotel'
            && !items.skip(i + 1).any((later) =>
                later.isCard && later.node!.nodeId == node.nodeId);
        return KeyedSubtree(
          key: widgetKey,
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 220),
            transitionBuilder: (child, anim) =>
                FadeTransition(opacity: anim, child: child),
            child: ActivityCard(
              key: ValueKey(
                '${sig(node)}|'
                '${state.lovedPlaceRefs.contains(node.venueId ?? node.venueName)}|'
                '${state.nodeOutcomes[node.nodeId]?.outcome}|'
                '${state.nodeOutcomes[node.nodeId]?.reason}|'
                '${state.outcomeRecordingNodeIds.contains(node.nodeId)}',
              ),
              node: node,
              nextNode: next,
              isLoved: state.lovedPlaceRefs.contains(
                node.venueId ?? node.venueName,
              ),
              recordedOutcome: state.nodeOutcomes[node.nodeId],
              isRecordingOutcome: state.outcomeRecordingNodeIds.contains(
                node.nodeId,
              ),
              onTapSwap: state.processing ? null : () => onSwap(node),
              onTapCancel: state.processing ? null : () => onCancel(node),
              onTapMove: (state.processing || onMove == null || !nodeIsMovable(node))
                  ? null
                  : () => onMove!(node),
              isContinuation: !isFirstOccurrence
                  && node.nodeKind == 'booking'
                  && node.bookingType == 'hotel',
              isLastHotelNight: isLastHotelNight,
              arrivalHubs: arrivalHubs,
              tripNodes: state.nodes,
              restrictOutcomeToToday: currentHeaderDate != null && (() {
                final nowLocal = toDestinationLocal(nowUtc, node.geoRegion);
                final hdr = currentHeaderDate!;
                return hdr.year == nowLocal.year
                    && hdr.month == nowLocal.month
                    && hdr.day == nowLocal.day;
              })(),
              onTapEditBooking:
                  (!state.processing && node.nodeKind == 'booking'
                      && !(node.bookingType == 'hotel' && !isFirstOccurrence))
                      ? () => onEditBooking(node)
                      : null,
              onTapDeleteBooking:
                  (!state.processing && node.nodeKind == 'booking'
                      && !(node.bookingType == 'hotel' && !isFirstOccurrence))
                      ? () => onDeleteBooking(node)
                      : null,
              onTapRecordOutcome:
                  state.processing ? null : () => onOutcome(node, isLastHotelNight: isLastHotelNight),
              onTapLoved: () => onLoved(node),
              onTapDetails: () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => ActivityDetailScreen(
                      node: node,
                      // SPEC-45: same love callback and state as the card.
                      onLoved: () => onLoved(node),
                      isLoved: state.lovedPlaceRefs.contains(node.venueId ?? node.venueName),
                      onSwap: state.processing ? null : () {
                        Navigator.of(context).pop();
                        onSwap(node);
                      },
                      onCancel: state.processing ? null : () {
                        Navigator.of(context).pop();
                        onCancel(node);
                      },
                      onMove: (state.processing || onMove == null || !nodeIsMovable(node))
                          ? null
                          : () {
                              Navigator.of(context).pop();
                              onMove!(node);
                            },
                    ),
                  ),
                );
              },
            ),
          ),
        );
      });
    final content = Column(children: children);
    if (isCorridor) {
      // Corridor: _CorridorTimeline is the scroll owner and applies
      // kItineraryBottomInset. Do not duplicate the bottom inset here.
      return Padding(
        padding: const EdgeInsets.only(top: AppSpacing.base),
        child: content,
      );
    }
    return SingleChildScrollView(
      padding: const EdgeInsets.only(
        top: AppSpacing.base,
        bottom: kItineraryBottomInset,
      ),
      child: content,
    );
  }
}

/// A flat-list item: date header, node card, or empty-day marker.
class _TimelineItem {
  final DateTime? date;
  final TripNode? node;
  final bool isEmptyDay;
  /// SPEC-42 amendment 2026-11-29: trailing "Add activity" row of a date.
  final bool isAddRow;

  const _TimelineItem._({
    this.date,
    this.node,
    this.isEmptyDay = false,
    this.isAddRow = false,
  });

  factory _TimelineItem.header(DateTime date) => _TimelineItem._(date: date);
  factory _TimelineItem.card(TripNode node) => _TimelineItem._(node: node);
  /// SPEC-42: carries the empty calendar date (never inferred from clock).
  factory _TimelineItem.emptyDay(DateTime date) =>
      _TimelineItem._(date: date, isEmptyDay: true);
  factory _TimelineItem.addRow(DateTime date) =>
      _TimelineItem._(date: date, isAddRow: true);

  /// Only real headers; empty-day cards and add rows carry a date too.
  bool get isHeader => date != null && !isEmptyDay && !isAddRow;
  /// True only for an ActivityCard item (the only kind with a node).
  bool get isCard => node != null;
}

/// SPEC-42: placeholder for an empty day in a sparse itinerary.
class _EmptyDayCard extends StatelessWidget {
  final DateTime date;
  final VoidCallback? onAdd;
  const _EmptyDayCard({required this.date, this.onAdd});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.base,
        vertical: AppSpacing.sm,
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              'Open day',
              style: Theme.of(context)
                  .textTheme
                  .bodySmall
                  ?.copyWith(color: Colors.grey),
            ),
          ),
          TextButton.icon(
            key: Key('empty_day_add_${directAddIsoDate(date)}'),
            onPressed: onAdd,
            icon: const Icon(Icons.add, size: 18),
            label: const Text('Add activity'),
          ),
        ],
      ),
    );
  }
}

/// SPEC-42 amendment 2026-11-29: trailing Add activity row on a day that
/// already has stops (key day_add_<date>; empty days keep _EmptyDayCard).
class _DayAddRow extends StatelessWidget {
  final DateTime date;
  final VoidCallback? onAdd;
  const _DayAddRow({required this.date, this.onAdd});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.base),
      child: Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          key: Key('day_add_${directAddIsoDate(date)}'),
          onPressed: onAdd,
          icon: const Icon(Icons.add, size: 18),
          label: const Text('Add activity'),
        ),
      ),
    );
  }
}

/// Calendar-date section header.
class _DateHeader extends StatelessWidget {
  final DateTime date;
  const _DateHeader({required this.date});

  static const _weekdays = [
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday',
  ];

  static const _months = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];

  @override
  Widget build(BuildContext context) {
    final weekday = _weekdays[date.weekday - 1];
    final day = date.day;
    final month = _months[date.month - 1];
    final year = date.year;
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.base,
        AppSpacing.lg,
        AppSpacing.base,
        AppSpacing.sm,
      ),
      child: Text(
        '$weekday, $day $month $year',
        style: AppTypography.label.copyWith(color: AppColors.muted),
      ),
    );
  }
}

/// SPEC-37: Compact schedule warnings.  Shows "N schedule issues - Review"
/// and opens a bottom sheet with the full list on tap.
///
/// SPEC-45 R2: warnings that quote a venue name ('Joma Bakery' is closed...)
/// are matched to state.nodes so the row can show venue, local date, and
/// an Open stop action that reuses SPEC-38 focus.
class _ScheduleWarningsBanner extends StatelessWidget {
  final List<String> warnings;
  final List<TripNode> nodes;
  final void Function(String nodeId)? onFocusNode;
  final VoidCallback? onDismiss;
  const _ScheduleWarningsBanner({
    required this.warnings,
    this.nodes = const [],
    this.onFocusNode,
    this.onDismiss,
  });

  @override
  Widget build(BuildContext context) {
    final count = warnings.length;
    final label = count == 1
        ? '1 schedule issue'
        : '$count schedule issues';
    return GestureDetector(
      onTap: () => _showWarningsSheet(context),
      child: Container(
        width: double.infinity,
        color: AppColors.accent.withValues(alpha: 0.08),
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.base,
          vertical: AppSpacing.sm,
        ),
        child: Row(
          children: [
            const Icon(Icons.warning_amber_rounded, size: 18, color: AppColors.accent),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Text(
                '$label \u2013 Review',
                style: AppTypography.caption.copyWith(
                  color: AppColors.accent,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const Icon(Icons.chevron_right, size: 18, color: AppColors.accent),
            if (onDismiss != null)
              IconButton(
                icon: const Icon(Icons.close, size: 18),
                onPressed: onDismiss,
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 44, minHeight: 44),
              ),
          ],
        ),
      ),
    );
  }

  void _showWarningsSheet(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(
        initialChildSize: 0.4,
        maxChildSize: 0.8,
        minChildSize: 0.2,
        expand: false,
        builder: (sheetContext, scrollController) => Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: ListView(
            controller: scrollController,
            shrinkWrap: true,
            children: [
              Text('Schedule Issues', style: AppTypography.h2),
              const SizedBox(height: AppSpacing.base),
              for (final w in warnings) ...[
                WarningRow(
                  warning: w,
                  nodes: nodes,
                  onFocusNode: (nodeId) {
                    Navigator.of(sheetContext).pop();
                    onFocusNode?.call(nodeId);
                  },
                  onDismiss: () {
                    Navigator.of(sheetContext).pop();
                    onDismiss?.call();
                  },
                ),
                const SizedBox(height: AppSpacing.sm),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

// Warning row widget and helpers are in warning_helpers.dart.

class _HeadsUpBanner extends StatelessWidget {
  final String text;
  final VoidCallback onClose;
  const _HeadsUpBanner({required this.text, required this.onClose});

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    color: AppColors.accent.withValues(alpha: 0.12),
    padding: const EdgeInsets.symmetric(
      horizontal: AppSpacing.base,
      vertical: AppSpacing.sm,
    ),
    child: Row(
      children: [
        const Icon(Icons.info_outline, size: 18, color: AppColors.accent),
        const SizedBox(width: AppSpacing.sm),
        Expanded(child: Text(text, style: AppTypography.caption)),
        IconButton(
          icon: const Icon(Icons.close, size: 16),
          onPressed: onClose,
          visualDensity: VisualDensity.compact,
        ),
      ],
    ),
  );
}

/// SPEC-07: Bottom sheet presenting the closed set of skip reasons.
/// Returns the selected reason string or null if dismissed.
class _SkipReasonSheet extends StatelessWidget {
  const _SkipReasonSheet();

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: ListView(
        shrinkWrap: true,
        children: [
          Padding(
            padding: const EdgeInsets.all(AppSpacing.base),
            child: Text('Why are you skipping?', style: AppTypography.h2),
          ),
          ...skipReasonLabels.entries.map(
            (e) => ListTile(
              leading: const Icon(Icons.arrow_forward_ios, size: 14),
              title: Text(e.value),
              onTap: () => Navigator.pop(context, e.key),
            ),
          ),
          const SizedBox(height: AppSpacing.base),
        ],
      ),
    );
  }
}

enum _OutcomeDecision { visited, skipped }

class _OutcomeSheet extends StatelessWidget {
  final TripNode node;
  final bool isLastHotelNight;
  const _OutcomeSheet({required this.node, this.isLastHotelNight = false});

  @override
  Widget build(BuildContext context) {
    // SPEC-45 B2: kind-specific title and confirm copy.
    final title = outcomePromptText(node, isLastHotelNight: isLastHotelNight);
    final confirmText = _confirmLabel(node);
    return SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: const EdgeInsets.all(AppSpacing.base),
            child: Text(title, style: AppTypography.h2),
          ),
          ListTile(
            leading: const Icon(Icons.check_circle_outline),
            title: Text(confirmText),
            onTap: () => Navigator.pop(context, _OutcomeDecision.visited),
          ),
          ListTile(
            leading: const Icon(Icons.skip_next),
            title: const Text('No, I skipped it'),
            onTap: () => Navigator.pop(context, _OutcomeDecision.skipped),
          ),
          ListTile(
            leading: const Icon(Icons.schedule),
            title: const Text('Not sure yet'),
            onTap: () => Navigator.pop(context),
          ),
          const SizedBox(height: AppSpacing.base),
        ],
      ),
    );
  }

  String _confirmLabel(TripNode node) {
    if (node.nodeKind == 'booking' && node.bookingType == 'flight') {
      return 'Yes, I arrived';
    }
    if (node.nodeKind == 'booking' && node.bookingType == 'hotel') {
      return 'Yes';
    }
    if (node.nodeKind == 'booking' && node.bookingType == 'tour') {
      return 'Yes, it happened';
    }
    return 'Yes, I went';
  }
}

/// SPEC-29: Non-blocking alert section above the timeline.
///
/// Renders alert cards when data is available. Does NOT show a spinner
/// or replace the itinerary while loading.
class ItineraryAlertsSection extends ConsumerStatefulWidget {
  final String tripId;
  final List<TripNode> nodes;
  final void Function(String nodeId)? onScrollToNode;
  final void Function(String nodeId)? onReviewAlternatives;
  const ItineraryAlertsSection({
    super.key,
    required this.tripId,
    this.nodes = const [],
    this.onScrollToNode,
    this.onReviewAlternatives,
  });

  @override
  ConsumerState<ItineraryAlertsSection> createState() =>
      _ItineraryAlertsSectionState();
}

class _ItineraryAlertsSectionState extends ConsumerState<ItineraryAlertsSection>
    with WidgetsBindingObserver {
  late DateTime _lastRefreshAttempt;

  @override
  void initState() {
    super.initState();
    _lastRefreshAttempt = DateTime.now();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final now = DateTime.now();
    if (state == AppLifecycleState.resumed &&
        alertResumeRefreshDue(_lastRefreshAttempt, now)) {
      _lastRefreshAttempt = now;
      // Refresh both alerts and departure notifications with same debounce.
      ref.read(alertsNotifierProvider(widget.tripId).notifier).refresh();
      ref.read(departureNotifierProvider(widget.tripId).notifier).refresh();
    }
  }

  @override
  Widget build(BuildContext context) {
    final alertsAsync = ref.watch(alertsNotifierProvider(widget.tripId));
    final departureAsync = ref.watch(departureNotifierProvider(widget.tripId));

    final departureState = departureAsync.valueOrNull;
    final departureBanner = departureState?.visible;
    final hasDeparture = departureBanner != null;

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // SPEC-35: Departure banner above weather cards.
        if (hasDeparture)
          DepartureBanner(
            candidate: departureBanner,
            onDismiss: () => ref
                .read(departureNotifierProvider(widget.tripId).notifier)
                .dismiss(departureBanner.notificationId),
            onTapNodeId: widget.onScrollToNode,
          ),
        // SPEC-29 weather cards: hidden while departure banner is visible.
        if (!hasDeparture)
          alertsAsync.when(
            loading: () => const SizedBox.shrink(),
            error: (_, __) => const SizedBox.shrink(),
            data: (alertsState) {
              final all = alertsState.visible;
              if (all.isEmpty) return const SizedBox.shrink();
              // SPEC-45 B1: coalesce duplicates, cap at 2, overflow row.
              final coalesced = coalesceAlerts(all);
              final (:visible, :overflowCount) = cappedAlerts(coalesced);
              return Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  for (final alert in visible)
                    AlertCard(
                      alert: alert,
                      onViewStop: alert.affectedNodeIds.isEmpty ||
                              widget.onScrollToNode == null
                          ? null
                          : () => widget.onScrollToNode!(
                                alert.affectedNodeIds.first,
                              ),
                      // SPEC-45 B3: Review alternatives only for unlocked nodes.
                      onReviewAlternatives: () {
                        if (alert.suggestedAction != 'review_outdoor_plans') return null;
                        if (alert.affectedNodeIds.isEmpty) return null;
                        if (widget.onReviewAlternatives == null) return null;
                        final nodeId = alert.affectedNodeIds.first;
                        final node = widget.nodes
                            .where((n) => n.nodeId == nodeId)
                            .firstOrNull;
                        if (node == null || node.isLocked) return null;
                        return () => widget.onReviewAlternatives!(nodeId);
                      }(),
                      onDismiss: () => ref
                          .read(alertsNotifierProvider(widget.tripId).notifier)
                          .dismiss(alert.alertId),
                    ),
                  if (overflowCount > 0)
                    Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.base,
                        vertical: AppSpacing.xs,
                      ),
                      child: Text(
                        '$overflowCount more alerts',
                        style: AppTypography.caption.copyWith(
                          color: AppColors.muted,
                        ),
                      ),
                    ),
                ],
              );
            },
          ),
        // Shared refresh button: refreshes both alerts and notifications.
        if (hasDeparture ||
            (alertsAsync.valueOrNull?.visible.isNotEmpty ?? false))
          Align(
            alignment: Alignment.centerRight,
            child: IconButton(
              icon: (alertsAsync.valueOrNull?.loading ?? false)
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.refresh, size: 18),
              tooltip: 'Refresh alerts',
              onPressed: (alertsAsync.valueOrNull?.loading ?? false)
                  ? null
                  : () {
                      ref
                          .read(alertsNotifierProvider(widget.tripId).notifier)
                          .refresh();
                      ref
                          .read(
                            departureNotifierProvider(widget.tripId).notifier,
                          )
                          .refresh();
                    },
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(),
            ),
          ),
      ],
    );
  }
}
