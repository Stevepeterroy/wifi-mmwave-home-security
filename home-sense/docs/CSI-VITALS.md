# ESP32-S3 CSI heartbeat and fall research integration

## Selected repositories

- [RuView](https://github.com/ruvnet/RuView/tree/ac573401e290f894bae13bf01d4b7cbda71b5995/firmware/esp32-csi-node): MIT, ESP32-S3 raw CSI acquisition, bandpass/autocorrelation vital-sign estimation and phase-acceleration fall heuristic. Its relevant C source and license are in `vendor/ruview`; Haven adapts the DSP in `csi_vitals.py`.
- [csi-pose](https://github.com/sel00000/csi-pose): MIT, six S3 boards (3 transmitters, 3 receivers), teacher-labelled pose training and pose-based fall rules. Not integrated: Haven's router-to-single-receiver stream cannot supply its nine-link input or trained room model.
- [Espressif esp-csi](https://github.com/espressif/esp-csi): official CSI capture baseline already used by Haven's collector. CSI support alone does not provide a validated heart-rate or fall model.

## Run in Haven

Use the existing Haven ESP32-S3 Wi-Fi firmware and pairing workflow. There is no
new firmware upload. Keep the router and receiver fixed, open Sensors → Wi-Fi
CSI and run the quiet-area calibration. Allow at least 20 continuous seconds at
10 or more samples/second. The existing live CSI summary now includes `research`;
the CSI panel shows its status and available heartbeat/breathing-band estimates.
Care status also includes each sensor's `csi_research` evidence.

The standalone `csi_usb` firmware records files; it does not feed Haven live.
For offline evaluation, pass decoded samples with boot/channel/sequence/device_ms/
iq fields to `csi_vitals.analyze(samples, fresh, motion)`. Set motion evidence from
actual calibration; don't mark an uncontrolled capture quiet just to get a rate.

Processing discards invalid/guard/DC bins, selects strong separated carriers,
unwraps differential phase, rejects discontinuities and excessive timing jitter,
resamples using device time, filters breathing (0.1–0.5 Hz) and heartbeat
(0.8–2 Hz), then searches periodicity with breathing harmonic rejection.
Outputs cover 48–120 BPM for heartbeat-band periodicity and 6–30/min breathing.
Values outside those research bands are unavailable, not evidence of illness.
New boots, channel changes, packet gaps or clock resets require a new continuous
window. Stale streams clear estimates; no reliable periodicity produces null.
The lightweight source adaptation uses no additional Python dependencies.

Three successive differential-phase second differences above 0.8 radians/sample²
produce a short-lived `fall_like` research indication. This threshold is
provisional and sampling-rate dependent, not calibrated on this room. It can
respond to radio interference, moving objects or board disturbance. It does not
infer posture, confirm a fall, or independently send care notifications. Existing
radar-drop and trained fusion care alerts retain their own checks. A false flag
also cannot establish safety.

## Verification and remaining work

`test_csi_vitals.py` exercises synthetic 70.2 BPM recovery, zero signal,
breathing harmonic rejection, phase bursts, stale data, motion, calibration and
continuity gates, plus live-summary propagation. Synthetic recovery verifies DSP
plumbing only. No physical heartbeat accuracy, fall sensitivity or false-alarm
rate has been measured. Compare controlled seated recordings against an
independent pulse reference; evaluate suitable existing labelled fall/non-fall
recordings across people, rooms and days before using results for care decisions.
Do not stage falls with an older adult. One CSI link cannot separate people or
attribute periodicity to a particular person.
