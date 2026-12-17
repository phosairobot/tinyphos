#include <assert.h>
#include <math.h>
#include <stdint.h>
#include "EyeExpressionController.h"
#include "EyeRenderer.h"
#include "AgentVisualProfiles.h"

uint32_t testNow=0;
uint8_t testPinValues[128]={0};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0;
uint32_t testNoToneCalls=0;
TestSerial Serial;

namespace {
void advance(EyeExpressionController& controller,uint32_t& now,uint32_t step,uint32_t duration) {
  const uint32_t end=now+duration;
  while (now<end) { now+=step; controller.update(now); }
}

void testAllLifecycleProfilesAndStyles() {
  TFT_eSPI display;
  EyeRenderer renderer;
  testNow=10;
  renderer.begin(display);
  const EyeStyle styles[]={EyeStyle::Classic,EyeStyle::Robot,EyeStyle::Cute};
  for (uint8_t state=0;state<9;state++) {
    const AgentVisualProfile& profile=agentVisualProfile(static_cast<AgentState>(state));
    const EyeExpression expression=toEyeExpression(profile.futureExpression);
    renderer.setExpression(expression);
    for (uint8_t style=0;style<3;style++) {
      renderer.setStyle(styles[style]);
      renderer.setGaze(0.65f,-0.4f);
      for (uint8_t frame=0;frame<12;frame++) {
        testNow+=33;
        renderer.update(testNow);
      }
      if (state!=static_cast<uint8_t>(AgentState::OFFLINE) &&
          state!=static_cast<uint8_t>(AgentState::DONE) &&
          state!=static_cast<uint8_t>(AgentState::SUCCESS)) {
        assert(renderer.pupilOffsetX()>0);
        assert(renderer.pupilOffsetX()<=40 && renderer.pupilOffsetX()>=-40);
        assert(renderer.pupilOffsetY()<=40 && renderer.pupilOffsetY()>=-40);
      }
    }
  }
  assert(display.fullScreenFills==1);
  assert(display.spritePushes>0);
  assert(renderer.renderCount()>20);
}

void testAnimationCanAdvanceWithoutDrawingDuringPermissionDisplay() {
  TFT_eSPI display;
  EyeRenderer renderer;
  testNow=100;
  renderer.begin(display);
  const uint32_t rendered=renderer.renderCount();
  renderer.setGaze(0.8f,-0.5f);
  renderer.update(testNow+33,false);
  assert(renderer.renderCount()==rendered);
  renderer.update(testNow+66,true);
  assert(renderer.renderCount()>rendered);
}

bool encloses(const EyeBounds& outer,const EyeBounds& inner) {
  return outer.valid && inner.valid && outer.x<=inner.x && outer.y<=inner.y &&
      outer.x+outer.width>=inner.x+inner.width && outer.y+outer.height>=inner.y+inner.height;
}

void settle(EyeRenderer& renderer,uint32_t& now,uint32_t duration=700) {
  const uint32_t end=now+duration;
  while (now<end) { now+=25; renderer.update(now); }
}

void testAllOrderedStateTransitionsCoverPreviousGeometry() {
  const EyeStyle styles[]={EyeStyle::Classic,EyeStyle::Robot,EyeStyle::Cute};
  for (uint8_t style=0;style<3;style++) {
    for (uint8_t from=0;from<9;from++) {
      for (uint8_t to=0;to<9;to++) {
        TFT_eSPI display;
        EyeRenderer renderer;
        testNow=100;
        renderer.begin(display);
        renderer.setStyle(styles[style]);
        const EyeExpression source=toEyeExpression(agentVisualProfile(static_cast<AgentState>(from)).futureExpression);
        const EyeExpression destination=toEyeExpression(agentVisualProfile(static_cast<AgentState>(to)).futureExpression);
        renderer.setExpression(source);
        settle(renderer,testNow);
        const uint32_t priorRender=renderer.renderCount();
        const uint32_t priorInvalidation=renderer.invalidationCount();
        const bool changed=source!=destination;
        renderer.setExpression(destination);
        if (!changed) {
          assert(renderer.invalidationCount()==priorInvalidation);
          settle(renderer,testNow,100);
          assert(renderer.renderCount()>=priorRender);
          continue;
        }
        for (uint8_t frame=0;frame<60;frame++) {
          const EyeBounds oldLeft=renderer.renderedEyeBounds(0),oldRight=renderer.renderedEyeBounds(1);
          const uint32_t before=renderer.renderCount();
          testNow+=25;
          renderer.update(testNow);
          if (renderer.renderCount()!=before) {
            assert(encloses(renderer.lastCompositeBounds(0),oldLeft));
            assert(encloses(renderer.lastCompositeBounds(1),oldRight));
            assert(encloses(renderer.lastCompositeBounds(0),renderer.renderedEyeBounds(0)));
            assert(encloses(renderer.lastCompositeBounds(1),renderer.renderedEyeBounds(1)));
          }
        }
        assert(display.fullScreenFills==1);
        assert(display.spritePushes>2);
      }
    }
  }
}

void testSmoothTransitionsAndFrameRateIndependence() {
  EyeExpressionController slow,fast;
  slow.begin(0); fast.begin(0);
  slow.setExpression(EyeExpression::Focused,0);
  fast.setExpression(EyeExpression::Focused,0);
  uint32_t slowNow=0,fastNow=0;
  advance(slow,slowNow,33,900);
  advance(fast,fastNow,10,900);
  assert(fabsf(slow.pose().openness-fast.pose().openness)<0.015f);
  assert(slow.pose().openness<0.84f && slow.pose().openness>0.81f);
}

void testThinkingGlanceAddsAndThenReturnsEmotionalGaze() {
  EyeExpressionController controller;
  uint32_t now=0;
  controller.begin(now);
  controller.setExpression(EyeExpression::Thinking,now);
  advance(controller,now,25,1500);
  assert(controller.pose().gazeY< -0.15f);
  advance(controller,now,25,1400);
  assert(fabsf(controller.pose().gazeY)<0.05f);
}

void testDoneAndSurpriseAreTransientWithoutChangingExpression() {
  EyeExpressionController done,surprised;
  uint32_t now=0;
  done.begin(now); done.setExpression(EyeExpression::Satisfied,now);
  advance(done,now,25,350);
  assert(done.expression()==EyeExpression::Satisfied);
  assert(done.pose().smile>0.2f);
  advance(done,now,25,1800);
  assert(done.expression()==EyeExpression::Satisfied);
  assert(done.pose().smile<0.05f);
  now=0; surprised.begin(now); surprised.setExpression(EyeExpression::Surprised,now);
  advance(surprised,now,25,150);
  assert(surprised.pose().openness>1.1f);
  advance(surprised,now,25,1500);
  assert(surprised.expression()==EyeExpression::Surprised);
  assert(fabsf(surprised.pose().openness-1.0f)<0.03f);
}

void testExpressionShapesAreDistinctAndGazeOffsetsAreIntentional() {
  EyeExpressionController controller;
  uint32_t now=0;
  controller.begin(now);
  controller.setExpression(EyeExpression::Sleepy,now);
  advance(controller,now,20,600);
  assert(controller.pose().openness<0.20f);

  controller.setExpression(EyeExpression::Focused,now);
  advance(controller,now,20,500);
  assert(controller.pose().gazeY>0.10f);

  controller.setExpression(EyeExpression::Thinking,now);
  advance(controller,now,20,1450);
  assert(controller.pose().gazeY< -0.15f);
  assert(controller.pose().gazeX>0.03f);

  controller.setExpression(EyeExpression::Satisfied,now);
  advance(controller,now,20,350);
  assert(controller.pose().smile>0.3f && controller.pose().openness>0.95f);
  controller.setExpression(EyeExpression::Happy,now);
  advance(controller,now,20,500);
  assert(controller.pose().smile>0.9f && controller.pose().openness>0.95f);
}
}

int main() {
  testAnimationCanAdvanceWithoutDrawingDuringPermissionDisplay();
  testAllLifecycleProfilesAndStyles();
  testAllOrderedStateTransitionsCoverPreviousGeometry();
  testSmoothTransitionsAndFrameRateIndependence();
  testThinkingGlanceAddsAndThenReturnsEmotionalGaze();
  testDoneAndSurpriseAreTransientWithoutChangingExpression();
  testExpressionShapesAreDistinctAndGazeOffsetsAreIntentional();
  return 0;
}
