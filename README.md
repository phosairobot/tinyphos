<p align="center">
  <img src="assets/tinyphos-banner.svg" alt="tinyPhos — Your AI coding companion, brought to life." width="100%">
</p>

# One companion. Multiple AI coding assistants.

tinyPhos is a small, expressive desktop companion for Claude Code and OpenAI Codex.

Powered by the Seeed Studio Wio Terminal, it brings coding assistant activity to life through animated eyes, colors, expressions and sounds. See when an assistant is thinking, working, waiting for your input or has finished a task—without constantly checking your terminal.

A little personality for your development workspace.

### Why tinyPhos?

- Understand your AI assistant's activity at a glance.
- Know when your attention is needed.
- Get visual and audible notifications.
- Check your terminal less often.
- Add a little personality to your workspace.

The host and Wio communicate over USB on your computer. tinyPhos does not need an additional cloud service. Each assistant uses its usual environment and connectivity.

### Meet the expressions

These previews show the Classic eye style. The Wio also offers Robot and Cute styles. Expressions and their timing come from the firmware profiles; short expressions such as DONE and NOTIFICATION change over time.

<table>
  <tr>
    <td align="center"><img src="assets/eyes/offline.svg" width="180" alt="OFFLINE sleepy eyes"><br><strong>OFFLINE</strong><br>Disconnected or resting</td>
    <td align="center"><img src="assets/eyes/idle.svg" width="180" alt="IDLE relaxed eyes"><br><strong>IDLE</strong><br>Ready for a request</td>
    <td align="center"><img src="assets/eyes/thinking.svg" width="180" alt="THINKING eyes glancing upward"><br><strong>THINKING</strong><br>Thinking about your request</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/eyes/working.svg" width="180" alt="WORKING focused eyes"><br><strong>WORKING</strong><br>Working on a task</td>
    <td align="center"><img src="assets/eyes/waiting-user.svg" width="180" alt="WAITING_USER attentive eyes"><br><strong>WAITING_USER</strong><br>Needs your attention</td>
    <td align="center"><img src="assets/eyes/done.svg" width="180" alt="DONE smiling eyes"><br><strong>DONE</strong><br>Finished a turn</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/eyes/success.svg" width="180" alt="SUCCESS smiling eyes"><br><strong>SUCCESS</strong><br>A task was marked complete</td>
    <td align="center"><img src="assets/eyes/error.svg" width="180" alt="ERROR concerned eyes"><br><strong>ERROR</strong><br>Something went wrong</td>
    <td align="center"><img src="assets/eyes/notification.svg" width="180" alt="NOTIFICATION surprised eyes"><br><strong>NOTIFICATION</strong><br>A new notification</td>
  </tr>
</table>

### What it can do

- Nine AI activity states, each with its own color and expression.
- Three selectable eye styles, animated eyes and natural blinking.
- Motion-sensitive gaze, tilt tracking and shake reactions.
- State sounds with a physical mute control.
- A local web Control Center and USB communication.
- Optional Claude Code and Codex integrations, subject to each agent's native hook support and trust settings.
- Standalone setup; VS Code is not needed for everyday use.

## Getting started & using tinyPhos

### What you need

- A Seeed Studio Wio Terminal.
- A USB data cable.
- A computer with Python 3.9 or newer.
- Claude Code or Codex, if you want automatic activity notifications.

### Install

1. Download and extract the tinyPhos distribution ZIP.
2. Install the tinyPhos firmware on the Wio Terminal. If it is already programmed, skip this step. See [Firmware installation](docs/FIRMWARE_INSTALLATION.md).
3. Run **Setup** and choose **1 — Install / Update Host Environment**.
4. Optionally configure Claude Code or Codex hooks (details below).
5. Connect the programmed Wio Terminal over USB.
6. Run **Start**.
7. In the Control Center, refresh devices, select the Wio's serial port, and press **Connect**. Choose MANUAL, CLAUDE CODE, CODEX or AUTO mode.

The launcher names are:

| Action | macOS | Windows | Linux |
|---|---|---|---|
| Setup | `launchers/macos/Setup.command` | `launchers/windows/Setup.bat` | `launchers/linux/setup.sh` |
| Start | `launchers/macos/Start.command` | `launchers/windows/Start.bat` | `launchers/linux/start.sh` |
| Stop | `launchers/macos/Stop.command` | `launchers/windows/Stop.bat` | `launchers/linux/stop.sh` |

You can also run the setup menu from the project folder:

```bash
python3 setup.py
python3 start.py
python3 stop.py
```

On Windows PowerShell, use `py -3 setup.py`, `py -3 start.py`, and `py -3 stop.py`. Setup creates a local Python environment and installs the host dependency. It does not need administrator access. The Control Center is available only on your computer at `http://127.0.0.1:8765`.

### Supported agents

Claude Code and Codex use their own native command hook formats. The tinyPhos adapters send allowlisted lifecycle metadata to the shared local host bridge. Codex requires native hook support and user trust review; project hooks load only for trusted projects. See [Codex setup](docs/CODEX_SETUP.md) for scope and event coverage.

Choose one setup scope to avoid duplicate events:

Run Setup and choose **2 — Configure Claude Code**, then select project or global scope.

Setup preserves existing Claude Code settings and hooks. It can also remove tinyPhos hooks without deleting other settings. Choose only one scope to avoid duplicate events. See [Claude Code setup](docs/CLAUDE_CODE_SETUP.md) for details.

For Codex, choose **3 — Configure Codex** in Setup. Project hooks go in the selected project's `.codex/hooks.json`; global hooks go under `CODEX_HOME` (normally `~/.codex`). Codex reviews and trusts hooks in its own interface. In AUTO mode, Claude Code and Codex sessions can run at the same time and share the Wio display.

### Privacy

The optional adapters run on your computer and send allowlisted lifecycle metadata to the local Control Center; they do not forward prompts, tool contents, commands, transcripts, file contents or credentials. The host and Wio communicate over local USB. tinyPhos adds no cloud relay or telemetry. The coding assistants may use their own network services.

### Use the Control Center

Run **Start**, connect the Wio from the dashboard, then choose a mode:

- **MANUAL** — Explore expressions and control the device from the dashboard.
- **CLAUDE CODE** — Let tinyPhos respond to Claude Code activity.
- **CODEX** — Let tinyPhos respond to Codex activity.
- **AUTO** — Accept activity from both agents.

Use **Stop** when you are finished. The host does not install a background service or start automatically at login.

For motion, controls and mute, see [Physical controls](docs/HARDWARE_CONTROLS.md). For setup and troubleshooting, see [Claude Code setup](docs/CLAUDE_CODE_SETUP.md), [Codex setup](docs/CODEX_SETUP.md) and [USB setup](docs/USB_SETUP.md).

### Supported platforms

- **macOS** is the primary development and test platform.
- **Windows** and **Linux** support is implemented, but has not been fully validated on native systems in this project work.

The Python host tests include simulated cross-platform path and process cases. They are not a substitute for native OS or physical-device testing. See [Development and testing](docs/DEVELOPMENT.md).

## For developers

tinyPhos uses the Seeed Studio Wio Terminal, C++ firmware, Arduino, PlatformIO, a Python host, a local web dashboard and native Claude Code and Codex hooks. VS Code is optional.

Common checks from the project directory:

```bash
python3 -m unittest discover -s host -p 'test_*.py'
pio run -e seeed_wio_terminal
pio run -e seeed_wio_terminal -t upload
```

Windows can use `py -3 -m unittest discover -s host -p "test_*.py"`. Firmware upload requires the Wio Terminal and a configured PlatformIO environment. The firmware unit-test compile commands and contribution notes are in [Development and testing](docs/DEVELOPMENT.md).

Contributions are welcome. Open an issue or pull request with a clear description of the change and how you checked it. For technical guides, see [Architecture](docs/ARCHITECTURE.md), [USB protocol](docs/PROTOCOL.md), [Emotional Eyes](docs/EMOTIONAL_EYES.md), [distribution](docs/DISTRIBUTION.md), and the [roadmap](docs/PLAN.md).

## License

tinyPhos original software is licensed under the GNU General Public License v3.0 only. You are free to use, study, modify and redistribute it under the terms of this license, including for commercial purposes. Distributed derivative works must comply with the GPL v3 requirements.

`SPDX-License-Identifier: GPL-3.0-only`

See [LICENSE](LICENSE) for the complete license terms and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for dependencies and attribution. The license applies to tinyPhos software; the tinyPhos name and visual identity are not separately licensed by this notice. No trademark registration is claimed.
