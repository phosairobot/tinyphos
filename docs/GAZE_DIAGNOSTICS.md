# Gaze diagnostics on Wio Terminal

## Identify the installed firmware

The display header shows firmware version and the compiler's `__DATE__` / `__TIME__` every time it runs. The current diagnostic build identifies as `0.3.0-diag`.

## Mode control

Long press button A (at least 800 ms) cycles `NORMAL → SYNTHETIC_GAZE → RAW_IMU → MOTION_DEBUG → NORMAL`. Release A after the mode label changes. A short press still changes eye style; B still changes eye color. In RAW_IMU, short C captures the current raw sample as the direct-mapping neutral. In NORMAL and MOTION_DEBUG, short C requests a stationary 30-sample calibration; hold the unit still and watch `CALIBRATING` become `CAL_OK`. If it does not stabilize within five seconds, it reports `CAL_FAILED`.

## Physical test order

1. Start in `NORMAL`; record the version/build line and whether it reports `IMU OK` or `IMU ERROR`.
2. Select `SYNTHETIC_GAZE`. The test holds center/right/center/left/center/up/center/down for one second each, then loops around the eye and performs a 4 Hz horizontal oscillation. The lower display reports requested gaze, effective gaze, pupil pixel, and offset. Confirm each value and both pupils visibly move. This mode does not poll the accelerometer for gaze.
3. Select `RAW_IMU` while the device is still and level to capture a one-time raw neutral. This mode reads axes through `getAccelerationX/Y/Z()` separately, while NORMAL/MOTION_DEBUG use the vector `getAcceleration()` call. The display reports raw XYZ, magnitude, sample counter/rate/age, neutral, direct gaze, and pixel offset. Tilt and shake each axis. Values should change, and the gaze should follow the configured X/Y mapping. Use short C to capture neutral again if needed.
4. Select `MOTION_DEBUG`; compare raw, gravity, dynamic, tilt, shake, target, renderer gaze, pixel offsets, calibration state, sample rate, age, and FPS. Press C while still to validate calibration. Shake during calibration to confirm it does not finish until stable.
5. Return to `NORMAL` and confirm filtered tilt and shake response.

Hardware direction check found that the previous signed gaze coordinates were exchanged: left appeared up, right down, down right, and up left. The corrected configuration is `GazeXAxis=0`, `GazeYAxis=1`, `GazeXSign=+1`, `GazeYSign=-1`, and `GazeSwapXY=true`. The swap now occurs after per-axis sign and offset, i.e. `(gazeY, gazeX)`, and is shared by raw, tilt, shake, normal, and motion-debug paths. `SYNTHETIC_GAZE` is already in display coordinates and bypasses this mapping.

Flat neutral defaults are sensor X/Y in the display plane and sensor Z normal to it: `FlatPlaneXAxis=0`, `FlatPlaneYAxis=1`, `FlatNormalAxis=2`, `FlatNormalSign=+1`. The expected neutral vector is `(0,0,+1g)`, with plane component tolerance 0.05g, gravity magnitude and normal component 0.90–1.10g, stable time 250ms, and dynamic magnitude no more than 0.05g. These axis/sign assumptions must be checked against the live RAW_IMU XYZ values with the screen facing up; change `FlatNormalSign` if flat-up reads negative Z. Flat detection only centers the gaze after stable gravity and low dynamic acceleration; it never learns or changes calibration offsets.

Button C starts one non-blocking stable sample window. On completion, its mean becomes the neutral, the gravity estimate is initialized to that mean, and dynamic/shake output is cleared. A moving sample window resets its anchor; no continuous recalibration runs. The first boot neutral is the configured flat vector, rather than the orientation present at power-on.

## Diagnostic interpretation

- `IMU ERROR` with no sample count means no valid sample reached the app, even if sensor identity initialization succeeded.
- `IMU OK` requires a valid sample younger than one second.
- `AGE NEVER` means the sensor has never delivered a valid sample; a growing age with a nonzero count means delivery stopped.
- `SAMPLES` is cumulative since boot; rate is an exponential average of intervals between accepted fresh samples.
- `CAL_FAILED` means the stationary window did not complete within five seconds. The calibration window restarts when any axis moves more than `CalibrationStableRangeG` from the current anchor.
- Display diagnostics refresh at 5 Hz while the eyes continue their 30 FPS schedule.
