#include "mocks/Arduino.h"
#include "../src/graphics/AgentDisplay.h"
#include "../include/AgentVisualProfiles.h"
#include <cassert>

uint32_t testNow=100;
uint8_t testPinValues[128]={0};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0;
uint32_t testNoToneCalls=0;
TestSerial Serial;

int main() {
  assert(!strcmp(agentIdentityName(AgentIdentity::TinyPhos),"tinyPhos"));
  assert(!strcmp(agentIdentityName(AgentIdentity::ClaudeCode),"CLAUDE CODE"));
  assert(!strcmp(agentIdentityName(AgentIdentity::Codex),"CODEX"));
  assert(!strcmp(agentIdentityName(AgentIdentity::Auto),"AUTO"));
  TFT_eSPI display;
  AgentDisplay chrome;
  chrome.setState(AgentState::OFFLINE,agentVisualProfile(AgentState::OFFLINE).orbitColor565());
  chrome.begin(display);
  assert(chrome.agentDrawCount()==1 && chrome.iconDrawCount()==1);
  assert(display.fullScreenFills==0);

  chrome.setProject("A very long project display name");
  chrome.setSessions(5,3,"AUTO_FOCUS");
  chrome.update();
  assert(chrome.projectDrawCount()==2 && chrome.sessionsDrawCount()==2);
  assert(display.drawnY[display.strings-1]==AgentDisplay::FooterTop+AgentDisplay::FooterHeight-14);
  bool sawTruncatedProject=false,sawAuto=false;
  for (uint32_t i=0;i<display.strings && i<16;i++) {
    if (strchr(display.drawnText[i],'~')) sawTruncatedProject=true;
    if (!strcmp(display.drawnText[i],"AUTO")) sawAuto=true;
  }
  assert(sawTruncatedProject && sawAuto);
  const uint32_t stableFills=display.rectFills;
  chrome.update();
  assert(display.rectFills==stableFills); // Stable metadata does not redraw or flicker.
  display.strings=0;
  const uint32_t circlesBeforeBoundsCheck=display.circleFills;
  chrome.setSessions(12,99,"SESSION_LOCK");
  chrome.update();
  assert(chrome.activeSessionCount()==12 && chrome.selectedSessionPosition()==12);
  assert(display.circleFills-circlesBeforeBoundsCheck==7); // Indicator drawing stays within its fixed slots.
  bool sawLock=false;
  for (uint32_t i=0;i<display.strings && i<16;i++) if (!strcmp(display.drawnText[i],"LOCK")) sawLock=true;
  assert(sawLock);
  display.strings=0;
  chrome.setProject("tiny"); chrome.setSessions(0,0,"MANUAL"); chrome.update();
  bool sawManualSessionLabel=false;
  for (uint32_t i=0;i<display.strings && i<16;i++)
    if (!strcmp(display.drawnText[i],"0 sess") || !strcmp(display.drawnText[i],"AUTO") ||
        !strcmp(display.drawnText[i],"LOCK")) sawManualSessionLabel=true;
  assert(!sawManualSessionLabel);
  assert(display.fullScreenFills==0);

  chrome.setAgent(AgentIdentity::Codex);
  chrome.update();
  assert(chrome.agentDrawCount()==2 && chrome.iconDrawCount()==1);
  assert(display.lastRectX==0 && display.lastRectY==20 && display.lastRectW==320 &&
         display.lastRectH==16);
  chrome.setAgent(AgentIdentity::ClaudeCode);
  chrome.update();
  assert(chrome.agentDrawCount()==3 && chrome.iconDrawCount()==1);

  for (uint8_t raw=0;raw<9;++raw) {
    const AgentState state=static_cast<AgentState>(raw);
    chrome.setState(state,agentVisualProfile(state).orbitColor565());
    chrome.update();
    assert(chrome.agentDrawCount()==3);
    assert(chrome.iconDrawCount()==static_cast<uint32_t>(raw)+1U);
  }
  chrome.setAgent(AgentIdentity::ClaudeCode);
  chrome.setState(AgentState::NOTIFICATION,agentVisualProfile(AgentState::NOTIFICATION).orbitColor565());
  chrome.update();
  assert(chrome.agentDrawCount()==3 && chrome.iconDrawCount()==9);
  assert(display.fullScreenFills==0);
  return 0;
}
