# Interactive Agent Companion — M4.1

## Scope and security boundary

M4.1 explores how a Wio Terminal could present a pending agent permission request and collect an explicit physical choice. The current proof of concept is confined to the Control Center: it creates a simulated request and records a simulated choice in memory. It does not open USB, read or write agent hook decisions, or affect Claude Code or Codex.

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
{"v":1,"id":"usb-transaction-id","type":"permission_request","request_id":"opaque-request-id","source":"codex","session_id":"pseudonymous-session-id","expires_in_s":45,"choices":["allow_once","deny","review_on_computer"]}
```

The request carries no prompt, command, tool arguments, file paths, output, or credential. `request_id` is unique for one pending approval, independent of the USB transaction ID. `session_id` is a short-lived pseudonymous alias; it associates an answer with the originating session without exposing the native session ID. The device ACK only confirms receipt and display eligibility; it does not mean that a choice was made.

Illustrative device-to-host response, emitted only after the user presses the physical center button to confirm the highlighted choice:

```json
{"v":1,"id":"usb-response-id","type":"permission_response","request_id":"opaque-request-id","session_id":"pseudonymous-session-id","choice":"deny"}
```

Responses are one-shot and tied to the exact outstanding request and session. The host rejects unknown, duplicate, expired, canceled, mismatched-session, and late responses. No choice is inferred from navigation, button release, disconnect, timeout, or reboot. `Review on Computer` means “abstain”; the native prompt remains in charge. The host then delivers a hook result only if the relevant native API and current policy explicitly support it. An abstention is never encoded as allow.

The Wio can show a compact request panel with `Allow Once`, `Deny`, and `Review on Computer`; up/down or left/right moves selection, center confirms, and a separate back action cancels. No tool arguments are shown. The existing display region and eye renderer need a layout feasibility pass before firmware changes: the eyes occupy most of the center area, so the prototype must not overwrite eyes on every frame or change animation, motion, sound, or lifecycle semantics.

## Request lifecycle

- At most one permission interaction is active on the device. It is held in RAM only.
- Generate a cryptographically random request ID per approval and a source-scoped session alias. Do not reuse the agent's raw ID as the USB ID.
- Start a finite deadline capped by the shorter of the native hook deadline and a product maximum. Timeout clears the panel and returns no decision to the agent.
- A newer request cannot replace a live request silently. Reject it as busy or cancel the previous request explicitly before presenting the new one.
- Agent interruption, hook cancellation, session end, host disconnect, mode change, or request timeout invalidates the associated request ID. Late physical confirmation is ignored.
- A confirmed response consumes the request ID before forwarding the result, preventing duplicate authorization.
- Keep approval state separate from lifecycle state so the existing eye state manager and its priority policy remain unchanged.

The existing host only reads USB while a request is pending and currently expects a matching ACK to complete that operation. Delivering an asynchronous physical response while lifecycle commands also need to flow therefore requires an explicit transport design review. Do not add heartbeat or periodic USB polling. Keep one serial owner, one bounded dispatch path, and one pending USB request; if a future design cannot satisfy both responsive lifecycle updates and exact response correlation under those constraints, retain `Review on Computer` as the only supported choice until it can.

## Prototype usage

Open the Control Center and use **Simulate Permission Request**. Select a choice, then press **Confirm Choice** as a separate action. The prototype displays generated request and session aliases, supports cancel and a 60-second timeout, permits one pending request, and keeps no persistent state. Its result is display-only and is never sent to an agent or firmware.

## Compatibility and limitations

- No firmware, USB protocol, lifecycle manager, Claude Code integration, or Codex integration changes are part of this prototype.
- The dashboard simulation is not a hardware test. Physical 5-way switch navigation and display rendering remain unimplemented.
- Native hooks can return decisions, but that does not make an external device automatically safe or authorized. Hook trust, user confirmation, enterprise policy, sandboxing, and normal agent authorization remain authoritative.
- Codex IDE and desktop support depends on their loading the same local hooks in a trusted environment. This project has not validated permission decisions in those surfaces.
- tinyPhos does not start Codex App Server or replace the Codex client.
- Permission request metadata may contain command/tool details in native input; any future adapter must discard those fields and forward only source, opaque IDs, and a generic request kind.

## Hardware validation checklist

- Verify old host + old firmware and new host + firmware without `permission_ui` capability retain the existing hello/state behavior.
- Verify capability-gated request and response framing, ACK IDs, duplicate rejection, expiry, cancel, disconnect, and late-response rejection using a serial mock before attaching hardware.
- On the Wio, verify each directional switch input and center press with debounce; confirm no choice is made without the center press.
- Confirm the request panel does not damage header/footer identity or icon, and that eye blink, tilt, shake, IMU sampling, buzzer patterns, and lifecycle display resume correctly.
- Confirm timeout and cancellation leave the native Claude Code or Codex prompt in control and never grant permission.
- Verify physical confirmation reaches only the matching native request and is consumed once.
- Repeat with no USB host, a bridge restart, a firmware reset, two concurrent agent sessions, and a stale response.
