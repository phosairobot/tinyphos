#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "MotionMath.h"
#include "GazeGeometry.h"

static MotionOutput hold(MotionProcessor& p, MotionVector raw, float seconds, float dt=0.01f) {
  MotionOutput out{};
  const int count=(int)lroundf(seconds/dt);
  for (int i=0;i<count;i++) out=p.update(raw,dt);
  return out;
}

int main() {
  MotionConfig cfg;
  MotionProcessor neutral(cfg);
  neutral.reset({0,0,1});
  MotionOutput out=hold(neutral,{0,0,1},2.0f);
  assert(fabsf(out.targetX)<0.001f && fabsf(out.targetY)<0.001f); // stable stillness

  // Held tilt reaches a visible position, then returns to center when neutral is restored.
  out=hold(neutral,{0.22f,0,0.975f},1.0f);
  assert(out.tiltX>0.35f && fabsf(out.shakeX)<0.08f);
  const float held=out.targetX;
  out=hold(neutral,{0.22f,0,0.975f},1.0f);
  assert(fabsf(out.targetX-held)<0.01f);
  out=hold(neutral,{0,0,1},1.5f);
  assert(fabsf(out.targetX)<0.04f);

  // Alternate real dynamic accelerations: the shake branch responds quickly in both directions.
  MotionProcessor shake(cfg); shake.reset({0,0,1});
  float minShake=0,maxShake=0;
  for (int i=0;i<80;i++) {
    const float x=((i/5)%2==0)?0.75f:-0.75f;
    out=shake.update({x,0,1},0.01f);
    if (out.shakeX<minShake) minShake=out.shakeX;
    if (out.shakeX>maxShake) maxShake=out.shakeX;
  }
  assert(minShake < -0.35f && maxShake > 0.35f);

  // Shake over an existing tilt decays back to that tilt, not to center.
  MotionProcessor mixed(cfg); mixed.reset({0,0,1});
  out=hold(mixed,{0.20f,0,0.98f},1.3f);
  const float tiltOnly=out.tiltX;
  for (int i=0;i<30;i++) {
    const float d=(i%2==0)?0.35f:-0.35f;
    out=mixed.update({0.20f+d,0,0.98f},0.01f);
  }
  out=hold(mixed,{0.20f,0,0.98f},1.0f);
  assert(out.targetX>0.25f && fabsf(out.targetX-out.tiltX)<0.03f);
  assert(fabsf(out.tiltX-tiltOnly)<0.08f);

  // Axis inversion and swap are applied in one mapping stage.
  MotionConfig swapped=cfg; swapped.swapXY=true; swapped.xSign=-1; swapped.ySign=1;
  MotionProcessor mapped(swapped); mapped.reset({0,0,1});
  out=hold(mapped,{0.20f,0.15f,0.96f},1.0f);
  assert(out.tiltX>0 && out.tiltY<0); // signs are applied before swapping final display coordinates.

  // Hardware observation: current physical direction mapping is corrected by exchanging final gaze coordinates.
  MotionConfig hardware=cfg; hardware.swapXY=true; hardware.xSign=1; hardware.ySign=-1;
  MotionProcessor oriented(hardware); oriented.reset({0,0,1});
  out=hold(oriented,{0,0.30f,0.954f},1.0f); assert(out.targetX<0 && fabsf(out.targetY)<0.05f); // left
  oriented.reset({0,0,1}); out=hold(oriented,{0,-0.30f,0.954f},1.0f); assert(out.targetX>0 && fabsf(out.targetY)<0.05f); // right
  oriented.reset({0,0,1}); out=hold(oriented,{0.30f,0,0.954f},1.0f); assert(out.targetY>0 && fabsf(out.targetX)<0.05f); // down
  oriented.reset({0,0,1}); out=hold(oriented,{-0.30f,0,0.954f},1.0f); assert(out.targetY<0 && fabsf(out.targetX)<0.05f); // up
  oriented.reset({0,0,1}); out=hold(oriented,{0.25f,-0.25f,0.935f},1.0f); assert(out.targetX>0 && out.targetY>0);

  // Flat neutral is recognized only after stable gravity and dynamic acceleration settles.
  oriented.reset({0.25f,0,0.968f},motionDefaultNeutral(hardware));
  out=hold(oriented,{0.25f,0,0.968f},1.0f); assert(fabsf(out.targetY)>0.20f);
  out=hold(oriented,{0,0,1},2.0f); assert(out.flatNeutral && out.targetX==0.0f && out.targetY==0.0f);

  // Horizontal shaking remains expressive; settling returns exactly to center.
  oriented.reset({0,0,1},motionDefaultNeutral(hardware));
  out=oriented.update({0.45f,0,1},0.01f); assert(!out.flatNeutral && fabsf(out.targetY)>0.0f);
  out=hold(oriented,{0,0,1},2.0f); assert(out.flatNeutral && out.targetX==0.0f && out.targetY==0.0f);

  // Shake over tilt decays back to tilt, and table calibration centers the reference.
  oriented.reset({0,0,1},motionDefaultNeutral(hardware));
  out=hold(oriented,{0.25f,0,0.968f},1.0f); const float tilted=out.targetY;
  for (int i=0;i<20;i++) out=oriented.update({0.25f+((i%2)?0.4f:-0.4f),0,0.968f},0.01f);
  out=hold(oriented,{0.25f,0,0.968f},1.5f); assert(fabsf(out.targetY-tilted)<0.10f);
  oriented.setNeutral({0,0,1});
  out=hold(oriented,{0,0,1},1.0f); assert(fabsf(out.targetX)<0.001f && fabsf(out.targetY)<0.001f);

  // Saturation and geometry constrain the complete pupil disk, including diagonal gaze.
  assert(motionMapTilt(2.0f,cfg)==1.0f);
  for (int ix=-10;ix<=10;ix++) for (int iy=-10;iy<=10;iy++) {
    const float gx=ix/10.0f, gy=iy/10.0f;
    const GazeOffset p=constrainPupilToEllipse(gx,gy,49,63,20);
    const float q=powf((fabsf(p.x)+20)/49,2)+powf((fabsf(p.y)+20)/63,2);
    assert(q<=1.00001f);
  }

  // Exponential update depends on elapsed time, not update frequency.
  MotionProcessor fast(cfg), slow(cfg); fast.reset({0,0,1}); slow.reset({0,0,1});
  const MotionOutput f=hold(fast,{0.3f,0,0.954f},1.0f,0.01f);
  const MotionOutput s=hold(slow,{0.3f,0,0.954f},1.0f,0.02f);
  assert(fabsf(f.gravity.x-s.gravity.x)<0.0001f);
  puts("Motion math and geometry tests passed");
  return 0;
}
