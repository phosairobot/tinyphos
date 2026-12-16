# Claude Code interactive approval

This optional prototype lets the Wio Terminal answer a narrowly supported Claude Code permission request. It is separate from the lifecycle hook and is disabled by default. It does not replace Claude Code's native trust, permission, or approval controls.

## Compatibility and installation

The official Claude Code `PermissionRequest` command hook receives the tool name and input, but it does not include `tool_use_id`. tinyPhos therefore creates a one-use opaque request ID and correlates it with a stable pseudonymous alias of the native `session_id`. A physical response must match both IDs.

The locally installed Claude Code version during this validation was **2.1.350**. The project installer accepts tinyPhos's existing verified hook floor, **2.1.241 or newer**, after checking the locally installed CLI. `Interrupt` cleanup is installed only on **2.1.335 or newer**; `SessionEnd` is also registered for cleanup. Official references: [Claude Code hooks](https://code.claude.com/docs/en/hooks) and [Claude Code changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md).

Claude's documentation describes command hooks as available in the terminal, IDE extension, desktop app, and cloud sessions. tinyPhos verified the local CLI version and project hook configuration; it has not validated interactive approvals in the IDE extension, desktop app, or cloud sessions. Use the supported local CLI project workflow for this prototype.

In **Setup → Configure Claude Code**, choose **Install interactive approval (project)** and select the project. This writes only `.claude/settings.local.json` in that project, creates a backup before changing it, preserves unrelated settings, and registers the dedicated permission adapter. Setup does not install this hook globally. Claude Code may ask you to trust the project or approve its hook; decide through Claude Code's own trust flow. tinyPhos does not approve or bypass that prompt.

The hook is still inactive until you open the Control Center and choose **Enable Claude Interactive Approval**. Disable it at any time using the same control. To remove the hook, choose **Uninstall interactive approval** in the project setup submenu. Uninstall removes only entries pointing to tinyPhos's permission adapter. Lifecycle hooks remain unchanged.

## Supported request and device behavior

The display-bound classifier currently accepts only these read-only operation classes:

```text
git status
git status --short
git status --porcelain
git diff --stat
git diff --name-only
pwd
Read of one supported source or documentation file inside the selected project
```

The Wio displays the actual Claude Code agent, project directory name, and full operation scope. For a file read, the screen shows the complete project-relative path and, when provided, the complete line range. Project names or operation labels that do not fit are rejected instead of truncated. File reads must resolve inside the selected project, use a supported source/documentation extension, and avoid hidden or sensitive-looking paths. Bash input must match one exact command token sequence, run from the project root, and contain no extra arguments or shell operators. Writes, edits, tests/build commands, arbitrary shell, secret-like paths, and every unsupported or ambiguous request abstain to Claude Code. This remains a conservative prototype, not a general-purpose approval classifier.

Use the joystick to select **Allow Once**, **Deny**, or **Review on Computer**, then press center to confirm. Allow returns one native allow decision for the current tool input; it does not include `updatedInput` or `updatedPermissions` and does not create a persistent permission rule. Deny returns a deny decision for that request only. Review returns no decision, leaving the native Claude Code approval prompt in control.

The host waits for a correlated physical response for at most 40 seconds after the device acknowledges the display. USB delivery has its own existing command timeout. Timeout, interruption, session end, cancellation, disconnect, malformed/expired response, duplicate ID, session mismatch, or bridge failure never returns allow. Late responses are ignored. Only one physical approval can be pending at a time; a simultaneous second request abstains.

Native fallback depends on how Claude Code was started. In interactive CLI/IDE/desktop sessions, abstaining leaves the native permission decision in control. Claude Code documents that a `-p` run without a `--permission-prompt-tool` or Agent SDK `canUseTool` callback has no person or host available to answer a prompt; in that case, tinyPhos cannot create an interactive approval surface, and the request may be denied by Claude Code.

## Privacy and limitations

The adapter reads the documented hook JSON from stdin, classifies it locally, then forwards only the allowlisted operation label, the project directory name, opaque request ID, pseudonymous session aliases, agent marker, expiry and project registration path to the authenticated loopback host. The approved display label is also sent over USB so the Wio can show the exact operation. It does not send prompts, model output, file contents, arbitrary tool arguments, credentials, or transcripts. Unsupported operation details are never forwarded.

The native event does not provide a tool-use identifier, so correlation is by the generated request ID plus session alias. Firmware **0.9.2-interactive-companion** advertises the `permission_scope_display` capability; earlier firmware can still display M4.2 simulator requests but cannot be used for native interactive approval. The single pending-device-request policy means concurrent permission requests fail open to Claude's own prompt. Codex approval is not connected.

Host tests include documented native fixtures, classifier allow/abstain cases, installer preservation/idempotency checks, failure and cancellation cases, and a disposable-project end-to-end route through the adapter, authenticated HTTP handler, approval manager and mocked serial transport. The integration test sends a normal read-only `git status --short` request and executes it in the disposable repository after a mocked physical response. The live CLI and physical approval validation results are recorded in the M4.3b section of [the roadmap](PLAN.md); the mocked test does not replace physical timeout, disconnect, or fallback checks.

The Control Center reports whether the hook version/project registration and Wio capability are available, whether a request is pending, and its outcome/wait duration. Diagnostic logs contain event class and pseudonymous IDs only, not request contents.
