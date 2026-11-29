import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/destination_tz.dart' show toDestinationLocal;
import '../../core/providers.dart';
import '../itinerary/date_scope.dart' show tripFirstLocalDate;
import '../itinerary/itinerary_notifier.dart';
import '../../data/models.dart';
import '../../theme/spacing.dart';
import '../../theme/typography.dart';
import 'booking_parser.dart';
import 'booking_reflow_sheet.dart';
import '../driver_card/driver_card_helpers.dart';

/// Parse a yyyy-mm-dd string as a local-midnight DateTime.
/// Do NOT use DateTime.parse -- it returns UTC for date-only strings,
/// which breaks when the device TZ is east of UTC.
DateTime _ymd(String raw) {
  final p = raw.split('-');
  return DateTime(int.parse(p[0]), int.parse(p[1]), int.parse(p[2]));
}

/// Derive the default corridor city for a given date vs trip segments.
///
/// Exported as a top-level function so widget tests can unit-test it
/// without driving the full sheet.  Both [dt] and segment boundaries
/// are compared as local calendar dates (year/month/day only).
String? defaultCityForDate(DateTime dt, List<TripSegment> segs) {
  final d = DateTime(dt.year, dt.month, dt.day);
  for (final s in segs) {
    final start = _ymd(s.startsOn);
    final end = _ymd(s.endsOn);
    if (!d.isBefore(start) && !d.isAfter(end)) return s.geoRegion;
  }
  return null; // gap or outside all segments -- no default
}

/// Modal bottom sheet for adding a booking anchor (SPEC-10).
class AddBookingSheet extends ConsumerStatefulWidget {
  final String tripId;
  final String initialBookingType;
  final TripNode? editNode;
  final DateTime? initialScheduledDate;
  /// SPEC-58: a pasted booking line; prefills the paste field and runs the
  /// existing auto-fill once. Null for every existing caller.
  final String? pastedText;

  /// [initialScheduledDate] overrides the default start (the trip's first
  /// day at 12:00) and is used exactly as given.
  const AddBookingSheet({
    super.key,
    required this.tripId,
    this.initialBookingType = 'flight',
    this.editNode,
    this.initialScheduledDate,
    this.pastedText,
  });

  @override
  ConsumerState<AddBookingSheet> createState() => _AddBookingSheetState();
}

class _AddBookingSheetState extends ConsumerState<AddBookingSheet> {
  late String _bookingType;
  final _titleController = TextEditingController();
  final _codeController = TextEditingController();
  final _notesController = TextEditingController();
  final _pasteController = TextEditingController();
  // SPEC-43 Gap 5: the booking reference starts hidden each time the sheet opens.
  bool _codeVisible = false;
  late DateTime _scheduledStart;
  int _durationMinutes = 180;
  DateTime? _checkoutDate;
  String _importSource = 'manual';
  bool _saving = false;
  String? _saveError;
  String? _parsedGeoRegion;
  String? _selectedGeoRegion;  // G0-B2: corridor city control
  bool _userOverrodeCity = false;  // true once traveller manually picks
  ParsedBooking? _lastParsed;

  bool get _isEditMode => widget.editNode != null;
  // SPEC-10: resolved hotel/venue coordinates.
  double? _resolvedLat;
  double? _resolvedLng;

  bool get _isHotel => _bookingType == 'hotel';

  @override
  void initState() {
    super.initState();
    final edit = widget.editNode;
    if (edit != null) {
      _bookingType = edit.bookingType ?? 'flight';
      _resolvedLat = edit.lat;
      _resolvedLng = edit.lng;
      _titleController.text = edit.venueName;
      _codeController.text = edit.confirmationCode ?? '';
      _notesController.text = edit.bookingNotes ?? '';
      // SPEC-10 rule 13: edit destination-local wall time, as the card shows.
      _scheduledStart = _wallTime(edit.scheduledStart, edit.geoRegion);
      _durationMinutes = edit.durationMinutes;
      if (edit.bookingType == 'hotel') {
        _checkoutDate = _wallTime(
          edit.scheduledStart.add(Duration(minutes: edit.durationMinutes)),
          edit.geoRegion,
        );
      }
      _importSource = edit.importSource ?? 'manual';
      _selectedGeoRegion = edit.geoRegion;
      _userOverrodeCity = true;  // editing: respect existing city
    } else {
      _bookingType = widget.initialBookingType;
      _durationMinutes = _defaultDurations[_bookingType] ?? 180;
      final override = widget.initialScheduledDate;
      if (override != null) {
        // Used exactly as given (callers and tests depend on it).
        _scheduledStart = override;
        if (_bookingType == 'hotel') {
          _checkoutDate = _scheduledStart.add(const Duration(hours: 24));
        }
      } else {
        // SPEC-10: the trip's first day at 12:00, never the phone clock.
        _scheduledStart = _atHour(_defaultBookingDay(), _kCheckinHour);
        if (_bookingType == 'hotel') {
          _checkoutDate = _hotelCheckoutAfter(_scheduledStart);
        }
      }
    }
    // B2: set city default from date after first frame (ref not yet ready).
    if (!_isEditMode) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _recomputeCityDefault();
      });
    }
    // SPEC-58: prefill from a pasted booking line, after the city default.
    final pasted = widget.pastedText;
    if (!_isEditMode && pasted != null && pasted.trim().isNotEmpty) {
      _pasteController.text = pasted;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _autoFill();
      });
    }
  }

  static const _typeIcons = {
    'flight': Icons.flight_takeoff,
    'hotel': Icons.hotel,
    'train': Icons.train,
    'ferry': Icons.directions_boat, // SPEC-10 amendment 2026-11-29
    'tour': Icons.explore,
  };

  static const _defaultDurations = {
    'flight': 180,
    'hotel': 480,
    'train': 120,
    'ferry': 120, // starting value, same as train; the traveller can change it
    'tour': 90,
  };

  // SPEC-10 owner decision: hotel check-in 12:00, check-out 11:00, and a new
  // non-hotel booking starts at 12:00.
  static const _kCheckinHour = 12;
  static const _kCheckoutHour = 11;

  static DateTime _atHour(DateTime day, int hour) =>
      DateTime(day.year, day.month, day.day, hour);

  /// Check-out at 11:00 on the day after [checkin].
  static DateTime _hotelCheckoutAfter(DateTime checkin) =>
      _atHour(DateTime(checkin.year, checkin.month, checkin.day + 1),
          _kCheckoutHour);

  /// Destination-local wall time of [instant] as a plain (non-UTC) DateTime,
  /// so toIso8601String() has no Z and the server reads it as local time.
  static DateTime _wallTime(DateTime instant, String? geoRegion) {
    final local = toDestinationLocal(instant, geoRegion);
    return DateTime(local.year, local.month, local.day, local.hour,
        local.minute, local.second, local.millisecond);
  }

  /// The trip's first day, or tomorrow when the trip has no dates.
  DateTime _defaultBookingDay() {
    final state = ref.read(itineraryControllerProvider(widget.tripId));
    final first = tripFirstLocalDate(
      creationContext: state.creationContext,
      segments: state.segments,
      nodes: state.nodes,
    );
    if (first != null) return first;
    final now = DateTime.now();
    return DateTime(now.year, now.month, now.day + 1);
  }

  static DateTime _dateOnly(DateTime d) => DateTime(d.year, d.month, d.day);

  /// Earlier of today and [initial] (date only), so a trip that started in
  /// the past never trips the date picker's initialDate assertion.
  static DateTime _pickerFirstDate(DateTime initial) {
    final today = _dateOnly(DateTime.now());
    final init = _dateOnly(initial);
    return init.isBefore(today) ? init : today;
  }

  /// Later of today + 365 days and [initial] + 365 days (date only).
  static DateTime _pickerLastDate(DateTime initial) {
    final fromToday = _dateOnly(DateTime.now()).add(const Duration(days: 365));
    final fromInitial = _dateOnly(initial).add(const Duration(days: 365));
    return fromInitial.isAfter(fromToday) ? fromInitial : fromToday;
  }

  @override
  void dispose() {
    _titleController.dispose();
    _codeController.dispose();
    _notesController.dispose();
    _pasteController.dispose();
    super.dispose();
  }

  void _autoFill() {
    final parsed = extractBookingFromText(
      _pasteController.text,
      importSource: 'email',
    );
    setState(() {
      _lastParsed = parsed;
      if (parsed.hasUsefulFields) {
        if (parsed.bookingType != null) _bookingType = parsed.bookingType!;
        if (parsed.venueName != null) {
          _titleController.text = parsed.venueName!;
        }
        if (parsed.confirmationCode != null) {
          _codeController.text = parsed.confirmationCode!;
        }
        if (parsed.durationMinutes != null) {
          _durationMinutes = parsed.durationMinutes!;
        }
        if (parsed.scheduledStart != null) {
          _scheduledStart = parsed.scheduledStart!;
        }
        if (parsed.checkoutDate != null && _bookingType == 'hotel') {
          _checkoutDate = parsed.checkoutDate;
        }
        _parsedGeoRegion = parsed.geoRegion;
        _selectedGeoRegion = parsed.geoRegion ?? _selectedGeoRegion;
        _importSource = 'email';
      } else {
        // Zero-useful-field or junk re-parse: reset to manual.
        _importSource = 'manual';
        _parsedGeoRegion = null;
      }
    });
  }

  Future<void> _pickDateTime() async {
    final date = await showDatePicker(
      context: context,
      initialDate: _scheduledStart,
      firstDate: _pickerFirstDate(_scheduledStart),
      lastDate: _pickerLastDate(_scheduledStart),
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_scheduledStart),
    );
    if (time == null || !mounted) return;
    setState(() {
      _scheduledStart = DateTime(
        date.year,
        date.month,
        date.day,
        time.hour,
        time.minute,
      );
    });
    _recomputeCityDefault();
  }

  Future<void> _pickCheckinDate() async {
    final date = await showDatePicker(
      context: context,
      initialDate: _scheduledStart,
      firstDate: _pickerFirstDate(_scheduledStart),
      lastDate: _pickerLastDate(_scheduledStart),
    );
    if (date == null || !mounted) return;
    // SPEC-10: hotel check-in is the chosen date at 12:00; no time picker.
    setState(() {
      _scheduledStart = _atHour(date, _kCheckinHour);
      // Push checkout forward if it is on or before new check-in.
      if (_checkoutDate != null &&
          !_checkoutDate!.isAfter(_scheduledStart)) {
        _checkoutDate = _hotelCheckoutAfter(_scheduledStart);
      }
    });
    _recomputeCityDefault();
  }

  Future<void> _pickCheckoutDate() async {
    final initial = _checkoutDate ?? _hotelCheckoutAfter(_scheduledStart);
    final date = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: _scheduledStart,
      lastDate: _scheduledStart.add(const Duration(days: 365)),
    );
    if (date == null || !mounted) return;
    // SPEC-10: hotel check-out is the chosen date at 11:00; no time picker.
    setState(() {
      _checkoutDate = _atHour(date, _kCheckoutHour);
    });
  }

  Future<void> _save() async {
    if (_saving) return;
    // Require venue name before saving -- prevents code-only footer imports
    // from creating a synthetic "Booking" anchor with no real data.
    if (_titleController.text.trim().isEmpty) {
      setState(() {
        _saveError = 'Property name is required.';
      });
      return;
    }
    // SPEC-33: For hotels, derive duration from check-in / check-out.
    if (_isHotel) {
      if (_checkoutDate == null ||
          !_checkoutDate!.isAfter(_scheduledStart)) {
        setState(() {
          _saveError = 'Check-out must be after check-in.';
        });
        return;
      }
      _durationMinutes =
          _checkoutDate!.difference(_scheduledStart).inMinutes;
    }
    final title = _titleController.text.trim().isEmpty
        ? 'Booking'
        : _titleController.text.trim();
    setState(() {
      _saving = true;
      _saveError = null;
    });
    final result = await ref
        .read(itineraryControllerProvider(widget.tripId).notifier)
        .applyEvent(
      type: _isEditMode ? EventType.editBooking : EventType.addBooking,
      message: _isEditMode ? 'Edit booking' : 'Add booking anchor',
      targetNodeId: widget.editNode?.nodeId,
      preferences: {
        'venue_name': title,
        'scheduled_start': _scheduledStart.toIso8601String(),
        'duration_minutes': _durationMinutes,
        'booking_type': _bookingType,
        // G0-B2: always send geo_region (city control wins over paste).
        if (_selectedGeoRegion != null)
          'geo_region': _selectedGeoRegion!
        else if (_parsedGeoRegion != null)
          'geo_region': _parsedGeoRegion!,
        // SPEC-10: send lat/lng when available (edit node or catalog match).
        if (_resolvedLat != null) 'lat': _resolvedLat,
        if (_resolvedLng != null) 'lng': _resolvedLng,
        'confirmation_code': _codeController.text.trim().isEmpty
            ? null
            : _codeController.text.trim(),
        'booking_notes': _notesController.text.trim().isEmpty
            ? null
            : _notesController.text.trim(),
        'import_source': _importSource,
      },
    );
    if (result == null) {
      if (mounted) {
        // SPEC-42: a typed server refusal (ValidationException) is shown in
        // the sheet; every other failure keeps the fixed copy below.
        final refusal =
            ref.read(itineraryControllerProvider(widget.tripId)).validationMessage;
        if (refusal != null) {
          ref.read(itineraryControllerProvider(widget.tripId).notifier).clearBanner();
        }
        setState(() {
          _saving = false;
          _saveError = refusal ??
              'Could not save this booking. Check your connection and try again.';
        });
      }
      return;
    }

    if (!_isEditMode) {
      ref.read(signalServiceProvider).emitBookingAdded(
            bookingType: _bookingType,
            importSource: _importSource,
            tripId: widget.tripId,
          );
    }

    // SPEC-04: Pre-cache place data for offline driver cards
    try {
      final db = ref.read(offlineDatabaseProvider);
      final savedNode = result.updatedNodes
          .where((node) =>
              node.nodeKind == 'booking' &&
              node.bookingType == _bookingType &&
              node.venueName == title)
          .firstOrNull;
      final placeData = savedNode == null
          ? PlaceDriverCardData(placeRef: title, venueName: title, bookingType: _bookingType)
          : PlaceDriverCardData.fromTripNode(savedNode);
      db
          .cachePlace(
            title,
            placeData.serialize(),
            identityScope: ref.read(identityCacheScopeProvider),
          )
          .catchError((_) {});
    } catch (_) {}

    // SPEC-10 HITL reflow: offer to thin the day before closing. Not now
    // sends no event; Confirm sends one confirm_booking_reflow.
    final reflow = result.bookingReflow;
    if (reflow != null && mounted) {
      setState(() => _saving = false);
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        builder: (_) => BookingReflowSheet(
          reflow: reflow,
          nodes: result.updatedNodes,
          onConfirm: (intent) => ref
              .read(itineraryControllerProvider(widget.tripId).notifier)
              .applyEvent(
                type: EventType.confirmBookingReflow,
                message: 'Adjust this day',
                targetNodeId: reflow.bookingNodeId,
                preferences: bookingReflowConfirmPreferences(reflow, intent),
              ),
        ),
      );
    }

    // SPEC-58: pop true on save so an import can count saved bookings.
    if (mounted) Navigator.of(context).pop(true);
  }

  Widget _buildExtractionReview() {
    final parsed = _lastParsed!;
    final providerName = switch (parsed.provider) {
      BookingProvider.bookingCom => 'Booking.com',
      BookingProvider.agoda => 'Agoda',
      BookingProvider.generic => 'Generic',
      BookingProvider.unknown => 'Unknown',
    };

    if (!parsed.hasUsefulFields) {
      return Padding(
        padding: const EdgeInsets.only(top: AppSpacing.sm),
        child: Text(
          "Couldn't find booking details in the pasted text.",
          key: const Key('extraction_no_fields'),
          style: AppTypography.caption.copyWith(
            color: Theme.of(context).colorScheme.error,
          ),
        ),
      );
    }

    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.sm),
      child: Column(
        key: const Key('extraction_review'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Provider: $providerName',
            style: AppTypography.caption,
          ),
          if (parsed.confirmedFields.isNotEmpty)
            Text(
              'Found: ${parsed.confirmedFields.join(", ")}',
              key: const Key('extraction_found'),
              style: AppTypography.caption.copyWith(
                color: Colors.green[700],
              ),
            ),
          if (parsed.partialFields.isNotEmpty)
            Text(
              'Check/confirm: ${parsed.partialFields.join(", ")}',
              key: const Key('extraction_partial'),
              style: AppTypography.caption.copyWith(
                color: Colors.orange[700],
              ),
            ),
          if (parsed.missingFields.isNotEmpty)
            Text(
              'Still needed: ${parsed.missingFields.join(", ")}',
              style: AppTypography.caption.copyWith(
                color: Theme.of(context).colorScheme.error,
              ),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    // F1: Recompute city default when segments arrive asynchronously.
    // ref.listen fires after build, avoiding setState-during-build.
    ref.listen<List<TripSegment>>(
      itineraryControllerProvider(widget.tripId)
          .select((s) => s.segments),
      (prev, next) {
        if (_userOverrodeCity) return;
        if ((prev?.length ?? 0) <= 1 && next.length > 1) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (!mounted) return;
            _recomputeCityDefault();
          });
        }
      },
    );
    return Padding(
      padding: EdgeInsets.only(
        bottom: MediaQuery.of(context).viewInsets.bottom,
        left: AppSpacing.lg,
        right: AppSpacing.lg,
        top: AppSpacing.lg,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(_isEditMode ? 'Edit Booking' : 'Add Booking',
                style: AppTypography.h2),
            const SizedBox(height: AppSpacing.base),
            // Type picker
            Wrap(
              spacing: AppSpacing.sm,
              children: _typeIcons.entries.map((e) {
                final selected = _bookingType == e.key;
                return ChoiceChip(
                  label: Text(e.key[0].toUpperCase() + e.key.substring(1)),
                  avatar: Icon(e.value, size: 18),
                  selected: selected,
                  onSelected: (_) => setState(() {
                    _bookingType = e.key;
                    _durationMinutes =
                        _defaultDurations[e.key] ?? 90;
                    if (e.key == 'hotel' && _checkoutDate == null) {
                      // SPEC-10: same fixed pair as a new hotel.
                      _scheduledStart =
                          _atHour(_scheduledStart, _kCheckinHour);
                      _checkoutDate = _hotelCheckoutAfter(_scheduledStart);
                    } else if (e.key != 'hotel') {
                      _checkoutDate = null;
                    }
                  }),
                );
              }).toList(),
            ),
            const SizedBox(height: AppSpacing.base),
            // G0-B2: city control for corridor trips (segments.length > 1).
            Consumer(
              builder: (context, ref, _) {
                final segs = ref.watch(
                  itineraryControllerProvider(widget.tripId)
                      .select((s) => s.segments),
                );
                if (segs.length <= 1) return const SizedBox.shrink();
                final items = segs
                    .map(
                      (s) => DropdownMenuItem<String>(
                        value: s.geoRegion,
                        child: Text(
                          _geoRegionDisplayName(s.geoRegion),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    )
                    .toList();
                return DropdownButtonFormField<String>(
                  key: const Key('booking_city_control'),
                  value: _selectedGeoRegion,
                  hint: const Text('City'),
                  decoration: const InputDecoration(labelText: 'City'),
                  items: items,
                  onChanged: (v) => setState(() {
                    _selectedGeoRegion = v;
                    _userOverrodeCity = true;
                  }),
                );
              },
            ),
            const SizedBox(height: AppSpacing.sm),
            TextField(
              controller: _titleController,
              decoration: const InputDecoration(labelText: 'Title / Venue'),
            ),
            const SizedBox(height: AppSpacing.sm),
            if (_isHotel) ...[
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Check-in'),
                subtitle: Text(_formatDate(_scheduledStart)),
                trailing: const Icon(Icons.calendar_today),
                onTap: _pickCheckinDate,
              ),
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Check-out'),
                subtitle: Text(
                  _checkoutDate != null
                      ? _formatDate(_checkoutDate!)
                      : 'Select check-out date',
                ),
                trailing: const Icon(Icons.calendar_today),
                onTap: _pickCheckoutDate,
              ),
            ] else
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Date & Time'),
                subtitle: Text(_formatDate(_scheduledStart)),
                trailing: const Icon(Icons.calendar_today),
                onTap: _pickDateTime,
              ),
            TextField(
              controller: _codeController,
              // SPEC-43 Gap 5: booking reference masked by default.
              obscureText: !_codeVisible,
              enableSuggestions: false,
              autocorrect: false,
              decoration: InputDecoration(
                labelText: 'Confirmation Code',
                suffixIcon: IconButton(
                  key: const Key('booking_code_reveal'),
                  tooltip: _codeVisible ? 'Hide code' : 'Show code',
                  icon: Icon(
                    _codeVisible ? Icons.visibility_off : Icons.visibility,
                  ),
                  onPressed: () => setState(() => _codeVisible = !_codeVisible),
                ),
              ),
            ),
            const SizedBox(height: AppSpacing.sm),
            TextField(
              controller: _notesController,
              decoration: const InputDecoration(labelText: 'Notes'),
              maxLines: 2,
            ),
            const SizedBox(height: AppSpacing.base),
            // Paste import
            ExpansionTile(
              title: const Text('Paste confirmation text'),
              children: [
                TextField(
                  controller: _pasteController,
                  maxLines: 4,
                  decoration: const InputDecoration(
                    hintText: 'Paste email / booking text here',
                  ),
                ),
                const SizedBox(height: AppSpacing.sm),
                TextButton(
                  onPressed: _autoFill,
                  child: const Text('Auto-fill from paste'),
                ),
                if (_lastParsed != null) _buildExtractionReview(),
              ],
            ),
            const SizedBox(height: AppSpacing.lg),
            if (_saveError != null) ...[
              Text(
                _saveError!,
                style: AppTypography.caption.copyWith(
                  color: Theme.of(context).colorScheme.error,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
            ],
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: _saving ? null : _save,
                icon: _saving
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.anchor),
                label: Text(
                  _saving
                      ? 'Saving\u2026'
                      : _isEditMode
                          ? 'Save Changes'
                          : 'Save Anchor',
                ),
              ),
            ),
            const SizedBox(height: AppSpacing.lg),
          ],
        ),
      ),
    );
  }

  /// B2: derive default city from date vs segments.
  /// Delegates to the top-level [defaultCityForDate] so tests can call it.
  String? _defaultCityForDate(DateTime dt, List<TripSegment> segs) =>
      defaultCityForDate(dt, segs);

  /// B2: recompute city default when date changes (unless user overrode).
  void _recomputeCityDefault() {
    if (_userOverrodeCity) return;
    final segs = ref.read(
      itineraryControllerProvider(widget.tripId)
          .select((s) => s.segments),
    );
    if (segs.length <= 1) return;
    final city = _defaultCityForDate(_scheduledStart, segs);
    if (city != null && city != _selectedGeoRegion) {
      setState(() => _selectedGeoRegion = city);
    }
  }

  /// Convert a geo_region code to a human-readable city name.
  static String _geoRegionDisplayName(String code) {
    const names = <String, String>{
      'vientiane_laos': 'Vientiane',
      'vang_vieng_laos': 'Vang Vieng',
      'luang_prabang_laos': 'Luang Prabang',
      'dubai_uae': 'Dubai',
      'zanzibar_tanzania': 'Zanzibar',
      'nungwi_tanzania': 'Nungwi (Zanzibar)',
    };
    if (names.containsKey(code)) return names[code]!;
    return code
        .split('_')
        .map((w) => w.isEmpty ? w : '${w[0].toUpperCase()}${w.substring(1)}')
        .join(' ');
  }

  String _formatDate(DateTime dt) =>
      '${dt.day}/${dt.month}/${dt.year} '
      '${dt.hour.toString().padLeft(2, "0")}:'
      '${dt.minute.toString().padLeft(2, "0")}';
}
