# Hardware acceptance checklist

Record results on a real Wio Terminal; software review cannot establish these outcomes.

- [ ] Build and upload with PlatformIO to `seeed_wio_terminal`.
- [ ] Confirm two eyes are centered and fully visible at 320×240.
- [ ] Tilt right/left and confirm pupils move in the matching screen direction; adjust axis/sign in `MotionController.cpp` if needed.
- [ ] Tilt forward/back and confirm the intended vertical direction.
- [ ] Confirm moderate tilts move pupils visibly; use debug series to tune `TiltFullRangeG` and signs in `include/AppConfig.h`.
- [ ] Shake in horizontal, vertical, and depth directions; confirm quick movement and return to the held tilt.
- [ ] During C calibration, hold still for at least 0.3 s; shake during calibration and verify it waits for a stable sample window.
- [ ] With the display facing up on a level table, verify RAW_IMU reads approximately X=0g, Y=0g, Z=+1g (or update `FlatNormalSign` if Z is negative); after 250 ms stable, gaze reports `FLAT` and both pupil offsets are zero.
- [ ] Verify left/right/up/down and diagonal tilt after the `(gazeY, gazeX)` mapping; synthetic gaze must remain unchanged.
- [ ] Shake while flat and while tilted; flat detection must not suppress shake, and release must settle to center or the held tilt respectively.
- [ ] Exercise extreme tilt: pupil disks remain inside each eye for all styles.
- [ ] Leave still for 30 seconds; confirm dead zone suppresses visible jitter.
- [ ] Press A/B/C separately; confirm style, color, and neutral calibration.
- [ ] Hold C beyond 800 ms; confirm no duplicate short-press event (long press reserved in M1).
- [ ] Confirm blink resumes without freezing gaze or inputs.
- [ ] Observe display for flicker/tearing and measure frame rate; target 25–30 FPS.
- [ ] Disconnect or fail the accelerometer path; confirm eyes continue centered.

Button mapping/polarity references are Seeed's Wio Terminal button guide (`WIO_KEY_A/B/C`, `INPUT_PULLUP`, LOW pressed). LIS3DHTR acquisition uses `Wire1` and the Seeed library's `begin`, `setOutputDataRate`, and `getAccelerationX/Y` API. Axis signs and display orientation remain hardware checks.
