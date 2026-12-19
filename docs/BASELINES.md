# Preserved firmware baselines

## M5.3 stable release baseline — host `0.18.0-multi-session-display`, firmware `0.10.0-multi-session-display`

Validated feature baseline: commit `9d362e34db7f0e0ea77b2f814b9e55e8def98d37`. The project owner confirmed successful physical validation of M5.3 on the Wio Terminal; this is recorded separately from automated checks and does not imply unreported scenario coverage. The final stable firmware build uses 9,648 bytes RAM and 101,184 bytes Flash; M5.2b measured 9,560 bytes RAM and 99,080 bytes Flash. See `RELEASE_NOTES.md` for automated results. The release distribution is source-only; compiled firmware is withheld pending the third-party license audit.

## Owner-tested interactive companion baseline — host `0.15.0-web-agent-configuration`, firmware `0.9.5-nonblocking-review-notices`

Source archive: `backups/tinyPhos-0.15.0-web-agent-configuration.tar.gz`; SHA-256: `79fbd3ca1622f891dff7b9160a2091407f4861cb5c758472e189ef83469f4da4`. Annotated tag: `stable-0.15.0-web-agent-configuration`. This captures the owner-tested M4.5b source before M4.6 release-documentation changes. It contains source only, not compiled firmware. The M4.6 PlatformIO build size is reported in `RELEASE_NOTES.md`.

## Stable multi-agent baseline — host `0.10.1-handshake-diagnostics`, firmware `0.9.0-agent-display`

The hardware-validated source baseline is Git commit `430cbd9` on `feature/codex-integration`. A local source archive is stored at `backups/tinyphos-0.10.1-multi-agent.tar.gz`; it contains tracked source only and is excluded from distribution archives. SHA-256: `83ca4f5e3c4f4c75cfc198c927a53aeb90d6703b7fff26a69ccdc3a7c4c73b94`. The Wio displays agent identities and state icons; Claude Code and Codex events share the host bridge and AUTO coordination. Host tests passed (91); firmware host-side tests and PlatformIO build passed. The baseline uses 9,208 bytes static RAM and 93,392 bytes Flash. No compiled firmware is included in the source archive.

## Firmware source baseline: `0.8.1-emotional-eyes-fix`

This historical baseline is preserved at Git commit `2270198` on `feature/codex-integration` and in a local Git bundle made before the agent-display changes. The Wio Terminal PlatformIO build measured 8,984 bytes static RAM and 90,848 bytes Flash before the change. It remains available for renderer comparison.

## `0.7.1-claude-stable`

Archive: `backups/tinyphos-0.7.1-claude-stable.tar.gz`.

This archive remains the preserved host and firmware baseline for the 0.8.x renderer work. Renderer corrections do not replace or rewrite it.

This is the working Control Center and Claude Code integration baseline, captured before M2.5 emotional eye changes. The user confirmed the host integration works. The archive preserves firmware, host sources, configuration templates, documentation and tests, while excluding build output, Python virtual environments, caches, personal Claude settings, local secrets and nested backup archives.

## `0.6.1-audio-fix`

Archive: `backups/tinyphos-0.6.1-audio-fix.tar.gz`.

This source snapshot was created before host-only M2.4 changes. The first physical hardware pass was reported as successful. The extended audio collaudo is not complete, so buzzer patterns, mute behavior and long-run audio regression remain to be verified on the Wio. The archive excludes build output, Python virtual environments, caches and backup archives.
