# Guided demonstrations and reviewed fusion learning

Haven Setup now uses both mmWave and Wi-Fi CSI. Communication remains Wi-Fi
only. Previous CSI-only recordings remain in `data/csi-rooms.sqlite3` for offline
use; they are not padded or converted into fusion examples. New paired data and
models live in `data/fusion-rooms.sqlite3`.

## Guided setup

1. Pair and power the sensor over Wi-Fi. Assign its room and save the physical
   sensor/router placement.
2. Open **Learn this room with mmWave + Wi-Fi CSI** in Setup, then **Start Wi-Fi
   sensing for learning**. This uses the existing finite-scan monitoring loop;
   no USB serial connection or raw UART export is involved.
3. Wait for both streams. Select an activity and pseudonymous participant ID,
   confirm observation, then record a 31-second demonstration. Save within two
   minutes. Repeat for empty room, still person, sitting, standing, walking,
   sit/stand transitions, lying down and selected custom activities. For a
   transition class, repeat that transition throughout the capture.
4. Empty-room recording also starts quiet motion calibration. Be outside the
   sensing area before pressing Record (for example, operate a device outside
   it). There is no preparation countdown. This label does not prove reliable
   stationary-person detection.
5. Collect every selected class in separate training, validation and test
   participant groups. Assign each person's background empty-room capture to
   that person's group. More people, occasions and days strengthen evaluation;
   different pseudonyms alone do not establish different people.
6. Train a candidate in Setup. The service compares radar-only (50 features),
   CSI-only (262) and fusion (312) Random Forests on exactly the same accepted
   windows and splits. Review held-out scores before enabling the first model.

## Pairing and quality

Pairing uses **host time**, not established hardware acquisition synchronization.
CSI time is host receipt minus device-reported packet age; radar time is host
parsing/receipt time. Wi-Fi batching and parsing delays remain limitations.

The first 30 seconds of a demonstration produce 15 disjoint two-second windows;
at least eight must pass both sensor checks. A window needs eight radar reports,
edge coverage within 400 ms, no radar gap over 600 ms and consecutive report
sequences. CSI needs 24 samples spanning 1.4 seconds, consecutive packet numbers,
no device gap over 200 ms, one boot/channel and host-edge coverage within 400 ms.
Zero-amplitude CSI, nonfinite radar coordinates and missing reports are rejected.
Zero-point reports are legitimate data; missing reports are not filled with zero.

The background observer retains frames across finite-scan buffer resets. A
window spanning a sequence reset or excessive gap is rejected. Guided buffers
are capped at 4,000 CSI samples and 1,000 radar reports. Single-point previews
are accepted as sparse reflection measurements, not body joints. Inference
stops when either stream becomes stale/unusable or the channel/rate scope changes.

## Normal sensing and review

After enabling a guided model, choose **Collect review examples during normal
sensing**. This preference persists across service restarts. Collection runs
without an open browser while the server and scanning remain active. It saves
at most one ten-second example per minute, requiring at least three valid paired
windows, with at most 100 pending examples per saved room/placement. Pause stops
collection without deleting examples or the model.

Pending examples are unlabelled. Model predictions are suggestions, never
training labels. Review shows timestamps, evidence counts, suggested activity,
and reflection height/velocity plots. Raw evidence can be exported. These plots
do not independently establish the activity.

Accept/correct an example only if you observed that interval: select its actual
activity (including custom activities), supply a training participant ID and
observation notes, and confirm the activity throughout the interval. Discard
mixed activities or examples you cannot label. Only reviewed examples enter the
training export. Reviewed scans are permanently training-only; held-out
participants are rejected. Pending/discarded examples never train a model.

## Retraining, activation and rollback

Choose **Train / retrain fusion candidate** after review. Training runs in the
background while the installed model continues serving. It retains original
guided training recordings and adds reviewed examples; it does not adjust old
trees incrementally or learn from its own predictions.

After first activation, validation/test recording IDs, hashes and participant
assignments are frozen. Original training records must also remain unchanged.
A replacement must improve frozen validation balanced accuracy without reducing
any existing class's validation recall. Equal or worse candidates remain blocked.
Test scores are reported, not used by the selection gate. Repeated validation
reuse can still overfit; independent audit recordings remain necessary.

Activation is explicit. A candidate evaluated against an older installed model
cannot replace a newer one. Previous installed versions can be restored in Setup.
Installed models, confirmed recordings, review queue and collection preferences
persist. Unfinished guided captures/training jobs do not survive restart.
Completed inputs/models remain in `data/fusion-training/<job-id>` and can be
loaded manually after restarting.

Adding a class requires new paired demonstrations for that class in every split
and a fresh baseline rather than an incremental replacement. Disable the existing
model before starting that new baseline; use fresh evaluation recordings where
possible rather than treating repeatedly inspected data as untouched evidence.

Models contain validated numeric trees, not executable pickle objects. Scope,
feature version and evaluation metadata are checked, but metadata in an externally
edited file is not authenticated evidence of accuracy.

## Offline training

The app uses this same pipeline (`requirements-ml.txt` provides dependencies):

```sh
.venv/bin/python train_fusion_room.py \
  --bundle /absolute/path/haven-room-fusion.json \
  --output /absolute/path/room-fusion.json \
  --train person-a --validation person-b --test person-c
```

For retraining, also pass `--baseline /absolute/path/current-room-fusion.json`.
Each branch uses 200 balanced Random Forest trees, maximum depth 16. Output
includes input hashes, frozen split membership, per-branch reports/confusion
matrices, traceable window predictions and promotion status. Existing output
files are never overwritten. Input bundles are capped at 64 MB.

No improved real-room accuracy is claimed until actual paired demonstrations
are collected and tested. Physical changes to furniture/router/sensor require
recollection; saved geometry cannot detect all such changes. CSI can include
through-wall motion. This path does not establish skeletons, people counts,
vital signs, verified empty-room status or reliable fall alarms.
