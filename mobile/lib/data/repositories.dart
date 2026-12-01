import '../core/api_client.dart';
import '../core/api_exception.dart';
import 'models.dart';

/// Trip operations: create, fetch, and send events.
/// Format DateTime as YYYY-MM-DD for date-only API fields.
String _dateOnly(DateTime d) =>
    d.toIso8601String().substring(0, 10);

/// SPEC-45 B4: Swap candidates with optional refusal explanation.
class SwapCandidatesResult {
  final List<VenueSearchResult> candidates;
  final String? refusalCode;
  final String? refusalCopy;
  const SwapCandidatesResult({
    required this.candidates,
    this.refusalCode,
    this.refusalCopy,
  });
}

class TripRepository {
  final ApiClient _api;
  TripRepository(this._api);

  /// Catalog-backed create: destination comes from GET /trips supported_regions.
  Future<TripState> create({
    required DateTime startDate,
    required String geoRegion,
    String? mood,
  }) async {
    final data = await _api.post('/trip/create', body: {
      'start_date': startDate.toIso8601String(),
      'geo_region': geoRegion,
      if (mood != null) 'initial_mood': mood,
    });
    // create returns {trip_id, nodes[...], ...}; fetch full state for consistency.
    return getTrip(data['trip_id'] as String);
  }


  /// SPEC-36: Create a corridor trip. Body contains only segments.
  Future<TripState> corridorCreate({
    required List<TripSegment> segments,
    String? mood,
  }) async {
    final data = await _api.post('/trip/create', body: {
      'segments': segments.map((s) => s.toJson()).toList(),
      if (mood != null) 'initial_mood': mood,
    });
    return getTrip(data['trip_id'] as String);
  }

  /// SPEC-40: Guided range create with dates, party, and interests.
  Future<TripState> rangeCreate({
    required String geoRegion,
    required DateTime startDate,
    required DateTime endDate,
    required String partyType,
    required int partySize,
    List<String> interestIds = const [],
    String? mood,
    bool startEmpty = false, // SPEC-58: empty days (import target)
  }) async {
    final body = <String, dynamic>{
      'geo_region': geoRegion,
      'start_date': _dateOnly(startDate),
      'end_date': _dateOnly(endDate),
      'party': {
        'party_type': partyType,
        'size': partySize,
        'members': <Map<String, dynamic>>[],
      },
      'preferences': {
        'interest_ids': interestIds,
      },
      if (mood != null) 'initial_mood': mood,
      if (startEmpty) 'start_empty': true,
    };
    final data = await _api.post('/trip/create', body: body);
    return getTrip(data['trip_id'] as String);
  }
  /// SPEC-43 single-trip delete. 204 and 404 both mean the trip is gone for
  /// this caller; any other error propagates (ServerException, NetworkException).
  Future<void> deleteTrip(String tripId) async {
    try {
      await _api.delete('/trip/$tripId');
    } on NotFoundException {
      return;
    }
  }

  Future<TripState> getTrip(String tripId) async => TripState.fromJson(
        await _api.get('/trip/$tripId') as Map<String, dynamic>,
      );

  Future<HomeSnapshot> getHomeSnapshot() async {
    final data = await _api.get('/trips') as Map<String, dynamic>;
    return HomeSnapshot.fromJson(data);
  }

  /// The one endpoint for cancel/swap/add/reroute/translate/ask_info/etc.
  /// There is NO WebSocket — chat is this REST call.
  Future<TripEventResult> sendEvent({
    required String tripId,
    required EventType type,
    required String message,
    String? targetNodeId,
    Map<String, dynamic>? preferences,
  }) async {
    final data = await _api.post('/trip/event', body: {
      'trip_id': tripId,
      'event_type': type.wire,
      'message': message,
      if (targetNodeId != null) 'target_node_id': targetNodeId,
      if (preferences != null) 'preferences': preferences,
    });
    return TripEventResult.fromJson(data as Map<String, dynamic>);
  }

  /// SPEC-25 trip-optional Ask: POST /ask with a question and a region.
  /// Never sends a trip_id (the server refuses one with use_trip_event).
  Future<AskResponse> askWithoutTrip({
    required String question,
    required String geoRegion,
    // SPEC-25 amendment (b): the stored-stop anchor (AskAnchor.toJson), sent
    // only when there is one. Never trip_id.
    Map<String, dynamic>? near,
  }) async {
    final data = await _api.post('/ask', body: {
      'question': question,
      'geo_region': geoRegion,
      if (near != null) 'near': near,
    });
    final body = data as Map<String, dynamic>;
    return AskResponse.fromJson(
      (body['ask_response'] as Map).cast<String, dynamic>(),
    );
  }

  /// SPEC-58: deterministic catalog name match. Sends only the region and
  /// the stop names (never the raw paste, notes, times or booking lines).
  Future<List<CatalogMatchResult>> catalogMatch({
    required String geoRegion,
    required List<String> names,
  }) async {
    final data = await _api.post('/trip/catalog_match', body: {
      'geo_region': geoRegion,
      'names': names,
    });
    final list = ((data as Map)['results'] as List?) ?? const [];
    return list
        .map((e) => CatalogMatchResult.fromJson(Map<String, dynamic>.from(e as Map)))
        .toList();
  }

  /// RAG venue search for swap suggestions.
  ///
  /// SPEC-34: lat/lng are required -- callers resolve coordinates from the
  /// trip's current_context or RegionDefaults. No hardcoded Dubai fallback.
  Future<List<VenueSearchResult>> searchVenues({
    required String query,
    required double lat,
    required double lng,
    int topK = 8,
  }) async {
    final data = await _api.get('/venues/search', query: {
      'query': query,
      'lat': lat,
      'lng': lng,
      'top_k': topK,
    });
    // Endpoint returns {query, results_count, results: [...]}.
    final results = (data as Map)['results'] as List? ?? const [];
    return results
        .map((v) => VenueSearchResult.fromJson(v as Map<String, dynamic>))
        .toList();
  }


  Future<SwapCandidatesResult> swapCandidates({
    required String tripId,
    required String targetNodeId,
  }) async {
    final data = await _api.get('/trip/$tripId/swap_candidates/$targetNodeId');
    final map = data as Map;
    final results = (map['candidates'] as List? ?? const [])
        .map((v) => VenueSearchResult.fromJson(v as Map<String, dynamic>))
        .toList();
    return SwapCandidatesResult(
      candidates: results,
      refusalCode: map['refusal_code'] as String?,
      refusalCopy: map['refusal_copy'] as String?,
    );
  }

  /// SPEC-42 empty-day Add: read-only server candidates for one date/slot.
  Future<AddCandidatesResult> addCandidates({
    required String tripId,
    required String targetDate,
    required String targetSlot,
  }) async {
    final data = await _api.get(
      '/trip/$tripId/add_candidates',
      query: {'target_date': targetDate, 'target_slot': targetSlot},
    );
    return AddCandidatesResult.fromJson(Map<String, dynamic>.from(data as Map));
  }
}

/// User status and tier info.
class UserRepository {
  final ApiClient _api;
  UserRepository(this._api);

  Future<UserStatus> status() async => UserStatus.fromJson(
        await _api.get('/user/status') as Map<String, dynamic>,
      );
}

/// Payment operations (scaffolded — activates when Stripe/RC keys are set).
class PaymentRepository {
  final ApiClient _api;
  PaymentRepository(this._api);

  /// Backend returns {"plans": [...]}, not a bare list.
  Future<List<Map<String, dynamic>>> getPlans() async {
    final data = await _api.get('/payment/plans');
    return ((data as Map)['plans'] as List).cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> getStatus() async =>
      await _api.get('/payment/status') as Map<String, dynamic>;

  /// Backend expects `plan_id` ("pro_monthly" | "pro_yearly"); it resolves the
  /// Stripe price id server-side.
  Future<String> createCheckout({required String planId}) async {
    final data = await _api.post('/payment/checkout', body: {'plan_id': planId});
    return data['checkout_url'] as String;
  }
}
