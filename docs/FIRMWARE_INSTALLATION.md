# Firmware installation

The standalone ZIP contains the firmware source, not a precompiled firmware image or UF2 installer. The Wio Terminal must be programmed once before using the host Control Center.

## Build and upload with VS Code

1. Install VS Code and the PlatformIO IDE extension.
2. Open the extracted `Wio tinyPhos` project folder.
3. Connect the Wio Terminal with a USB data cable and close any program using its serial port.
4. Open **Tasks: Run Task** from the Command Palette.
5. Run **tinyPhos — Upload Firmware**. PlatformIO builds the sole environment, `seeed_wio_terminal`, and uploads it.

The project task stops the tinyPhos Control Center first if it owns the port. It does not stop unrelated serial applications; close those yourself.

## Build and upload with PlatformIO CLI

With PlatformIO Core installed and the project directory as the working directory:

```bash
pio run -e seeed_wio_terminal
pio run -e seeed_wio_terminal -t upload
```

If more than one board is connected or automatic port selection fails, use PlatformIO's normal upload-port configuration. The project does not provide or claim a prebuilt UF2 file.

After upload, use the standalone Setup and Start launchers for normal operation. VS Code and PlatformIO are not needed again unless you want to rebuild or update firmware.

See [USB setup](USB_SETUP.md) for serial ownership and connection troubleshooting. Hardware checks are listed in [Hardware checklist](HARDWARE_CHECKLIST.md).
