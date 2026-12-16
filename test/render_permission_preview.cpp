#include <stdio.h>
#include <string.h>
#include "EyeRenderer.h"
#include "AgentDisplay.h"
#include "PermissionScreen.h"
#include "AgentVisualProfiles.h"

uint32_t testNow=100;
uint8_t testPinValues[128]={};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0,testNoToneCalls=0;
TestSerial Serial;

int main(int argc,char** argv) {
  if (argc!=2) return 2;
  const AgentIdentity agents[]={AgentIdentity::Codex,AgentIdentity::ClaudeCode};
  for (uint8_t a=0;a<2;a++) for (uint8_t selected=0;selected<3;selected++) {
    TFT_eSPI display;
    const AgentVisualProfile& profile=agentVisualProfile(AgentState::WORKING);
    EyeRenderer eyes; eyes.begin(display); eyes.setColor(profile.orbitColor565());
    eyes.setExpression(toEyeExpression(profile.futureExpression)); eyes.setGaze(-0.2f,0.1f);
    testNow+=40; eyes.update(testNow);
    AgentDisplay chrome; chrome.setAgent(agents[a]); chrome.setState(AgentState::WORKING,profile.orbitColor565()); chrome.begin(display);
    display.fillScreen(TFT_BLACK); // The application clears once when entering PERMISSION mode.
    PermissionScreen::draw(display,agents[a],"tinyphos","git status --short",selected);
    if (selected==2 && display.pixelAt(40,160)==TFT_BLACK) return 3;
    char path[512];
    snprintf(path,sizeof(path),"%s/%u_%u.ppm",argv[1],a,selected);
    if (!display.writePpm(path)) return 4;
  }
  for (uint8_t a=0;a<2;a++) {
    TFT_eSPI display;
    display.fillScreen(TFT_BLACK);
    PermissionScreen::draw(display,agents[a],"tinyphos","Review required",0,true);
    char path[512];
    snprintf(path,sizeof(path),"%s/%u_review.ppm",argv[1],a);
    if (!display.writePpm(path)) return 5;
  }
  return 0;
}
