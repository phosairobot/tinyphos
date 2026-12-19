# Codex interactive approval

Codex interactive approval is an optional project-level integration that lets the Wio Terminal present eligible permission requests. It is disabled by default and shares the existing one-request-at-a-time permission manager with Claude Code.

**M4.4a review notices:** Review-only requests return immediately with no hook decision, so Codex's native prompt is not held open for joystick input. If connected firmware advertises `permission_notice`, a separate Wio information notice displays a fixed operation category, agent, project and Review on Computer. Local joystick dismissal produces no response and cannot authorize or deny the operation. Correlated lifecycle resolution/cancellation or the bounded display timeout clears it. Firmware 0.9.5 is required for physical notice display; the owner must upload and validate it.

## Compatibility and native contract

The installed Codex CLI is `0.177.4`; `codex features list` reports `hooks` as stable. The native `PermissionRequest` command hook runs when Codex is about to ask for tool approval. It receives JSON on standard input, including `hook_event_name`, `session_id`, `cwd`, `tool_name`, and `tool_input` for the operation. The adapter does not depend on prompts, transcript files, or development-only APIs.

Codex hook output can return `hookSpecificOutput` with `hookEventName: "PermissionRequest"` and a decision behavior of `allow` or `deny`. tinyPhos emits one of these only after a correlated physical Allow Once or Deny. Review on Computer, unsupported operations, invalid input, another agent's active request, timeout, cancellation, bridge/USB failure, and disconnect return no decision; Codex continues its native approval workflow. This hook cannot be assumed to receive requests that Codex does not route through its approval prompt.

Official references: [Codex hooks](https://developers.openai.com/codex/hooks), [Codex hooks source](https://github.com/openai/codex/tree/main/codex-rs/hooks). The installed CLI version is the compatibility floor verified for tinyPhos. CLI fixtures and automated HTTP/USB-mock tests do not establish live CLI, IDE-extension, or Desktop-app compatibility. Those surfaces have not been independently validated.

## Project installation

In Setup, choose **Configure Codex → Install optional project interactive approval**, select the project, and confirm. This creates or updates only `.codex/hooks.json` entries targeting tinyPhos's `permission_adapter.py` for `PermissionRequest`, `Interrupt`, and `SessionEnd`. Existing Codex settings and other hooks are preserved and backed up. The normal Codex lifecycle hook remains separate. Uninstall removes only the tinyPhos permission adapter entries for those events and removes the project from tinyPhos's Codex permission registry.

Installation does not modify global Codex settings, Claude settings, approval policies, sandbox settings, or trust state. After installation, inspect and trust the project hook using Codex's own `/hooks` workflow. tinyPhos never uses a hook-trust bypass and never approves hooks on the user's behalf. If the project is not trusted or the hook is not approved by Codex, native behavior remains in effect.

Enable **Codex Interactive Approval** separately in the Control Center. This preference is independent of Claude Code's setting and defaults to off. Disabling it cancels an active Codex request fail-closed. AUTO mode may receive Claude Code and Codex lifecycle events at the same time, but only one physical permission interaction can be pending.

## Display and authorization

The shared authorization classifier remains unchanged. It can authorize only an operation already in its narrow explicit allowlist and only after the Wio displays the exact supported scope and the user confirms Allow Once. The existing safe directory-creation and read-only scopes remain subject to exact path, project, length, and display checks. The fixed operation categories shown for all other requests summarize the request and do not describe its full scope; they offer Review on Computer only. No operation creates a persistent grant.

The adapter sends the bridge only pseudonymous session IDs, a generated request ID, the project display label, and classifier-approved operation text or a fixed review label/category. It does not forward prompts, transcripts, arbitrary tool arguments, commands outside the approved display classifier, credentials, command output, or API keys. Codex `Interrupt` and `SessionEnd` hooks cancel a matching pending interaction. These events cannot guarantee detection of every abrupt subagent or process termination; expiry and failure always return to Codex without an allow decision.

## Troubleshooting

- Confirm the project contains `.codex/hooks.json` and that the hook command points to the current tinyPhos Python environment and adapter.
- In Codex, use `/hooks` to review/trust the project hook; do not bypass native trust.
- Confirm the project is registered and **Codex Interactive Approval** is enabled in the Control Center.
- Confirm the Wio is connected and its firmware advertises permission UI and scope display support.
- If a second permission request arrives while another is displayed, it is intentionally left to Codex's normal approval prompt.
- If any validation, connection, timeout, or correlation check fails, tinyPhos abstains. Continue using Codex's native prompt.

Physical response, timeout, and live Codex CLI validation are outstanding owner checks. No firmware changes are part of M4.4, so no firmware upload is required for this host-only increment.
