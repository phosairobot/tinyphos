# Rendering and USB Disconnect Investigation

Firmware baseline for this investigation: `0.4.2-usb-stable`.

## Rendering

The normal UI previously drew a USB status icon whose appearance changed with transport state. It has been removed; NORMAL now draws only the eyes, and transport requests have no display callback. The sensor and gaze path is unchanged.

The renderer previously treated every new gaze value as a redraw and repainted the eye bounds. The gaze source is continuously updated, so this could cause repeated large TFT writes even when rounding produced the same pupil pixels. `setGaze()` now dirties the pupil layer only when either pupil's pixel coordinates change. Motion redraw restores just the previous pupil disks in orbit color, then paints both new pupils. Eye bases are repainted for style/color/expression changes and blink transitions, not every loop. No full-screen framebuffer was added. `fillScreen()` remains only in renderer initialization and explicit restoration after leaving a diagnostic screen.

These are source-confirmed redraw causes and corrections. Whether they explain every reported band on the physical display still requires a visual test. Blinking remains enabled and can briefly compress the eye vertically by design.

`AppConfig::SerialTransportDiagnosticEnabled` can be set to `false` for a one-off A/B build. This skips SerialTransport `begin()` and `update()` while leaving all other application components enabled. Restore it to `true` for the regular firmware. No additional PlatformIO environment is created.

## USB bridge disconnect

The previous bridge treated an open serial handle as connected before validating the application hello. Heartbeat and status work could begin before the handshake, and the dashboard's periodic cached-status poll was also written into the visible log. This made `Connected` ambiguous and made logs appear active independently of serial traffic.

Now the bridge starts disconnected and only enables automatic reconnect after an explicit Connect. READY requires a matching protocol-v1 ACK for the hello request from `tinyPhos`. Heartbeats/status polling begin only after READY. A voluntary Disconnect disables reconnect, invalidates the connection generation, cancels and wakes pending requests, stops future poll/heartbeat work, and closes the serial handle. Involuntary loss can reconnect only while the user-enabled reconnect intent remains set. Dashboard status polling reads cached state and is not logged as USB activity.

## Diagnostics and verification

The firmware `get_status` response exposes FPS, maximum measured frame-update time, full-screen clears, renderer draws/invalidations, serial TX/RX, handshake and timeout counts. The host status adds reconnect and host timeout counts. None of these metrics are shown in NORMAL.

Build results and host tests are reported with the change. Physical display appearance, USB enumeration, real Wio handshake/heartbeat and gaze regression are not established by host mocks or compilation; verify them on the device using `docs/USB_SETUP.md` and the USB diagnostic screen.
