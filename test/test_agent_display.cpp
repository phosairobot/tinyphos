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

  chrome.setAgent(AgentIdentity::Codex);
  chrome.update();
  assert(chrome.agentDrawCount()==2 && chrome.iconDrawCount()==1);
  assert(display.lastRectX==0 && display.lastRectY==0 && display.lastRectW==320 &&
         display.lastRectH==AgentDisplay::HeaderHeight);
  chrome.setAgent(AgentIdentity::ClaudeCode);
  chrome.update();
  assert(chrome.agentDrawCount()==3 && chrome.iconDrawCount()==1);

  for (uint8_t raw=0;raw<9;++raw) {
    const AgentState state=static_cast<AgentState>(raw);
    chrome.setState(state,agentVisualProfile(state).orbitColor565());
    chrome.update();
    assert(chrome.agentDrawCount()==3);
    assert(chrome.iconDrawCount()==raw+1);
  }
  chrome.setAgent(AgentIdentity::ClaudeCode);
  chrome.setState(AgentState::NOTIFICATION,agentVisualProfile(AgentState::NOTIFICATION).orbitColor565());
  chrome.update();
  assert(chrome.agentDrawCount()==3 && chrome.iconDrawCount()==9);
  assert(display.fullScreenFills==0);
  return 0;
}
