// SPEC-25 amendment (b): Ask anchor from a stored itinerary stop (NA1 to NA7).
// Written without a local Flutter SDK; CI is the first compile and run.

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'package:travel_buddy/core/api_client.dart';
import 'package:travel_buddy/core/connectivity_helper.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/data/repositories.dart';
import 'package:travel_buddy/features/ask/ask_anchor.dart';
import 'package:travel_buddy/features/ask/trip_optional_ask_screen.dart';
import 'package:travel_buddy/features/chat/ask_entry_bar.dart';
import 'package:travel_buddy/features/home/home_controller.dart';

TripNode _node(String id, DateTime start, {double? lat, double? lng, String kind = 'activity', String? type}) =>
    TripNode(
      nodeId: id,
      venueName: 'Stop $id',
      scheduledStart: start,
      durationMinutes: 60,
      isLocked: kind == 'booking',
      status: NodeStatus.pending,
      vibeTags: const [],
      lat: lat,
      lng: lng,
      geoRegion: 'zanzibar_tanzania',
      nodeKind: kind,
      bookingType: type,
    );

TripNode _hotel(String id, DateTime start, {double? lat = -6.16, double? lng = 39.19}) =>
    _node(id, start, lat: lat, lng: lng, kind: 'booking', type: 'hotel');

// Trip: Dec 10 to Dec 12 (device local).
final _d10 = DateTime(2026, 12, 10);
final _d11 = DateTime(2026, 12, 11);
final _d12 = DateTime(2026, 12, 12);

class _FakeConnectivity extends ConnectivityHelper {
  @override
  Future<bool> checkConnectivity() async => true;
}

class _RecordingApi extends Fake implements ApiClient {
  final bodies = <Map<String, dynamic>>[];

  @override
  Future<dynamic> post(String path, {Object? body}) async {
    bodies.add((body as Map).cast<String, dynamic>());
    return {
      'ask_response': {
        'answer': 'ok',
        'tier': 'hedge',
        'path': 'grounded_deterministic',
        'intent': 'nearby_option',
        'source_ids': <String>[],
        'source_class': 'curated_catalog',
        'from_cache': false,
        'fallback_reason': '',
      },
    };
  }
}

void main() {
  test('NA1 during the trip the anchor is the last started stop with coordinates', () {
    final nodes = [
      _hotel('h', _d10.add(const Duration(hours: 14))),
      _node('a', _d11.add(const Duration(hours: 9)), lat: -6.10, lng: 39.10),
      _node('b', _d11.add(const Duration(hours: 13, minutes: 30)), lat: -6.20, lng: 39.20),
      _node('c', _d11.add(const Duration(hours: 18)), lat: -6.30, lng: 39.30),
      _node('z', _d12.add(const Duration(hours: 9)), lat: -6.40, lng: 39.40),
    ];
    final anchor = askAnchorFor(nodes, _d11.add(const Duration(hours: 15)));
    expect(anchor, isNotNull);
    expect(anchor!.label, 'Stop b (your 1:30 PM stop)');
    expect(anchor.lat, -6.20);
    expect(anchor.lng, 39.20);
    final morning = askAnchorFor(nodes, _d11.add(const Duration(hours: 9, minutes: 5)));
    expect(morning!.label, 'Stop a (your 9:00 AM stop)');
  });

  test('NA2 a started stop without coordinates is skipped for the previous one that has them', () {
    final nodes = [
      _node('a', _d11.add(const Duration(hours: 9)), lat: -6.10, lng: 39.10),
      _node('b', _d11.add(const Duration(hours: 13))),
      _node('z', _d12.add(const Duration(hours: 9)), lat: -6.40, lng: 39.40),
    ];
    final anchor = askAnchorFor(nodes, _d11.add(const Duration(hours: 15)));
    expect(anchor!.label, 'Stop a (your 9:00 AM stop)');
    expect(anchor.lat, -6.10);
  });

  test('NA3 during the trip with no started stop today the anchor is the latest hotel on or before today', () {
    final nodes = [
      _hotel('h1', _d10.add(const Duration(hours: 14)), lat: -6.11, lng: 39.11),
      _hotel('h2', _d11.add(const Duration(hours: 14)), lat: -6.22, lng: 39.22),
      _hotel('h3', _d12.add(const Duration(hours: 14)), lat: -6.33, lng: 39.33),
      _node('a', _d11.add(const Duration(hours: 18)), lat: -6.10, lng: 39.10),
    ];
    // h2 checks in later today but is dated today, so it is the latest on or before today.
    final anchor = askAnchorFor(nodes, _d11.add(const Duration(hours: 8)));
    expect(anchor!.label, 'Stop h2 (your hotel)');
    expect(anchor.lat, -6.22);
    final lastDay = askAnchorFor(nodes, DateTime(2026, 12, 12, 8));
    expect(lastDay!.label, 'Stop h3 (your hotel)');
  });

  test('NA4 before the trip the anchor is the first hotel with coordinates', () {
    final nodes = [
      _hotel('hx', _d10.add(const Duration(hours: 12)), lat: null, lng: null),
      _node('a', _d10.add(const Duration(hours: 9)), lat: -6.10, lng: 39.10),
      _hotel('h1', _d10.add(const Duration(hours: 14)), lat: -6.11, lng: 39.11),
      _hotel('h2', _d12.add(const Duration(hours: 14)), lat: -6.22, lng: 39.22),
    ];
    final anchor = askAnchorFor(nodes, DateTime(2026, 12, 1, 10));
    expect(anchor!.label, 'Stop h1 (your hotel)');
    expect(anchor.lat, -6.11);
  });

  test('NA5 after the trip, or with no node with coordinates, there is no anchor', () {
    final withCoords = [
      _hotel('h', _d10.add(const Duration(hours: 14))),
      _node('a', _d11.add(const Duration(hours: 9)), lat: -6.10, lng: 39.10),
    ];
    expect(askAnchorFor(withCoords, DateTime(2026, 12, 20, 10)), isNull);
    final noCoords = [
      _hotel('h', _d10.add(const Duration(hours: 14)), lat: null, lng: null),
      _node('a', _d11.add(const Duration(hours: 9))),
    ];
    expect(askAnchorFor(noCoords, _d11.add(const Duration(hours: 15))), isNull);
    expect(askAnchorFor(noCoords, DateTime(2026, 12, 1)), isNull);
    expect(askAnchorFor(const [], _d11), isNull);
  });

  test('NA6 the repository sends near only when given and never sends trip_id', () async {
    final api = _RecordingApi();
    final repo = TripRepository(api);
    await repo.askWithoutTrip(question: 'best restaurant', geoRegion: 'zanzibar_tanzania');
    const anchor = AskAnchor(label: 'Stop a (your 9:00 AM stop)', lat: -6.1, lng: 39.1);
    await repo.askWithoutTrip(question: 'best restaurant', geoRegion: 'zanzibar_tanzania', near: anchor.toJson());
    expect(api.bodies[0].containsKey('near'), isFalse);
    expect(api.bodies[1]['near'], {'label': 'Stop a (your 9:00 AM stop)', 'lat': -6.1, 'lng': 39.1});
    for (final body in api.bodies) {
      expect(body.containsKey('trip_id'), isFalse);
    }
  });

  group('NA7 the Ask screen reads the phone cache for the anchor', () {
    Future<_RecordingApi> pumpAndAsk(WidgetTester tester, CachedTripReader reader) async {
      tester.view.physicalSize = const Size(1080, 2400);
      tester.view.devicePixelRatio = 3.0;
      addTearDown(tester.view.reset);
      final api = _RecordingApi();
      final snapshot = HomeSnapshot(
        supportedRegions: const ['vientiane_laos', 'zanzibar_tanzania'],
        trips: [
          TripSummary(
            tripId: 't1',
            geoRegion: 'zanzibar_tanzania',
            nodeCount: 1,
            bookingCount: 0,
            updatedAt: DateTime.utc(2026, 11, 20),
          ),
        ],
      );
      final router = GoRouter(initialLocation: '/ask', routes: [
        GoRoute(
          path: '/ask',
          builder: (_, __) => TripOptionalAskScreen(
            connectivityOverride: _FakeConnectivity(),
            readCachedTrip: reader,
          ),
        ),
      ]);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          homeSnapshotProvider.overrideWith((ref) async => snapshot),
          tripRepoProvider.overrideWithValue(TripRepository(api)),
        ],
        child: MaterialApp.router(routerConfig: router),
      ));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.descendant(of: find.byType(AskEntryBar), matching: find.byType(TextField)),
        'best restaurant',
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Send'));
      await tester.pumpAndSettle();
      return api;
    }

    testWidgets('no cached trip: no near key, no error', (tester) async {
      final api = await pumpAndAsk(tester, (_) async => null);
      expect(api.bodies, hasLength(1));
      expect(api.bodies.single.containsKey('near'), isFalse);
      expect(find.byKey(const Key('ask_error')), findsNothing);
    });

    testWidgets('cached trip with a qualifying stop: near is sent', (tester) async {
      final now = DateTime.now();
      final start = DateTime(now.year, now.month, now.day);
      final state = TripState(
        tripId: 't1',
        userId: 'u1',
        geoRegion: 'zanzibar_tanzania',
        nodes: [_node('a', start, lat: -6.16, lng: 39.19)],
      );
      final api = await pumpAndAsk(tester, (id) async => id == 't1' ? jsonEncode(state.toJson()) : null);
      expect(api.bodies, hasLength(1));
      expect(api.bodies.single['near'], {
        'label': 'Stop a (your 12:00 AM stop)',
        'lat': -6.16,
        'lng': 39.19,
      });
      expect(api.bodies.single.containsKey('trip_id'), isFalse);
    });
  });
}
