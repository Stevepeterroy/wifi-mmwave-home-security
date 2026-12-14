# Haven — home sensing application

React + TypeScript + Three.js dashboard with a local Python acquisition service. This app extends the earlier Radar Pilot with home/room views, placement setup, care capability status, source-labelled Away review events and trial safeguards.

## Run

Double-click `Start Haven.command`, then open http://127.0.0.1:8768. The launcher uses Haven’s separate .venv environment. Create it with a supported Python 3.11 or newer and install requirements.txt when setting up a fresh checkout. Alternatively:

```sh
npm ci
npm run build
.venv/bin/python server.py
```

For frontend development, run `npm run dev` while the Python service is running.

Read [the user guide](docs/USER-GUIDE.md) for setup, demonstration and trial-cancellation steps.

## Walkthrough

1. Enter a local profile and home name. This is a local workspace, not a cloud login.
2. Start with Replay. It uses the original 6 October ESP capture. The floor plan starts as an editable example, not a scan of your house.
3. Hover a room, or hold/tap it on a phone-sized screen, for the details. Click a room to open the 3D view and reflection trails.
4. In Setup, import a Polycam GLB, GLTF plus companion files, or OBJ. Set model units and adjust room boundaries. Imported files are stored in the workspace service and retrieved on demand by authenticated devices; browser storage provides a local cache.
5. Add a module; choose it in the placement selector and tap the map. Set mounting height and orientation. Physically calibrate the axes before treating the mapping as a location measurement.
6. Enable Away mode to test motion review events. Live review events are recorded by the service while a scan is active; the current scan is finite, so this is not continuous coverage: persistent monitoring repeats finite scans with setup gaps. Choose Start persistent monitoring in Sensors; Stop disables future cycles. Faults disable repetition. Replay events remain marked as replay. Review/export them from Activity log.
7. For live input, close other serial monitors, open Sensors, choose the ESP and connect. The app verifies existing firmware and the radar before enabling a finite scan. It never flashes firmware.
   For home Wi-Fi, Sensors now provides per-module pairing controls; see [ESP-WIFI.md](docs/ESP-WIFI.md). The prepared firmware requires private network settings and Haven's HTTPS deployment, and has not been uploaded.
8. Care settings reserve room-level monitoring; falls/vitals remain unavailable until supported and validated.
9. Add your actual trial dates in Trial safeguards. Export the three calendar reminder dates, enable desktop notifications, and enter a cancellation confirmation reference when verified. App-open notifications repeat; closing the app stops this local loop.

## Current limitations

People count, human activities, fall detection, vital signs, CSI fusion, secure remote phone alerts are unfinished. Google Calendar, Google Tasks and Polycam API adapters exist but require server credentials and account-level verification. Reflection groups are not people. Registered modules now have independent live readers, port ownership checks, freshness and tracking. Select a module in Sensors to connect or control it; other connected readers continue independently. Multi-node hardware validation remains outstanding. Room-specific scans and the active home scan selection are saved. Polycam's Content API requires Enterprise access; local exports are the available import path without that account capability.

On 9 October, live acquisition succeeded through the user-selected `USB serial port`. The radar returned firmware V4.130.4.2, 100 reports with 24 visible reflections across 17 nonempty reports, and acknowledged the final stop. GPIO21 received zero bytes, so complete binary point-cloud acquisition remains unresolved. Capture: `data/captures/20261009T164752Z-preview.json`. These reflections have no verified human/activity labels. Browser and native-app automation permissions were denied, so rendered UI and touch/WebGL behavior remain unverified.

## Verification

`npm run build`, `npm test`, and `npm audit` pass; see docs/REQUIREMENTS.md for the scope-preserving audit. Backend API checks confirm production assets, real recorded capture totals, port enumeration and finite live acquisition with a radar stop acknowledgment. No model accuracy is claimed.

Settings/events are in `data/haven.sqlite3`; raw historical capture stays in the original project folder and is not modified. The service listens only on localhost by default; see docs/SECURE-DEPLOYMENT.md for gated authenticated TLS deployment. Do not expose it publicly without authentication and encrypted remote transport.

For new operator-annotated experiments, see [the data collection workflow](docs/DATA-COLLECTION.md). The included dataset tool retains provenance and partial-frame limits; it does not provide a trained classifier.

An initial public-dataset model has been trained on MVRHAR, with source-domain results in [TRAINING-COMPATIBILITY.md](docs/TRAINING-COMPATIBILITY.md). It is not validated on this RD-60 setup and is not used for live predictions.

## Android application

The Android app bundles the shared Haven interface: overview and 3D maps, module pairing, live radar and CSI, activity recordings and exports, paired room learning and model review, care-mode controls, events, and alert settings. It connects to the Python service on the Haven computer; acquisition and training continue there. ESP USB firmware installation remains a local computer operation.

For this workspace, run `npm run mobile:prepare` after provisioning LAN TLS in desktop Setup. This copies **only the public certificate** into the Android trust resource and prepares an authenticated HTTPS application listener on port **8770**. Restart Haven, then run `npm run mobile:apk` with Java 21 and the Android SDK configured. Install `android/app/build/outputs/apk/debug/app-debug.apk` on your Android phone. The debug APK is for development, not a signed store release.

Keep the phone and Haven computer on the same reachable LAN; Ethernet on the computer is supported. Connect using the address shown by `mobile:prepare`, then sign in with your existing workspace password. Port 8769 is reserved for ESP transport and cannot serve the application. Certificate validation stays enabled; HTTP addresses are rejected. A changed computer address or regenerated TLS certificate requires running preparation and rebuilding the APK again. This deployment's embedded trust is intentionally specific to its certificate and host.

Exports open Android's save/share sheet. In Setup, **Enable Android background monitoring** requests notification permission and starts a user-visible foreground service connected to the Haven gateway. It checks an authenticated, bounded event feed about every five seconds, keeps an ongoing status notification, and offers Stop in both the app and notification. First connection establishes a baseline; previously saved events are not replayed as new alerts. The saved event cursor prevents repeated notifications after reconnects or process restarts. Signing out or changing servers stops monitoring. Sign-in expiry stops the service and asks the user to sign in again. A stopped server or unreachable LAN is shown as an unknown state, with retries; it is never treated as proof of an empty or safe room.

Android power restrictions, force stop, reboot, lost network access, notification-channel settings and expired sessions can interrupt delivery. Reopen Haven and enable monitoring again after a force stop or reboot. Background delivery is not an emergency service and still needs testing on the target phone with screen off, app backgrounded, Wi-Fi interrupted, session expired and server restarted. Browser Web Push is a separate delivery mechanism. A successful build or unit test does not establish real-device delivery.

Phone acceptance checks: sign in; confirm the live ESP/radar counts; open the 3D room and place the sensor at its actual installed position; verify live CSI; export and save a recording; check guided paired collection and review screens; enable Android background monitoring and allow notifications; confirm its ongoing notification; verify that an actual new Away event appears while the phone screen is off; interrupt the server/network and confirm a connection warning; reconnect and confirm the same event is not notified twice; sign out and confirm the service stops. Do not stage a fall to test care mode.

## ESP32-S3 heartbeat and fall research

Haven now adapts RuView’s CSI DSP to the existing live stream and displays experimental heartbeat/breathing-band estimates and fall-like phase changes in Sensors. This does not enable validated vital signs or CSI-only care alerts. See [setup, sources and validation limits](docs/CSI-VITALS.md).
