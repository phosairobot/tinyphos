#include "PermissionScreen.h"
#include <stdio.h>

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr uint16_t Highlight=0x39E7;
constexpr int16_t PanelX=18,PanelY=39,PanelW=284,PanelH=158;
constexpr int16_t ReviewPanelY=18,ReviewPanelH=204;
const char* const Options[]={"Allow Once","Deny","Review on Computer"};
const char* const LegacyProject="Control Center";
void centered(TFT_eSPI& display,const char* text,int16_t y,uint8_t font) {
  const int16_t width=display.textWidth(text,font);
  display.drawString(text,(320-width)/2,y,font);
}
void drawRow(TFT_eSPI& display,uint8_t row,bool active,bool reviewOnly=false,int16_t reviewOffset=75) {
  if (row>=(reviewOnly?1:3)) return;
  constexpr int16_t rowX=PanelX+17,rowW=PanelW-34;
  const int16_t rowY=(reviewOnly?ReviewPanelY+reviewOffset:PanelY+75)+row*22;
  const uint16_t background=active?Highlight:Black;
  display.fillRoundRect(rowX,rowY-2,rowW,20,3,background);
  display.setTextColor(active?TFT_CYAN:TFT_WHITE,background);
  centered(display,reviewOnly?Options[2]:Options[row],rowY,2);
}
}

void PermissionScreen::draw(TFT_eSPI& display,AgentIdentity agent,const char* project,const char* operation,uint8_t selected,bool reviewOnly,const char* category,bool informationalNotice) {
  const int16_t x=PanelX,y=reviewOnly?ReviewPanelY:PanelY,w=PanelW,h=reviewOnly?ReviewPanelH:PanelH;
  display.fillRoundRect(x,y,w,h,7,Black);
  display.drawRoundRect(x,y,w,h,7,TFT_WHITE);
  display.setTextColor(TFT_WHITE,Black);
  centered(display,agentIdentityName(agent),y+7,2);
  char projectLine[29];
  snprintf(projectLine,sizeof(projectLine),"Project: %s",project?project:LegacyProject);
  centered(display,projectLine,y+29,1);
  if (reviewOnly && category) {
    centered(display,"Permission required",y+52,2);
    centered(display,"Operation category",y+77,1);
    centered(display,category,y+94,2);
    for (uint8_t row=0;row<1;row++) drawRow(display,row,row==selected,true,139);
    if (informationalNotice) centered(display,"Press center to dismiss",y+174,1);
  } else {
    centered(display,operation?operation:"Review on Computer",y+46,1);
    for (uint8_t row=0;row<(reviewOnly?1:3);row++) drawRow(display,row,row==selected,reviewOnly);
  }
}

void PermissionScreen::draw(TFT_eSPI& display,AgentIdentity agent,const char* description,uint8_t selected) {
  draw(display,agent,LegacyProject,description,selected);
}

const char* PermissionScreen::categoryLabel(const char* categoryId) {
  if (!categoryId) return nullptr;
  if (!strcmp(categoryId,"file_reading")) return "File reading";
  if (!strcmp(categoryId,"file_creation")) return "File creation";
  if (!strcmp(categoryId,"file_modification")) return "File modification";
  if (!strcmp(categoryId,"directory_creation")) return "Directory creation";
  if (!strcmp(categoryId,"running_tests")) return "Running tests";
  if (!strcmp(categoryId,"building_projects")) return "Building projects";
  if (!strcmp(categoryId,"installing_dependencies")) return "Installing dependencies";
  if (!strcmp(categoryId,"git_commit")) return "Git commit";
  if (!strcmp(categoryId,"git_push")) return "Git push";
  if (!strcmp(categoryId,"git_pull")) return "Git pull";
  if (!strcmp(categoryId,"network_requests")) return "Network requests";
  if (!strcmp(categoryId,"shell_commands")) return "Shell commands";
  if (!strcmp(categoryId,"other_operations")) return "Other operations";
  return nullptr;
}

void PermissionScreen::drawSelection(TFT_eSPI& display,uint8_t previous,uint8_t selected,uint8_t optionCount) {
  if (previous==selected || previous>=optionCount || selected>=optionCount) return;
  drawRow(display,previous,false);
  drawRow(display,selected,true);
}
