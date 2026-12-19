# Claude Code interactive approval

This optional prototype lets the Wio Terminal answer a narrowly supported Claude Code permission request. It is separate from the lifecycle hook and is disabled by default. It does not replace Claude Code's native trust, permission, or approval controls.

**M4.4a review notices:** Review-only requests return immediately with no hook decision. When firmware advertises `permission_notice`, tinyPhos displays a separate informational notice on the Wio; dismissing it locally cannot allow or deny an operation. Correlated lifecycle completion/cancellation or the bounded notice timeout clears the display. Interactive Allow Once/Deny requests continue to use the single explicit approval slot. Physical validation of firmware 0.9.5 is still required.

## Compatibility and installation

The official Claude Code `PermissionRequest` command hook receives the tool name and input, but it does not include `tool_use_id`. tinyPhos therefore creates a one-use opaque request ID and correlates it with a stable pseudonymous alias of the native `session_id`. A physical response must match both IDs.

The locally installed Claude Code version is **2.1.350**. The project installer accepts tinyPhos's existing verified hook floor, **2.1.241 or newer**, after checking the locally installed CLI. `Interrupt` cleanup is installed only on **2.1.335 or newer**; `SessionEnd` is also registered for cleanup. Official references: [Claude Code hooks](https://code.claude.com/docs/en/hooks) and [Claude Code changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md).

Claude's documentation describes command hooks as available in the terminal, IDE extension, desktop app, and cloud sessions. tinyPhos verified the local CLI version and project hook configuration; it has not validated interactive approvals in the IDE extension, desktop app, or cloud sessions. Use the supported local CLI project workflow for this prototype.

In the Control Center, open **Settings → Claude Code**, choose **Project** scope, select the project, and choose **Install** for approval. This writes only `.claude/settings.local.json` in that project, creates a backup before changing it, preserves unrelated settings, and registers the dedicated permission adapter. The PermissionRequest matcher covers all tools so unsupported requests can reach the review-only notice; updating an earlier tinyPhos install migrates its Bash-only entry while preserving sibling hooks. Setup does not install this hook globally. Claude Code may ask you to trust the project or approve its hook; decide through Claude Code's own trust flow. tinyPhos does not approve or bypass that prompt.

The hook is still inactive until you open **Settings → Claude Code** and choose **Enable Claude approval**. Disable it at any time using the same control. To remove the hook, choose **Uninstall** in the project Approval section. Uninstall removes only entries pointing to tinyPhos's permission adapter. Lifecycle hooks remain unchanged.

## Supported request and device behavior

The display-bound classifier currently permits these operation classes:

```text
git status
git status --short
git status --porcelain
git diff --stat
git diff --name-only
pwd
Read of one supported source or documentation file inside the selected project
Create one new directory inside the selected project with `mkdir NAME` or `mkdir -p PATH`
```

For directory creation, the destination must be a new, non-hidden relative path inside the registered project; symlink traversal, absolute paths, parent escapes, existing targets, extra operands, shell operators, and paths too long to display are rejected for automatic allowance. The Wio shows the exact `mkdir` operation, destination path, project name, and Claude Code identity. Each center press authorizes only that one pending native operation.

Authorization classification remains limited to the existing exact, allowlisted operations. Separately, presentation classification maps review-only events to fixed categories such as **Running tests**, **Git push**, or **File modification**. Labels are conservative summaries; no command, arguments, file path, prompt content, or arbitrary text is sent to the device. Firmware advertising `permission_categories` maps known IDs to built-in labels and displays **Permission required**, **Operation category**, and **Review on Computer**. The category never enables Allow Once or Deny. Ambiguous operations use **Other operations**. Older firmware keeps the generic review screen. Press center to return no decision and leave Claude's native approval prompt in control. Supported operations retain **Allow Once**, **Deny**, and **Review on Computer** choices. Allow is one-shot and emits no `updatedInput` or `updatedPermissions`; no persistent rule is created.

The host waits for a correlated physical response for at most 40 seconds after the device acknowledges the display. Timeout, interruption, session end, cancellation, disconnect, malformed/expired response, duplicate ID, session mismatch, or bridge failure never returns allow. A review-only request ignores any Allow or Deny response even if received from an older or malformed client. Late responses are ignored. Only one physical request can be pending at a time; a simultaneous second permission request falls through to Claude's native prompt without replacing the displayed request.

### USB command concurrency

The bridge owns one USB command/ACK slot. A lifecycle state command already on the wire is allowed to finish or time out; a waiting permission request is then dispatched before queued lifecycle state changes. The host holds a bounded queue of up to eight commands, and a permission request's queue wait is capped by its remaining expiry. It never writes a second request before the current ACK. If the queue is full or the permission wait expires, the hook abstains with `USB_BUSY` and Claude's native approval flow remains responsible.

Before this serialization, `send_permission_request()` raised “A USB request is already pending” whenever `set_state(WAITING_USER)` was awaiting its ACK. The permission manager mapped that exception to `DEVICE_UNAVAILABLE`, even though the firmware was connected and had advertised permission UI; this is why the Wio showed `WAITING_USER` without the permission menu. The bridge now distinguishes `USB_BUSY` from `DEVICE_UNAVAILABLE` and records the command kind, queue wait and failure reason without logging operation arguments.

Native fallback depends on how Claude Code was started. In interactive CLI/IDE/desktop sessions, abstaining leaves the native permission decision in control. Claude Code documents that a `-p` run without a `--permission-prompt-tool` or Agent SDK `canUseTool` callback has no person or host available to answer a prompt; in that case, tinyPhos cannot create an interactive approval surface, and the request may be denied by Claude Code.

## Privacy and limitations

The adapter reads the documented hook JSON from stdin, classifies it locally, then forwards only an allowlisted operation label or a generic review marker, the project directory label, opaque request ID, pseudonymous session aliases, agent marker, expiry and project registration path to the authenticated loopback host. The approved display label is also sent over USB so the Wio can show the exact operation. It does not send prompts, model output, file contents, arbitrary tool arguments, credentials, or transcripts. Unsupported operation details are never forwarded.

The native event does not provide a tool-use identifier, so correlation is by the generated request ID plus session alias. Firmware **0.9.2-interactive-companion** advertises `permission_scope_display` for exact operation review; firmware **0.9.3-interactive-companion** additionally advertises `permission_review_only` for generic review notices. Earlier firmware fails open to Claude's own prompt when those capabilities are absent. Codex approval is not connected.

Host tests cover exact low-risk classifiers, generic review-only routing, hook matcher migration, privacy, failure/cancellation, and the disposable-project adapter-to-authenticated-HTTP-to-manager-to-mocked-USB path. The live Claude CLI and Wio test status is recorded in [the roadmap](PLAN.md); mocked serial results are not physical validation.

The Control Center reports whether the hook version/project registration and Wio capability are available, whether a request is pending, and its outcome/wait duration. Diagnostic logs contain event class and pseudonymous IDs only, not request contents.
