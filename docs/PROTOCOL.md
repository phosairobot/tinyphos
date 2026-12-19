# tinyPhos USB JSON Lines Protocol

## Framing

- Transport: Wio Terminal USB CDC, nominal `115200` baud.
- One UTF-8 JSON object per line, terminated by `\n` (CRLF is accepted).
- Protocol version: integer `v: 1`.
- The Wio reads at most 64 bytes per app update, accepts lines up to 319 bytes, uses fixed RX/TX buffers, and never waits for Serial to open.
- Partial lines expire after 2 seconds. Overlong lines are discarded through their newline. The TX response queue holds four bounded messages; excess responses increment the drop counter.
- Unknown scalar and nested fields are ignored. The envelope requires unique `v`, `id`, and `type` fields. IDs are limited to ASCII letters, digits, dot, underscore and dash.
- USB diagnostic log lines begin with `#`; all protocol output is JSON Lines. Firmware does not print prompts or credentials.

## Handshake and liveness

Host sends:

```json
{"v":1,"id":"h1","type":"hello"}
```

Wio replies:

```json
{"v":1,"id":"h1","type":"ack","device":"tinyPhos","firmware":"0.10.0-multi-session-display","capabilities":["agent_identity","permission_ui","permission_scope_display","permission_review_only","permission_categories","permission_notice","multi_session_display"]}
```

The host and firmware versions `0.18.0-multi-session-display` and `0.10.0-multi-session-display` are released as a coordinated protocol update. A device without `multi_session_display` can complete hello, but the host does not deliver lifecycle display snapshots to it; update host and firmware together.

`permission_ui` advertises the M4.2 permission screen. `permission_scope_display` guarantees that host-supplied `operation` and `project` strings are shown without truncation. `permission_review_only` guarantees that unsupported operations show only the **Review on Computer** action. `permission_categories` advertises support for the optional, fixed `category` ID on a review-only request. Firmware maps known IDs to built-in labels and never renders arbitrary category text. Older firmware gets the generic review screen; older hosts may omit the category and remain compatible. Hosts gate each extension on the exact capabilities received in the current hello ACK.

`permission_notice` advertises the nonblocking informational notice screen. A `permission_notice` is distinct from an approval `permission_request`: it has no Allow or Deny action, and local dismissal sends no authorization response. The host clears a notice using the existing correlated `permission_cancel` message when lifecycle resolution or its bounded display timeout occurs. Hosts must not send this message unless the current hello ACK advertises the capability.

`multi_session_display` advertises the required M5.3 snapshot fields carried atomically with every host lifecycle `set_state`: bounded `project` (0–19 printable ASCII characters), pseudonymous selected `session_id` (1–39 safe ID characters, with `none` meaning no selected session), `active_session_count` and one-based `selected_session_position` (0–99), and `focus_mode` (`AUTO_FOCUS`, `SESSION_LOCK`, or `MANUAL`). A selected position may be zero when there is no eligible session. MANUAL sends an empty project, `none`, zero count/position, and `MANUAL`; firmware hides all session-specific footer content. The ACK echoes session ID, count, position and focus mode alongside state and agent. The host confirms the selected display only when these values match the pending request. It sends a fresh full snapshot after each hello ACK; no periodic telemetry is used.

The host sends one `hello` per Connect action and waits for the matching ACK; the dashboard's Hello button starts one manual retry. Firmware retains heartbeat and status support for protocol compatibility, but this host does not send those commands. A partial hello or absent host never blocks the application loop. NORMAL shows the agent, project label, animated eyes, lifecycle icon and bounded session focus details in automatic session mode. MANUAL hides session-specific information.

```json
{"v":1,"id":"hb-1","type":"heartbeat"}
```

`get_status` returns the USB bridge state, current IMU diagnostic code, device uptime in seconds and RX error count:

```json
{"v":1,"id":"q1","type":"get_status"}
```

```json
{"v":1,"id":"q1","type":"status","device":"tinyPhos","firmware":"0.4.2-usb-stable","bridge":"CONNECTED","imu":"IMU_OK","uptime_s":120,"rx_errors":0,"metrics":{"fps":30.0,"max_frame_us":0,"full_screen_clears":1,"render_count":1,"render_invalidations":1,"serial_tx_count":1,"serial_rx_count":1,"handshake_count":1,"timeout_count":0}}
```

## State command

The host sends semantic agent state names. The firmware owns the visual profile and does not accept remote colors or expressions. The M5.3 snapshot stays in the same one-in-flight request and ACK:

```json
{"v":1,"id":"s1","type":"set_state","state":"THINKING"}
```

An optional `agent` field carries the display identity in the same request, so changing agent while retaining the same lifecycle state still updates the screen:

```json
{"v":1,"id":"s2","type":"set_state","state":"THINKING","agent":"CODEX"}
```

```json
{"v":1,"id":"s3","type":"set_state","state":"WORKING","agent":"CLAUDE_CODE","project":"tinyphos","session_id":"cc-opaque","active_session_count":3,"selected_session_position":2,"focus_mode":"SESSION_LOCK"}
```

Accepted values are `tinyPhos`, `CLAUDE_CODE`, `CODEX`, and `AUTO`. M5.3 firmware validates the complete display snapshot when its fields are present and uses the selected agent's existing visual profile.

```json
{"v":1,"id":"s3","type":"ack","state":"WORKING","agent":"CLAUDE_CODE","session_id":"cc-opaque","active_session_count":3,"selected_session_position":2,"focus_mode":"SESSION_LOCK"}
```

## Interactive permission request

The host sends the request and its pseudonymous session association over the existing serial owner. `operation` is an allowlisted exact scope for supported actions. If the operation cannot be safely presented for authorization, the host sends `review_only:true`; capable firmware displays a fixed operation category, **Permission required**, and one selectable action, **Review on Computer**. The category is a summary and does not claim to show the full operation scope. Allow and Deny are never available for that request.

```json
{"v":1,"id":"q1","type":"permission_request","request_id":"p-0123456789abcde","session_id":"cc-01234567890123456789","agent":"CLAUDE_CODE","operation":"mkdir -p app","project":"sample","expires_in_s":40}
```

```json
{"v":1,"id":"q2","type":"permission_request","request_id":"p-abcdef012345678","session_id":"cc-01234567890123456789","agent":"CLAUDE_CODE","operation":"Review required","project":"sample","review_only":true,"category":"running_tests","expires_in_s":40}
```

Unknown or missing state names return `INVALID_STATE` and leave the current state unchanged:

```json
{"v":1,"id":"s2","type":"error","code":"INVALID_STATE"}
```

The firmware deduplicates the most recent eight request IDs. A duplicate accepted `set_state` returns an ACK with the cached state and `duplicate:true`; it does not apply the state again. The localhost host API `POST /api/v1/state` returns success only after the matching state ACK. See `docs/USB_SETUP.md`.

## Firmware command support

### Permission UI (M4.2 / M4.3b)

A permission request is capability-gated and does not change lifecycle state. The M4.2 simulator form uses `description`; M4.3b uses explicit `operation` and `project` fields, each bounded to the exact display capacity. The host excludes the legacy `description` field on structured requests. Firmware 0.9.4 increases its bounded receive line to 319 bytes for the negotiated category field; older firmware never receives that extension:

```json
{"v":1,"id":"p1","type":"permission_request","request_id":"p-0123456789abcde","session_id":"cc-01234567890123456789","agent":"CLAUDE_CODE","operation":"git status --short","project":"tinyphos","expires_in_s":40}
```

For supported authorization requests the Wio displays the agent, project, exact operation, and all three choices. Review-only requests display the agent, project, **Permission required**, **Operation category**, one fixed label, and **Review on Computer**. The category is informational and does not claim to show the full scope. The user must confirm a choice with the joystick center press. An asynchronous `permission_response` or `permission_cancel` echoes both request and session IDs and requires an ACK using the event ID. The host does not treat display or request ACKs as an approval. See [Claude interactive approval](CLAUDE_INTERACTIVE_APPROVAL.md) for the local classifier, native hook behavior, and supported scopes. Firmware without `permission_scope_display` remains compatible with lifecycle and the older display-only simulator but is not eligible for native approval.

Firmware commands include `hello`, `heartbeat`, `get_status`, and `set_state`. The host issues hello during Connect. State commands follow manual input, lifecycle events, or a selected-agent change. A new hello starts a new dedupe session. Invalid JSON, unsupported protocol versions, missing handshake, unknown message types, RX overflow, partial-line timeout, and response queue overflow are handled without resetting the firmware.

The protocol envelope reserves these future command types: `agent_event`, `notify`, and `buzz`. They receive `NOT_IMPLEMENTED_IN_M2_1`; they do not trigger lifecycle aggregation or sound. Response errors have the form:

```json
{"v":1,"id":"e1","type":"error","code":"NOT_IMPLEMENTED_IN_M2_1"}
```

Error codes include `INVALID_JSON`, `RX_OVERFLOW`, `INCOMPLETE_LINE`, `VERSION_UNSUPPORTED`, `HANDSHAKE_REQUIRED`, `INVALID_STATE`, `INVALID_AGENT`, `STATE_HANDLER_UNAVAILABLE`, `UNKNOWN_TYPE`, and `NOT_IMPLEMENTED_IN_M2_1`. `ack` and `error` are device response types, not host commands.

There is no network listener or token on the Wio. The development host Control Center binds HTTP only to `127.0.0.1`, requires its local per-process token for mutating API routes, and reports a state command successful only after its matching Wio ACK. See `docs/USB_SETUP.md` for host routes.

## Host lifecycle API (M2.4)

The host-only `POST /api/v1/events` endpoint accepts Claude-independent lifecycle metadata at `127.0.0.1:8765`. It requires `Content-Type: application/json`, the local `X-TinyPhos-Token`, protocol version-independent event metadata, and a body no larger than 4096 bytes. Example:

```json
{"source":"claude-code","session_id":"cc-opaque","event":"PermissionRequest","event_id":"evt-01","tool_name":"Bash"}
```

Only `source`, `session_id`, `event`, `event_id`, `notification_type`, `tool_name`, `tool_use_id`, and `agent_id` are accepted. Prompt, tool input/output, command text, transcript, file content, and credentials are rejected. The adapter creates opaque session IDs and sends no original Claude payload to the host. An accepted event gets `204 No Content` immediately after host-side validation/recording; this is **not** a USB delivery ACK. The lifecycle worker later serializes semantic Wio `set_state` commands through the existing single-request USB bridge. Device-confirmed state is available in cached `GET /api/v1/status` under `lifecycle.confirmed_state`.

`POST /api/v1/lifecycle/config` accepts `{ "mode": "MANUAL" | "CLAUDE_CODE" | "CODEX" | "AUTO" }`. In AUTO, the selected display identity follows the session responsible for the aggregated lifecycle state; it is `AUTO` when no session is active. `POST /api/v1/state` remains the manual test API and is rejected outside MANUAL mode. These routes remain local to loopback and token-protected. The adapters get the host token from the local session endpoint, have short HTTP timeouts and exit 0 on all availability or payload failures. HTTP polling does not create serial traffic.

The lifecycle manager keeps session state in memory. It aggregates active sessions by `WAITING_USER > ERROR > WORKING > THINKING > IDLE > OFFLINE`. `DONE`, `SUCCESS`, `ERROR`, and `NOTIFICATION` are short-lived overlays; a session with no `SessionEnd` is not declared offline based on elapsed time. There is no heartbeat or automatic USB retry.
