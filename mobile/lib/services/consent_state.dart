// SPEC-43 Gap 7: phone consent state. In memory only, fail closed.
//
// Starts all-denied on every cold start. Filled only from GET /api/v1/consent
// (ConsentRepository.refresh). Never persisted: no local table, no schema
// change. Sign-out clears it. ASCII only.

import 'package:flutter/foundation.dart';

const kPurposeNecessary = 'necessary_operation';

const kOptionalPurposes = <String>{
  'analytics',
  'personalization',
  'location',
  'marketing',
};

/// Signal type to purpose. Mirrors services/consent.py SIGNAL_PURPOSE, the
/// authority. test/spec43_consent_gate_test.dart (DT1) checks it against
/// test/fixtures/consent/signal_purposes.json, which
/// tests/test_spec43_consent_phone_fixture.py (TP1) checks against the server.
const kSignalPurposes = <String, String>{
  'arrival_delta': 'analytics',
  'booking_added': 'necessary_operation',
  'dish_loved': 'personalization',
  'dish_ordered': 'personalization',
  'driver_card_shown': 'necessary_operation',
  'name_confirmed': 'necessary_operation',
  'node_skipped': 'necessary_operation',
  'prompt_dismissed': 'necessary_operation',
  'reroute_accepted': 'personalization',
  'reroute_rejected': 'personalization',
  'session_start': 'necessary_operation',
  'user_loved': 'personalization',
  'visited_confirmed': 'necessary_operation',
};

/// Purpose for [signalType]. Unmapped types are optional analytics (as on the
/// server), so an unknown type is never queued without a grant.
String purposeForSignal(String signalType) => kSignalPurposes[signalType] ?? 'analytics';

@immutable
class PurposeGrant {
  final bool granted;
  final DateTime? expiresAt;
  final String? noticeVersion;

  const PurposeGrant({required this.granted, this.expiresAt, this.noticeVersion});

  static const denied = PurposeGrant(granted: false);
}

DateTime _utcNow() => DateTime.now().toUtc();

class ConsentState {
  ConsentState({DateTime Function()? clock}) : _clock = clock ?? _utcNow;

  final DateTime Function() _clock;
  final Map<String, PurposeGrant> _grants = {};
  String? _noticeVersion;

  /// The server's current notice version, as last refreshed.
  String? get noticeVersion => _noticeVersion;

  PurposeGrant grantFor(String purpose) => _grants[purpose] ?? PurposeGrant.denied;

  /// True only for an optional purpose that is granted, not expired, and
  /// granted under the notice version this phone holds.
  bool allows(String purpose) {
    if (purpose == kPurposeNecessary) return true;
    if (!kOptionalPurposes.contains(purpose)) return false;
    final grant = grantFor(purpose);
    final expiresAt = grant.expiresAt;
    final current = _noticeVersion;
    if (!grant.granted || expiresAt == null || current == null) return false;
    // R17b sabotage: expiresAt is effectively ignored (compared 100 years back).
    if (!expiresAt.isAfter(_clock().subtract(const Duration(days: 36500)))) return false;
    return grant.noticeVersion == current;
  }

  bool allowsSignal(String signalType) => allows(purposeForSignal(signalType));

  void setNoticeVersion(String? version) => _noticeVersion = version;

  void setGrant(String purpose, PurposeGrant grant) {
    if (kOptionalPurposes.contains(purpose)) _grants[purpose] = grant;
  }

  void clearPurpose(String purpose) => _grants.remove(purpose);

  void clearAll() {
    _grants.clear();
    _noticeVersion = null;
  }

  /// Apply a GET /api/v1/consent body. A malformed body changes nothing and
  /// returns false, so a bad response can never grant anything.
  bool applyServer(Object? body) {
    if (body is! Map) return false;
    final version = body['notice_version'];
    final purposes = body['purposes'];
    if (version is! String || version.isEmpty || purposes is! Map) return false;
    final next = <String, PurposeGrant>{};
    for (final purpose in kOptionalPurposes) {
      final entry = purposes[purpose];
      if (entry == null) continue;
      if (entry is! Map) return false;
      final granted = entry['granted'];
      final expires = entry['expires_at'];
      final current = entry['notice_version_current'];
      if (granted is! bool || current is! bool) return false;
      if (expires != null && expires is! String) return false;
      DateTime? expiresAt;
      if (expires is String) {
        expiresAt = DateTime.tryParse(expires)?.toUtc();
        if (expiresAt == null) return false;
      }
      next[purpose] = PurposeGrant(
        granted: granted,
        expiresAt: expiresAt,
        noticeVersion: current ? version : null,
      );
    }
    _grants
      ..clear()
      ..addAll(next);
    _noticeVersion = version;
    return true;
  }
}
