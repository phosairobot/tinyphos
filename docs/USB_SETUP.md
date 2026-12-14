# USB Hello Control Center

The host dashboard binds only to `127.0.0.1:8765`. It owns at most one USB serial port, sends hello on Connect and sends semantic `set_state` commands only when selected. The Wio firmware remains standalone when the host is absent.

## VS Code

Open the project in VS Code and use **Tasks: Run Task**:

- **tinyPhos — Start Control Center** starts the host and opens the dashboard.
- **tinyPhos — Open Dashboard** opens the page if the host is already running.
- **tinyPhos — Stop Control Center** closes the host and its serial port.
- **tinyPhos — USB Communication Test** stops the managed Control Center, sends one direct hello with `usb_probe.py`, and restarts the Control Center if it had been running.

The host task creates `host/.venv` and installs pinned `pyserial` on first run. Python 3 and internet access are needed for that initial installation. The venv, PID and log are project-local. Upload stops the Control Center before programming and restarts it after a successful upload.

## Manual probe

Stop the Control Center first, then from `host/` run:

```bash
python usb_probe.py
```

The probe makes one request. It opens USB CDC at 115200 baud, waits two seconds, prints the raw bytes received, validates a matching protocol-v1 hello ACK and reports latency. Select a port with `--port PORT`. It does not use the bridge, dashboard or firmware status/heartbeat commands.

## Dashboard behavior

The dashboard shows the selected USB port, connection state, firmware, ACK latency and configurable timeout (1–30 seconds, default 30). On **Connect**, the bridge opens the port, waits two seconds and sends one hello. **Agent Lifecycle** exposes the nine firmware states. Each click sends one `set_state` and the HTTP operation completes only after a matching ACK; the dashboard shows last confirmed state and pending request. Buttons are disabled while disconnected or while any command is pending. Disconnect cancels the request and closes the port. No automatic retries, heartbeat, status, metrics or telemetry requests are sent.

The dashboard polls only the bridge's in-memory state over localhost HTTP; these requests do not touch USB. `POST /api/v1/state` accepts `{"state":"WORKING"}` and succeeds only after the Wio ACK. Mutating API endpoints require the page's per-process token, validate Host/Origin and accept JSON bodies up to 4096 bytes. Do not expose this development server beyond localhost.

## Troubleshooting

- **No port found:** use a data-capable USB cable, reconnect the Wio and press **Refresh Devices**. Select the application USB serial port, not the bootloader port.
- **Port busy:** stop PlatformIO Serial Monitor or another process that owns the serial port.
- **Timeout:** note the displayed timeout, then try **Hello** manually while the port remains open. Run **USB Communication Test** with the Control Center stopped to make one independent hello attempt.
- **Dashboard unavailable:** check whether another process is already using localhost port 8765 and stop the tinyPhos Control Center task if needed.

The timeout reported previously has not been conclusively explained. This minimal flow removes the separate background reader, automatic requests and reconnect scheduling from the host path so hello timing can be tested directly. It does not change the firmware protocol or movement firmware.
