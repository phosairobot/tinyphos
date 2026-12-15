#include "PermissionScreen.h"

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr uint16_t Highlight=0x39E7;
constexpr int16_t PanelX=18,PanelY=57,PanelW=284;
const char* const Options[]={"Allow Once","Deny","Review on Computer"};
void centered(TFT_eSPI& display,const char* text,int16_t y,uint8_t font) {
  const int16_t width=display.textWidth(text,font);
  display.drawString(text,(320-width)/2,y,font);
}
void drawRow(TFT_eSPI& display,uint8_t row,bool active) {
  if (row>=3) return;
  constexpr int16_t rowX=PanelX+17,rowW=PanelW-34;
  const int16_t rowY=PanelY+51+row*22;
  const uint16_t background=active?Highlight:Black;
  display.fillRoundRect(rowX,rowY-2,rowW,20,3,background);
  display.setTextColor(active?TFT_CYAN:TFT_WHITE,background);
  centered(display,Options[row],rowY,2);
}
}

void PermissionScreen::draw(TFT_eSPI& display,AgentIdentity agent,const char* description,uint8_t selected) {
  constexpr int16_t x=PanelX,y=PanelY,w=PanelW,h=126;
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
  for (uint8_t row=0;row<3;row++) drawRow(display,row,row==selected);
}

void PermissionScreen::drawSelection(TFT_eSPI& display,uint8_t previous,uint8_t selected) {
  if (previous==selected || previous>=3 || selected>=3) return;
  drawRow(display,previous,false);
  drawRow(display,selected,true);
}
