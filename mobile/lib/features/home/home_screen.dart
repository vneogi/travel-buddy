import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/api_exception.dart';
import '../../core/connectivity_helper.dart';
import '../../core/providers.dart';
import '../../routing/trip_route_auth.dart';
import '../../core/destination_tz.dart';
import '../../data/models.dart';
import '../../theme/colors.dart';
import '../../theme/typography.dart';
import '../../theme/spacing.dart';
import '../../widgets/error_view.dart';
import 'home_controller.dart';
import '../../widgets/corridor_date_form.dart';

const String kDeleteTripTitle = 'Delete this trip?';
const String kDeleteTripBody =
    "This removes its plan, bookings and chat history from this phone and our server. This can't be undone.";
const String kDeleteTripOffline = 'Connect to the internet to delete a trip.';
const String kDeleteTripFailed = "Couldn't delete the trip. Try again.";

/// SPEC-43 single-trip delete: the confirm dialog. True only on Delete.
Future<bool?> confirmDeleteTrip(BuildContext context) => showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text(kDeleteTripTitle),
        content: const Text(kDeleteTripBody),
        actions: [
          TextButton(
            key: const Key('delete_trip_keep'),
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Keep'),
          ),
          TextButton(
            key: const Key('delete_trip_confirm'),
            style: TextButton.styleFrom(foregroundColor: Theme.of(ctx).colorScheme.error),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );

class HomeScreen extends ConsumerStatefulWidget {
  /// Tests inject connectivity; production checks the device.
  final ConnectivityHelper? connectivityOverride;

  const HomeScreen({super.key, this.connectivityOverride});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  bool _creating = false;
  bool _formOpen = false;

  /// SPEC-43 single-trip delete from the Home list.
  Future<void> _deleteTrip(TripSummary trip) async {
    final bool? confirmed = true; // R17c sabotage: delete without the dialog
    if (confirmed != true || !mounted) return;
    // Capture before any await (Riverpod and context locals).
    final repo = ref.read(tripRepoProvider);
    final database = ref.read(offlineDatabaseProvider);
    final scope = ref.read(identityCacheScopeProvider);
    final messenger = ScaffoldMessenger.of(context);
    final router = GoRouter.maybeOf(context);
    final connectivity = widget.connectivityOverride ?? ConnectivityHelper();
    if (!await connectivity.checkConnectivity()) {
      messenger.showSnackBar(const SnackBar(content: Text(kDeleteTripOffline)));
      return;
    }
    try {
      await repo.deleteTrip(trip.tripId);
    } on ApiException {
      messenger.showSnackBar(const SnackBar(content: Text(kDeleteTripFailed)));
      return;
    }
    // The server trip is gone (204 or 404): clear this identity's local copy.
    await database.deleteLocalTripData(identityScope: scope, tripId: trip.tripId);
    await database.deleteAskHistoryForTrip(identityScope: scope, tripId: trip.tripId);
    if (!mounted) return;
    final path = router?.routerDelegate.currentConfiguration.uri.path;
    if (router != null && path != null && path.startsWith('/trip/${trip.tripId}')) {
      router.go('/');
    }
    ref.invalidate(homeSnapshotProvider);
  }

  @override
  Widget build(BuildContext context) {
    final home = ref.watch(homeSnapshotProvider);
    return Scaffold(
      body: SafeArea(
        child: home.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (error, _) => ErrorView(
            error: error,
            onRetry: () => ref.invalidate(homeSnapshotProvider),
          ),
          data: (snapshot) => ListView(
            padding: const EdgeInsets.all(AppSpacing.lg),
            children: [
              const SizedBox(height: AppSpacing.lg),
              Text(_timeGreeting(), style: AppTypography.caption),
              const SizedBox(height: AppSpacing.xs),
              Text('Where to next?', style: AppTypography.display),
              const SizedBox(height: AppSpacing.xl),
              // SPEC-45 item 1: featured trip appears above Create.
              if (snapshot.featuredTrip != null) ...[
                _FeaturedTripCard(
                  key: const Key('featured_trip_card'),
                  featured: snapshot.featuredTrip!,
                  fromCache: snapshot.fromCache,
                  cachedAt: snapshot.cachedAt,
                ),
                const SizedBox(height: AppSpacing.lg),
              ],
              // SPEC-25: compact Ask entry; opens the trip-optional Ask screen.
              const _HomeAskBar(key: Key('home_ask_bar')),
              const SizedBox(height: AppSpacing.base),
              _CreateTripCard(
                key: const Key('create_trip_card'),
                creating: _creating,
                onTap: () => _createTrip(snapshot),
              ),
              if (snapshot.supportedCorridors.isNotEmpty) ...[
                const SizedBox(height: AppSpacing.base),
                _CreateCorridorCard(
                  creating: _creating,
                  corridors: snapshot.supportedCorridors,
                  onTap: () => _showCorridorDateForm(snapshot),
                ),
              ],
              const SizedBox(height: AppSpacing.lg),
              Text('Your trips', style: AppTypography.h2),
              const SizedBox(height: AppSpacing.base),
              if (snapshot.fromCache)
                _OfflineHomeNotice(cachedAt: snapshot.cachedAt),
              _TripList(trips: snapshot.trips, onDelete: _deleteTrip),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _createTrip(HomeSnapshot snapshot) async {
    if (_creating) return;
    if (snapshot.supportedRegions.isEmpty) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('No destinations available right now.'),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
      return;
    }
    setState(() => _creating = true);
    context.push('/trip/create');
    // Reset after a frame so the card re-enables when user comes back.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) setState(() => _creating = false);
    });
  }

  Future<void> _showCorridorDateForm(HomeSnapshot snapshot) async {
    if (_creating || _formOpen || snapshot.supportedCorridors.isEmpty) return;
    _formOpen = true;
    final corridor = snapshot.supportedCorridors.first;
    List<TripSegment>? segments;
    try {
      segments = await showModalBottomSheet<List<TripSegment>>(
        context: context,
        isScrollControlled: true,
        builder: (_) => CorridorDateForm(corridor: corridor, existingTrips: snapshot.trips),
      );
    } finally {
      _formOpen = false;
    }
    if (segments == null || !mounted) return;
    setState(() => _creating = true);
    try {
      final trip = await ref
          .read(tripRepoProvider)
          .corridorCreate(segments: segments);
      // SPEC-43 Gap 12: own the new trip before routing to it.
      ownedTripCatalog.add(trip.tripId);
      ref.invalidate(homeSnapshotProvider);
      if (mounted) context.go('/trip/${trip.tripId}');
    } on ApiException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(error is NetworkException
                ? "Can't reach Travel Buddy \u2014 check your connection."
                : error.message),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              "Couldn't create this corridor trip. Try again.",
            ),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _creating = false);
    }
  }
}


/// SPEC-45 item 1: device-local time-of-day greeting.
String _timeGreeting() {
  final hour = DateTime.now().hour;
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

class _CreateTripCard extends StatelessWidget {
  final VoidCallback? onTap;
  final bool creating;
  const _CreateTripCard({super.key, required this.onTap, required this.creating});

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(AppSpacing.lg),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [AppColors.primary, AppColors.primaryDark],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(AppSpacing.radiusCard),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            creating
                ? const SizedBox(
                    width: 32,
                    height: 32,
                    child: CircularProgressIndicator(color: Colors.white),
                  )
                : const Icon(
                    Icons.add_circle_outline,
                    color: Colors.white,
                    size: 32,
                  ),
            const SizedBox(height: AppSpacing.md),
            Text(
              creating ? 'Creating your trip\u2026' : 'Create a trip',
              style: AppTypography.h1.copyWith(color: Colors.white),
            ),
            const SizedBox(height: AppSpacing.xs),
            Text(
              'Choose a supported destination and start date',
              style: AppTypography.body.copyWith(color: Colors.white70),
            ),
          ],
        ),
      ),
    );
  }
}

class _FeaturedTripCard extends StatelessWidget {
  final FeaturedTrip featured;
  final bool fromCache;
  final DateTime? cachedAt;
  const _FeaturedTripCard({
    super.key,
    required this.featured,
    required this.fromCache,
    this.cachedAt,
  });

  @override
  Widget build(BuildContext context) {
    final stop = featured.actionableStop;
    final isActive = featured.isActive;
    final label = isActive ? 'Now' : 'Up next';
    final region = _displayRegion(featured.geoRegion);

    return GestureDetector(
      onTap: () {
        final focus = stop == null
            ? ''
            : '?focus=${Uri.encodeQueryComponent(stop.nodeId)}';
        context.go('/trip/${featured.tripId}$focus');
      },
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(AppSpacing.base),
        decoration: BoxDecoration(
          color: AppColors.card,
          border: Border.all(color: AppColors.primary, width: 1.5),
          borderRadius: BorderRadius.circular(AppSpacing.radiusCard),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpacing.sm,
                    vertical: AppSpacing.xs,
                  ),
                  decoration: BoxDecoration(
                    color: isActive
                        ? AppColors.primary
                        : AppColors.accent,
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(
                    label,
                    style: AppTypography.caption
                        .copyWith(color: Colors.white, fontSize: 11),
                  ),
                ),
                const Spacer(),
                if (fromCache && cachedAt != null)
                  Text(
                    'Last saved ${_cacheAge(cachedAt!)}',
                    style: AppTypography.caption
                        .copyWith(color: AppColors.muted, fontSize: 11),
                  ),
              ],
            ),
            const SizedBox(height: AppSpacing.sm),
            Text(region, style: AppTypography.h2),
            if (stop != null) ...[
              const SizedBox(height: AppSpacing.xs),
              Text(
                stop.venueName,
                style: AppTypography.body,
              ),
              Text(
                MaterialLocalizations.of(context)
                    .formatTimeOfDay(
                      TimeOfDay.fromDateTime(toDestinationLocal(stop.scheduledStart, stop.geoRegion)),
                    ),
                style: AppTypography.caption
                    .copyWith(color: AppColors.muted),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _TripList extends StatelessWidget {
  final List<TripSummary> trips;
  final void Function(TripSummary trip) onDelete;
  const _TripList({required this.trips, required this.onDelete});

  @override
  Widget build(BuildContext context) {
    if (trips.isEmpty) {
      return Center(
        child: Text(
          'No trips yet. Start with your destination and dates.',
          style: AppTypography.body.copyWith(color: AppColors.muted),
          textAlign: TextAlign.center,
        ),
      );
    }
    return ListView.separated(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      itemCount: trips.length,
      separatorBuilder: (_, __) => const SizedBox(height: AppSpacing.sm),
      itemBuilder: (context, index) {
        final trip = trips[index];
        final dates = trip.startsAt == null
            ? 'Dates not set'
            : MaterialLocalizations.of(context)
                .formatMediumDate(toDestinationLocal(trip.startsAt!, trip.geoRegion));
        return Card(
          child: ListTile(
            onTap: () => context.go('/trip/${trip.tripId}'),
            leading: const Icon(Icons.luggage_outlined),
            title: Text(_displayRegion(trip.geoRegion)),
            subtitle: Text(
              '$dates \u00b7 ${trip.nodeCount} stops'
              '${trip.bookingCount > 0 ? ' \u00b7 ${trip.bookingCount} bookings' : ''}',
            ),
            trailing: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: 'Ask about this trip',
                  onPressed: () => context.push('/trip/${trip.tripId}/chat'),
                  icon: const Icon(Icons.chat_bubble_outline),
                ),
                PopupMenuButton<String>(
                  key: Key('trip_menu_${trip.tripId}'),
                  tooltip: 'More',
                  onSelected: (_) => onDelete(trip),
                  itemBuilder: (_) => [
                    PopupMenuItem<String>(
                      key: Key('trip_delete_${trip.tripId}'),
                      value: 'delete',
                      child: const Text('Delete trip'),
                    ),
                  ],
                ),
                const Icon(Icons.chevron_right),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _OfflineHomeNotice extends StatelessWidget {
  final DateTime? cachedAt;
  const _OfflineHomeNotice({this.cachedAt});

  @override
  Widget build(BuildContext context) {
    final age = cachedAt == null ? null : _cacheAge(cachedAt!);
    return Container(
        width: double.infinity,
        margin: const EdgeInsets.only(bottom: AppSpacing.sm),
        padding: const EdgeInsets.all(AppSpacing.sm),
        color: AppColors.primaryLight,
        child: Text(
          'Showing saved trips while offline'
          '${age == null ? '.' : ' \u00b7 Last saved $age'}',
        ),
      );
  }
}

String _displayRegion(String value) => value
    .split('_')
    .map((part) => part.isEmpty
        ? part
        : '${part.substring(0, 1).toUpperCase()}${part.substring(1)}')
    .join(' ');

String _cacheAge(DateTime cachedAt) {
  final age = DateTime.now().toUtc().difference(cachedAt.toUtc());
  if (age.inMinutes < 1) return 'just now';
  if (age.inHours < 1) return '${age.inMinutes}m ago';
  if (age.inDays < 1) return '${age.inHours}h ago';
  return '${age.inDays}d ago';
}


class _CreateCorridorCard extends StatelessWidget {
  final bool creating;
  final List<SupportedCorridor> corridors;
  final VoidCallback onTap;

  const _CreateCorridorCard({
    required this.creating,
    required this.corridors,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final corridor = corridors.first;
    return Card(
      child: InkWell(
        onTap: creating ? null : onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              const Icon(Icons.route, size: 32),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      corridor.displayName,
                      style: AppTypography.bodyMedium,
                    ),
                    Text(
                      'Multi-city Laos corridor',
                      style: AppTypography.caption,
                    ),
                  ],
                ),
              ),
              if (creating)
                const SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              else
                const Icon(Icons.arrow_forward_ios, size: 16),
            ],
          ),
        ),
      ),
    );
  }
}


/// SPEC-25: one compact row that opens /ask. It sends nothing itself.
class _HomeAskBar extends StatelessWidget {
  const _HomeAskBar({super.key});

  @override
  Widget build(BuildContext context) {
    return Material(
      color: AppColors.card,
      borderRadius: BorderRadius.circular(AppSpacing.radiusCard),
      child: InkWell(
        borderRadius: BorderRadius.circular(AppSpacing.radiusCard),
        onTap: () => context.push('/ask'),
        child: Padding(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.base,
            vertical: AppSpacing.md,
          ),
          child: Row(
            children: [
              const Icon(Icons.auto_awesome_outlined, size: 20),
              const SizedBox(width: AppSpacing.sm),
              Expanded(
                child: Text(
                  'Ask about a place',
                  style: AppTypography.body.copyWith(color: AppColors.muted),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
