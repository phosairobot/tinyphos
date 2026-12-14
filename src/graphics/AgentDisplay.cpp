#include "AgentDisplay.h"

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr uint16_t AgentGray=0xBDF7;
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

void AgentDisplay::invalidate() {
  agentDirty_=stateDirty_=true;
}

void AgentDisplay::update() {
  if (!display_) return;
  if (agentDirty_) {
    display_->fillRect(0,0,320,HeaderHeight,Black);
    display_->setTextColor(AgentGray,Black);
    const char* name=agentIdentityName(identity_);
    const int16_t width=display_->textWidth(name,2);
    display_->drawString(name,(320-width)/2,3,2);
    agentDirty_=false;
    ++agentDrawCount_;
  }
  if (stateDirty_) {
    display_->fillRect(0,FooterTop,320,FooterHeight,Black);
    drawIcon();
    stateDirty_=false;
    ++iconDrawCount_;
  }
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
