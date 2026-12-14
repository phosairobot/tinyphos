# Emotional eyes (firmware 0.8.1)

Lifecycle state still comes from the firmware state machine, and animations never change that state. RGB565 lifecycle colors, sound profiles and the host integration are unchanged. This fix addresses old pixels left behind when the rendered eye geometry changed and makes the lifecycle shapes more distinct.

| State | Expression | Shape / motion |
|---|---|---|
| OFFLINE | Sleepy | Horizontal slit at 0.16× normal height; pupil hidden while nearly closed. |
| IDLE | Neutral | Relaxed style geometry and existing natural blink. |
| THINKING | Thinking | Occasional glance up and right; X peaks at +0.16 and Y at −0.42 normalized. |
| WORKING | Focused | Slightly narrowed eye with an additive downward gaze offset of +0.18. |
| WAITING_USER | Alert | Open, attentive eyes. |
| DONE | Satisfied | Filled curved smile arch, moderate curvature, pulsed for 1.05 s before returning to neutral geometry. |
| SUCCESS | Happy | Persistent, more pronounced filled curved smile arch. |
| ERROR | Concerned | Narrowed eye with mirrored cuts at the upper inner lid corners. |
| NOTIFICATION | Surprised | Up to 1.30× opening; pupil radius is 60% of the normal radius. |

The three orbit identities remain distinct: Classic uses an ellipse, Robot uses a rounded rectangle, and Cute uses a circle. Smile arches are procedural filled shapes with style-dependent thickness and tessellation, rather than black strokes over the normal eye.

## Rendering and timing

- Expression geometry, gaze offsets and smile strength use exponential interpolation with a 170 ms time constant, based on elapsed time.
- Thinking begins its first 900 ms glance 1.2 s after entry; later glances have 2.6–4.1 s gaps. The glance eases in for 180 ms and out for 280 ms.
- DONE's smile pulse lasts 1.05 s. NOTIFICATION's opening pulse lasts 650 ms.
- OFFLINE openness is 0.16; IDLE is 1.00; THINKING is 0.94; WORKING is 0.82; WAITING_USER is 1.08. DONE and SUCCESS keep the eye height open and communicate through the curved arch.
- Emotion gaze is added to the existing IMU gaze before the existing geometric pupil containment. IMU mapping and calibration are unchanged.
- Each eye has a reusable 116 × 180 RGB565 local sprite. Geometry, pupil (when visible), lid overlays and smile are composed off-screen and pushed as one local region. A previous/current geometry bounding-box union is retained and covered on every geometry repaint. Pupil-only movement still restores just the two pupil disks.
- If sprite allocation fails at startup, the renderer falls back to local union clearing and redraw. No screen-sized framebuffer or per-frame allocation is used.

## Footprint

PlatformIO `seeed_wio_terminal`, compared with the recorded 0.8.0 build:

| Resource | 0.8.0 | 0.8.1 | Change |
|---|---:|---:|---:|
| Static RAM reported by PlatformIO | 8,564 B | 8,984 B | +420 B |
| Flash reported by PlatformIO | 81,720 B | 90,824 B | +9,104 B |
| Sprite pixel buffer (runtime heap) | 0 B | 41,760 B | +41,760 B |

The sprite buffer is allocated once in `begin()`. Static RAM plus this buffer is approximately 50,744 B, or 25.8% of the Wio Terminal's 192 KiB RAM; remaining runtime heap, stack and library allocations are not represented in that estimate. Flash use is 17.9% of PlatformIO's 507,904-byte application region.

## Previews and regression tests

`docs/previews/emotional-eyes-0.8.1.png` is a contact sheet produced by compiling the firmware's actual `EyeRenderer` and `EyeExpressionController` against a host TFT raster mock. Columns are Classic, Robot, Cute; rows top-to-bottom are OFFLINE, IDLE, THINKING, WORKING, WAITING_USER, DONE, SUCCESS, ERROR, NOTIFICATION. The mock rasterizes the same firmware drawing primitives; the image is for pre-upload comparison, not a physical LCD capture.

Regenerate it from the project root with:

```bash
python3 test/generate_eye_previews.py
```

`test/test_eye_expressions.cpp` verifies all 81 ordered start/end state pairs for each of the three styles (243 pair/style cases), including identical-state requests. Every actual composed frame must cover the previously rendered and current eye bounds. The test also covers lifecycle profiles, smooth timing, gaze offsets, thinking return, transient DONE/NOTIFICATION behavior and single startup screen clear. These host checks validate bounds and control logic; hardware rendering, SPI transfer time, frame rate and flicker still require the Wio Terminal.
