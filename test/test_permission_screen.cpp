#include "mocks/Arduino.h"
#include "../src/graphics/PermissionScreen.h"
#include <cassert>
#include <cstring>

uint32_t testNow=0;
uint8_t testPinValues[128]={};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0,testNoToneCalls=0;
TestSerial Serial;

int main() {
  const char* categoryIds[]={"file_reading","file_creation","file_modification","directory_creation",
    "running_tests","building_projects","installing_dependencies","git_commit","git_push","git_pull",
    "network_requests","shell_commands","other_operations"};
  const char* categoryNames[]={"File reading","File creation","File modification","Directory creation",
    "Running tests","Building projects","Installing dependencies","Git commit","Git push","Git pull",
    "Network requests","Shell commands","Other operations"};
  for (unsigned index=0;index<sizeof(categoryIds)/sizeof(categoryIds[0]);++index)
    assert(std::strcmp(PermissionScreen::categoryLabel(categoryIds[index]),categoryNames[index])==0);
  assert(PermissionScreen::categoryLabel("untrusted text") == nullptr);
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

  TFT_eSPI review;
  PermissionScreen::draw(review,AgentIdentity::ClaudeCode,"sample","Review required",0,true,"Running tests");
  assert(review.strings==6); // Agent, project, permission notice, category heading/value, and review action.
  TFT_eSPI notification;
  PermissionScreen::draw(notification,AgentIdentity::Codex,"sample","Review required",0,true,
                          "Running tests",true);
  assert(notification.strings==7);
  assert(std::strcmp(notification.drawnText[6],"Press center to dismiss")==0);
  assert(std::strcmp(review.drawnText[0],"CLAUDE CODE")==0);
  assert(std::strcmp(review.drawnText[1],"Project: sample")==0);
  assert(std::strcmp(review.drawnText[2],"Permission required")==0);
  assert(std::strcmp(review.drawnText[3],"Operation category")==0);
  assert(std::strcmp(review.drawnText[4],"Running tests")==0);
  assert(std::strcmp(review.drawnText[5],"Review on Computer")==0);
  const uint32_t reviewStrings=review.strings;
  PermissionScreen::drawSelection(review,0,1,1);
  assert(review.strings==reviewStrings);
  return 0;
}
