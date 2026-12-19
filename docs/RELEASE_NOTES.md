# Release notes

## v0.18.0 — tinyPhos — Multi-Session Companion

- **Host:** `0.18.0-multi-session-display`
- **Firmware:** `0.10.0-multi-session-display`
- **Source distribution:** `tinyPhos-0.18.0.zip` (source only)
- **Physical validation:** The project owner confirmed successful M5.3 validation on the Wio Terminal. No individual physical test scenarios are claimed here beyond that confirmation.

Automated results below are separate from the owner's hardware confirmation. Compiled firmware is not included because the Seeed ArduinoCore-samd license audit is still outstanding. M5.4 joystick navigation is deferred.

## M5.3 — Multi-session display

- **Host:** `0.18.0-multi-session-display` (diagnostic schema 13)
- **Firmware:** `0.10.0-multi-session-display`
- **USB protocol:** `multi_session_display` capability; snapshot shares `set_state` and ACK

The host sends the selected session alias, project basename, active session count, selected position and Auto Focus/Session Lock mode together with lifecycle state. It validates the echoed snapshot before marking the Wio display confirmed and sends the latest snapshot after USB handshake. MANUAL sends an empty snapshot. The Wio renders project text below agent identity and small count/focus/session indicators in the footer while preserving the animated eyes, lifecycle profiles, expressions, motion and buzzer. Fixed buffers, bounded text and partial redraws avoid full-screen framebuffers and unchanged-value redraws. Permission and review screens retain exclusive display priority, and normal rendering resumes with the latest accepted snapshot.

### Verification

- Previous M5.2b firmware: **9,560 bytes RAM and 99,080 bytes Flash**.
- M5.3 firmware: **9,648 bytes RAM (4.9% of 196,608)** and **101,184 bytes Flash (19.9% of 507,904)**, an increase of 88 bytes RAM and 2,104 bytes Flash over M5.2b. The final stable build includes a small C++ initialization change required by GCC's `-Werror` check.
- Python host suite: **205 tests passed**; dashboard Node.js suite: **6 passed**; firmware host-side C++ suite: **10 executables passed**.
- Firmware-rendered previews generated: all nine lifecycle states across three eye styles, plus Auto Focus, Session Lock and MANUAL comparison.
- PlatformIO `seeed_wio_terminal` build: **PASS**. The project owner subsequently confirmed successful physical validation of M5.3 on the Wio Terminal. No firmware upload was performed during automated release preparation.

## M5.2b — Session management UX simplification

**Host:** `0.17.0-session-management` (diagnostic schema 12)

**Firmware:** unchanged (`0.9.5-nonblocking-review-notices`)

**USB protocol:** unchanged

Session focus now uses one lock icon on each active card. The focus indicator is derived from the valid in-memory lock; host restarts begin in Auto Focus. The dashboard separates active and ended sessions, highlights the ACK-confirmed session displayed on the Wio, and can clear only ended registry records. Removal leaves the agent process, project files and native history untouched. Tombstones reject delayed events for removed sessions. Active permission-correlated records are protected from removal.

The permission delivery investigation found a project-registration mismatch in the inspected host: interactive approval was enabled and the connected Wio negotiated the required permission capabilities, but the latest Claude request ended as `PROJECT_NOT_INSTALLED`. The request's canonical project root was absent from the installed-project registry, so the host correctly abstained before USB dispatch and preserved Claude's native prompt. Verify or repair the project approval installation for the exact project root in Agent configuration; review native hook trust there as well. No firmware upload is required for this failure.

### Automated verification

- Python 3.11.6 host suite: **198 tests passed**; includes dashboard Node.js v22.11.0 regressions (**6 passed**).
- Apple clang 17.0.0: all **10 firmware host-side C++ regression executables passed**.
- PlatformIO Core 6.2.0 build: **PASS**, environment `seeed_wio_terminal`; Atmel SAM 6.3.1, Seeed Arduino framework 1.8.2+sha.28c4ac5, ARM GCC 7.2.1.
- Firmware memory: **9,560 bytes RAM (4.9% of 196,608)** and **99,080 bytes Flash (19.5% of 507,904)**. No firmware source changed and no upload was performed.

Physical session-focus and permission-screen validation remain with the project owner.

## M4.6 — Interactive Companion stable release

**Host:** `0.15.0-web-agent-configuration`  
**Firmware:** `0.9.5-nonblocking-review-notices`  
**Source package:** `tinyPhos-0.15.0-web-agent-configuration.zip` (source only)

This release prepares the owner-tested M4.5b Control Center and web-based Claude Code/Codex hook management for integration. It preserves existing device, mode, activity, permission and manual controls. The setup page uses the shared Python installers and displays configuration verification separately from native trust or runtime readiness. Standalone setup and launchers remain available for recovery.

### Confirmed hardware and owner validation

- The project owner successfully tested web-based hook management (M4.5b).
- Prior hardware confirmations remain: Wio joystick navigation and display-only USB permission responses (M4.2), and agent identity/state display (Milestone 3).
- These confirmations do not establish live native permission decisions or physical review-notice behavior for firmware 0.9.5.

### Automated release checks

- Host: Python 3.11.6; **169 tests passed** (`python3 -m unittest discover -s host -p 'test_*.py'`).
- Dashboard: Node.js v22.11.0; **4 interface regression tests passed** (`node --test host/dashboard/test_dashboard.js`).
- Firmware regression: Apple clang 17.0.0; **10 C++11 regression executables passed**.
- PlatformIO Core 6.2.0 build: **PASS**, environment `seeed_wio_terminal`; Platform Atmel SAM 6.3.1, Seeed Arduino framework 1.8.2+sha.28c4ac5, ARM GCC 7.2.1.
- Firmware memory: **9,560 bytes RAM (4.9% of 196,608)** and **99,080 bytes Flash (19.5% of 507,904)**.
- Distribution: **PASS**, 159 source files; ZIP CRC/member/path checks, secret/local-artifact exclusions, personal-path scan, extraction, and `setup.py --help` smoke test passed. Package SHA-256: `59f6eb9f393f6a1fdc469d6c3722202d9b98f83528c0aabd6a3e49f8a7504d87`.

No firmware source or USB protocol changes are part of this release preparation. PlatformIO built firmware only; it was not uploaded to hardware.

### Remaining live and physical validation

- Upload firmware `0.9.5-nonblocking-review-notices` and confirm review-only notifications on the Wio with real Claude Code and Codex prompts.
- Validate enabled project approval hooks in live Claude Code and Codex CLI sessions, including allow-once, deny, review/native fallback, timeout, interruption and disconnect behavior.
- Codex IDE/Desktop delivery remains unverified. These checks are project-owner validation and were not performed as part of the automated release build.
