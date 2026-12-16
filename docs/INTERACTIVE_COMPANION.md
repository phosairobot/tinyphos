# Interactive Agent Companion — M4.1 / M4.2

M4.3 adds a separate, opt-in Claude Code PermissionRequest adapter. See [Claude Code interactive approval](CLAUDE_INTERACTIVE_APPROVAL.md) for its restricted prototype scope, installation, and native security boundary. Codex remains lifecycle-only.

## Scope and security boundary

M4.2 extends the Control Center simulator to the Wio Terminal. A simulated request can be sent to compatible firmware, navigated with the 5-way switch, and confirmed with the center press. The dashboard-only choice path remains available without hardware. All choices remain simulation results: they are never sent to Claude Code or Codex and cannot approve an agent action.

This boundary is deliberate. `Allow Once` is an authorization decision. A future adapter must pass it back only through the documented native permission hook, after an explicit press on the device, and only for the exact pending request. `Deny` must likewise be tied to that request. `Review on Computer` must make no decision and leave the normal agent approval UI in control. A timeout, disconnect, unknown ID, malformed reply, or lost session must never become an allow.

Do not install such hooks automatically as trusted. Keep the existing native hook review/trust flows and native approval policy. No tinyPhos hook may change sandbox settings, persist an allow rule, or alter tool arguments.

## Native API findings

Claude Code documents `PermissionRequest` hooks for command approvals. A hook can return an allow or deny decision; a hook can also return no decision so that the normal prompt remains responsible. This is a security-sensitive hook output and is distinct from merely observing lifecycle events. Hook behavior is documented for Claude Code CLI, IDE integrations and desktop app hook runtime; exact availability still depends on the installed version and host policy. See the [Claude Code hooks reference](https://code.claude.com/docs/en/hooks).

Codex documents a `PermissionRequest` hook event with `session_id`, `turn_id`, `tool_name`, and tool input fields. Its output can allow, deny, or abstain so the normal Codex approval prompt continues. In the documented combination of matching hook results, a deny wins, while an allow suppresses the normal prompt. Non-managed hook definitions must be reviewed and trusted before execution. See [Codex Hooks](https://developers.openai.com/codex/hooks).

Codex App Server has a separate bidirectional JSON-RPC interface for clients that start and manage Codex conversations and respond to approval requests. It is the integration surface used by rich clients such as the Codex IDE extension, but it would require tinyPhos to own or launch an app-server client. M4.1 does not introduce that client or wrap Codex. See [Codex App Server](https://developers.openai.com/codex/app-server).

## Proposed USB design

Retain JSON Lines v1 framing, the current handshake, `set_state`, ACK matching, and the one-pending-request rule. Add a new `permission_ui` capability only in firmware that implements this exchange. A host must not send permission messages unless the capability was received in the matching hello ACK. Older firmware continues to handle existing messages; older hosts ignore the extra capability and send no new message.

Illustrative host-to-device request:

```json
{"v":1,"id":"usb-transaction-id","type":"permission_request","request_id":"opaque-request-id","session_id":"pseudonymous-session-id","agent":"CODEX","description":"Simulated tool permission request","expires_in_s":45}
```

The request carries no prompt, command, tool arguments, file paths, output, or credential. `request_id` is unique for one pending approval, independent of the USB transaction ID. `session_id` is a short-lived pseudonymous alias; it associates an answer with the originating session without exposing the native session ID. The device ACK only confirms receipt and display eligibility; it does not mean that a choice was made.

Device-to-host response, emitted only after the user presses the physical center button to confirm the highlighted choice:

```json
{"v":1,"id":"perm-opaque-request-id","type":"permission_response","request_id":"opaque-request-id","session_id":"pseudonymous-session-id","choice":"deny"}
```

The host ACKs async permission events using the event ID. The firmware retains only one pending event ACK ID. Permission command ACKs remain separate, correlated USB transactions; the bridge reader handles both command ACKs and async events through one serial owner. Responses are one-shot and tied to the exact outstanding request and session. The host rejects unknown, duplicate, expired, canceled, and mismatched-session responses. No choice is inferred from navigation, button release, disconnect, timeout, or reboot. `Review on Computer` is a simulation choice only; no native prompt is changed.

The Wio shows the agent name, a short generic description, and the three choices. Up/down moves the highlight, center confirms, and left cancels. The initial selection is always `Review on Computer`. No command, tool arguments, prompt text, paths, or output is sent to the device. NORMAL and PERMISSION are mutually exclusive display modes: entering the permission screen clears the previous frame once, then draws the menu once; navigation redraws only the old and new selected rows. Eye drawing and agent chrome pause while the menu is visible, while gaze/IMU processing, eye expression and blink scheduling, buzzer updates, physical buttons, and USB communication continue. Leaving the menu invalidates and draws the current eye display and agent chrome once. Existing A/B/C button behavior is retained.

## Request lifecycle

- At most one permission interaction is active on the device. It is held in RAM only.
- Generate a cryptographically random request ID per approval and a source-scoped session alias. Do not reuse the agent's raw ID as the USB ID.
- Start a finite deadline capped by the shorter of the native hook deadline and a product maximum. Timeout clears the panel and returns no decision to the agent.
- A newer request cannot replace a live request silently. Reject it as busy or cancel the previous request explicitly before presenting the new one.
- Agent interruption, hook cancellation, session end, host disconnect, mode change, or request timeout invalidates the associated request ID. Late physical confirmation is ignored.
- A confirmed response consumes the request ID before forwarding the result, preventing duplicate authorization.
- Keep approval state separate from lifecycle state so the existing eye state manager and its priority policy remain unchanged.

The bridge owns one blocking serial reader for the connection. It reads newline-terminated frames and routes matching ACKs to the single outstanding command worker; asynchronous permission responses are correlated to the in-memory simulator independently, then ACKed by the same serial owner under the bridge lock. There is no heartbeat, timer-driven serial poll, or second serial-port owner. A normal lifecycle command can proceed after the permission-request ACK while the device waits for joystick input.

## Prototype usage

Open the Control Center and use **Simulate Permission Request**. For dashboard-only testing, select a choice and use **Confirm Choice**. For physical testing, connect a Wio that advertises `permission_ui`, then select **Send to Wio**. The device starts on Review on Computer. Navigate with up/down; center confirms; left cancels. The dashboard displays the device response and identifies it as a device result. Requests have generated IDs, a pseudonymous demo session ID, a 60-second deadline, and no persistent state.

## Compatibility and limitations

- Firmware reports `permission_ui` in hello capabilities. M4.3b firmware 0.9.2 adds `permission_scope_display`; native approval requires this capability so the Wio can show the complete operation and project. The display-only simulator continues to work with earlier permission UI firmware. Older firmware remains usable for lifecycle and identity; older hosts ignore the extra capability and continue existing messages unchanged.
- Host tests use a mocked serial port. They validate message routing and ACK correlation, not physical USB timing or switch behavior.
- The user confirmed the M4.2 physical Wio interaction works. That validation does not cover the M4.3 native Claude Code approval hook, which still needs a separate hardware check.
- A physical disconnect while the bridge is still running sends a correlated `permission_cancel` before closing when possible. Abrupt cable removal or host crash cannot send a cancel; the on-device deadline clears the simulated prompt and no approval is produced.
- Native hooks can return decisions, but that does not make an external device automatically safe or authorized. Hook trust, user confirmation, enterprise policy, sandboxing, and normal agent authorization remain authoritative.
- Codex IDE and desktop support depends on their loading the same local hooks in a trusted environment. This project has not validated permission decisions in those surfaces.
- tinyPhos does not start Codex App Server or replace the Codex client.
- The M4.3b Claude Code adapter forwards only classified read-only operation labels, project names, opaque IDs, and limited routing metadata. Writes, arbitrary shell, and unsupported or truncated scopes abstain to Claude Code. See the dedicated guide for the classifier's supported operations and remaining validation.

## Hardware validation checklist

- Verify old host + old firmware and new host + firmware without `permission_ui` capability retain the existing hello/state behavior.
- Verify capability-gated request and response framing, ACK IDs, duplicate rejection, expiry, cancel, disconnect, and late-response rejection using a serial mock before attaching hardware.
- On the Wio, verify each directional switch input and center press with debounce; confirm no choice is made without the center press.
- Confirm there is no text flicker while waiting; navigation changes only the two affected rows and leaves no remnants.
- Confirm eye blink scheduling, tilt, shake, IMU sampling, buzzer patterns, physical buttons, and lifecycle state continue while the menu is visible; verify the current eyes, identity, and icon restore cleanly on exit.
- Confirm timeout and cancellation affect only the simulator and never grant agent permission.
- Verify a physical response reaches only the matching simulated request and is consumed once; check its event ACK is accepted before disconnecting.
- Repeat with no USB host, a bridge restart, a firmware reset, two concurrent agent sessions, and a stale response.
