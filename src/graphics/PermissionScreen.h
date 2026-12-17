#pragma once
#include <TFT_eSPI.h>
#include "../../include/AgentIdentity.h"

class PermissionScreen {
 public:
  static void draw(TFT_eSPI& display,AgentIdentity agent,const char* project,const char* operation,uint8_t selected,bool reviewOnly=false,const char* category=nullptr,bool informationalNotice=false);
  static void draw(TFT_eSPI& display,AgentIdentity agent,const char* description,uint8_t selected);
  static void drawSelection(TFT_eSPI& display,uint8_t previous,uint8_t selected,uint8_t optionCount=3);
  static const char* categoryLabel(const char* categoryId);
};
