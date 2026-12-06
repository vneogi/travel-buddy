// SPEC-24: Sign Out is hidden until accounts exist (SO1 to SO3).
// Owner decision 2026-12-06; see docs/briefs/GENIE_HIDE_SIGN_OUT.md.
// The sign-out controller and its tests stay; only the button is hidden.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:travel_buddy/core/providers.dart';
import 'package:travel_buddy/data/models.dart';
import 'package:travel_buddy/features/profile/profile_screen.dart';

Future<void> _pumpProfile(WidgetTester tester) async {
  // Same surface as the existing profile test, to avoid the known overflow.
  tester.view.physicalSize = const Size(800, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        userStatusProvider.overrideWith(
          (ref) async => const UserStatus(
            userId: 'user-so',
            tier: 'free',
            used: 0,
            remaining: 3,
            max: 3,
          ),
        ),
        deviceIdProvider.overrideWith((ref) => 'device-so'),
      ],
      child: const MaterialApp(home: ProfileScreen()),
    ),
  );
  await tester.pump();
}

void main() {
  test('SO1 kShowSignOut is false', () {
    expect(kShowSignOut, isFalse);
  });

  testWidgets('SO2 the Sign Out button is not shown on Profile', (tester) async {
    await _pumpProfile(tester);
    expect(find.byKey(const Key('profile_sign_out')), findsNothing);
    expect(find.text('Sign Out'), findsNothing);
  });

  testWidgets('SO3 Sync Status and Upgrade still render on Profile', (tester) async {
    await _pumpProfile(tester);
    expect(find.text('Sync Status'), findsOneWidget);
    expect(find.text('Upgrade to Pro'), findsOneWidget);
    expect(find.byType(ElevatedButton), findsOneWidget);
  });
}
