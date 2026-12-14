# Experimental elderly-care review mode

Setup now includes **Elderly care · fall-like movement review**. Existing
`houseCare` and room `care` flags are connected to the background service.
Care alerts are separate from Away motion episodes and work when Away is off.

## Enable

1. Connect and verify the mmWave/CSI sensor over Wi-Fi and save its room/placement.
2. Run an empty-room quiet CSI calibration in room learning. Care mode does not
   require a trained activity classifier; it requires the calibrated motion
   baseline and fresh radar reports.
3. Select care rooms and check that every selected radar is mounted so its
   reported Z direction is vertical. This is an operator check, not independent
   physical calibration verification.
4. Choose **Enable care mode**. Settings persist in the home database. The
   service keeps supported Wi-Fi radar monitoring active in selected rooms and
   attempts to resume it when a verified sensor reconnects. Disable care mode
   to stop care alerts; other sensing/Away monitoring is not switched off.

Enabling care selects live data. It never generates alerts from recorded replay.
No USB connection is used for sensing.

## What the prototype checks

The original motion rule is a fixed, unvalidated heuristic:

- Only one visible reflection in a complete single-point report is accepted.
- At least three preceding reports establish a local median Z over 1.5 seconds.
- A drop of at least 50 cm, with radial speed evidence of at least 50 cm/s, can
  start a candidate when fresh calibrated CSI indicates motion near that report.
- The reflection must then remain at least 40 cm below the preceding median for
  at least three seconds. This is lower-reflection persistence, not proof of an
  immobile or injured person.
- Rising back up cancels the candidate. Missing/ambiguous points, nonfinite
  coordinates, sequence resets, excessive report gaps, scope changes, stale
  signals or lost CSI calibration cancel continuity. Repeated model/reading
  polls cannot advance persistence without new radar reports.
- A 60-second per-sensor cooldown uses saved care events to limit repeated alerts,
  including across service restarts.

Normal lying down alone, or a lying-down model label, does not create a fall
alert. A controlled posture transition can still resemble a fall to this rule.
The RD-60 preview does not establish that successive reflections belong to the
same body part or person. Multiple people, objects, mounting errors, finite-scan
setup gaps and low-radial-velocity falls can produce false alarms or missed
falls. A lack of points or a quiet signal does not mean someone is safe.

## Trained Fall-label path

Care mode also considers the enabled room-fusion model's `custom:fall` class.
Use **Setup → Learn this room with mmWave + Wi-Fi CSI** to collect/review paired
Fall examples, include that class in every participant split, train and explicitly
enable the fusion model. Merely naming or saving an activity does not create a
trained classifier. An active model without Fall requires a fresh evaluated
baseline, because adding classes is blocked for incremental replacements.

The older **Prepare an activity session** archive does not automatically feed
room-fusion training. Use the paired room-learning flow for this trained path.

A learned alert requires two fresh, non-overlapping two-second Fall predictions
from the same model and saved room scope. Each must have a model vote of at
least 0.80 and a margin of at least 0.20 over the next class. Votes are not
calibrated probabilities or measured fall-detection accuracy. CSI motion must be
present when the first window is accepted; CSI must remain fresh/calibrated.
Changing model/scope, low/uncertain predictions, stale windows, or a gap over
three seconds resets the learned candidate. Repeated/overlapping predictions
cannot count as independent evidence. Model predictions still require both
fresh paired sensor streams, including zero-point radar reports where valid.

This path can create a possible-fall review event without satisfying the height
rule. The original rule remains available independently. Events record
`motion_rule`, `learned_fall`, or both sources. Evidence arriving within the
60-second cooldown enriches the existing event without another notification.
Setup shows whether the enabled model contains Fall. The learned path does not
establish a confirmed fall, and ordinary lying-down predictions never substitute
for Fall. Reviewed examples can improve a candidate model only through the
existing held-out evaluation and activation process; the fixed height rule itself
is not retrained.
Do not ask an older adult to perform falls for calibration or demonstrations.
Software tests use synthetic reflection sequences. For actual fall-prevention
information, see the [National Institute on Aging](https://www.nia.nih.gov/health/falls-and-falls-prevention/falls-and-fractures-older-adults-causes-and-prevention).

## Events and notifications

An accepted candidate creates **Possible fall-like movement — check required**
in Events, with radar evidence, CSI score and explicit unverified person/fall
flags. A care event is a closed review record, so Away logic cannot reuse it as
an open motion episode. Marking it reviewed acknowledges the record; it does
not certify a fall or recovery.

Browser/desktop push uses a separate `care:` message ID and wording. Configured
email uses care-specific wording. Delivery still depends on server uptime,
permissions, provider/network availability, registered devices, configured email,
and existing retry/rate limits (including email's shared five-minute cooldown).
Nothing contacts emergency services automatically. Real delivery is unverified.

API status exposes `validated_fall_detection: false`; capabilities continue to
report `fall_detection: false` and add `experimental_care_review: true`.
This prototype is not a validated fall detector, medical device or emergency
service, and does not replace caregiver checks or normal fall-prevention care.
