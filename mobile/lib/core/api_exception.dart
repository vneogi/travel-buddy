/// Typed API exceptions for clean UI error handling.
sealed class ApiException implements Exception {
  final String message;
  const ApiException(this.message);
  @override
  String toString() => message;
}

class UnauthorizedException extends ApiException {
  const UnauthorizedException([super.m = 'Please sign in again.']);
}

class ForbiddenException extends ApiException {
  const ForbiddenException([super.m = 'You don\'t have access to that.']);
}

class NotFoundException extends ApiException {
  const NotFoundException([super.m = 'Not found.']);
}

class ServerException extends ApiException {
  const ServerException([super.m = 'Something went wrong. Try again.']);
}

class NetworkException extends ApiException {
  const NetworkException([
    super.m = "Can't reach Travel Buddy. Check your connection.",
  ]);
}

class UnsupportedRegionException extends ApiException {
  const UnsupportedRegionException([
    super.m = 'Travel Buddy is not ready for that destination yet.',
  ]);
}

/// Lever 1: raised on HTTP 403 with error == "daily_reroute_limit_reached".
/// The UI should show the upgrade CTA, not a generic error.
class RerouteLimitException extends ApiException {
  const RerouteLimitException([super.m = 'Daily reroute limit reached.']);
}

/// SPEC-29: Weather provider returned 503 (structured unavailable).
/// Alert cache fallback is allowed for this exception only.
class WeatherUnavailableException extends ApiException {
  const WeatherUnavailableException([
    super.m = 'Weather data temporarily unavailable.',
  ]);
}

/// SPEC-40: Generic typed 422 validation error.
/// Surfaces the server's detail.message for all typed 422 responses
/// not handled by a specific exception class.
class ValidationException extends ApiException {
  /// SPEC-58: the full 422 `detail` map when the server sent one (for
  /// example `import_plan_refused` with per-item `results`).
  final Map<String, dynamic>? detail;
  const ValidationException([super.m = 'Validation error.', this.detail]);
}

/// SPEC-10 move_next_day: 409 reflow_plan_changed (the plan the traveller
/// reviewed no longer matches the trip). Other 409s are unchanged.
class ReflowPlanChangedException extends ApiException {
  const ReflowPlanChangedException([super.m = 'Your trip changed. Review the new plan.']);
}
