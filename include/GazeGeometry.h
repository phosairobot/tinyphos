#pragma once
#include <math.h>
#include <stdint.h>

struct GazeOffset { float x, y; };

// Largest pupil-center offset whose whole disk remains in the eye ellipse.
inline GazeOffset constrainPupilToEllipse(float gx, float gy, float rx, float ry, float pupilRadius) {
  GazeOffset offset={gx*fmaxf(0.0f,rx-pupilRadius),gy*fmaxf(0.0f,ry-pupilRadius)};
  const float q=powf((fabsf(offset.x)+pupilRadius)/rx,2.0f)+powf((fabsf(offset.y)+pupilRadius)/ry,2.0f);
  if (q>1.0f) {
    float low=0.0f,high=1.0f;
    for (uint8_t i=0;i<12;i++) {
      const float mid=(low+high)*0.5f;
      const float test=powf((fabsf(offset.x)*mid+pupilRadius)/rx,2.0f)+powf((fabsf(offset.y)*mid+pupilRadius)/ry,2.0f);
      if (test<=1.0f) low=mid; else high=mid;
    }
    offset.x*=low; offset.y*=low;
  }
  return offset;
}
