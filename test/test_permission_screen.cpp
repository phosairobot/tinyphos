#include "mocks/Arduino.h"
#include "../src/graphics/PermissionScreen.h"
#include <cassert>

uint32_t testNow=0;
uint8_t testPinValues[128]={};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0,testNoToneCalls=0;
TestSerial Serial;

int main() {
  TFT_eSPI display;
  display.fillScreen(TFT_BLACK); // The app clears once when entering PERMISSION mode.
  PermissionScreen::draw(display,AgentIdentity::ClaudeCode,"tinyphos","Read: src/main.py",2);
  assert(display.fullScreenFills==1);
  const uint32_t initialStrings=display.strings;
  const uint32_t initialRowFills=display.roundRectFills;
  assert(initialStrings==6); // Agent, project, operation, and the three menu options.
  assert(std::strcmp(display.drawnText[0],"CLAUDE CODE")==0);
  assert(std::strcmp(display.drawnText[1],"Project: tinyphos")==0);
  assert(std::strcmp(display.drawnText[2],"Read: src/main.py")==0);
  assert(display.drawnY[1]<display.drawnY[2] && display.drawnY[2]<display.drawnY[3]);
  assert(std::strlen(display.drawnText[2])*6<=284);

  PermissionScreen::drawSelection(display,2,1);
  assert(display.strings==initialStrings+2);
  assert(display.roundRectFills==initialRowFills+2);
  assert(display.fullScreenFills==1);

  PermissionScreen::drawSelection(display,1,1);
  assert(display.strings==initialStrings+2);
  assert(display.roundRectFills==initialRowFills+2);
  return 0;
}
