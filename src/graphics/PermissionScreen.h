#pragma once
#include <TFT_eSPI.h>
#include "../../include/AgentIdentity.h"

class PermissionScreen {
 public:
  static void draw(TFT_eSPI& display,AgentIdentity agent,const char* description,uint8_t selected);
};
