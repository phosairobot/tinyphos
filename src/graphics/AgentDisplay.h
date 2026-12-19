#pragma once
#include <TFT_eSPI.h>
#include "../../include/AgentIdentity.h"
#include "../agent/AgentStateMachine.h"

class AgentDisplay {
 public:
  static constexpr int16_t HeaderHeight=36;
  static constexpr int16_t FooterTop=202;
  static constexpr int16_t FooterHeight=38;
  static constexpr int16_t IconCenterY=211;

  void begin(TFT_eSPI& display);
  void setAgent(AgentIdentity identity);
  void setState(AgentState state,uint16_t color);
  void setProject(const char* project);
  void setSessions(uint8_t activeCount,uint8_t selectedPosition,const char* focusMode);
  void invalidate();
  void update();
  uint32_t agentDrawCount() const { return agentDrawCount_; }
  uint32_t iconDrawCount() const { return iconDrawCount_; }
  uint32_t projectDrawCount() const { return projectDrawCount_; }
  uint32_t sessionsDrawCount() const { return sessionsDrawCount_; }
  uint8_t activeSessionCount() const { return activeCount_; }
  uint8_t selectedSessionPosition() const { return selectedPosition_; }

 private:
  TFT_eSPI* display_=nullptr;
  AgentIdentity identity_=AgentIdentity::TinyPhos;
  AgentState state_=AgentState::OFFLINE;
  uint16_t color_=0x738F;
  bool agentDirty_=true,stateDirty_=true;
  bool projectDirty_=true,sessionsDirty_=true;
  char project_[20]{};
  uint8_t activeCount_=0,selectedPosition_=0;
  char focusMode_[16]="MANUAL";
  uint32_t agentDrawCount_=0,iconDrawCount_=0,projectDrawCount_=0,sessionsDrawCount_=0;
  void drawIcon();
  void drawProject();
  void drawSessions();
};
