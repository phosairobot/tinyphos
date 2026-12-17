#include <stdio.h>
#include "PermissionScreen.h"

uint32_t testNow=100;
uint8_t testPinValues[128]={};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0,testNoToneCalls=0;
TestSerial Serial;

int main(int argc,char** argv) {
  if (argc!=2) return 2;
  const char* labels[]={"File reading","File creation","File modification","Directory creation",
    "Running tests","Building projects","Installing dependencies","Git commit","Git push",
    "Git pull","Network requests","Shell commands","Other operations"};
  for (unsigned index=0;index<sizeof(labels)/sizeof(labels[0]);++index) {
    TFT_eSPI display;
    display.fillScreen(TFT_BLACK);
    PermissionScreen::draw(display,AgentIdentity::ClaudeCode,"sample","Review required",0,true,labels[index]);
    char path[512];
    snprintf(path,sizeof(path),"%s/%02u.ppm",argv[1],index);
    if (!display.writePpm(path)) return 3;
  }
  return 0;
}
