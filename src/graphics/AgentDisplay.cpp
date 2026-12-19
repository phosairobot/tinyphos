#include "AgentDisplay.h"

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr uint16_t AgentGray=0xBDF7;
constexpr uint16_t MutedGray=0x7BEF;
constexpr int16_t CenterX=160;

void drawCheck(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawLine(cx-6,cy,cx-2,cy+4,color);
  display.drawLine(cx-2,cy+4,cx+7,cy-6,color);
}

void drawPower(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawCircle(cx,cy,9,color);
  display.fillRect(cx-4,cy-11,9,7,Black);
  display.drawLine(cx,cy-11,cx,cy-1,color);
}

void drawCoffee(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawLine(cx-7,cy-1,cx+6,cy-1,color);
  display.drawLine(cx-6,cy, cx-4,cy+7,color);
  display.drawLine(cx-4,cy+7,cx+4,cy+7,color);
  display.drawLine(cx+4,cy+7,cx+6,cy,color);
  display.drawCircle(cx+8,cy+2,3,color);
  display.drawLine(cx-3,cy-4,cx-3,cy-7,color);
  display.drawLine(cx+1,cy-4,cx+1,cy-7,color);
}

void drawTerminal(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawRoundRect(cx-11,cy-8,22,16,2,color);
  display.drawLine(cx-6,cy-3,cx-2,cy,color);
  display.drawLine(cx-2,cy,cx-6,cy+3,color);
  display.drawLine(cx+1,cy+4,cx+6,cy+4,color);
}

void drawBubble(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawRoundRect(cx-10,cy-8,20,14,3,color);
  display.drawLine(cx-4,cy+6,cx-8,cy+10,color);
  display.drawLine(cx-8,cy+10,cx-8,cy+5,color);
  display.drawLine(cx,cy-4,cx,cy+1,color);
  display.fillCircle(cx,cy+4,1,color);
}

void drawWarning(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawLine(cx,cy-10,cx+11,cy+9,color);
  display.drawLine(cx+11,cy+9,cx-11,cy+9,color);
  display.drawLine(cx-11,cy+9,cx,cy-10,color);
  display.drawLine(cx,cy-4,cx,cy+2,color);
  display.fillCircle(cx,cy+6,1,color);
}

void drawBell(TFT_eSPI& display,int16_t cx,int16_t cy,uint16_t color) {
  display.drawLine(cx-8,cy+5,cx-6,cy+2,color);
  display.drawLine(cx-6,cy+2,cx-6,cy-3,color);
  display.drawLine(cx-6,cy-3,cx-3,cy-7,color);
  display.drawLine(cx-3,cy-7,cx+3,cy-7,color);
  display.drawLine(cx+3,cy-7,cx+6,cy-3,color);
  display.drawLine(cx+6,cy-3,cx+6,cy+2,color);
  display.drawLine(cx+6,cy+2,cx+8,cy+5,color);
  display.drawLine(cx+8,cy+5,cx-8,cy+5,color);
  display.fillCircle(cx,cy+8,2,color);
}
}

void AgentDisplay::begin(TFT_eSPI& display) {
  display_=&display;
  invalidate();
  update();
}

void AgentDisplay::setAgent(AgentIdentity identity) {
  if (identity_!=identity) { identity_=identity; agentDirty_=true; }
}

void AgentDisplay::setState(AgentState state,uint16_t color) {
  if (state_!=state || color_!=color) {
    state_=state;
    color_=color;
    stateDirty_=true;
  }
}

void AgentDisplay::setProject(const char* project) {
  char bounded[sizeof(project_)]{};
  if (project) {
    size_t i=0;
    for (;i<sizeof(bounded)-1 && project[i];++i) {
      const unsigned char c=static_cast<unsigned char>(project[i]);
      bounded[i]=(c>=32 && c<127)?static_cast<char>(c):'?';
    }
    if (project[i] && i>=sizeof(bounded)-1) {
      bounded[sizeof(bounded)-2]='~';
      bounded[sizeof(bounded)-1]='\0';
    }
  }
  if (strncmp(project_,bounded,sizeof(project_))) {
    memcpy(project_,bounded,sizeof(project_));
    projectDirty_=true;
  }
}

void AgentDisplay::setSessions(uint8_t activeCount,uint8_t selectedPosition,const char* focusMode) {
  const uint8_t boundedCount=activeCount>99?99:activeCount;
  const uint8_t boundedPosition=selectedPosition>boundedCount?boundedCount:selectedPosition;
  char boundedFocus[sizeof(focusMode_)]="MANUAL";
  if (focusMode && (!strcmp(focusMode,"AUTO_FOCUS") || !strcmp(focusMode,"SESSION_LOCK")))
    strncpy(boundedFocus,focusMode,sizeof(boundedFocus)-1);
  if (activeCount_!=boundedCount || selectedPosition_!=boundedPosition ||
      strcmp(focusMode_,boundedFocus)) {
    activeCount_=boundedCount;
    selectedPosition_=boundedPosition;
    strncpy(focusMode_,boundedFocus,sizeof(focusMode_)-1);
    focusMode_[sizeof(focusMode_)-1]='\0';
    sessionsDirty_=true;
  }
}

void AgentDisplay::invalidate() {
  agentDirty_=stateDirty_=projectDirty_=sessionsDirty_=true;
}

void AgentDisplay::update() {
  if (!display_) return;
  if (agentDirty_) {
    display_->fillRect(0,0,320,HeaderHeight,Black);
    display_->setTextColor(AgentGray,Black);
    const char* name=agentIdentityName(identity_);
    const int16_t width=display_->textWidth(name,2);
    display_->drawString(name,(320-width)/2,3,2);
    drawProject();
    agentDirty_=false;
    ++agentDrawCount_;
  }
  if (stateDirty_) {
    display_->fillRect(0,FooterTop,320,FooterHeight,Black);
    drawIcon();
    drawSessions();
    stateDirty_=false;
    ++iconDrawCount_;
  }
  if (projectDirty_) drawProject();
  if (sessionsDirty_) drawSessions();
}

void AgentDisplay::drawProject() {
  if (!display_) return;
  display_->fillRect(0,20,320,16,Black);
  if (project_[0]) {
    char visible[sizeof(project_)];
    strncpy(visible,project_,sizeof(visible)-1);
    visible[sizeof(visible)-1]='\0';
    while (strlen(visible) && display_->textWidth(visible,1)>308) {
      const size_t n=strlen(visible);
      visible[n-1]='\0';
      if (n>1) visible[n-2]='~';
    }
    display_->setTextColor(MutedGray,Black);
    const int16_t width=display_->textWidth(visible,1);
    display_->drawString(visible,(320-width)/2,24,1);
  }
  projectDirty_=false;
  ++projectDrawCount_;
}

void AgentDisplay::drawSessions() {
  if (!display_) return;
  display_->fillRect(0,FooterTop+FooterHeight-17,320,17,Black);
  if (strcmp(focusMode_,"MANUAL")) {
    char count[12];
    snprintf(count,sizeof(count),"%u sess",static_cast<unsigned>(activeCount_));
    display_->setTextColor(AgentGray,Black);
    display_->drawString(count,3,FooterTop+FooterHeight-14,1);
    const char* focus=!strcmp(focusMode_,"SESSION_LOCK")?"LOCK":"AUTO";
    const int16_t fw=display_->textWidth(focus,1);
    display_->drawString(focus,317-fw,FooterTop+FooterHeight-14,1);
    if (activeCount_) {
      const uint8_t slots=activeCount_>7?7:activeCount_;
      const uint8_t selected=activeCount_>7
          ? static_cast<uint8_t>((static_cast<uint16_t>(selectedPosition_?selectedPosition_-1:0)*6)/
                                 (activeCount_-1))
          : static_cast<uint8_t>(selectedPosition_?selectedPosition_-1:255);
      const int16_t start=CenterX-static_cast<int16_t>(slots-1)*6/2;
      for (uint8_t i=0;i<slots;i++) {
        const uint16_t dot=(i==selected && selectedPosition_)?color_:MutedGray;
        display_->fillCircle(start+i*6,FooterTop+FooterHeight-8,2,dot);
      }
    }
  }
  sessionsDirty_=false;
  ++sessionsDrawCount_;
}

void AgentDisplay::drawIcon() {
  const int16_t cx=CenterX,cy=IconCenterY;
  switch (state_) {
    case AgentState::OFFLINE: drawPower(*display_,cx,cy,color_); break;
    case AgentState::IDLE: drawCoffee(*display_,cx,cy,color_); break;
    case AgentState::THINKING:
      display_->fillCircle(cx-6,cy,2,color_);
      display_->fillCircle(cx,cy,2,color_);
      display_->fillCircle(cx+6,cy,2,color_);
      break;
    case AgentState::WORKING: drawTerminal(*display_,cx,cy,color_); break;
    case AgentState::WAITING_USER: drawBubble(*display_,cx,cy,color_); break;
    case AgentState::DONE: drawCheck(*display_,cx,cy,color_); break;
    case AgentState::SUCCESS:
      display_->drawCircle(cx,cy,10,color_);
      drawCheck(*display_,cx,cy,color_);
      break;
    case AgentState::ERROR: drawWarning(*display_,cx,cy,color_); break;
    case AgentState::NOTIFICATION: drawBell(*display_,cx,cy,color_); break;
  }
}
