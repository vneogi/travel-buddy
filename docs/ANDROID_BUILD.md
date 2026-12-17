# Android Signed APK Build Guide (SPEC-37)

Build an installable Android APK that points at the hosted Cloud Run backend.
No emulator, no `flutter run`, no laptop required after install.

The Android platform under `mobile/android/` is committed. Do not run
`flutter create` in CI. Do not regenerate the platform unless Flutter's
Android template must be refreshed, and then commit the result.

## Prerequisites

- Flutter SDK 3.44.8 (stable), matching the owner's Windows compile proof
- Android SDK with build-tools and platform 34+
- A USB-connected Android phone with Developer Options and USB Debugging enabled
  (USB is only for `adb install`; disconnect before acceptance)

## Current local compile proof (2026-09-12)

On the owner's Windows laptop, Flutter 3.44.8 built:

```text
flutter build apk --debug --dart-define=TB_API_BASE_URL=https://example.invalid
```

That APK is a compile proof only. `example.invalid` does not resolve. Do not
sideload it as the field-test artifact.

Settled identity:

- applicationId / namespace / MainActivity package: `com.vneogi.travelbuddy`
- INTERNET on the main manifest
- release minify and resource shrinking off
- `main` `1de6ff2` (PR #110) treats SQLCipher `open_failed` as a
  leftover store and wipes it, then reopens with a password.
  The 2026-10-31 owner APK is still `1aa405c`; rebuild from
  `1de6ff2` for overlay without `pm clear`. Pass
  `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines on
  release. Talks JWT to `00014-sbm`.
- If release minify is later turned on, add
  `-keep class net.sqlcipher.** { *; }` to ProGuard. Minify is
  off today, so that keep is not load-bearing yet.

## 1. Pull the reviewed commit (PowerShell)

```powershell
cd travel-buddy
git fetch origin
git checkout main
git pull origin main
git log -1 --oneline
```

Confirm `mobile/android/` is tracked, including `gradle-wrapper.jar`.

## 2. Create a signing keystore (one-time, after CI android-compile is green)

Skip this until GitHub `android-compile` is green and Cloud Run has a URL.

```powershell
keytool -genkey -v `
  -keystore "$HOME\travel-buddy-release.jks" `
  -keyalg RSA -keysize 2048 -validity 10000 `
  -alias travel-buddy
```

Do not commit the keystore or passwords. Keep the same application ID and
signing key for future upgrades.

## 3. Create `mobile/android/key.properties` (gitignored)

```powershell
@"
storePassword=<your-keystore-password>
keyPassword=<your-key-password>
keyAlias=travel-buddy
storeFile=$HOME\travel-buddy-release.jks
"@ | Set-Content mobile\android\key.properties -Encoding UTF8
```

Do not print or commit this file. Release Gradle must load it (Kotlin DSL) and
fail clearly if it is missing. Until that wiring is committed, `flutter build
apk --release` may still sign with the debug key -- that is not the field APK.

PowerShell `Set-Content -Encoding utf8` adds a BOM. Never use it on
`build.gradle.kts` or other Gradle/Kotlin files.

## 4. Build the signed release APK (after Cloud Run exists)

```powershell
cd mobile
flutter pub get
flutter build apk --release `
  --dart-define=TB_API_BASE_URL=https://<your-service>.asia-south1.run.app
```

APK path (from `mobile/`):

```text
build\app\outputs\flutter-apk\app-release.apk
```

## 5. Record the APK SHA-256 (no secrets)

```powershell
certutil -hashfile build\app\outputs\flutter-apk\app-release.apk SHA256
```

## 6. Install, then disconnect

```powershell
adb install build\app\outputs\flutter-apk\app-release.apk
```

If a previous debug install exists:

```powershell
adb uninstall com.vneogi.travelbuddy.debug
adb install build\app\outputs\flutter-apk\app-release.apk
```

Then disconnect USB, close any `adb reverse` or local tunnel, and launch from
the phone home screen. Profile > API Host must show the Cloud Run hostname.

Field APK built 2026-11-30 (owner Windows, `main` `9ae1be2`). Owner ran
`flutter build apk --release` with the three dart-defines below, recorded
the SHA-256, then `adb install -r` (Success) on the Pixel Fold. The anon
key value is not recorded here. Hosted revision confirmed as
`travel-buddy-00022-pxb`.

| Field | Value |
|---|---|
| Source commit SHA | `9ae1be2739e33b1485324de457419dacf1fe6647` |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.5 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00022-pxb` |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| APK SHA-256 | `f8aa83eb2c4c0de855dbfaff4ed4aa6e351c0f3285cf741a4af7f1527b2af6e2` |
| Device | `49261FDKD001JM` (`adb install -r`: Success) |
| Includes | slice 1c short-line import (#407); trip delete (#410); move to next day (#414); Driver Card bookings (#421); Add activity on every day (#429); ferry booking type (#433) |

Field APK built 2026-12-06 (owner Windows, `main` `14c9b9b`). Owner ran
`flutter build apk --release` with the dart-defines below (anon key only, value
not recorded), recorded the SHA-256, then `adb install -r` (Success) on the
Pixel Fold. Generated localization files (`mobile/lib/l10n/app_localizations*.dart`)
are created by `flutter pub get` from the `.arb` files and are not committed.

| Field | Value |
|---|---|
| Source commit SHA | `14c9b9b` (main, PR #499) |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.5 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00023-8b6` |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| APK SHA-256 | `ca3b2cfcae04a6b264abb27ca6b164ed19c03978d578918e2eff9f0ffb68cabd` |
| Device | `49261FDKD001JM` (`adb install -r`: Success) |
| Includes | SPEC-25 Ask best place (#440) and distance from the stop (#451); consent ledger routes (#472); phone consent gate (#480); consent deletion execution (#487, server); retention dry-run script (#494, owner-run, not in the app); SPEC-59 venue signal table and loader (no app change) |

Field APK built 2026-12-16 (owner Windows, `main` `7a0cb34`). Owner ran
`flutter build apk --release` with the dart-defines below (anon key only, value
not recorded), recorded the SHA-256, then `adb install -r` (Success) on the
Pixel Fold.

| Field | Value |
|---|---|
| Source commit SHA | `7a0cb34` (main, PR #532; SPEC-24 slices 2 and 3 merged) |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.6 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00024-kc2` |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| APK SHA-256 | `f052f5f124ceb9c09df5806b3d1cc602f0bbbe7d2e65eb6a54893f6c6fb58959` |
| Device | `49261FDKD001JM` (`adb install -r`: Success) |
| Includes | SPEC-24 slice 1 Google sign-in plumbing (#513) and slice 2 Google linking with the button shown (#519); Sign Out hidden (#507); Ask "closest" and distance (#506, server side, live on `00024-kc2`) |

Field APK built 2026-12-17 (owner Windows, `main` `552e767`). Owner ran
`flutter build apk --release` with the dart-defines below (anon key only, value
not recorded), recorded the SHA-256, then `adb install -r` (Success) on the
Pixel Fold. Phone checks (restore on a fresh install, trip Chat "closest
market", "Ask about a place") are pending; their results go in the next update.

| Field | Value |
|---|---|
| Source commit SHA | `552e767` (main; restore #545 `d6ed6fa`, docs #551 `36ba11a`, docs #544 `552e767`) |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.7 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00025-ntr` |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| APK SHA-256 | `5653a9fc8bf500b4898bbfb2d621e15ca62f1f44ecc5f7abb21fe1dce2ca758c` |
| Device | `49261FDKD001JM` (`adb install -r`: Success) |
| Includes | SPEC-24 restore on a fresh install, Flutter only (#545); trip Chat Ask distance anchor (#536, server, live on `00025-ntr`); everything in the 2026-12-16 build |

Earlier tables below are historical records.

## What to record in the PR (no secrets)

Field APK used 2026-10-31 (owner Windows, `main` `1aa405c`):

| Field | Value |
|---|---|
| Source commit SHA | `1aa405c57f04fa204ce52ff67f1333e2ffb49408` |
| Platform | Android |
| Artifact | Signed release APK |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00014-sbm` |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL`, `TB_SUPABASE_ANON_KEY` dart-defines |
| APK SHA-256 | `76d7e9be3186a817a12664ed51b62e1db1ea8c946d5d5ac67b47912762036714` |
| Device | `49261FDKD001JM` (`pm clear` then `adb install -r`) |

Prior field APK 2026-09-27 (owner Windows, `main` `9a7b9d9`, pre-JWT):

| Field | Value |
|---|---|
| Source commit SHA | `9a7b9d928d3c280a28b1c0d7feb2c36a6ef88e7a` |
| Platform | Android |
| Artifact | Signed release APK |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00012-8wv` |
| Build command | `flutter build apk --release --dart-define=TB_API_BASE_URL=https://travel-buddy-196190001420.asia-south1.run.app` |
| APK SHA-256 | `bd935bf2654b17be17f27acedc5ad449e8ce5f67d390a4b35e4e4d68c1df0e2b` |
| Device | `49261FDKD001JM` (`pm clear` then `adb install -r`) |

Field APK built 2026-11-21 (owner Windows, `main` `30f38a0`, SPEC-57
slice 1, SPEC-49, SPEC-48, SPEC-50 and the test fixes PR #301 to #304).
Owner ran `flutter build apk --release` with the three dart-defines below
and installed with `adb install -r` (Success). The anon key value is not
recorded here. The Cloud Run revision is still "owner to confirm".

| Field | Value |
|---|---|
| Source commit SHA | `30f38a0db52f5324f6f54c502ce787aab50432b5` |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.0 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` (Profile > API Host, 2026-11-21 screenshot) |
| Cloud Run revision | owner to confirm (last recorded hosted revision `00019-nl7`) |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| Signing keystore | `adb install -r` succeeded over the app already on the device, which Android allows only when the signing key matches; treated as the same keystore as the earlier field APKs |
| APK SHA-256 | `79ac36dc13afc13dd25899c253189c47871a9a8b63b595a02533497b36fd780e` |
| Device | `RZ8NA06XPCH` (`adb install -r`: Success) |

Field APK built 2026-11-21 from `main` `831724f` (owner Windows; PR #309
booking defaults, edit wall time and off-span cards). Owner ran
`flutter build apk --release` with the three dart-defines below, verified
`git rev-parse HEAD`, then `adb install -r` (Success). The anon key value is
not recorded here. The Cloud Run revision is still "owner to confirm".

| Field | Value |
|---|---|
| Source commit SHA | `831724f85562c7b07b3b2aaf5d26844f40771e98` |
| Platform | Android |
| Artifact | Signed release APK (`app-release.apk`, 79.1 MB) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | owner to confirm (last recorded hosted revision `00019-nl7`) |
| Build command | `flutter build apk --release` with `TB_API_BASE_URL`, `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY` dart-defines (anon key only; value not recorded) |
| APK SHA-256 | `f39afc434878770e27764c32bf603a142707b8a41a81a1a0b399fb3d5d8146f6` |
| Device | `RZ8NA06XPCH` (`adb install -r`: Success) |

Field APK used 2026-11-15 (owner Windows, `main` `5a4be12`, F2 + F3):

| Field | Value |
|---|---|
| Source commit SHA | `5a4be12792551143695eeb1514ae70cbcd1a6049` |
| Platform | Android |
| Artifact | Release APK (`flutter build apk --release`, `TB_API_BASE_URL` dart-define; installed with `adb install -r`) |
| Hosted API hostname | `travel-buddy-196190001420.asia-south1.run.app` |
| Cloud Run revision | `travel-buddy-00016-hbx` |
| APK SHA-256 | `aa0021c2d7b2b94c383c9ec9ae4b3303717ad70df1215e23188ccd2adee77dbd` |
| Device | `RZ8NA06XPCH` (`adb install -r`: Success) |
| Includes | F2 Swahili driver-card priority (PR #231); F3 existing-trip date markers (PR #238) |
