import 'dart:convert';

import '../../data/models.dart';
import '../../render/fact_envelope.dart';

/// SPEC-12 Decision 4: ordered language preference per region.
/// Mirrors REGION_LANGUAGES in scripts/load_venues.py; a Python test keeps them in step.
List<String> languagePriority(String? geoRegion) {
  final region = (geoRegion ?? '').toLowerCase();
  if (region.contains('laos')) return const ['lo', 'th', 'en'];
  if (region.contains('dubai')) return const ['ar', 'en'];
  if (region.contains('tanzania')) return const ['sw', 'en'];
  return const ['en'];
}

/// Walks the region language priority list and returns the first
/// matching entry from [localizedMap] where value is non-empty.
MapEntry<String, Map<String, dynamic>>? resolvePreferredLocalEntry({
  required Map<String, dynamic>? localizedMap,
  required String? geoRegion,
}) {
  if (localizedMap == null || localizedMap.isEmpty) return null;
  final priority = languagePriority(geoRegion);
  for (final lang in priority) {
    final entry = localizedMap[lang];
    if (entry is Map<String, dynamic>) {
      final value = entry['value'];
      if (value is String && value.isNotEmpty) {
        return MapEntry(lang, entry);
      }
    }
  }
  return null;
}

/// SPEC-12 Decision 3 + SPEC-22: provenance to FactTier.
FactTier tierForNameSource(String source) {
  switch (source) {
    case 'wikidata':
    case 'osm':
    case 'official':
    case 'manual':
    case 'field_verified':
      return FactTier.assert_;
    case 'generated':
      return FactTier.ask;
    default:
      return FactTier.refuse;
  }
}

/// Offline map hand-off. `geo:` opens the device map app on Android without a
/// Google dependency; coordinates stay on the card as the last-resort fallback.
///
/// When [label] is provided the venue name is appended to the query so the
/// map app can show a meaningful pin title.  Coordinates are always present
/// so the pin resolves even when the label is not in any geocoding index.
///
/// NOTE: Ban Anou Night Market coordinates are from seed data and have not
/// been field-verified.  Coordinate accuracy for all Laos venues is
/// recorded as **unverified** until the owner confirms on-site.
Uri? buildMapsUri(double? lat, double? lng, {String? label}) {
  if (lat == null || lng == null) return null;
  final encodedLabel = label != null ? Uri.encodeComponent(label) : null;
  final query = encodedLabel != null
      ? '$lat,$lng($encodedLabel)'
      : '$lat,$lng';
  return Uri.parse('geo:$lat,$lng?q=$query');
}

/// Browser fallback for desktop platforms without a `geo:` URI handler.
Uri? buildMapsFallbackUri(double? lat, double? lng) {
  if (lat == null || lng == null) return null;
  return Uri(
    scheme: 'https',
    host: 'www.openstreetmap.org',
    path: '/',
    queryParameters: {'mlat': '$lat', 'mlon': '$lng'},
    fragment: 'map=17/$lat/$lng',
  );
}

/// Data class for offline driver card rendering from SQLite cache_place.
/// SPEC-12 amendment 2026-11-29: travel bookings (no Driver card).
bool isTravelBookingType(String? type) =>
    type == 'flight' || type == 'train' || type == 'ferry';

class PlaceDriverCardData {
  final String placeRef;
  final String venueName;
  final Map<String, dynamic>? namesLocal;
  final String? nearestLandmark;
  final Map<String, dynamic>? landmarksLocal;
  final double? lat;
  final double? lng;
  final String? microLocation;
  final String? geoRegion;
  /// Booking type when the card is for a booking node; null for places and
  /// for cache entries saved before 2026-11-29.
  final String? bookingType;

  const PlaceDriverCardData({
    required this.placeRef,
    required this.venueName,
    this.namesLocal,
    this.nearestLandmark,
    this.landmarksLocal,
    this.lat,
    this.lng,
    this.microLocation,
    this.geoRegion,
    this.bookingType,
  });

  factory PlaceDriverCardData.fromTripNode(TripNode node) {
    return PlaceDriverCardData(
      placeRef: node.venueId ?? node.venueName,
      venueName: node.venueName,
      namesLocal: node.namesLocal,
      nearestLandmark: node.nearestLandmark,
      landmarksLocal: node.landmarksLocal,
      lat: node.lat,
      lng: node.lng,
      microLocation: node.microLocation,
      geoRegion: node.geoRegion,
      bookingType: node.nodeKind == 'booking' ? node.bookingType : null,
    );
  }

  factory PlaceDriverCardData.fromJson(Map<String, dynamic> j) {
    return PlaceDriverCardData(
      placeRef: j['place_ref'] as String,
      venueName: j['venue_name'] as String,
      namesLocal: (j['names_local'] as Map?)?.cast<String, dynamic>(),
      nearestLandmark: j['nearest_landmark'] as String?,
      landmarksLocal: (j['landmarks_local'] as Map?)?.cast<String, dynamic>(),
      lat: (j['lat'] as num?)?.toDouble(),
      lng: (j['lng'] as num?)?.toDouble(),
      microLocation: j['micro_location'] as String?,
      geoRegion: j['geo_region'] as String?,
      bookingType: j['booking_type'] as String?,
    );
  }

  Map<String, dynamic> toJson() => {
        'place_ref': placeRef,
        'venue_name': venueName,
        'names_local': namesLocal,
        'nearest_landmark': nearestLandmark,
        'landmarks_local': landmarksLocal,
        'lat': lat,
        'lng': lng,
        'micro_location': microLocation,
        'geo_region': geoRegion,
        // Only for bookings, so every non-booking card's JSON is unchanged.
        if (bookingType != null) 'booking_type': bookingType,
      };

  String serialize() => jsonEncode(toJson());

  static PlaceDriverCardData deserialize(String data) =>
      PlaceDriverCardData.fromJson(jsonDecode(data) as Map<String, dynamic>);
}
