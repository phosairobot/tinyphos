# Implementation plan

## Milestone 4 — Interactive Agent Companion

### M4.1 — Permission request prototype

- [ ] Keep permission responses behind each agent's native permission policy; no integration may silently grant or broaden access.
- [x] Verify Claude Code and Codex native `PermissionRequest` hooks. Both expose allow/deny decisions, but that makes a hook a security-sensitive decision surface.
- [x] Define a capability-gated, correlated bidirectional USB message design in [INTERACTIVE_COMPANION.md](INTERACTIVE_COMPANION.md); retain v1 `hello` and `set_state` unchanged.
- [x] Add an isolated Control Center prototype with simulated requests, request/session IDs, one pending request, expiry, cancellation and separate explicit confirmation.
- [ ] Implement capability-gated Wio display and 5-way joystick interaction after protocol/API review and physical interaction design.
- [ ] Add end-to-end hook → approval response validation without weakening user, project, sandbox or managed policy.
- [ ] Hardware validate request rendering, joystick debounce, cancellation, timeout, normal eyes/IMU/buzzer/lifecycle and old-host/old-firmware interoperability.

The current prototype is intentionally host-only. It does not communicate with the Wio or either agent and its displayed choice is not an approval.

## Milestone 3 — Multi-agent and agent display (complete; hardware confirmed)

- [x] Support MANUAL, CLAUDE CODE, CODEX and AUTO modes through one host bridge and one USB connection.
- [x] Coordinate Claude Code and Codex sessions in AUTO mode while preserving separate native hook adapters and settings.
- [x] Add capability-gated agent identity to the backward-compatible `set_state` extension; retain state control for firmware 0.8.1.
- [x] Render the active agent name and state icon with the firmware display renderer; the user confirmed both on the Wio Terminal.
- [x] Verify Codex CLI hook integration against 0.177.4; IDE and desktop runtime surfaces remain unverified.
- [x] Pass 91 host tests, firmware host-side C++ tests and the `seeed_wio_terminal` PlatformIO build.

Host baseline `0.10.1-handshake-diagnostics`; firmware baseline `0.9.0-agent-display`. RAM and Flash measurements and the archived source snapshot are recorded in [BASELINES.md](BASELINES.md). Release packaging contains source only, not compiled firmware.

## Milestone 1 — Interactive Eyes

Status: preserved. The USB milestone does not change `EyeRenderer`, LIS3DHTR driver/configuration, `Wire1`/0x18, mapping, filters, calibration, pupil containment, blink scheduling, or button short-press behavior. Existing motion/geometry host tests are retained.

## Milestone 2 — USB Agent Lifecycle

### M2.1 — USB transport (current increment)

- [x] Keep USB Serial as the sole firmware transport and remove abandoned Wi-Fi code, dependencies and diagnostic environment.
- [x] Boot to eyes with automatic IMU/motion tracking and blink; NORMAL contains only the eyes.
- [x] Add bounded, incremental JSON Lines v1 framing, handshake, heartbeat state, status, timeout/overflow handling, deduplication and structured errors.
- [x] Keep diagnostics prefixed by `#` so protocol output remains parseable.
- [x] Add VS Code GUI tasks for build/upload, Control Center, dashboard and USB smoke check; upload releases only the tinyPhos-owned port and restarts the Control Center after success.
- [x] Add a minimal loopback HTTP dashboard and serial bridge for physical USB validation.
- [x] Add host-mocked handshake, heartbeat, status, timeout, malformed RX, busy/absent port and reconnect tests.
- [x] Remove transport-driven UI drawing and optimize pupil redraws; make host Disconnect cancel pending work and suppress reconnect.
- [ ] Verify hello/ACK/heartbeat with a live USB host and confirm USB CDC disconnect/reconnect on the physical Wio.
- [ ] Upload and verify M1 motion behavior after USB firmware changes.
- [ ] Compare eye rendering on hardware with the bridge active and inactive; verify the reported black bands are absent.

### M2.2 — Agent lifecycle (implemented; physical validation pending)

- [x] Add an independent AgentStateMachine with all nine lifecycle states and canonical parsing/string conversion.
- [x] Add centralized RGB888/RGB565 visual profiles, with future expression/animation/sound metadata; apply orbit color only.
- [x] Add bounded `set_state` parsing, INVALID_STATE handling, cached duplicate ACKs and renderer integration that skips identical-state invalidation.
- [x] Add explicit HTTP/dashboard state selection and wait for the matching Wio ACK; no automatic state or telemetry traffic.
- [x] Add host and host-compiled transport/state/protocol tests.
- [x] Upload `0.5.0-lifecycle` and verify the nine states, ACK/color update and motion/render behavior on the physical Wio (10 hardware checks reported PASS).

### M2.3 — Audio (implemented; ACK regression fix awaiting hardware validation)

- [x] Archive the verified `0.5.0-lifecycle` source baseline.
- [x] Add state-owned sound profiles and a non-blocking `millis()` BuzzerController using the integrated Wio buzzer.
- [x] Start/restart/stop patterns only on actual state transitions; duplicate requests and hello remain silent.
- [x] Add immediate mute on C long press while preserving C short calibration.
- [x] Add host tests for profile mappings, note/pause timing, pattern interruption, mute and C short/long press behavior.
- [x] Compare `0.5.0-lifecycle` against `0.6.0-audio`: state callback invoked audio synchronously before transport queued/flushed its ACK; silent patterns also called `noTone()` and reset TC0 despite no active tone.
- [x] Defer sound startup to the next app loop after ACK service, call `noTone()` only for an active tone, and add a same-environment no-audio switch.
- [ ] Upload `0.6.1-audio-fix` and physically verify every state ACK, audible patterns, mute, and no display/motion regression; compare with audio disabled if ACKs still fail.

### M2.4 — Claude Code host integration (implemented; end-to-end validation pending)

- [x] Archive the `0.6.1-audio-fix` firmware baseline; extended physical audio checks remain incomplete.
- [x] Add metadata-only, fail-open Claude Code hook adapter and version-aware event installer.
- [x] Add host generic lifecycle aggregation, bounded/deduplicated urgent delivery, multi-session priorities and a single USB dispatch worker.
- [x] Add authenticated, loopback-only `POST /api/v1/events` with immediate HTTP 204 acceptance and separate device confirmation.
- [x] Add mutually exclusive MANUAL/CLAUDE_CODE dashboard controls and lifecycle status.
- [x] Add project/global install and uninstall tasks, backups, atomic settings writes, and tests for preserving existing settings.
- [x] Test event mappings against the installed Claude Code 2.1.241 hook set; omit `Interrupt`, which requires 2.1.335+.
- [ ] Run a live Claude Code lifecycle with the physical Wio and verify colors/sounds end to end.
- [ ] Verify hook timings and Wio state under concurrent real Claude sessions.
