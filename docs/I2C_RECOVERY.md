# LIS3DHTR I²C recovery firmware

This temporary diagnostic build starts in `I2C_SCAN`. At boot it initializes `Wire1` and `Wire` separately at 100 kHz, probes 7-bit addresses `0x01..0x7E`, then checks `WHO_AM_I` register `0x0F` at `0x18` and `0x19`. The scanner uses no LIS3DHTR library calls. The TFT shows each bus's found addresses, probe `endTransmission()` result (`S`), WHO register-pointer `endTransmission()` result (`R`), register value, and match status. Serial logs the complete address list and candidate details when the CDC port is open.

The installed Seeed library is `Grove-3-Axis-Digital-Accelerometer-2g-to-16g-LIS3DHTR` version 1.2.4. In the installed source:

- `LIS3DHTR_DEFAULT_ADDRESS` is `0x18`; `LIS3DHTR_ADDRESS_UPDATED` is `0x19`.
- `begin(TwoWire&, address)` calls `Wire.begin()`, writes temperature/axis/control registers, then defaults to ±16g and 400 Hz. Those writes include delays.
- `operator bool()` calls `isConnection()`, which checks `WHO_AM_I == 0x33`.
- `available()` checks only the status register's data-ready bit; false does not imply the device is disconnected.
- `getAccelerationX/Y/Z()` return float values divided by the selected range scale. The firmware's raw diagnostic calls these directly without gating on `available()`. Since those methods do not return bus status, each sample also performs a checked six-byte output-register transaction; failed transfer status is reported as `I2C_READ_FAILED`, separately from a WHO register that validly contains zero.

The installed Wio variant declares `WIO_LIS3DH_WiRE` as `Wire1`, with `PIN_WIRE1_SDA=78`, `PIN_WIRE1_SCL=77`, SERCOM4. The board test confirmed address `0x18`; firmware therefore initializes only `Wire1`/`0x18` after its one startup scan. In `I2C_SCAN` the driver is intentionally not initialized, so the previous `NO SAMPLES` display there meant “scan-only, no acquisition attempted,” not a failed sensor stream. It now displays `SCAN_ONLY_NOT_INIT`. The scanner runs once at boot and is not repeated during sampling.

RAW_IMU initializes through `lis.begin(Wire1, 0x18)`, requests 25 Hz and ±2g, then writes and reads back `CTRL_REG1=0x37` and `CTRL_REG4=0x88`. `WHO_AM_I`, both control registers and `STATUS_REG` are read directly over Wire1. Each 40 ms sampling attempt reads the Seeed X/Y/Z getters, checks `STATUS_REG.ZYXDA`, and validates a six-byte auto-increment output burst. The `READ TRY` count includes attempts; `NEW VALID` increments only when data-ready and the complete I²C burst are verified. The burst fallback decodes signed little-endian 12-bit high-resolution values (right-shift 4, then 1 mg/LSB at ±2g). The full motion processing path is not used as the RAW_IMU gaze source.

## Device procedure

1. Connect the terminal, build, and upload the diagnostic firmware. If the automatic 1200-baud reset misses SAM-BA, enter the bootloader manually by sliding the Wio Terminal reset/power switch twice quickly; Seeed describes the breathing blue LED as confirmation in its [bootloader instructions](https://wiki.seeedstudio.com/Wio-Terminal-Getting-Started/).
2. Confirm the screen says `MODE I2C_SCAN`. The reported hardware result so far is that Wire1 ACKs at `0x18`; confirm the displayed `WHO_AM_I` is `0x33`.
3. Hold A for 800 ms to enter `RAW_IMU`. Confirm ID `33`, CTRL1 `37`, CTRL4 `88`, a changing STATUS register, increasing `NEW VALID`, and approximately 1g magnitude while still. Tilt and shake; X/Y/Z should vary. This mode maps raw X/Y deltas to gaze.
4. `I2C_NO_DEVICE`, `I2C_READ_FAILED`, `WHO_AM_I_MISMATCH`, `IMU_INIT_FAILED`, `IMU_NO_SAMPLES`, and `IMU_OK` distinguish the failure stages. A scanner result of `S:0` means the address acknowledged; a WHO value of `0x00` is a successful read with a mismatch, not a read error. In RAW_IMU, the display shows raw axes, magnitude, count, measured sample rate and age; an optional 4 Hz `RAW_IMU` line is emitted on USB serial.
5. Do not treat host math tests or a successful firmware build as evidence of sensor recovery. Keep the 25 Hz / ±2g setup until physical acceleration changes have been confirmed. Only then change the ODR back to 100 Hz and recheck. This diagnostic build is identified as `0.3.1-diag` on the display.
