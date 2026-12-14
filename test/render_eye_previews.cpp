#include <stdio.h>
#include <string.h>
#include "EyeRenderer.h"
#include "AgentVisualProfiles.h"

uint32_t testNow=100;
uint8_t testPinValues[128]={0};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0;
uint32_t testNoToneCalls=0;
TestSerial Serial;

int main(int argc,char** argv){
  if(argc!=2)return 2;
  const EyeStyle styles[]={EyeStyle::Classic,EyeStyle::Robot,EyeStyle::Cute};
  const char* styleNames[]={"classic","robot","cute"};
  for(uint8_t state=0;state<9;++state){
    const AgentState agent=static_cast<AgentState>(state);
    const AgentVisualProfile& profile=agentVisualProfile(agent);
    for(uint8_t style=0;style<3;++style){
      testNow=100;
      TFT_eSPI display;
      EyeRenderer renderer;
      renderer.begin(display);
      renderer.setStyle(styles[style]);
      renderer.setColor(profile.orbitColor565());
      renderer.setExpression(toEyeExpression(profile.futureExpression));
      uint8_t frames=24;
      if(agent==AgentState::THINKING)frames=60;
      if(agent==AgentState::DONE)frames=14;
      if(agent==AgentState::NOTIFICATION)frames=8;
      for(uint8_t frame=0;frame<frames;++frame){testNow+=25;renderer.update(testNow);}
      char path[512];
      snprintf(path,sizeof(path),"%s/%02u_%s.ppm",argv[1],state,styleNames[style]);
      if(!display.writePpm(path))return 3;
    }
  }
  return 0;
}
