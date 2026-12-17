# Release notes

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
