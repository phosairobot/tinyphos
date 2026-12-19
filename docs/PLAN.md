# Implementation plan

## Milestone 4 — Interactive Agent Companion

### M4.1 — Permission request prototype

- [x] Keep permission results display-only; native hook approvals remain outside the scope of this milestone.
- [x] Verify Claude Code and Codex native `PermissionRequest` hooks. Both expose allow/deny decisions, but that makes a hook a security-sensitive decision surface.
- [x] Define a capability-gated, correlated bidirectional USB message design in [INTERACTIVE_COMPANION.md](INTERACTIVE_COMPANION.md); retain v1 `hello` and `set_state` unchanged.
- [x] Add simulated Control Center requests with request/session IDs, bounded lifetime, cancellation and explicit dashboard confirmation.
- [x] Keep the simulator isolated from Claude Code and Codex permission decisions.

### M4.2 — Physical interaction (implemented; hardware validated)

- [x] Add capability-gated `permission_ui` handshake and backward-compatible request, response, cancel, and async event ACK messages.
- [x] Add one blocking serial reader per bridge connection; command workers share its ACK routing and never read the serial port themselves.
- [x] Add a Wio permission panel and debounced 5-way input: up/down navigation, center confirmation, left cancellation, Review on Computer selected by default.
- [x] Extend the simulator to send a request to capable firmware and display the actual joystick response; retain dashboard-only choices.
- [x] Keep permission results display-only; do not connect them to native agent hooks.
- [x] Add host, firmware protocol/transport, joystick and renderer-preview checks.
- [x] The user confirmed physical validation of joystick navigation, USB permission responses, and the permission display on the Wio. This did not validate native agent approval integration.

### M4.3 — Claude Code interactive approval (prototype implemented; native/hardware validation pending)

- [x] Review the official `PermissionRequest` contract and the installed Claude Code 2.1.346. Keep the optional project hook separate from the lifecycle adapter.
- [x] Add project-only install, verify, and uninstall. The hook remains disabled until explicitly enabled in Control Center; native Claude trust and approval remain user-controlled.
- [x] Keep native decisions one-shot and correlated. M4.3b replaces the original test-command allowlist with a conservative structured classifier and scope display.
- [x] Return only explicit one-shot allow/deny decisions from a correlated joystick response. Review, unsupported input, concurrent requests, timeout, interruption, disconnect, or bridge failure abstains and returns control to Claude's native approval flow.
- [x] Add adapter, installer, manager, and disposable-project HTTP-to-mocked-USB end-to-end regression tests.
- [ ] Validate the enabled hook in a normal disposable-project Claude Code CLI session and physically confirm supported operation scopes on the Wio. Automated endpoint tests use documented hook fixtures and mocked USB.

### M4.3b — Real-world interactive approval (implemented; live/physical validation pending)

- [x] Replace the test-only command with structured classifiers for exact read-only Git summaries, `pwd`, supported project file reads, and single-destination `mkdir`/`mkdir -p` operations.
- [x] Display the Claude Code identity, project folder, and exact operation/destination for allow-once scopes; reject truncated or unsafe destinations.
- [x] Route every native PermissionRequest tool matcher to the adapter; keep unsupported requests private and display a review-only screen with no Allow or Deny actions.
- [x] Add capability-gated `permission_review_only` framing. Firmware predating this capability gets no generic request and the hook abstains directly to Claude.
- [x] Migrate existing Bash-only tinyPhos hook entries to the all-tool PermissionRequest matcher without changing sibling hook entries.
- [x] Add classifier, installer migration, review-only security, HTTP-to-mocked-USB, protocol parser, and firmware screen regression tests.
- [ ] Run a normal live Claude Code CLI task in a disposable project without custom ask rules, and verify joystick confirmation, denial, timeout, native fallback, and physical display behavior.
- [x] Recover the Wio after an earlier failed SAM-BA attempt and verify that it now reports firmware 0.9.2 with `permission_scope_display`.
- [ ] Physically validate review-only behavior on firmware 0.9.4, which includes `permission_review_only` and the negotiated operation-category display.

The permission display uses mutually exclusive NORMAL/PERMISSION modes. Eye rendering pauses while animation, blink, motion, audio, buttons, and USB processing continue; selection changes redraw only the affected rows.

Firmware `0.9.1-interactive-companion` and host `0.11.0-interactive-companion` are the M4.2 baseline. M4.2's dashboard simulator remains display-only; M4.3 and M4.3b add a separate opt-in Claude Code hook. M4.3d proposes firmware `0.9.4-informative-permissions` and host `0.12.4-informative-permissions`.

### M4.3d — Informative permission requests (implemented; physical validation pending)

- [x] Keep the existing joystick authorization allowlist unchanged and classify review-only presentation independently.
- [x] Add conservative fixed categories for file, directory, test/build, dependency, Git, network, shell, and other operations without forwarding commands, arguments, or paths.
- [x] Negotiate the `permission_categories` capability; older firmware and hosts retain the generic review screen.
- [x] Display the agent, project, permission notice, category summary, and Review on Computer using the production permission renderer.
- [x] Add classifier, privacy, protocol, display, and capability-negotiation regression tests and category previews.
- [x] Compile firmware `0.9.4-informative-permissions` with PlatformIO and run firmware host-side C++ tests.
- [ ] Upload and physically validate the permission category display; live agent tests remain for the project owner.

Presentation categories are informational summaries only and never alter which requests can receive joystick authorization.

### M4.4 — Codex interactive approval (implemented; native/hardware validation pending)

- [x] Add a dedicated Codex `PermissionRequest` adapter using the documented native JSON input/output contract; keep lifecycle event observation in its existing adapter.
- [x] Reuse the shared presentation and authorization classifiers and the single permission manager/USB request slot. The existing authorization allowlist is unchanged.
- [x] Add optional, disabled-by-default Codex project hooks for `PermissionRequest`, `Interrupt`, and `SessionEnd`; preserve other `hooks.json` entries and Codex trust decisions.
- [x] Add independent Codex enablement/status in Control Center and project install, verification, and uninstall in Setup.
- [x] Codex may return only an explicit correlated Allow Once or Deny; Review, unsupported input, concurrent requests, timeout, cancellation, disconnect, or bridge failure abstains to the normal Codex prompt.
- [x] Add native-fixture, privacy, installer, concurrent-agent, and HTTP-to-mocked-USB tests.
- [ ] Validate a trusted project hook in a live Codex CLI session and physically confirm Wio Allow Once, Deny, Review, timeout, interruption, and native fallback. Codex IDE/Desktop delivery is not validated separately.

Codex hook support has been checked against the installed CLI 0.177.4, where `hooks` is stable. Project hook trust must still be reviewed by the user in Codex; tinyPhos never bypasses that trust step.
Host version for this increment: `0.13.0-codex-interactive-approval`. Firmware remains `0.9.4-informative-permissions` and is unchanged.

### M4.4a — Nonblocking review notifications (implemented; owner validation pending)

- [x] Separate review-only informational notices from the one pending joystick approval slot for Claude Code and Codex.
- [x] Return no authorization decision immediately from review-only native hooks; queue bounded Wio notices asynchronously.
- [x] Clear notices on correlated lifecycle resolution, cancellation/disconnect, or bounded display timeout; local joystick dismissal sends no decision.
- [x] Give interactive approvals priority and gate notice delivery on the firmware `permission_notice` capability.
- [ ] Owner validation: upload firmware `0.9.5-nonblocking-review-notices` and test real Claude Code and Codex prompts with physical Wio hardware.

### M4.5/M4.5b — Production Control Center and web agent configuration (owner-tested)

- [x] Simplify the default dashboard for end users while retaining agent activity, readiness, permission status, theme, modes, and manual controls.
- [x] Add authenticated web configuration for Claude Code and Codex hooks using the shared Python installation service, with project/global lifecycle hooks and opt-in project-only approval hooks.
- [x] Provide native folder selection where supported, path fallback, verification, repair/update, and selective removal with backup and confirmation safeguards.
- [x] Owner tested web-based hook management. Automated tests cover installers, REST security, project paths, settings preservation, backups, uninstall, and platform-specific selection behavior.

### M4.6 — Interactive Companion stable release

- [x] Preserve the owner-tested M4.5b baseline as an archive and annotated stable tag.
- [x] Update release documentation and the source distribution package; report automated checks separately from hardware validation.
- [x] Integrate to `dev` after host tests, dashboard regression tests, firmware regression tests, PlatformIO build, and distribution audit passed.
- [x] Push the integration to `dev`; `main` remains unchanged.
- [ ] Keep live Claude/Codex permission decisions and firmware 0.9.5 review notices as project-owner physical/live validation items.

## Milestone 5 — Multi-session focus

### M5.1 — Multi-session manager

- [x] Track concurrent Claude Code and Codex sessions independently, including multiple sessions in one project, project basename, display label and last activity.
- [x] Keep session aliases pseudonymous; retain ended sessions briefly and mark long-silent sessions stale without persisting session identifiers.
- [x] Filter session cards and focus candidates by the existing agent mode while preserving single-session lifecycle behavior.
- [x] Keep the single correlated permission request slot and pause lifecycle dispatch while its physical approval screen is active.

### M5.2 — Web session control

- [x] Add session cards with state eyes, agent/project/session labels, last activity, permission status and device-confirmed focus.
- [x] Add Auto Focus priority and deterministic tie-breaking, dwell-based anti-flicker and project-session lock with permission override/restore.
- [x] Derive Session Lock from one in-memory session key; lock icons activate, transfer and release it. Restart always begins in Auto Focus.
- [x] Separate active and ended sessions; safely clear ended local records with tombstones for delayed hook events and automatic retention cleanup.
- [x] Add authenticated web controls, regression tests and responsive desktop/mobile previews.
### M5.2b — Session management UX simplification

- [x] Replace focus selectors and session buttons with direct accessible lock/unlock icons and a read-only focus status.
- [x] Show Active and Ended sessions separately; add safe per-session removal and Clear ended without affecting agent processes or history.
- [x] Preserve active permission records, correlate temporary focus overrides and restore a surviving lock or Auto Focus after resolution.
- [x] Update host API schema, dashboard previews, documentation and session/permission regression tests.
- [ ] Verify or repair project approval registration for the exact canonical root where prompts should appear, then review native hook trust; the inspected request returned `PROJECT_NOT_INSTALLED` before USB dispatch despite connected firmware capabilities.
- [ ] Project-owner physical validation remains required. Firmware upload is not required for this host-only change.

### M5.2f — Control Center settings simplification

- [x] Remove redundant Agent Activity from the main dashboard while retaining device, mode, sessions and active permission status.
- [x] Move Claude Code and Codex hook management into an accessible Settings dialog with agent tabs and project/global scope controls.
- [x] Show local hook installation separately from project runtime registration; show native trust guidance without persistent trust warnings on the dashboard.
- [x] Refresh desktop/mobile previews and setup documentation; retain authenticated configuration APIs and a single status poll.
- [x] Run all host and dashboard automated tests; firmware remains unchanged.

### M5.3 — Multi-session display

- [x] Add project name, selected session, active count, selected position and focus mode to a bounded USB display snapshot.
- [x] Render project, count, focus and session markers around the existing animated eyes and lifecycle icon; keep MANUAL free of session details.
- [x] ACK the selected snapshot, resynchronize after USB reconnect and preserve exclusive permission-screen priority/restoration.
- [x] Add incremental redraw and bounds tests, firmware-rendered previews, and update protocol, architecture and release notes.
- [x] Project owner confirmed successful physical validation of M5.3 on the Wio Terminal. The confirmation is recorded separately from automated checks; no unreported scenario detail is inferred.

### M5.4 — Joystick session navigation (deferred)

- [ ] Add physical session navigation with host-owned selection and ACK-confirmed focus. This is intentionally outside M5.3.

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
