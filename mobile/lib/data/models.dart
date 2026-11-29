/// Data models matching the Travel Buddy backend API contract.
/// Hand-written fromJson (no codegen) for flexibility.

enum EventType {
  cancelActivity('cancel_activity'),
  swapActivity('swap_activity'),
  addActivity('add_activity'),
  changeMood('change_mood'),
  weatherAlert('weather_alert'),
  translate('translate'),
  askInfo('ask_info'),
  reroute('reroute'),
  addBooking('add_booking'),
  editBooking('edit_booking'),
  deleteBooking('delete_booking'),
  moveActivity('move_activity'),
  confirmBookingReflow('confirm_booking_reflow'); // SPEC-10 HITL reflow

  final String wire;
  const EventType(this.wire);
}

enum NodeStatus {
  pending,
  active,
  completed,
  skipped;

  static NodeStatus fromWire(String s) => NodeStatus.values.firstWhere(
        (e) => e.name == s,
        orElse: () => NodeStatus.pending,
      );
}

class TripNode {
  final String nodeId;
  final String venueName;
  final String? venueId;
  final DateTime scheduledStart;
  final int durationMinutes;
  final bool isLocked;
  final NodeStatus status;
  final String? microLocation;
  final List<String> vibeTags;
  final double? lat, lng;
  final String? openingHours;
  final Map<String, dynamic>? namesLocal;
  final Map<String, dynamic>? landmarksLocal;
  final String? nearestLandmark;
  final String? geoRegion;
  // SPEC-10: Booking anchor fields
  final String nodeKind;
  final String? bookingType;
  final String? confirmationCode;
  final String? bookingNotes;
  final String? importSource;
  // SPEC-41: named day slot for flexible catalog-packed nodes.
  // Null for locked bookings (they display exact local times).
  final String? slotName;
  // SPEC-42: provenance. 'catalog' (default; old cached trips) or
  // 'trip_private' (traveller-added place, only on this trip).
  final String placeSource;
  /// SPEC-42 unknown-time excursion window: morning | afternoon | whole_day.
  final String? timeWindow;

  bool get isTripPrivate => placeSource == 'trip_private';

  const TripNode({
    required this.nodeId,
    required this.venueName,
    required this.scheduledStart,
    required this.durationMinutes,
    required this.isLocked,
    required this.status,
    required this.vibeTags,
    this.venueId,
    this.microLocation,
    this.lat,
    this.lng,
    this.openingHours,
    this.namesLocal,
    this.landmarksLocal,
    this.nearestLandmark,
    this.geoRegion,
    this.nodeKind = 'activity',
    this.bookingType,
    this.confirmationCode,
    this.bookingNotes,
    this.importSource,
    this.slotName,
    this.placeSource = 'catalog',
    this.timeWindow,
  });

  factory TripNode.fromJson(Map<String, dynamic> j) => TripNode(
        nodeId: j['node_id'] as String,
        venueName: j['venue_name'] as String,
        venueId: j['venue_id'] as String?,
        scheduledStart: DateTime.parse(j['scheduled_start'] as String),
        durationMinutes: (j['duration_minutes'] as num?)?.toInt() ?? 90,
        isLocked: j['is_locked'] as bool? ?? false,
        status: NodeStatus.fromWire(j['status'] as String? ?? 'pending'),
        microLocation: j['micro_location'] as String?,
        vibeTags: (j['vibe_tags'] as List?)?.cast<String>() ?? const [],
        lat: (j['lat'] as num?)?.toDouble(),
        lng: (j['lng'] as num?)?.toDouble(),
        openingHours: j['opening_hours'] as String?,
        namesLocal: (j['names_local'] as Map?)?.cast<String, dynamic>(),
        landmarksLocal: (j['landmarks_local'] as Map?)?.cast<String, dynamic>(),
        nearestLandmark: j['nearest_landmark'] as String?,
        geoRegion: j['geo_region'] as String?,
        nodeKind: (j['node_kind'] as String?) ?? 'activity',
        bookingType: j['booking_type'] as String?,
        confirmationCode: j['confirmation_code'] as String?,
        bookingNotes: j['booking_notes'] as String?,
        importSource: j['import_source'] as String?,
        slotName: j['slot_name'] as String?,
        placeSource: (j['place_source'] as String?) ?? 'catalog',
        timeWindow: j['time_window'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'node_id': nodeId,
        'venue_name': venueName,
        'venue_id': venueId,
        'scheduled_start': scheduledStart.toUtc().toIso8601String(),
        'duration_minutes': durationMinutes,
        'is_locked': isLocked,
        'status': status.name,
        'micro_location': microLocation,
        'vibe_tags': vibeTags,
        'lat': lat,
        'lng': lng,
        'opening_hours': openingHours,
        'names_local': namesLocal,
        'landmarks_local': landmarksLocal,
        'nearest_landmark': nearestLandmark,
        'geo_region': geoRegion,
        'node_kind': nodeKind,
        'booking_type': bookingType,
        'confirmation_code': confirmationCode,
        'booking_notes': bookingNotes,
        'import_source': importSource,
        'slot_name': slotName,
        'place_source': placeSource,
        if (timeWindow != null) 'time_window': timeWindow,
      };
}


/// SPEC-36: A supported corridor advertised by the server.
class SupportedCorridor {
  final String corridorId;
  final String displayName;
  final List<String> geoRegions;
  final int maxDays;
  final int maxDaysPerSegment;
  final Map<String, int> maxDaysPerRegion;

  const SupportedCorridor({
    required this.corridorId,
    required this.displayName,
    required this.geoRegions,
    required this.maxDays,
    required this.maxDaysPerSegment,
    this.maxDaysPerRegion = const {},
  });

  factory SupportedCorridor.fromJson(Map<String, dynamic> j) =>
      SupportedCorridor(
        corridorId: j['corridor_id'] as String,
        displayName: j['display_name'] as String,
        geoRegions: (j['geo_regions'] as List).cast<String>(),
        maxDays: (j['max_days'] as num).toInt(),
        maxDaysPerSegment: (j['max_days_per_segment'] as num).toInt(),
        maxDaysPerRegion:
            ((j['max_days_per_region'] as Map?) ?? const {})
                .map<String, int>(
                  (key, value) => MapEntry(
                    key as String,
                    (value as num).toInt(),
                  ),
                ),
      );

  int maxDaysForRegion(String geoRegion) =>
      maxDaysPerRegion[geoRegion] ?? maxDaysPerSegment;

  Map<String, dynamic> toJson() => {
        'corridor_id': corridorId,
        'display_name': displayName,
        'geo_regions': geoRegions,
        'max_days': maxDays,
        'max_days_per_segment': maxDaysPerSegment,
        'max_days_per_region': maxDaysPerRegion,
      };
}

/// SPEC-36: A city segment in a corridor trip.
class TripSegment {
  final String geoRegion;
  final String startsOn;
  final String endsOn;

  const TripSegment({
    required this.geoRegion,
    required this.startsOn,
    required this.endsOn,
  });

  factory TripSegment.fromJson(Map<String, dynamic> j) => TripSegment(
        geoRegion: j['geo_region'] as String,
        startsOn: j['starts_on'] as String,
        endsOn: j['ends_on'] as String,
      );

  Map<String, dynamic> toJson() => {
        'geo_region': geoRegion,
        'starts_on': startsOn,
        'ends_on': endsOn,
      };
}
class TripState {
  final String tripId;
  final String userId;
  final String? mood;
  final String? geoRegion;
  final double? locationLat;
  final double? locationLng;
  final List<TripNode> nodes;
  final String? corridorId;
  final List<TripSegment> segments;
  final CreationContext? creationContext;
  final TripParty? party;

  const TripState({
    required this.tripId,
    required this.userId,
    required this.nodes,
    this.corridorId,
    this.segments = const [],
    this.mood,
    this.geoRegion,
    this.locationLat,
    this.locationLng,
    this.creationContext,
    this.party,
  });

  factory TripState.fromJson(Map<String, dynamic> j) {
    final ctx = j['current_context'] as Map?;
    return TripState(
      tripId: j['trip_id'] as String,
      userId: j['user_id'] as String,
      mood: ctx?['mood'] as String?,
      geoRegion: j['geo_region'] as String?,
      locationLat: (ctx?['location_lat'] as num?)?.toDouble(),
      locationLng: (ctx?['location_lng'] as num?)?.toDouble(),
      nodes: ((j['nodes'] as List?) ?? const [])
          .map((n) => TripNode.fromJson(n as Map<String, dynamic>))
          .toList(),
      corridorId: j['corridor_id'] as String?,
      segments: ((j['segments'] as List?) ?? const [])
          .map((s) => TripSegment.fromJson(s as Map<String, dynamic>))
          .toList(),
      creationContext: j['creation_context'] == null
          ? null
          : CreationContext.fromJson(
              (j['creation_context'] as Map).cast<String, dynamic>()),
      party: j['party'] == null
          ? null
          : TripParty.fromJson(
              (j['party'] as Map).cast<String, dynamic>()),
    );
  }

  Map<String, dynamic> toJson() => {
        'trip_id': tripId,
        'user_id': userId,
        if (geoRegion != null) 'geo_region': geoRegion,
        'current_context': {
          'mood': mood,
          if (locationLat != null) 'location_lat': locationLat,
          if (locationLng != null) 'location_lng': locationLng,
        },
        'nodes': nodes.map((n) => n.toJson()).toList(),
        if (corridorId != null) 'corridor_id': corridorId,
        if (segments.isNotEmpty)
          'segments': segments.map((s) => s.toJson()).toList(),
        if (creationContext != null)
          'creation_context': {
            'destination': creationContext!.destination,
            'start_date_local': creationContext!.startDateLocal,
            'end_date_local': creationContext!.endDateLocal,
            'interest_ids': creationContext!.interestIds,
          },
        if (party != null) 'party': party!.toJson(),
      };
}

class TripSummary {
  final String tripId;
  final String geoRegion;
  final DateTime? startsAt;
  final DateTime? endsAt;
  final int nodeCount;
  final int bookingCount;
  final DateTime updatedAt;
  final String? corridorId;

  const TripSummary({
    required this.tripId,
    required this.geoRegion,
    required this.nodeCount,
    required this.bookingCount,
    required this.updatedAt,
    this.corridorId,
    this.startsAt,
    this.endsAt,
  });

  factory TripSummary.fromJson(Map<String, dynamic> json) => TripSummary(
        tripId: json['trip_id'] as String,
        geoRegion: json['geo_region'] as String,
        startsAt: json['starts_at'] == null
            ? null
            : DateTime.parse(json['starts_at'] as String),
        endsAt: json['ends_at'] == null
            ? null
            : DateTime.parse(json['ends_at'] as String),
        nodeCount: (json['node_count'] as num).toInt(),
        bookingCount: (json['booking_count'] as num).toInt(),
        updatedAt: DateTime.parse(json['updated_at'] as String),
        corridorId: json['corridor_id'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'trip_id': tripId,
        'geo_region': geoRegion,
        'starts_at': startsAt?.toUtc().toIso8601String(),
        'ends_at': endsAt?.toUtc().toIso8601String(),
        'node_count': nodeCount,
        'booking_count': bookingCount,
        'updated_at': updatedAt.toUtc().toIso8601String(),
        if (corridorId != null) 'corridor_id': corridorId,
      };
}

/// SPEC-26: A single actionable stop inside the featured trip.
class FeaturedStop {
  final String nodeId;
  final String? venueId;
  final String venueName;
  final DateTime scheduledStart;
  final String status;
  final String? geoRegion;

  const FeaturedStop({
    required this.nodeId,
    this.venueId,
    required this.venueName,
    required this.scheduledStart,
    required this.status,
    this.geoRegion,
  });

  factory FeaturedStop.fromJson(Map<String, dynamic> json) => FeaturedStop(
        nodeId: json['node_id'] as String,
        venueId: json['venue_id'] as String?,
        venueName: json['venue_name'] as String,
        scheduledStart: DateTime.parse(json['scheduled_start'] as String),
        status: json['status'] as String,
        geoRegion: json['geo_region'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'node_id': nodeId,
        'venue_id': venueId,
        'venue_name': venueName,
        'scheduled_start': scheduledStart.toUtc().toIso8601String(),
        'status': status,
        'geo_region': geoRegion,
      };
}

/// SPEC-26: Featured trip for the Home card. Never contains state_json
/// or a full node list.
class FeaturedTrip {
  final String tripId;
  final String geoRegion;
  final DateTime? startsAt;
  final DateTime? endsAt;
  final bool isActive;
  final FeaturedStop? actionableStop;
  final String? corridorId;

  const FeaturedTrip({
    required this.tripId,
    required this.geoRegion,
    this.isActive = false,
    this.startsAt,
    this.endsAt,
    this.actionableStop,
    this.corridorId,
  });

  factory FeaturedTrip.fromJson(Map<String, dynamic> json) => FeaturedTrip(
        tripId: json['trip_id'] as String,
        geoRegion: json['geo_region'] as String,
        startsAt: json['starts_at'] == null
            ? null
            : DateTime.parse(json['starts_at'] as String),
        endsAt: json['ends_at'] == null
            ? null
            : DateTime.parse(json['ends_at'] as String),
        isActive: json['is_active'] as bool? ?? false,
        actionableStop: json['actionable_stop'] == null
            ? null
            : FeaturedStop.fromJson(
                (json['actionable_stop'] as Map).cast<String, dynamic>()),
        corridorId: json['corridor_id'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'trip_id': tripId,
        'geo_region': geoRegion,
        'starts_at': startsAt?.toUtc().toIso8601String(),
        'ends_at': endsAt?.toUtc().toIso8601String(),
        'is_active': isActive,
        'actionable_stop': actionableStop?.toJson(),
        if (corridorId != null) 'corridor_id': corridorId,
      };
}

class HomeSnapshot {
  final List<String> supportedRegions;
  final List<SupportedCorridor> supportedCorridors;
  final List<TripSummary> trips;
  final FeaturedTrip? featuredTrip;
  final CreateTripOptions? createTripOptions;
  final bool fromCache;
  final DateTime? cachedAt;

  const HomeSnapshot({
    required this.supportedRegions,
    this.supportedCorridors = const [],
    required this.trips,
    this.featuredTrip,
    this.createTripOptions,
    this.fromCache = false,
    this.cachedAt,
  });

  factory HomeSnapshot.fromJson(
    Map<String, dynamic> json, {
    bool fromCache = false,
    DateTime? cachedAt,
  }) =>
      HomeSnapshot(
        supportedRegions:
            ((json['supported_regions'] as List?) ?? const []).cast<String>(),
        supportedCorridors: ((json['supported_corridors'] as List?) ?? const [])
            .map((c) => SupportedCorridor.fromJson(
                  (c as Map).cast<String, dynamic>()))
            .toList(),
        trips: ((json['trips'] as List?) ?? const [])
            .map((trip) => TripSummary.fromJson(
                  (trip as Map).cast<String, dynamic>(),
                ))
            .toList(),
        featuredTrip: json['featured_trip'] == null
            ? null
            : FeaturedTrip.fromJson(
                (json['featured_trip'] as Map).cast<String, dynamic>()),
        createTripOptions: json['create_trip_options'] == null
            ? null
            : CreateTripOptions.fromJson(
                (json['create_trip_options'] as Map)
                    .cast<String, dynamic>()),
        fromCache: fromCache,
        cachedAt: cachedAt,
      );

  Map<String, dynamic> toJson() => {
        'supported_regions': supportedRegions,
        'supported_corridors':
            supportedCorridors.map((c) => c.toJson()).toList(),
        'trips': trips.map((trip) => trip.toJson()).toList(),
        'featured_trip': featuredTrip?.toJson(),
        if (createTripOptions != null)
          'create_trip_options': {
            'party_types': createTripOptions!.partyTypes
                .map((p) => {'id': p.id, 'label': p.label})
                .toList(),
            'interests': createTripOptions!.interests
                .map((i) => {'id': i.id, 'label': i.label})
                .toList(),
            'max_days_by_region': createTripOptions!.maxDaysByRegion,
          },
      };
}

// ---------------------------------------------------------------------------
// SPEC-25: Ask response envelope (mirrors backend AskResponseEnvelope)
// ---------------------------------------------------------------------------

/// Closed set of Ask paths matching the backend Literal.
enum AskPath {
  groundedDeterministic('grounded_deterministic'),
  groundedModelPhrased('grounded_model_phrased'),
  cacheHit('cache_hit'),
  noKey('no_key'),
  retrievalMiss('retrieval_miss'),
  budgetExhausted('budget_exhausted'),
  breakerOpen('breaker_open'),
  modelErrorFallback('model_error_fallback'),
  outOfScope('out_of_scope');

  final String wire;
  const AskPath(this.wire);

  static AskPath fromWire(String s) => AskPath.values.firstWhere(
        (e) => e.wire == s,
        orElse: () => throw ArgumentError('Unknown AskPath: "$s"'),
      );
}

/// Closed set of Ask intents matching the backend Literal.
enum AskResponseIntent {
  placeIdentity('place_identity'),
  openingHours('opening_hours'),
  dishFact('dish_fact'),
  tripCurrentNext('trip_current_next'),
  planChange('plan_change'),
  todayTonight('today_tonight'),
  nearbyOption('nearby_option'),
  practicalRule('practical_rule'),
  compare('compare'),
  whatNow('what_now'),
  outOfScope('out_of_scope');

  final String wire;
  const AskResponseIntent(this.wire);

  static AskResponseIntent fromWire(String s) =>
      AskResponseIntent.values.firstWhere(
        (e) => e.wire == s,
        orElse: () => throw ArgumentError('Unknown AskResponseIntent: "$s"'),
      );
}

/// Closed set of proposal event types matching the backend Literal.
enum ProposalEventType {
  swapActivity('swap_activity'),
  cancelActivity('cancel_activity'),
  addActivity('add_activity'),
  reroute('reroute');

  final String wire;
  const ProposalEventType(this.wire);

  static ProposalEventType fromWire(String s) =>
      ProposalEventType.values.firstWhere(
        (e) => e.wire == s,
        orElse: () => throw ArgumentError('Unknown ProposalEventType: "$s"'),
      );
}

/// Typed plan-change proposal returned inside an Ask envelope.
class AskProposal {
  final ProposalEventType eventType;
  final String targetNodeId;
  final String summary;

  const AskProposal({
    required this.eventType,
    this.targetNodeId = '',
    this.summary = '',
  });

  factory AskProposal.fromJson(Map<String, dynamic> j) => AskProposal(
        eventType: ProposalEventType.fromWire(j['event_type'] as String),
        targetNodeId: j['target_node_id'] as String? ?? '',
        summary: j['summary'] as String? ?? '',
      );

  Map<String, dynamic> toJson() => {
        'event_type': eventType.wire,
        'target_node_id': targetNodeId,
        'summary': summary,
      };
}

/// Closed set of Ask tiers matching the backend wire values.
enum AskTier {
  assert_('assert'),
  hedge('hedge'),
  ask('ask'),
  defer_('defer'),
  refuse('refuse');

  final String wire;
  const AskTier(this.wire);

  static AskTier fromWire(String s) => AskTier.values.firstWhere(
        (e) => e.wire == s,
        orElse: () => throw ArgumentError('Unknown AskTier: "$s"'),
      );
}

class WhatNowCandidate {
  final String candidateId;
  final String venueId;
  final String name;
  final String microLocationDisplay;
  final String category;
  final int? typicalDwellMinutes;
  final String? scheduledStart;
  final List<String> reasonCodes;
  final List<String> unknownFields;

  const WhatNowCandidate({
    required this.candidateId,
    required this.venueId,
    required this.name,
    this.microLocationDisplay = '',
    this.category = '',
    this.typicalDwellMinutes,
    this.scheduledStart,
    this.reasonCodes = const [],
    this.unknownFields = const [],
  });

  factory WhatNowCandidate.fromJson(Map<String, dynamic> j) => WhatNowCandidate(
        candidateId: j['candidate_id'] as String? ?? '',
        venueId: j['venue_id'] as String? ?? '',
        name: j['name'] as String? ?? '',
        microLocationDisplay: j['micro_location_display'] as String? ?? '',
        category: j['category'] as String? ?? '',
        typicalDwellMinutes: j['typical_dwell_minutes'] as int?,
        scheduledStart: j['scheduled_start'] as String?,
        reasonCodes: ((j['reason_codes'] as List?) ?? const []).cast<String>(),
        unknownFields: ((j['unknown_fields'] as List?) ?? const []).cast<String>(),
      );

  Map<String, dynamic> toJson() => {
        'candidate_id': candidateId,
        'venue_id': venueId,
        'name': name,
        'micro_location_display': microLocationDisplay,
        'category': category,
        if (typicalDwellMinutes != null) 'typical_dwell_minutes': typicalDwellMinutes,
        if (scheduledStart != null) 'scheduled_start': scheduledStart,
        'reason_codes': reasonCodes,
        'unknown_fields': unknownFields,
      };
}

class WhatNowResult {
  final String locationSource;
  final String contextLabel;
  final List<WhatNowCandidate> candidates;

  const WhatNowResult({
    required this.locationSource,
    required this.contextLabel,
    this.candidates = const [],
  });

  factory WhatNowResult.fromJson(Map<String, dynamic> j) => WhatNowResult(
        locationSource: j['location_source'] as String? ?? '',
        contextLabel: j['context_label'] as String? ?? '',
        candidates: ((j['candidates'] as List?) ?? const [])
            .map((c) => WhatNowCandidate.fromJson((c as Map).cast<String, dynamic>()))
            .toList(),
      );

  Map<String, dynamic> toJson() => {
        'location_source': locationSource,
        'context_label': contextLabel,
        'candidates': candidates.map((c) => c.toJson()).toList(),
      };
}

/// SPEC-25 typed Ask response. Parsed from `ask_response` on TripEventResult.
class AskResponse {
  final String answer;
  final AskTier tier;
  final AskPath path;
  final AskResponseIntent intent;
  final List<String> sourceIds;
  final String sourceClass;
  final bool fromCache;
  final String? fallbackReason;
  final AskProposal? proposal;
  final String? foodDisclaimer;
  final WhatNowResult? whatNow;

  const AskResponse({
    required this.answer,
    required this.tier,
    required this.path,
    required this.intent,
    this.sourceIds = const [],
    this.sourceClass = '',
    this.fromCache = false,
    this.fallbackReason,
    this.proposal,
    this.foodDisclaimer,
    this.whatNow,
  });

  factory AskResponse.fromJson(Map<String, dynamic> j) {
    final tierWire = j['tier'];
    if (tierWire == null || tierWire is! String) {
      throw ArgumentError('AskResponse: missing or invalid "tier"');
    }
    return AskResponse(
      answer: j['answer'] as String? ?? '',
      tier: AskTier.fromWire(tierWire),
      path: AskPath.fromWire(j['path'] as String? ?? ''),
      intent: AskResponseIntent.fromWire(j['intent'] as String? ?? ''),
      sourceIds: ((j['source_ids'] as List?) ?? const []).cast<String>(),
      sourceClass: j['source_class'] as String? ?? '',
      fromCache: j['from_cache'] as bool? ?? false,
      fallbackReason: j['fallback_reason'] as String?,
      proposal: j['proposal'] == null
          ? null
          : AskProposal.fromJson(
              (j['proposal'] as Map).cast<String, dynamic>()),
      foodDisclaimer: j['food_disclaimer'] as String?,
      whatNow: j['what_now'] == null
          ? null
          : WhatNowResult.fromJson(
              (j['what_now'] as Map).cast<String, dynamic>()),
    );
  }

  /// Serialize to JSON for local storage (envelope_json column).
  Map<String, dynamic> toJson() => {
        'answer': answer,
        'tier': tier.wire,
        'path': path.wire,
        'intent': intent.wire,
        'source_ids': sourceIds,
        'source_class': sourceClass,
        'from_cache': fromCache,
        if (fallbackReason != null) 'fallback_reason': fallbackReason,
        if (proposal != null) 'proposal': proposal!.toJson(),
        if (foodDisclaimer != null) 'food_disclaimer': foodDisclaimer,
        if (whatNow != null) 'what_now': whatNow!.toJson(),
      };
}

/// SPEC-10 HITL reflow: one affected local day of a booking proposal.
class BookingReflowDay {
  final String localDate; // YYYY-MM-DD, destination-local
  final List<String> conservativeSlots;
  final List<String> extraNodeIds;

  const BookingReflowDay({
    required this.localDate,
    required this.conservativeSlots,
    required this.extraNodeIds,
  });

  factory BookingReflowDay.fromJson(Map<String, dynamic> j) => BookingReflowDay(
        localDate: j['local_date'] as String? ?? '',
        conservativeSlots:
            ((j['conservative_slots'] as List?) ?? const []).cast<String>(),
        extraNodeIds: ((j['extra_node_ids'] as List?) ?? const []).cast<String>(),
      );
}

/// SPEC-10 move_next_day: one plan entry (ids and dates only, no names).
class BookingReflowMove {
  final String nodeId;
  final String fromDate; // YYYY-MM-DD
  final String? toDate; // null when outcome is "skip"
  final String slot;
  final String outcome; // "move" | "skip"
  final String? reason; // move refusal code when "skip"

  const BookingReflowMove({
    required this.nodeId,
    required this.fromDate,
    this.toDate,
    required this.slot,
    required this.outcome,
    this.reason,
  });

  bool get isMove => outcome == 'move';

  factory BookingReflowMove.fromJson(Map<String, dynamic> j) => BookingReflowMove(
        nodeId: j['node_id'] as String? ?? '',
        fromDate: j['from_date'] as String? ?? '',
        toDate: j['to_date'] as String?,
        slot: j['slot'] as String? ?? '',
        outcome: j['outcome'] as String? ?? '',
        reason: j['reason'] as String?,
      );
}

/// SPEC-10 HITL reflow proposal returned after add/edit booking. Mirrors the
/// server DTO 1:1; nothing is skipped until confirm_booking_reflow.
class BookingReflow {
  final String bookingNodeId;
  final List<String> intents;
  final String defaultIntent;
  final List<BookingReflowDay> days;
  /// Present only when move_next_day is offered (empty otherwise).
  final List<BookingReflowMove> movePlan;

  const BookingReflow({
    required this.bookingNodeId,
    required this.intents,
    required this.defaultIntent,
    required this.days,
    this.movePlan = const [],
  });

  factory BookingReflow.fromJson(Map<String, dynamic> j) => BookingReflow(
        bookingNodeId: j['booking_node_id'] as String? ?? '',
        intents: ((j['intents'] as List?) ?? const []).cast<String>(),
        defaultIntent: j['default_intent'] as String? ?? 'conservative',
        days: ((j['days'] as List?) ?? const [])
            .map((d) => BookingReflowDay.fromJson((d as Map).cast<String, dynamic>()))
            .toList(),
        movePlan: ((j['move_plan'] as List?) ?? const [])
            .map((m) => BookingReflowMove.fromJson((m as Map).cast<String, dynamic>()))
            .toList(),
      );
}

/// SPEC-42: stops an excursion window would skip. Nothing is applied until
/// the same Add is resent with confirm_skip_node_ids.
class ExcursionReview {
  final String timeWindow;
  final List<String> skipNodeIds;

  const ExcursionReview({required this.timeWindow, required this.skipNodeIds});

  factory ExcursionReview.fromJson(Map<String, dynamic> j) => ExcursionReview(
        timeWindow: j['time_window'] as String? ?? '',
        skipNodeIds: ((j['skip_node_ids'] as List?) ?? const []).cast<String>(),
      );
}

class TripEventResult {
  /// May include a "Heads up: ..." scheduler note at the end.
  final String message;
  final List<TripNode> updatedNodes;
  final String routingTier; // "light" | "heavy"
  final bool fromCache;
  final int? reroutesRemaining;
  /// SPEC-37: Structured schedule warnings from the backend.
  final List<String> scheduleWarnings;
  /// SPEC-25: Typed Ask envelope (present only for ask_info events).
  final AskResponse? askResponse;
  /// SPEC-10 HITL reflow proposal (add/edit booking only; null otherwise).
  final BookingReflow? bookingReflow;
  /// SPEC-42 excursion review (needs_review only; null otherwise).
  final ExcursionReview? excursionReview;
  /// SPEC-58: per-item results of an import_plan batch (empty otherwise).
  final List<Map<String, dynamic>> importResults;

  const TripEventResult({
    required this.message,
    required this.updatedNodes,
    required this.routingTier,
    required this.fromCache,
    this.reroutesRemaining,
    this.scheduleWarnings = const [],
    this.askResponse,
    this.bookingReflow,
    this.excursionReview,
    this.importResults = const [],
  });

  factory TripEventResult.fromJson(Map<String, dynamic> j) {
    final askJson = j['ask_response'] as Map?;
    final reflowJson = j['booking_reflow'] as Map?;
    final reviewJson = j['excursion_review'] as Map?;
    return TripEventResult(
      importResults: ((j['import_results'] as List?) ?? const [])
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList(),
      message: j['message'] as String? ?? '',
      updatedNodes: ((j['updated_nodes'] as List?) ?? const [])
          .map((n) => TripNode.fromJson(n as Map<String, dynamic>))
          .toList(),
      routingTier: j['routing_tier_used'] as String? ?? 'light',
      fromCache: j['from_cache'] as bool? ?? false,
      reroutesRemaining: (j['reroutes_remaining'] as num?)?.toInt(),
      scheduleWarnings: ((j['schedule_warnings'] as List?) ?? const [])
          .cast<String>(),
      askResponse: askJson == null
          ? null
          : AskResponse.fromJson(askJson.cast<String, dynamic>()),
      bookingReflow: reflowJson == null
          ? null
          : BookingReflow.fromJson(reflowJson.cast<String, dynamic>()),
      excursionReview: reviewJson == null
          ? null
          : ExcursionReview.fromJson(reviewJson.cast<String, dynamic>()),
    );
  }
}

class UserStatus {
  final String userId;
  final String tier; // "free" | "pro"
  final int used, remaining, max;

  const UserStatus({
    required this.userId,
    required this.tier,
    required this.used,
    required this.remaining,
    required this.max,
  });

  factory UserStatus.fromJson(Map<String, dynamic> j) => UserStatus(
        userId: j['user_id'] as String,
        tier: j['tier'] as String,
        used: (j['daily_reroutes_used'] as num).toInt(),
        remaining: (j['daily_reroutes_remaining'] as num).toInt(),
        max: (j['max_daily_reroutes'] as num).toInt(),
      );
}


// ---------------------------------------------------------------------------
// SPEC-40: Guided Create Trip models
// ---------------------------------------------------------------------------

/// A single party type option advertised by the server.
class PartyOption {
  final String id;
  final String label;
  const PartyOption({required this.id, required this.label});

  factory PartyOption.fromJson(Map<String, dynamic> j) => PartyOption(
        id: j['id'] as String,
        label: j['label'] as String,
      );
}

/// A single interest option advertised by the server.
class InterestOption {
  final String id;
  final String label;
  const InterestOption({required this.id, required this.label});

  factory InterestOption.fromJson(Map<String, dynamic> j) => InterestOption(
        id: j['id'] as String,
        label: j['label'] as String,
      );
}

/// Advertised create-trip options from GET /trips.
class CreateTripOptions {
  final List<PartyOption> partyTypes;
  final List<InterestOption> interests;
  final Map<String, int> maxDaysByRegion;
  final int maxAutoPopulatedDays;
  final int tripSpanSanityDays;

  const CreateTripOptions({
    this.partyTypes = const [],
    this.interests = const [],
    this.maxDaysByRegion = const {},
    this.maxAutoPopulatedDays = 5,
    this.tripSpanSanityDays = 90,
  });

  factory CreateTripOptions.fromJson(Map<String, dynamic> j) {
    return CreateTripOptions(
      partyTypes: ((j['party_types'] as List?) ?? const [])
          .map((e) => PartyOption.fromJson((e as Map).cast<String, dynamic>()))
          .toList(),
      interests: ((j['interests'] as List?) ?? const [])
          .map((e) =>
              InterestOption.fromJson((e as Map).cast<String, dynamic>()))
          .toList(),
      maxDaysByRegion: ((j['max_days_by_region'] as Map?) ?? const {})
          .map((k, v) => MapEntry(k as String, (v as num).toInt())),
      maxAutoPopulatedDays:
          (j['max_auto_populated_days'] as num?)?.toInt() ?? 5,
      tripSpanSanityDays:
          (j['trip_span_sanity_days'] as num?)?.toInt() ?? 90,
    );
  }
}

/// SPEC-03/40: Trip party as returned by GET /trip/{id}.
class TripParty {
  final String partyType;
  final int size;
  final String? notes;

  const TripParty({
    required this.partyType,
    this.size = 1,
    this.notes,
  });

  factory TripParty.fromJson(Map<String, dynamic> j) => TripParty(
        partyType: j['party_type'] as String? ?? 'solo',
        size: (j['size'] as num?)?.toInt() ?? 1,
        notes: j['notes'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'party_type': partyType,
        'size': size,
        if (notes != null) 'notes': notes,
      };
}

/// SPEC-40: Persisted creation context from the guided create flow.
class CreationContext {
  final String? destination;
  final String? startDateLocal;
  final String? endDateLocal;
  final List<String> interestIds;

  const CreationContext({
    this.destination,
    this.startDateLocal,
    this.endDateLocal,
    this.interestIds = const [],
  });

  factory CreationContext.fromJson(Map<String, dynamic> j) => CreationContext(
        destination: j['destination'] as String?,
        startDateLocal: j['start_date_local'] as String?,
        endDateLocal: j['end_date_local'] as String?,
        interestIds: ((j['interest_ids'] as List?) ?? const []).cast<String>(),
      );
}

class VenueSearchResult {
  final String venueId, name, description, microLocation;
  final List<String> vibeTags;
  final double? distanceKm;
  final bool isSponsored;

  /// SPEC-17 decision 15: true when the server determined that a positive
  /// sponsored ranking contribution was applied to this result.
  final bool sponsoredBoostApplied;

  const VenueSearchResult({
    required this.venueId,
    required this.name,
    required this.description,
    required this.microLocation,
    required this.vibeTags,
    this.distanceKm,
    this.isSponsored = false,
    this.sponsoredBoostApplied = false,
  });

  factory VenueSearchResult.fromJson(Map<String, dynamic> j) => VenueSearchResult(
        venueId: j['venue_id'] as String,
        name: j['name'] as String,
        description: j['description'] as String? ?? '',
        microLocation: j['micro_location'] as String? ?? '',
        vibeTags: (j['vibe_tags'] as List?)?.cast<String>() ?? const [],
        distanceKm: (j['distance_km'] as num?)?.toDouble(),
        isSponsored: j['is_sponsored'] as bool? ?? false,
        sponsoredBoostApplied: j['sponsored_boost_applied'] as bool? ?? false,
      );
}


/// SPEC-42 empty-day Add: one server-approved catalog candidate.
class AddCandidate {
  final String venueId;
  final String name;
  final String category;
  final String? microLocation;
  final List<String> vibeTags;
  final String plannedStart; // destination-local ISO-8601 with offset
  final int typicalDwellMinutes;

  const AddCandidate({
    required this.venueId,
    required this.name,
    required this.category,
    this.microLocation,
    this.vibeTags = const [],
    required this.plannedStart,
    required this.typicalDwellMinutes,
  });

  factory AddCandidate.fromJson(Map<String, dynamic> j) => AddCandidate(
        venueId: j['venue_id'] as String,
        name: j['name'] as String? ?? '',
        category: j['category'] as String? ?? '',
        microLocation: j['micro_location'] as String?,
        vibeTags: (j['vibe_tags'] as List? ?? const []).cast<String>(),
        plannedStart: j['planned_start'] as String,
        typicalDwellMinutes: (j['typical_dwell_minutes'] as num).toInt(),
      );
}

/// SPEC-42 GET /trip/{id}/add_candidates (closed DTO).
class AddCandidatesResult {
  final String targetDate;
  final String targetSlot;
  final String? geoRegion;
  final List<AddCandidate> candidates;
  final String? refusalCode;
  final String? refusalCopy;

  const AddCandidatesResult({
    required this.targetDate,
    required this.targetSlot,
    this.geoRegion,
    this.candidates = const [],
    this.refusalCode,
    this.refusalCopy,
  });

  factory AddCandidatesResult.fromJson(Map<String, dynamic> j) =>
      AddCandidatesResult(
        targetDate: j['target_date'] as String? ?? '',
        targetSlot: j['target_slot'] as String? ?? '',
        geoRegion: j['geo_region'] as String?,
        candidates: (j['candidates'] as List? ?? const [])
            .map((c) => AddCandidate.fromJson(Map<String, dynamic>.from(c as Map)))
            .toList(),
        refusalCode: j['refusal_code'] as String?,
        refusalCopy: j['refusal_copy'] as String?,
      );
}


/// SPEC-58: one catalog venue suggested by POST /trip/catalog_match.
class CatalogMatchVenue {
  final String venueId;
  final String name;
  final String? geoRegion;
  final String provenance;

  const CatalogMatchVenue({
    required this.venueId,
    required this.name,
    this.geoRegion,
    required this.provenance,
  });

  factory CatalogMatchVenue.fromJson(Map<String, dynamic> j) => CatalogMatchVenue(
        venueId: j['venue_id'] as String,
        name: j['name'] as String,
        geoRegion: j['geo_region'] as String?,
        provenance: j['provenance'] as String? ?? '',
      );
}

/// SPEC-58: the match result for one stop name (request order).
class CatalogMatchResult {
  final String name;
  final CatalogMatchVenue? match;
  final List<CatalogMatchVenue> near;

  const CatalogMatchResult({required this.name, this.match, this.near = const []});

  factory CatalogMatchResult.fromJson(Map<String, dynamic> j) => CatalogMatchResult(
        name: j['name'] as String? ?? '',
        match: j['match'] == null
            ? null
            : CatalogMatchVenue.fromJson(Map<String, dynamic>.from(j['match'] as Map)),
        near: ((j['near'] as List?) ?? const [])
            .map((e) => CatalogMatchVenue.fromJson(Map<String, dynamic>.from(e as Map)))
            .toList(),
      );
}
