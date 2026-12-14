#pragma once
#include <TFT_eSPI.h>
#include "../../include/AgentIdentity.h"
#include "../agent/AgentStateMachine.h"

class AgentDisplay {
 public:
  static constexpr int16_t HeaderHeight=24;
  static constexpr int16_t FooterTop=204;
  static constexpr int16_t FooterHeight=36;
  static constexpr int16_t IconCenterY=222;

  void begin(TFT_eSPI& display);
  void setAgent(AgentIdentity identity);
  void setState(AgentState state,uint16_t color);
  void invalidate();
  void update();
  uint32_t agentDrawCount() const { return agentDrawCount_; }
  uint32_t iconDrawCount() const { return iconDrawCount_; }

 private:
  TFT_eSPI* display_=nullptr;
  AgentIdentity identity_=AgentIdentity::TinyPhos;
  AgentState state_=AgentState::OFFLINE;
  uint16_t color_=0x738F;
  bool agentDirty_=true,stateDirty_=true;
  uint32_t agentDrawCount_=0,iconDrawCount_=0;
  void drawIcon();
};
