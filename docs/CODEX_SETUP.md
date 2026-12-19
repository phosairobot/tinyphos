# Codex setup

tinyPhos uses Codex's native command hooks. It does not start Codex for you or inspect conversation logs. The locally verified Codex CLI is `0.177.4`, and `codex features list` reports `hooks` as stable and enabled. This is the minimum version verified for this integration; older versions are not claimed as supported. Hardware testing confirmed that the Wio displays agent identities and state icons. Codex IDE-extension and Desktop runtime delivery have not been tested separately.

Host version: `0.18.0-multi-session-display`. Automatic session display requires firmware `0.10.0-multi-session-display`; host and firmware are updated together for this protocol.

## Supported surfaces

Codex documents hooks for local Codex CLI and its Desktop app hook review UI. The official page also describes hooks used by Codex Work. This project has only inspected the local CLI interface; IDE extension, Desktop runtime delivery, and Codex Work delivery have not been tested. Treat them as unvalidated.

Native Codex hook files are `CODEX_HOME/hooks.json` for user scope and `.codex/hooks.json` for a project. With no `CODEX_HOME`, Codex uses `~/.codex` on macOS and Linux and `%USERPROFILE%\.codex` on Windows. Project hooks are loaded only from trusted project layers. Setup preserves unrelated hook entries and creates a backup before editing.

Each hook command receives one JSON object on stdin. The documented common fields include `session_id`, nullable `transcript_path`, `cwd`, `hook_event_name`, and `model`. Turn events can include `turn_id`; tool events can include `tool_name`, `tool_use_id`, and `tool_input`; session start includes `source`; permission events include approval context. The adapter reads only the event name, session ID, and optional tool name/ID. It ignores cwd, transcript path, prompt, model, tool input/output, permission details, and all other fields. Commands run with the session working directory as their current directory. Each handler is configured with a two-second timeout.

## Install and trust

1. Start the tinyPhos Control Center and open **Settings** using the gear in the header. Select the **Codex** tab.
2. Choose **Project** scope, select a project folder with the host folder picker or enter its absolute path, then use **Install**, **Repair**, or **Verify** for lifecycle hooks. Optional project approval hooks are a separate action and remain disabled until enabled independently.
3. Use **Global** scope and choose **Install** or **Repair** only when user-wide scope is desired; confirm the change. Global installation applies in all projects using this account.
4. In Codex CLI, open `/hooks` and review/trust the tinyPhos hook definition. In the Desktop app, use its hook review controls if supported by that version. tinyPhos never grants trust or changes sandbox/approval policies.
5. Choose **CODEX** for Codex events only, or **AUTO** to coordinate Codex and Claude Code sessions together. Choose **MANUAL** to disable agent events.

The standalone Setup menu and platform launchers remain alternatives and recovery tools. They call the same host installation service as the Control Center.

Settings shows **Not Installed**, **Installed**, or **Update Required** for local hook configuration, plus a separate runtime registration status for project approval. **Installed** means the settings and registry were verified; it does not claim that Codex trusts or runs the hook. Follow Codex’s native hook review workflow when prompted. The standalone Setup output also prints the absolute path and verification result.

tinyPhos does not trust or enable hooks for you, does not alter approval or sandbox settings, and does not request a permission decision. The hook returns no output, so it cannot change the Codex approval decision. Codex hooks must be enabled in the Codex installation; current official documentation says hooks are enabled by default and can be disabled with `[features].hooks = false`.

## Event coverage

| Codex event | tinyPhos state | Notes |
|---|---|---|
| `SessionStart` | IDLE | Session starts or resumes |
| `UserPromptSubmit` | THINKING | Prompt contents are discarded |
| `PreToolUse` | WORKING | Tool name and tool ID only |
| `PostToolUse` | THINKING | Does not infer terminal failure from tool results |
| `PermissionRequest` | WAITING_USER | Observes an already requested approval; never decides it |
| `Stop` | DONE | Turn has stopped; this is not proof of task success |
| `Interrupt` | IDLE or remaining activity | Clears that session's pending attention and tool activity |
| `SessionEnd` | OFFLINE for that session | Codex runs it for the main thread on close/archive/delete or after 30 minutes idle; not an immediate tab switch signal |

Codex does not expose a corresponding general notification event here, so tinyPhos does not synthesize NOTIFICATION or SUCCESS. Subagent hooks are intentionally not mapped as separate sessions because hook inputs identify the parent session. Tool hooks are lifecycle signals, not an audit of every tool path. Claude Code exposes different events and coverage; its adapter remains independent.

In **AUTO** mode, session state is tracked separately for each source and session. WAITING_USER takes priority; WORKING takes priority over THINKING. Completion feedback is temporary and does not hide another active session. Active sessions are held in memory only. If a Codex process exits abnormally before `SessionEnd`, choose MANUAL then AUTO (or another mode) to clear the in-memory sessions.

## Uninstall and verify

Use the Codex configuration submenu and select uninstall for the same scope. The uninstaller removes only entries whose command points to tinyPhos's `hook_adapter.py`. Verify checks the selected scope. Claude Code configuration is untouched by Codex operations. After moving the tinyPhos folder, reinstall the hook in each configured scope so its absolute adapter path points to the new location.

## Privacy and troubleshooting

The adapter forwards only source, a pseudonymous session ID, event name, and safe tool identifiers to the authenticated loopback endpoint. It never forwards prompts, model output, source code, tool input/output, transcripts, or credentials. Calls have short timeouts and fail open if the bridge is unavailable.

- If no events arrive, check that the Control Center is running and the mode is CODEX or AUTO.
- Review hook trust in Codex with `/hooks`; untrusted hooks are skipped by Codex.
- Confirm the project is trusted and the hook file is in `.codex/hooks.json`, or check the configured `CODEX_HOME` for global installation.
- Use Setup diagnostics to inspect the local bridge and installed integration files.

Official references: [Codex hooks](https://developers.openai.com/codex/hooks) and [Codex CLI source hooks](https://github.com/openai/codex/tree/main/codex-rs/hooks). The upstream source link tracks the development branch; event behavior must be confirmed against the installed release before relying on newer events.
