# Room-specific CSI activity learning

The live Setup flow is now [guided mmWave + CSI fusion learning](FUSION-ROOM-LEARNING.md).
This document describes the earlier CSI-only offline tools. Existing CSI-only
recordings remain saved separately; actual paired radar data is required for
the new learning flow.

Haven now has a CSI-only setup/training/inference path. Radar coordinates remain
location/motion evidence; they are not body pose or activity labels. Sparse or
single-point reports do not block CSI recording or room-model inference.

## In Setup

1. Assign the selected sensor to a room and save its physical placement. Fix the
   router position and channel. Connect a fresh CSI stream.
2. Open **Learn this room with Wi-Fi CSI**. Check the stream is continuous.
3. Choose **Empty room**, enter a pseudonymous ID, confirm observation, start the
   recording, leave the sensing area and save after 31 seconds. Use another
   observer/device outside the sensing area if necessary. Be clear of the area
   before pressing Record. This flow has no preparation countdown.
   Starting an empty-room example also starts Haven's existing 30-second
   quiet-baseline motion calibration. That in-memory detector still needs fresh
   calibration after restarting Haven or changing the sensor/channel.
4. Collect separate examples of still person, walking, sitting, lying down and
   repeated sit/stand transitions, choosing only the classes you intend to train.
   Choose **Custom activity…** to name another activity (up to 80 characters).
   Custom activities persist with the recordings and appear in the dropdown for
   repeated captures. Up to 32 classes can be included in a trained model.
   For transitions, repeat the transition across the capture; this is a
   whole-recording label, not a precisely localized transition detector.
5. Repeat every class, including empty-room, for each participant group. Use
   at least three different participant IDs, reserved for training, validation
   and testing. Assign an empty-room capture to each corresponding participant's
   session. More participants and separate days are strongly preferable. Include
   normal fans/background conditions in empty-room examples.
6. Enter training, validation and test participant IDs in Setup and choose
   **Train room activity model**. The job runs locally in the background. Review
   the displayed held-out results before choosing **Enable this experimental
   room model**. You can also export the bundle for offline training below.
   Capture errors retain the pending recording
   for retry/cancel. Unsaved captures expire after two minutes or server restart.
   Completed captures persist in `data/csi-rooms.sqlite3`.

All setup requests use the existing workspace authentication/origin protections.
The raw IQ and operator labels remain local. Export contains raw IQ, feature names,
quality rejections, sensor placement, channel and participant provenance.

## Features and quality

Each 31-second capture contributes the first 30 seconds of post-start data as
15 disjoint two-second windows. At least 12 must pass. Windows require at least
24 samples, 1.4 seconds of device-time coverage, edge coverage within 200 ms,
strict sequence continuity and no device gap over 200 ms. Sensor reboot or
channel change invalidates the capture. Missing beginning data is rejected,
including when the existing bounded CSI buffer has overwritten it.

Feature version `normalized-lltf-temporal-v1` has 262 inputs:

- 248 amplitude statistics: mean, standard deviation, range and mean absolute
  adjacent difference for each of 62 retained LLTF complex samples.
- 2 RSSI statistics.
- 3 global adjacent-vector change statistics: mean, standard deviation, maximum.
- 4 normalized autocorrelations of the change envelope, at sample lags 1–4.
- 4 relative DFT power bands of the centered, Hann-windowed change envelope.
- 1 measured device sample rate.

The first four IQ bytes are always excluded. Per-packet amplitude is normalized
by its L2 norm. Frequency bands use sample-index frequencies, not assumed Hz or
physiological bands. Packet jitter still affects the spectrum. These are
engineered features, not reconstructed joints, breathing rate or heartbeat.

## Train an experimental model

The app training button and command below use the same fixed training pipeline.
Training dependencies have been installed in this project's environment. For a
new installation, install optional training dependencies first:

```sh
.venv/bin/python -m pip install -r requirements-ml.txt
.venv/bin/python train_csi_room.py \
  --bundle /absolute/path/haven-room-csi.json \
  --output /absolute/path/room-csi-rf.json \
  --train person-a --validation person-b --test person-c
```

Every participant must belong to exactly one split, and every split must include
every selected class, including empty-room. Windows from one participant never
cross splits. The script verifies recording hashes and recomputes features from
raw samples rather than trusting exported feature arrays. Training uses a fixed
200-tree balanced Random Forest with maximum depth 16. Output includes validation
and test balanced accuracy, per-class reports, confusion matrices and traceable
window predictions. Existing output files are never overwritten.

These results measure agreement with operator labels in this room. Empty-room
samples grouped with each participant do not make them independent human subjects;
vary background conditions/days too. Do not repeatedly tune against the test set.

## Enable and use

In Setup, choose the resulting JSON under **Load and enable a trained room
model**, or use **Enable this experimental room model** after an in-app job.
Loading is explicit and requires numeric trees, matching feature
version/scope, an empty-room class, disjoint participant groups and reported
held-out support for every class. Numeric validation does not independently
authenticate an externally edited model or its claimed evaluation.

Inference works with CSI alone. The model is persisted for the recorded scope.
Changes to saved room geometry, sensor/router placement or sensor ID select a
different scope. Wi-Fi channel mismatch and sample rate outside the training
range (with 25% tolerance) suspend estimates. Stale, discontinuous or zero-amplitude
data cannot produce an estimate. Estimates pause during example recording.

Votes below 0.60, or a margin below 0.15 over the second class, display
**uncertain**. This is a heuristic rejection rule, not calibrated confidence or a
reliable detector of all unseen activities. Use **Disable room activity
estimates** to stop use while preserving recordings and exported files.

In-app training archives each input and model under `data/csi-training/<job-id>`.
The latest job display is in memory; a server restart interrupts an unfinished
job and clears that display. Installed models survive restart. A completed
archived `room-model.json` can also be loaded manually after a restart.

Physical changes not entered into Setup (furniture, router replacement or channel
bandwidth changes) cannot all be detected automatically. Recollect and reevaluate.
Multiple people and motion outside the assigned room can contaminate a link.
Room names alone do not spatially isolate CSI. No pose, person count, fall alarm
or vital-sign capability is inferred from these activity labels.

## RuView reference

The supplied RuView page motivated the separation of capture, feature extraction,
room adaptation and inference. No RuView code or weights were imported. This
implementation makes no claim that its advertised pretrained representations,
pose models or vital-sign processing are compatible with Haven's LLTF stream.
