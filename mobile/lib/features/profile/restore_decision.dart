import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/providers.dart';

/// SPEC-24 restore: true only when the phone is KNOWN to hold no trips.
///
/// [cachedHomeListJson] is the cached Home trip list for the current identity
/// (null: never loaded, so unknown). [hasCachedTripRows] says whether any
/// cache_trip row exists (null: unknown). Known-empty means the cached list
/// exists, has no trips and no featured trip, and there are no cached trip
/// rows. Anything else, or anything unreadable, means "has trips", so the
/// existing link path runs.
bool phoneHasNoTrips({
  required String? cachedHomeListJson,
  required bool? hasCachedTripRows,
}) {
  if (cachedHomeListJson == null || hasCachedTripRows == null) return false; // R17b sabotage
  Object? decoded;
  try {
    decoded = jsonDecode(cachedHomeListJson);
  } catch (_) {
    return false;
  }
  if (decoded is! Map) return false;
  final trips = decoded['trips'];
  return trips is List && trips.isEmpty && decoded['featured_trip'] == null;
}

/// Reads the two local inputs (no network call) and decides. Any error while
/// reading counts as unknown, which keeps the link path.
Future<bool> readPhoneHasNoTrips(Ref ref) async {
  try {
    final database = ref.read(offlineDatabaseProvider);
    final scope = ref.read(identityCacheScopeProvider);
    final cached = await database.getCachedTripList(scope);
    final rows = await database.hasCachedTripRows();
    return phoneHasNoTrips(cachedHomeListJson: cached?.json, hasCachedTripRows: rows);
  } catch (_) {
    return false;
  }
}
