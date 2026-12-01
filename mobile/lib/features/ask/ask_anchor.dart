// SPEC-25 amendment (b): the itinerary stop an Ask ranking answer is sorted
// from. Pure: uses only coordinates already stored on trip nodes. Never
// geocodes, never copies coordinates between nodes, never uses device
// location. Device local date and time.

import '../../data/models.dart';

/// Server limit for the anchor label (routers/ask_router.py NearAnchor).
const kAskAnchorLabelMax = 80;

class AskAnchor {
  final String label;
  final double lat;
  final double lng;
  const AskAnchor({required this.label, required this.lat, required this.lng});

  /// The request's `near` object.
  Map<String, dynamic> toJson() => {'label': label, 'lat': lat, 'lng': lng};
}

DateTime _day(DateTime d) => DateTime(d.year, d.month, d.day);

String _clock(DateTime t) {
  final h = t.hour % 12 == 0 ? 12 : t.hour % 12;
  final m = t.minute.toString().padLeft(2, '0');
  return '$h:$m ${t.hour < 12 ? 'AM' : 'PM'}';
}

/// "<title> (your ...)" kept within the server's 80-character limit.
String _label(String title, String suffix) {
  final room = kAskAnchorLabelMax - suffix.length;
  final t = title.trim();
  final shown = t.length <= room ? t : '${t.substring(0, room - 3).trimRight()}...';
  return '$shown$suffix';
}

bool _hasCoords(TripNode n) => n.lat != null && n.lng != null;

bool _isHotel(TripNode n) => n.bookingType == 'hotel';

AskAnchor _anchor(TripNode n, String suffix) =>
    AskAnchor(label: _label(n.venueName, suffix), lat: n.lat!, lng: n.lng!);

/// The anchor for [nodes] at [now], or null (no anchor: today's answer).
AskAnchor? askAnchorFor(List<TripNode> nodes, DateTime now) {
  if (nodes.isEmpty) return null;
  final localNow = now.toLocal();
  final today = _day(localNow);
  final byStart = [...nodes]
    ..sort((a, b) => a.scheduledStart.compareTo(b.scheduledStart));
  final first = _day(byStart.first.scheduledStart.toLocal());
  final last = _day(byStart.last.scheduledStart.toLocal());

  if (today.isBefore(first)) {
    // Before the trip: the first hotel of the trip that has coordinates.
    for (final n in byStart) {
      if (_isHotel(n) && _hasCoords(n)) return _anchor(n, ' (your hotel)');
    }
    return null;
  }
  if (today.isAfter(last)) return null; // after the trip

  // During the trip: the last stop today that has started and has coordinates.
  TripNode? started;
  for (final n in byStart) {
    final start = n.scheduledStart.toLocal();
    // R17c sabotage: coordinates check ignored for started stops.
    if (_day(start) == today && !start.isAfter(localNow)) {
      started = n;
    }
  }
  if (started != null) {
    return _anchor(started, ' (your ${_clock(started.scheduledStart.toLocal())} stop)');
  }
  // No started stop today: the most recent hotel on or before today.
  TripNode? hotel;
  for (final n in byStart) {
    if (_isHotel(n) && _hasCoords(n) && !_day(n.scheduledStart.toLocal()).isAfter(today)) {
      hotel = n;
    }
  }
  return hotel == null ? null : _anchor(hotel, ' (your hotel)');
}
