#include <stdio.h>
#include <string.h>
#include "EyeRenderer.h"
#include "AgentDisplay.h"
#include "AgentVisualProfiles.h"
#include <cassert>

uint32_t testNow=100;
uint8_t testPinValues[128]={0};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0;
uint32_t testNoToneCalls=0;
TestSerial Serial;

static void assertLayout(const EyeRenderer& renderer) {
  for(uint8_t eye=0;eye<2;++eye){
    const EyeBounds bounds=renderer.lastCompositeBounds(eye);
    if (!(bounds.valid && bounds.x>=0 && bounds.x+bounds.width<=320 &&
          bounds.y>=AgentDisplay::HeaderHeight && bounds.y+bounds.height<=AgentDisplay::FooterTop))
      fprintf(stderr,"eye %u bounds %d,%d %dx%d header=%d footer=%d\n",eye,bounds.x,bounds.y,
              bounds.width,bounds.height,AgentDisplay::HeaderHeight,AgentDisplay::FooterTop);
    assert(bounds.valid && bounds.x>=0 && bounds.x+bounds.width<=320);
    assert(bounds.y>=AgentDisplay::HeaderHeight && bounds.y+bounds.height<=AgentDisplay::FooterTop);
  }
  assert(EyeRenderer::EyeTileTop>=AgentDisplay::HeaderHeight);
  assert(EyeRenderer::EyeTileTop+EyeRenderer::EyeTileHeight<=AgentDisplay::FooterTop);
}

int main(int argc,char** argv){
  if(argc!=2)return 2;
  {
    TFT_eSPI display;
    AgentDisplay chrome;
    chrome.setAgent(AgentIdentity::ClaudeCode);
    chrome.begin(display);
    assert(display.pixelAt(94,7)!=TFT_BLACK);
    const uint32_t iconDraws=chrome.iconDrawCount();
    chrome.setAgent(AgentIdentity::Codex);
    chrome.update();
    assert(display.pixelAt(94,7)==TFT_BLACK);
    assert(chrome.iconDrawCount()==iconDraws);
    chrome.setState(AgentState::THINKING,agentVisualProfile(AgentState::THINKING).orbitColor565());
    chrome.update();
    assert(chrome.iconDrawCount()==iconDraws+1);
  }
  const EyeStyle styles[]={EyeStyle::Classic,EyeStyle::Robot,EyeStyle::Cute};
  const char* styleNames[]={"classic","robot","cute"};
  {
    testNow=100;
    TFT_eSPI display;
    EyeRenderer renderer;
    renderer.begin(display);
    renderer.setGaze(-1.0f,1.0f);
    AgentDisplay chrome;
    chrome.setAgent(AgentIdentity::ClaudeCode);
    chrome.begin(display);
    for(uint8_t style=0;style<3;++style){
      renderer.setStyle(styles[style]);
      for(uint8_t state=0;state<9;++state){
        const AgentVisualProfile& profile=agentVisualProfile(static_cast<AgentState>(state));
        renderer.setColor(profile.orbitColor565());
        renderer.setExpression(toEyeExpression(profile.futureExpression));
        for(uint8_t frame=0;frame<8;++frame){testNow+=25;renderer.update(testNow);assertLayout(renderer);}
      }
    }
  }
  for(uint8_t state=0;state<9;++state){
    const AgentState agent=static_cast<AgentState>(state);
    const AgentVisualProfile& profile=agentVisualProfile(agent);
    const AgentIdentity identity=(state%2==0)?AgentIdentity::ClaudeCode:AgentIdentity::Codex;
    for(uint8_t style=0;style<3;++style){
      testNow=100;
      TFT_eSPI display;
      EyeRenderer renderer;
      renderer.begin(display);
      renderer.setStyle(styles[style]);
      renderer.setColor(profile.orbitColor565());
      renderer.setExpression(toEyeExpression(profile.futureExpression));
      renderer.setGaze(-1.0f,1.0f);
      AgentDisplay chrome;
      chrome.setAgent(identity);
      chrome.setProject("tinyphos");
      chrome.setSessions(4,2,"AUTO_FOCUS");
      chrome.setState(agent,profile.orbitColor565());
      chrome.begin(display);
      uint8_t frames=24;
      if(agent==AgentState::THINKING)frames=60;
      if(agent==AgentState::DONE)frames=14;
      if(agent==AgentState::NOTIFICATION)frames=8;
      for(uint8_t frame=0;frame<frames;++frame){testNow+=25;renderer.update(testNow);assertLayout(renderer);}
      renderer.blink();
      testNow+=10;renderer.update(testNow);
      assertLayout(renderer);
      testNow+=160;renderer.update(testNow);
      assertLayout(renderer);
      char path[512];
      snprintf(path,sizeof(path),"%s/%02u_%s.ppm",argv[1],state,styleNames[style]);
      if(!display.writePpm(path))return 3;
      if(state==3 && style==0){
        char variantPath[512];
        snprintf(variantPath,sizeof(variantPath),"%s/multi-auto.ppm",argv[1]);
        if(!display.writePpm(variantPath))return 4;
        chrome.setSessions(4,3,"SESSION_LOCK"); chrome.update();
        snprintf(variantPath,sizeof(variantPath),"%s/multi-lock.ppm",argv[1]);
        if(!display.writePpm(variantPath))return 5;
        chrome.setProject(""); chrome.setSessions(0,0,"MANUAL"); chrome.update();
        snprintf(variantPath,sizeof(variantPath),"%s/multi-manual.ppm",argv[1]);
        if(!display.writePpm(variantPath))return 6;
      }
    }
  }
  return 0;
}
