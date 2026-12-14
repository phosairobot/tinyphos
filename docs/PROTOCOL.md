# tinyPhos USB JSON Lines Protocol

## Framing

- Transport: Wio Terminal USB CDC, nominal `115200` baud.
- One UTF-8 JSON object per line, terminated by `\n` (CRLF is accepted).
- Protocol version: integer `v: 1`.
- The Wio reads at most 64 bytes per app update, accepts lines up to 255 bytes, uses fixed RX/TX buffers, and never waits for Serial to open.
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
{"v":1,"id":"h1","type":"ack","device":"tinyPhos","firmware":"0.9.0-agent-display","capabilities":["agent_identity"]}
```

Older firmware omits `capabilities`; hosts continue to use state-only commands. New hosts accept those legacy handshakes and report that display identity is unavailable while state control remains supported.

The host sends one `hello` per Connect action and waits for the matching ACK; the dashboard's Hello button starts one manual retry. Firmware retains heartbeat and status support for protocol compatibility, but this host does not send those commands. A partial hello or absent host never blocks the application loop. The NORMAL screen shows only the selected agent and the lifecycle icon alongside the eyes.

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

The host sends semantic agent state names. The firmware owns the visual profile and does not accept remote colors or expressions:

```json
{"v":1,"id":"s1","type":"set_state","state":"THINKING"}
```

An optional `agent` field carries the display identity in the same request, so changing agent while retaining the same lifecycle state still updates the screen:

```json
{"v":1,"id":"s2","type":"set_state","state":"THINKING","agent":"CODEX"}
```

Accepted values are `tinyPhos`, `CLAUDE_CODE`, `CODEX`, and `AUTO`. Firmware predating this extension ignores the unknown field and acknowledges the lifecycle state as before. New firmware accepts state-only commands from older hosts and uses `tinyPhos` as their identity.

```json
{"v":1,"id":"s2","type":"ack","state":"THINKING","agent":"CODEX"}
```

Unknown or missing state names return `INVALID_STATE` and leave the current state unchanged:

```json
{"v":1,"id":"s2","type":"error","code":"INVALID_STATE"}
```

The firmware deduplicates the most recent eight request IDs. A duplicate accepted `set_state` returns an ACK with the cached state and `duplicate:true`; it does not apply the state again. The localhost host API `POST /api/v1/state` returns success only after the matching state ACK. See `docs/USB_SETUP.md`.

## Firmware command support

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
