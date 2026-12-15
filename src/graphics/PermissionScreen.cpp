#include "PermissionScreen.h"

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr uint16_t Highlight=0x39E7;
constexpr int16_t CenterX=160;
void centered(TFT_eSPI& display,const char* text,int16_t y,uint8_t font) {
  const int16_t width=display.textWidth(text,font);
  display.drawString(text,(320-width)/2,y,font);
}
}

void PermissionScreen::draw(TFT_eSPI& display,AgentIdentity agent,const char* description,uint8_t selected) {
  constexpr int16_t x=18,y=57,w=284,h=126;
  display.fillRoundRect(x,y,w,h,7,Black);
  display.drawRoundRect(x,y,w,h,7,TFT_WHITE);
  display.setTextColor(TFT_WHITE,Black);
  centered(display,agentIdentityName(agent),y+7,2);
  char shortDescription[40];
  uint8_t i=0;
  while (description && description[i] && i<sizeof(shortDescription)-1) {
    const unsigned char c=static_cast<unsigned char>(description[i]);
    shortDescription[i]=(c>=32 && c<127)?static_cast<char>(c):' ';
    ++i;
  }
  shortDescription[i]='\0';
  centered(display,shortDescription,y+30,1);
  const char* options[]={"Allow Once","Deny","Review on Computer"};
  for (uint8_t row=0;row<3;row++) {
    const int16_t rowY=y+51+row*22;
    const bool active=row==selected;
    if (active) display.fillRoundRect(x+17,rowY-2,w-34,20,3,Highlight);
    display.setTextColor(active?TFT_CYAN:TFT_WHITE,active?Highlight:Black);
    centered(display,options[row],rowY,2);
  }
}
