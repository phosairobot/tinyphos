# Development and testing

For user-facing changes and release verification, see [Release notes](RELEASE_NOTES.md).

## Stack and tools

- Seeed Studio Wio Terminal and its Arduino framework.
- C++ firmware built with PlatformIO; the configured environment is `seeed_wio_terminal`.
- Python 3.9+ host, with `pyserial` from `host/requirements.txt`.
- Local HTML/CSS/JavaScript Control Center.
- Optional Claude Code and Codex native command hooks.

VS Code is optional. It provides tasks for firmware build/upload, host operation and tests.

## Host tests

From the project directory:

```bash
python3 -m unittest discover -s host -p 'test_*.py' -v
```

On Windows PowerShell, use `py -3 -m unittest discover -s host -p "test_*.py" -v`.

## Dashboard regression tests

With Node.js 18 or newer, run the focused Control Center checks:

```bash
node --test host/dashboard/test_dashboard.js
```

These cover the production dashboard controls, single status polling, lock-icon session focus, active/ended session management, manual-mode visibility, and theme behavior.

## Firmware host-side tests

The hardware-independent C++ tests use a compiler with C++11 support. The following commands match the repository tests; output binaries are written under `/tmp` on macOS/Linux:

```bash
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Iinclude test/test_motion_math.cpp -o /tmp/tinyphos-motion-tests && /tmp/tinyphos-motion-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic test/test_serial_protocol.cpp src/transport/SerialProtocol.cpp -o /tmp/tinyphos-protocol-tests && /tmp/tinyphos-protocol-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic test/test_agent_state_machine.cpp src/agent/AgentStateMachine.cpp src/agent/AgentVisualProfiles.cpp -o /tmp/tinyphos-agent-tests && /tmp/tinyphos-agent-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude -Isrc/transport -Isrc/agent test/test_serial_transport.cpp src/transport/SerialTransport.cpp src/transport/SerialProtocol.cpp src/agent/AgentStateMachine.cpp src/agent/AgentVisualProfiles.cpp -o /tmp/tinyphos-transport-tests && /tmp/tinyphos-transport-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude -Isrc/graphics -Isrc/agent test/test_agent_display.cpp src/graphics/AgentDisplay.cpp src/agent/AgentStateMachine.cpp src/agent/AgentVisualProfiles.cpp -o /tmp/tinyphos-agent-display-tests && /tmp/tinyphos-agent-display-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude -Isrc/graphics test/test_eye_expressions.cpp src/graphics/EyeRenderer.cpp src/graphics/EyeExpressionController.cpp src/agent/AgentVisualProfiles.cpp -o /tmp/tinyphos-eye-expression-tests && /tmp/tinyphos-eye-expression-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude -Isrc/graphics test/test_permission_screen.cpp src/graphics/PermissionScreen.cpp -o /tmp/tinyphos-permission-screen-tests && /tmp/tinyphos-permission-screen-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks test/test_buzzer_controller.cpp src/audio/BuzzerController.cpp src/audio/SoundProfiles.cpp src/agent/AgentStateMachine.cpp -o /tmp/tinyphos-audio-tests && /tmp/tinyphos-audio-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude test/test_button_controller.cpp src/input/ButtonController.cpp -o /tmp/tinyphos-button-tests && /tmp/tinyphos-button-tests
c++ -std=c++11 -Wall -Wextra -Werror -pedantic -Itest/mocks -Iinclude test/test_joystick_controller.cpp src/input/JoystickController.cpp -o /tmp/tinyphos-joystick-tests && /tmp/tinyphos-joystick-tests
```

These host-side checks do not replace build, upload or physical validation on a Wio Terminal. The optional firmware expression preview uses the firmware renderer compiled against the lightweight display mock:

```bash
python3 test/generate_eye_previews.py
python3 test/generate_permission_preview.py
```

The legacy comparison sheet is [emotional-eyes-0.8.1.png](previews/emotional-eyes-0.8.1.png). The current renderer preview, including agent, project, session focus and state icons for all nine states and three styles, is [agent-display-0.10.0.png](previews/agent-display-0.10.0.png). The [multi-session display comparison](previews/multi-session-display-0.10.0.png) shows Auto Focus, Session Lock and MANUAL. Permission-screen previews include [M4.3b](previews/interactive-companion-m4.3b.png) and [M4.3d categories](previews/m4.3d-permission-categories.png). The eye generator also refreshes the nine SVG display examples and banner using the firmware renderer. Renderer behavior and timing are described in [Emotional Eyes](EMOTIONAL_EYES.md).

## Build and upload

For PlatformIO CLI:

```bash
pio run -e seeed_wio_terminal
pio run -e seeed_wio_terminal -t upload
```

The VS Code tasks use the same environment. See [Firmware installation](FIRMWARE_INSTALLATION.md).

## Contributing

Contributions are welcome. Open an issue or pull request with a focused description of the change and the checks you ran. Do not include personal Claude Code settings, serial logs with private data, local credentials or build output.

For technical orientation, see [Architecture](ARCHITECTURE.md), [USB protocol](PROTOCOL.md), [Claude Code setup](CLAUDE_CODE_SETUP.md), [hardware controls](HARDWARE_CONTROLS.md), and [the roadmap](PLAN.md).
