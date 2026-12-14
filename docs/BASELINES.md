# Preserved firmware baselines

## Current firmware source: `0.8.1-emotional-eyes-fix`

This is the firmware source present in the project checkout and the baseline preserved by the documentation and distribution work. It has not been changed. No separate 0.8.1 archive is present in `backups/`.

## `0.7.1-claude-stable`

Archive: `backups/tinyphos-0.7.1-claude-stable.tar.gz`.

This archive remains the preserved host and firmware baseline for the 0.8.x renderer work. Renderer corrections do not replace or rewrite it.

This is the working Control Center and Claude Code integration baseline, captured before M2.5 emotional eye changes. The user confirmed the host integration works. The archive preserves firmware, host sources, configuration templates, documentation and tests, while excluding build output, Python virtual environments, caches, personal Claude settings, local secrets and nested backup archives.

## `0.6.1-audio-fix`

Archive: `backups/tinyphos-0.6.1-audio-fix.tar.gz`.

This source snapshot was created before host-only M2.4 changes. The first physical hardware pass was reported as successful. The extended audio collaudo is not complete, so buzzer patterns, mute behavior and long-run audio regression remain to be verified on the Wio. The archive excludes build output, Python virtual environments, caches and backup archives.
