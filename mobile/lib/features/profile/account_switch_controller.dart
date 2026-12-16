import 'dart:async';

import 'package:flutter/foundation.dart' show debugPrint, visibleForTesting;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../../core/google_link.dart';
import '../../core/providers.dart';
import '../../routing/trip_route_auth.dart';
import 'sign_out_controller.dart';

/// The current auth user id, read only when needed and never logged.
/// Tests override this.
final currentAuthUserIdProvider = Provider<String? Function()>((ref) {
  final auth = ref.watch(supabaseAuthClientProvider);
  return () => auth?.currentUser?.id;
});

/// Clock for the restore callback window. Tests override this.
final accountSwitchClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

enum AccountSwitchOutcome { switched, failed }

/// One notice. A new instance per outcome, so the UI shows each once.
class AccountSwitchNotice {
  final AccountSwitchOutcome outcome;
  AccountSwitchNotice(this.outcome);
}

/// SPEC-24 restore (fresh install): after restoreWithGoogle opened the
/// browser, waits up to [kLinkCallbackWindow] for a signedIn with a DIFFERENT
/// user id and then runs the switch lifecycle (shape of SignOutController):
/// 1. halt sync; 2. clear consent; 3. delete every local row, including the
/// whole outbox, and clear ownedTripCatalog; 4. invalidate the identity-scoped
/// providers; 5. reset the auth halt and restart sync; 6. the Home trip list
/// refetches for the new account (homeSnapshotProvider is invalidated once,
/// by the shared helper in step 4). Ignores tokenRefreshed, initialSession, userUpdated and every
/// other event, a signedIn with the same user id, anything outside the window
/// and anything when no restore was started. Never signs out and never mints
/// an anonymous user. The previous user id is held in memory only, only
/// during the window. Logs only error types.
class AccountSwitchController extends StateNotifier<AccountSwitchNotice?> {
  final Ref _ref;
  final DateTime Function() _clock;
  StreamSubscription<AuthState>? _sub;
  DateTime? _deadline;
  String? _previousUserId;
  Future<void>? _running;

  AccountSwitchController(this._ref, {DateTime Function()? clock})
      : _clock = clock ?? DateTime.now,
        super(null) {
    _sub = _ref.read(authStateStreamProvider)?.listen(
          _onEvent,
          onError: (Object _, StackTrace __) => _onError(),
        );
  }

  /// Call only when restoreWithGoogle returned ok (the browser opened).
  /// Expiry is checked when an event arrives; no timer is left running.
  void restoreStarted() {
    _previousUserId = _ref.read(currentAuthUserIdProvider)();
    _deadline = _clock().add(kLinkCallbackWindow);
  }

  bool get _inWindow {
    final deadline = _deadline;
    return deadline != null && _clock().isBefore(deadline);
  }

  void _endWindow() {
    _deadline = null;
    _previousUserId = null;
  }

  void _onEvent(AuthState data) {
    if (data.event != AuthChangeEvent.signedIn) return;
    if (_deadline == null) {
      // R17e sabotage: the window is not checked.
      _endWindow();
      return;
    }
    final current = _ref.read(currentAuthUserIdProvider)();
    if (current == null || current == _previousUserId) return;
    _endWindow();
    _running = _switchAccount();
  }

  void _onError() {
    if (!_inWindow) {
      _endWindow();
      return;
    }
    _endWindow();
    if (mounted) state = AccountSwitchNotice(AccountSwitchOutcome.failed);
  }

  Future<void> _switchAccount() async {
    final sync = _ref.read(syncEngineProvider);
    final db = _ref.read(offlineDatabaseProvider);
    sync.haltForAuthChange();
    // SPEC-43 Gap 7: the prior identity's consent never carries over.
    _ref.read(consentStateProvider).clearAll();
    try {
      await db.deleteAllLocalRows();
      // SPEC-43 Gap 12: the prior identity's owned trips are not ours.
      ownedTripCatalog.clear();
      invalidateIdentityScopedProviders(_ref);
      sync.resetAuthHalted();
      await sync.start();
      if (mounted) state = AccountSwitchNotice(AccountSwitchOutcome.switched);
    } catch (e) {
      // Sync stays halted, so nothing of the prior identity can upload.
      debugPrint('Account switch failed: ${e.runtimeType}');
    }
  }

  /// Completes when a started switch lifecycle has finished.
  @visibleForTesting
  Future<void> get idle => _running ?? Future<void>.value();

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }
}

final accountSwitchProvider =
    StateNotifierProvider<AccountSwitchController, AccountSwitchNotice?>((ref) {
  return AccountSwitchController(ref, clock: ref.read(accountSwitchClockProvider));
});
