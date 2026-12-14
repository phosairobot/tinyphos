# Third-party notices and licensing review

This file records the components identified in the current tinyPhos source and the installed PlatformIO build environment. The tinyPhos GPL-3.0-only license applies to original tinyPhos software only. It does not replace third-party copyright notices or relicense third-party code.

## Components reviewed

| Component | Current source/version evidence | License evidence and distribution notes |
|---|---|---|
| Seeed LIS3DHTR Arduino library | PlatformIO dependency from Seeed Studio; installed `library.properties` says 1.2.4; source revision `fea80127de9610b16ecb14174c1ec912b12feb64` | MIT; the installed dependency includes Seeed Studio's license text. The source distribution does not bundle `.pio` dependencies. |
| Seeed Arduino LCD / TFT_eSPI fork | Included as a git submodule in Seeed ArduinoCore-samd revision `28c4ac5980a0393f7417c773c5d8fa4f5283b379`; LCD revision `2209f5061effb545d047da1cd0f436ff158b3548`; library reports version 1.6.0 | Its `license.txt` records MIT-origin Adafruit ILI9341 code, BSD-licensed Adafruit_GFX portions, and FreeBSD-licensed original TFT_eSPI code, with their attribution terms. Preserve the upstream notice when distributing firmware that contains the library. |
| ArduinoCore-samd (Seeed fork) | PlatformIO package `framework-arduino-samd-seeed` 1.8.2, revision `28c4ac5980a0393f7417c773c5d8fa4f5283b379` | The package checkout has no root LICENSE file. The Arduino upstream core identifies LGPL-2.1, but this Seeed fork's root checkout does not itself state a license. Treat the exact fork's licensing and the obligations for distributing a linked firmware image as requiring confirmation before redistributing compiled firmware. The current ZIP contains source/configuration, not compiled firmware or the framework package. |
| Adafruit TinyUSB Arduino core | Present inside the Seeed framework package | The package includes an MIT license for the Adafruit TinyUSB Arduino core. |
| Adafruit ZeroDMA | Present in the installed framework; `library.properties` reports 1.0.4 and it is compiled in the current PlatformIO build | MIT; the framework package includes Adafruit's license text. |
| PlatformIO Atmel SAM platform | Installed platform version 6.3.1 | `platform.json` identifies Apache-2.0. This is a build platform/tool package, not source bundled by the tinyPhos ZIP. Apache-2.0 is compatible with GPLv3 when the combined work is distributed under GPLv3, subject to preserving its notices. |
| pySerial | `host/requirements.txt` pins pyserial 3.5; installed by Setup into a virtual environment | BSD-3-Clause. It is installed separately and is not copied into the distribution ZIP. Preserve its notice if redistributing the package itself. |
| Python standard library and dashboard | Python standard library; dashboard HTML/CSS/JavaScript is part of tinyPhos | No additional third-party frontend package is declared or bundled. |

The permissive MIT, BSD and FreeBSD terms found in the LCD and sensor dependencies do not themselves prevent combination with GPLv3. LGPL-2.1 is generally GPL-compatible, but the exact Seeed core fork has no root license file in the installed revision, so its permission and linked-firmware distribution obligations are not treated here as conclusively verified. Do not infer a blanket compatibility clearance for a compiled firmware redistribution from this source-package review. The PlatformIO toolchain/framework is fetched separately during firmware build and is excluded from the generated ZIP.

## Firmware redistribution

The project ZIP is a source distribution and excludes `.pio`, `.pio-core`, compiled firmware, and downloaded library source. A compiled Wio firmware image will include or link third-party components from the selected board framework and libraries. Before redistributing such an image, ship the required notices and source/relinking materials for the exact versions used, and confirm the Seeed ArduinoCore-samd fork's applicable license. The project currently does not offer a precompiled firmware image.

## tinyPhos copyright ownership

The nine state SVGs, renderer preview sheet and display vignette in the banner are generated from the repository's original `EyeRenderer` and `AgentDisplay` code using the lightweight TFT test mock. No external image, icon or font files are bundled in these assets.

No project-level copyright notice or source history identifying a legal copyright holder was present in the inspected checkout. No person's or organization's name has therefore been invented for tinyPhos. The project owner should confirm that they hold or have permission to license all original tinyPhos contributions under GPL-3.0-only before publishing a release. This notice does not claim ownership of the tinyPhos name or branding.

## Upstream references

- [Seeed LIS3DHTR library](https://github.com/Seeed-Studio/Seeed_Arduino_LIS3DHTR)
- [Seeed ArduinoCore-samd](https://github.com/Seeed-Studio/ArduinoCore-samd)
- [Arduino SAMD core license](https://github.com/arduino/ArduinoCore-samd)
- [Seeed Arduino LCD](https://github.com/Seeed-Studio/Seeed_Arduino_LCD)
- [TFT_eSPI upstream](https://github.com/Bodmer/TFT_eSPI)
- [Adafruit ZeroDMA](https://github.com/adafruit/Adafruit_ZeroDMA)
- [pySerial](https://github.com/pyserial/pyserial)
- [GNU GPL version 3 text](https://www.gnu.org/licenses/gpl-3.0.txt)
