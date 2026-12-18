# Claude Code Integration Setup

Host version: `0.16.0-multi-session-manager`. The supported agent-display firmware baseline is `0.9.0-agent-display`; firmware `0.8.1` remains compatible with state control and does not display agent identities.

## Compatibility

The installed CLI was checked as Claude Code `2.1.241`. The installer detects the installed version and registers the event set supported by that version. It includes SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, PostToolUseFailure, PermissionRequest, PermissionDenied, Notification, SubagentStart, SubagentStop, TaskCompleted, Stop, StopFailure, SessionEnd, Elicitation and ElicitationResult. It does not configure Interrupt: Claude Code requires `2.1.335` or newer for that event. If you upgrade Claude Code, rerun the installer to refresh the supported event set.

Versions earlier than `2.1.241` are refused because this is the oldest version for which the complete configured event set was verified in this project.

The adapter uses command hooks, which receive a JSON payload on stdin. It extracts only the event name, an opaque SHA-256 session alias, and optional allowlisted metadata (`tool_name`, `tool_use_id`, `agent_id`, `notification_type`). It does not forward prompts, tool input/output, command text, transcript paths, filenames, file content, notification message/title, or credentials. Notification types `permission_prompt`, `elicitation_dialog`, and `elicitation_url_dialog` map to WAITING_USER; `idle_prompt` returns the session to IDLE; other notification types map to a temporary NOTIFICATION. `Elicitation` and user-facing tools such as `AskUserQuestion` and `ExitPlanMode` map to WAITING_USER; `ElicitationResult` resumes THINKING. `TaskCompleted` means Claude declared a task complete, not that tinyPhos independently verified it.

Hooks run synchronously with a 2 second Claude hook timeout and 250 ms limits per localhost HTTP exchange. This keeps event ordering observable for paired tool-start/tool-finish events. Claude Code supports background command hooks, but those return control before the event reaches the host and concurrent completions can reorder lifecycle updates; this integration does not set `async: true`. When the Control Center is absent, the adapter fails open after short HTTP timeouts and prints nothing.

## Python environment

Python 3.9 or newer is required. On macOS/Linux run `python3 setup.py`; on Windows PowerShell run `py -3 setup.py`. Choose **1 — Install / Update Host Environment**, or use `python3 setup.py --action install-env` / `py -3 setup.py --action install-env`. This creates `host/.venv` and installs `host/requirements.txt`. That file contains pyserial for the USB bridge; the hook adapter and installer use the Python standard library.

To set it up from a terminal:

macOS / Linux:

```bash
python3 setup.py
# Select 1 to install/update dependencies.
```

Windows PowerShell:

```powershell
py -3 setup.py
```

The setup manager always runs host dependencies through `host/.venv`; manual activation is optional.

## Start the host and enable lifecycle control

1. Run `python3 setup.py` (macOS/Linux) or `py -3 setup.py` (Windows) and select **5 — Start Control Center**, or use **Tasks: Run Task → tinyPhos — Start Control Center** in VS Code. The browser opens at `http://127.0.0.1:8765` after the local health check succeeds. Open **Settings** with the gear in the header and choose the **Claude Code** tab to configure hooks.
2. Connect the Wio and wait for the USB connection to be confirmed.
3. In the Control Center, choose **CLAUDE CODE** to enable Claude Code events, **MANUAL** to disable automatic events, or **AUTO** to accept events from Claude Code and Codex together. The nine manual state buttons are hidden while automatic mode owns state control.
4. Install hooks explicitly using the project or global installation steps below.
5. Start or restart Claude Code in the intended project. Use `/hooks` to inspect loaded hooks. In AUTO mode, the display can coordinate Claude Code and Codex sessions at the same time.

Claude hook processes make a short localhost HTTP request and exit. They do not open serial and do not wait for a USB ACK. The bridge's lifecycle worker sends one semantic `set_state` at a time; the Control Center distinguishes the desired state from a state confirmed by the Wio. HTTP 204 means accepted by the host, not delivered to the device.

## Install for one project

The recommended path is **Start → Settings → Claude Code** in the Control Center. Choose **Project** scope and select a folder using the host's native picker, or enter its absolute path. Use **Install**, **Repair**, or **Verify** for lifecycle hooks. The service calls the existing Python installer, which writes only to that project's `.claude/settings.local.json`, preserves existing settings and hooks, creates a backup before atomic replacement, and verifies the configured hooks. Paths with spaces are supported.

Optional interactive approval is a separate **Install optional approval** action and remains disabled until its independent switch is enabled. It is project-only. This installs a hook; it does not trust or enable that hook in Claude Code. Review trust with Claude Code's native `/hooks` workflow. Use **Remove lifecycle** or **Remove approval** to selectively remove the chosen tinyPhos entries after confirmation.

The standalone Setup menu and platform launchers remain alternatives and recovery tools. They use the same host installation service. VS Code task and terminal workflows below remain available.

For terminal use, pass the target project's absolute path (quote paths containing spaces):

```bash
"host/.venv/bin/python" host/integrations/claude_code/install_hooks.py install \
  --scope project --project "/absolute/path/to/your project"
```

On Windows use `host\.venv\Scripts\python.exe`. The generated hook command quotes the interpreter and adapter paths using the platform's command-line quoting rules.

## Install globally

The global hook applies across Claude Code projects for this user. In **Settings → Claude Code**, choose **Global** scope, then **Install** or **Repair** and explicitly confirm. This modifies only `~/.claude/settings.json`, preserves existing settings and hooks, creates a timestamped backup, and verifies the written entries. Trust review remains in Claude Code. The standalone **Install Claude Hooks (Global)** alternative also requires confirmation.

Equivalent terminal command, with the project virtual environment active:

```bash
python host/integrations/claude_code/install_hooks.py install --scope global
```

Review the printed target and backup path. If your Claude installation uses a custom config directory, place settings in its configured location instead; the installer currently targets the standard `~/.claude` path.

## Uninstall

In **Settings → Claude Code**, choose **Project** scope, select the project, and choose **Uninstall** for lifecycle or approval. Confirm the removal. The standalone Setup menu and VS Code task **tinyPhos — Uninstall Claude Hooks (Project)** remain alternatives. Removal targets only the selected project's `.claude/settings.local.json`, removes entries pointing to this tinyPhos adapter, preserves unrelated hooks and settings, and creates a backup before the atomic update. Project removal never edits global Claude settings.

Terminal equivalent for one selected project:

```bash
python host/integrations/claude_code/install_hooks.py uninstall --scope project \
  --project "/absolute/path/to/your project"
```

For global removal, choose **Global** scope in **Settings → Claude Code**, then select **Uninstall** and confirm. The standalone Setup menu or `python3 setup.py --action uninstall-global-hooks` remain recovery alternatives. Each removes only tinyPhos entries from `~/.claude/settings.json`.

Uninstalling hooks does not change the Control Center mode; select MANUAL or disable automatic integration separately.

## VS Code tasks

- **tinyPhos — Start Control Center** starts the persistent USB owner and opens the dashboard.
- **tinyPhos — Stop Control Center** stops only the tinyPhos-owned bridge.
- **tinyPhos — Open Dashboard** opens the local UI.
- **tinyPhos — Install Claude Hooks (Project)** prompts for the target project directory and installs only there.
- **tinyPhos — Install Claude Hooks (Global)** requests explicit global confirmation.
- **tinyPhos — Uninstall Claude Hooks (Project)** prompts for one project and removes tinyPhos hooks only from that project's local settings.
- **tinyPhos — Uninstall Claude Hooks (Global)** is separate and always asks for global confirmation.
- **tinyPhos — Test Claude Integration** runs the host unit tests; it does not call Claude or send USB commands.

## Event and session behavior

The integration keeps session state in memory and aggregates active sessions with this priority: WAITING_USER, ERROR, WORKING, THINKING, IDLE, OFFLINE. Parallel tool and subagent starts keep a session WORKING until tracked work completes. DONE, SUCCESS, ERROR, and NOTIFICATION are temporary overlays; they expire after a few seconds and newer work in the same session clears stale cues. Idle notifications return to IDLE and do not produce another DONE cue. A SessionEnd only makes the aggregate OFFLINE when no other session remains active.

There is no periodic serial traffic, heartbeat, host-side telemetry, persistent database, or age-based session expiry. If Claude terminates abnormally without SessionEnd, the host cannot know immediately; the session remains in memory until a restart or explicit lifecycle event. Disconnected Wio events do not accumulate as a serial backlog; after reconnect, the manager synchronizes the latest aggregate state. Some transient sound cues can expire while disconnected and are intentionally not replayed.

## Troubleshooting

- **Hook not listed in `/hooks`:** restart Claude Code and check that the settings file was written to the project currently open. Inspect the installer output and the timestamped backup.
- **Installer says Claude Code is unavailable:** install or put `claude` on PATH; version detection is required to avoid generating hooks for unsupported events.
- **Hook fires but Control Center shows disabled:** select CLAUDE CODE. MANUAL disables the automatic integration; the hook remains observational and exits normally.
- **Host unavailable:** start Control Center first. The adapter exits 0 after a short timeout when localhost or the token endpoint is unavailable; Claude continues normally.
- **Wio unavailable or USB request times out:** host events can still be accepted, but no device confirmation is shown. Reconnect the Wio in the dashboard. Old transient notifications are discarded rather than played late.
- **Manual buttons disabled:** choose MANUAL mode. Automatic and manual state controls cannot issue conflicting commands.
- **Previous hook install:** select **Uninstall Claude Hooks (Project)** and choose the project that was previously configured. This removes only entries pointing to this checkout's adapter. Use **Uninstall Claude Hooks (Global)** only if the global settings file was explicitly configured.
- **Existing hook settings were rejected:** malformed JSON or a non-list entry for an event is left untouched. Repair that settings entry manually, rerun the installer, and keep the backup.

## References

The hook event schema and input behavior follow the official [Hooks reference](https://code.claude.com/docs/en/hooks), [Hooks guide](https://code.claude.com/docs/en/hooks-guide), and [Settings documentation](https://code.claude.com/docs/en/settings).
