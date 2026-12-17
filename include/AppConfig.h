#pragma once
#include <Arduino.h>

namespace AppConfig {
#ifndef TINYPHOS_BUZZER_ENABLED
#define TINYPHOS_BUZZER_ENABLED 1
#endif
constexpr char FirmwareVersion[] = "0.9.5-nonblocking-review-notices";
// Set to 0 for a same-environment firmware comparison without tone/noTone.
constexpr bool BuzzerEnabled = TINYPHOS_BUZZER_ENABLED != 0;
constexpr uint8_t Lis3dhAddress = 0x18;
constexpr uint16_t ScreenWidth = 320;
constexpr uint16_t ScreenHeight = 240;
constexpr uint32_t FrameIntervalMs = 33;
// Set false for a diagnostic build that excludes SerialTransport from begin/update.
constexpr bool SerialTransportDiagnosticEnabled = true;
constexpr float ImuSampleHz = 100.0f;
constexpr uint32_t MotionIntervalMs = static_cast<uint32_t>(1000.0f / ImuSampleHz);
constexpr uint16_t ButtonDebounceMs = 28;
constexpr uint16_t ButtonLongPressMs = 800;
constexpr float TiltFilterTauSeconds = 0.18f;
constexpr float TiltDeadzoneG = 0.025f;
constexpr float TiltFullRangeG = 0.45f;
constexpr float TiltGain = 1.0f;
constexpr float ShakeThresholdG = 0.12f;
constexpr float ShakeGain = 1.8f;
constexpr float ShakeAttackTauSeconds = 0.025f;
constexpr float ShakeDecayTauSeconds = 0.10f;
constexpr float MaxGazeNormalized = 1.0f;
constexpr int8_t GazeXSign = 1;
constexpr int8_t GazeYSign = -1;
// Hardware test found current gaze axes exchanged; swap the final signed display coordinates.
constexpr bool GazeSwapXY = true;
constexpr uint8_t GazeXAxis = 0; // 0=X, 1=Y, 2=Z
constexpr uint8_t GazeYAxis = 1;
// Wio flat, display-up is expected to align gravity with sensor +Z; verify on device.
constexpr uint8_t FlatPlaneXAxis = 0;
constexpr uint8_t FlatPlaneYAxis = 1;
constexpr uint8_t FlatNormalAxis = 2;
constexpr int8_t FlatNormalSign = 1;
constexpr float FlatThresholdG = 0.05f;
constexpr float FlatGravityMinG = 0.90f;
constexpr float FlatGravityMaxG = 1.10f;
constexpr uint32_t FlatStableTimeMs = 250;
constexpr float DefaultNeutralXG = 0.0f;
constexpr float DefaultNeutralYG = 0.0f;
constexpr float DefaultNeutralZG = 1.0f;
constexpr float ShakeZGain = 0.70f;
constexpr float NeutralGazeOffsetX = 0.0f;
constexpr float NeutralGazeOffsetY = 0.0f;
constexpr float CalibrationStableRangeG = 0.05f;
constexpr uint8_t CalibrationSamples = 30;
constexpr uint32_t CalibrationTimeoutMs = 5000;
constexpr uint32_t RawNeutralFreshnessMs = 150;
constexpr bool MotionDebugEnabled = false;
constexpr uint16_t MotionDebugIntervalMs = 67;
constexpr bool SyntheticGazeTest = false;
constexpr int ButtonA = WIO_KEY_A;
constexpr int ButtonB = WIO_KEY_B;
constexpr int ButtonC = WIO_KEY_C;
constexpr int BuzzerPin = WIO_BUZZER;
}
