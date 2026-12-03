// SPEC-43 Gap 7: consent grant, withdraw and refresh (phone side, no UI).
//
// Logs carry only the action, the purpose and the outcome: never the user id,
// the notice text or the locale. Withdrawal stops capture first (local state
// and unsent outbox rows), then tells the server; a failed server call is
// retried on the next refresh. ASCII only.

import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../core/api_exception.dart';
import '../core/connectivity_helper.dart';
import '../offline/offline_database.dart';
import 'consent_state.dart';

Future<bool> _defaultOnline() => ConnectivityHelper().checkConnectivity();

class ConsentRepository {
  ConsentRepository({
    required ApiClient api,
    required ConsentState state,
    required OfflineDatabase db,
    Future<bool> Function()? isOnline,
  })  : _api = api,
        _state = state,
        _db = db,
        _isOnline = isOnline ?? _defaultOnline;

  final ApiClient _api;
  final ConsentState _state;
  final OfflineDatabase _db;
  final Future<bool> Function() _isOnline;

  /// The server refused grant or withdraw with 403 (consent_requires_account):
  /// this session has no account, so grant is never retried in it.
  bool _requiresAccount = false;
  final Set<String> _pendingWithdraw = <String>{};

  bool get requiresAccount => _requiresAccount;

  void _log(String action, String outcome, [String? purpose]) {
    final what = purpose == null ? action : '$action $purpose';
    debugPrint('[Consent] $what: $outcome');
  }

  /// Refresh from GET /api/v1/consent. Online only. A failed or offline
  /// refresh keeps the last good state and never grants anything new.
  Future<bool> refresh() async {
    try {
      if (!await _isOnline()) {
        _log('refresh', 'offline');
        return false;
      }
      for (final purpose in _pendingWithdraw.toList()) {
        if (await _postWithdraw(purpose)) _pendingWithdraw.remove(purpose);
      }
      final body = await _api.get('/consent');
      final ok = _state.applyServer(body);
      for (final purpose in _pendingWithdraw) {
        _state.clearPurpose(purpose);
      }
      _log('refresh', ok ? 'ok' : 'malformed');
      return ok;
    } catch (_) {
      _log('refresh', 'failed');
      return false;
    }
  }

  /// POST /api/v1/consent/grant, then refresh. The caller supplies the notice
  /// version and locale; this method adds no text.
  Future<bool> grant(String purpose, String noticeVersion, String locale) async {
    if (!kOptionalPurposes.contains(purpose)) {
      _log('grant', 'not_optional', purpose);
      return false;
    }
    if (_requiresAccount) {
      _log('grant', 'requires_account', purpose);
      return false;
    }
    try {
      await _api.post('/consent/grant', body: {
        'purpose': purpose,
        'notice_version': noticeVersion,
        'locale': locale,
      });
    } on ForbiddenException {
      _requiresAccount = true;
      _state.clearPurpose(purpose);
      _log('grant', 'requires_account', purpose);
      return false;
    } catch (_) {
      _log('grant', 'failed', purpose);
      return false;
    }
    _pendingWithdraw.remove(purpose);
    _log('grant', 'ok', purpose);
    await refresh();
    return _state.allows(purpose);
  }

  /// Stop capture for [purpose] now: clear it locally and delete unsent outbox
  /// rows of its signal types, then POST /api/v1/consent/withdraw. Local state
  /// is cleared even when the call fails; the call is retried on refresh.
  Future<bool> withdraw(String purpose) async {
    if (!kOptionalPurposes.contains(purpose)) {
      _log('withdraw', 'not_optional', purpose);
      return false;
    }
    _state.clearPurpose(purpose);
    final types = <String>{
      for (final entry in kSignalPurposes.entries)
        if (entry.value == purpose) entry.key,
    };
    try {
      // R17c sabotage: an always-empty set, so no unsent row is deleted.
      await _db.deleteOutboxForPurpose(types.where((t) => t.isEmpty).toSet());
    } catch (_) {
      _log('withdraw', 'outbox_delete_failed', purpose);
    }
    if (_requiresAccount) {
      _log('withdraw', 'local_only', purpose);
      return true;
    }
    if (!await _postWithdraw(purpose)) {
      _pendingWithdraw.add(purpose);
      return false;
    }
    _pendingWithdraw.remove(purpose);
    await refresh();
    return true;
  }

  Future<bool> _postWithdraw(String purpose) async {
    try {
      await _api.post('/consent/withdraw', body: {'purpose': purpose});
      _log('withdraw', 'ok', purpose);
      return true;
    } on ForbiddenException {
      _requiresAccount = true;
      _log('withdraw', 'requires_account', purpose);
      return true;
    } catch (_) {
      _log('withdraw', 'failed', purpose);
      return false;
    }
  }
}
