# USB Hello Timeout Investigation

## Findings from the previous bridge

The earlier implementation had one background serial reader, a pending-request table, heartbeat/status workers and automatic reconnect. Source review found no clear pending-ID or lock defect: the reader started before Connect, the pending ID was registered before write, response matching was by ID and generation, and waiting did not hold the bridge lock. The ACK IDs observed on hardware showed that firmware parsed and answered hello, but the available evidence did not include receive timestamps relative to the timeout. The original timeout cause therefore remained unverified.

## Current minimal flow

The bridge no longer has a background serial reader. Connect opens the port at 115200 baud, waits two seconds, sends one newline-terminated hello, and the same temporary worker reads until a matching ACK or the configured timeout (maximum 30 seconds). After the attempt ends there is no serial reader or automatic request. Explicit Hello or state actions start one request worker at a time; each stops reading after its matching ACK or timeout. Disconnect signals cancellation and closes the port even while a request is waiting.

The existing firmware protocol remains unchanged. The installed Seeed SAMD legacy USB CDC core reports 63 bytes from `availableForWrite()` and returns the accepted byte count from `Serial.write()`. Firmware sends any remaining response bytes on a later application update. No firmware rendering, IMU, gaze or protocol code was changed for this simplification.

## Verification state

Automated host tests use the same hello worker read path and cover immediate and delayed ACKs, fragmented lines, mismatched IDs, manual retries, timeout and disconnect cancellation. These tests establish host logic only. A direct `host/usb_probe.py` run and the dashboard handshake on the physical Wio are still required to establish actual USB latency and confirm the prior timeout behavior. No hardware success is claimed.
