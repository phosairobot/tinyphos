#pragma once
#include <Arduino.h>
#include <stdint.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <vector>

#define TFT_BLACK 0x0000
#define TFT_WHITE 0xFFFF

class TFT_eSPI {
 public:
  TFT_eSPI() : width_(320),height_(240),pixels_(320U*240U,TFT_BLACK) {}
  virtual ~TFT_eSPI() {}
  void fillScreen(uint16_t c) { std::fill(pixels_.begin(),pixels_.end(),c); }
  void fillRect(int32_t x,int32_t y,int32_t w,int32_t h,uint32_t c) {
    for (int32_t py=std::max<int32_t>(0,y);py<std::min<int32_t>(height_,y+h);++py)
      for (int32_t px=std::max<int32_t>(0,x);px<std::min<int32_t>(width_,x+w);++px) pixel(px,py,c);
  }
  void fillEllipse(int32_t cx,int32_t cy,int32_t rx,int32_t ry,uint32_t c) {
    if(rx<1||ry<1)return;
    for(int32_t y=-ry;y<=ry;++y) for(int32_t x=-rx;x<=rx;++x)
      if((x*x)/(double)(rx*rx)+(y*y)/(double)(ry*ry)<=1.0) pixel(cx+x,cy+y,c);
  }
  void fillRoundRect(int32_t x,int32_t y,int32_t w,int32_t h,int32_t r,uint32_t c) {
    if(r<1){fillRect(x,y,w,h,c);return;}
    for(int32_t py=0;py<h;++py) for(int32_t px=0;px<w;++px){
      const int32_t qx=px<r?r-1-(px):((px>=w-r)?px-(w-r):0);
      const int32_t qy=py<r?r-1-(py):((py>=h-r)?py-(h-r):0);
      if((px>=r&&px<w-r)||(py>=r&&py<h-r)||qx*qx+qy*qy<=r*r) pixel(x+px,y+py,c);
    }
  }
  void fillCircle(int32_t cx,int32_t cy,int32_t r,uint32_t c) {
    for(int32_t y=-r;y<=r;++y) for(int32_t x=-r;x<=r;++x) if(x*x+y*y<=r*r)pixel(cx+x,cy+y,c);
  }
  void drawLine(int32_t x0,int32_t y0,int32_t x1,int32_t y1,uint32_t c) {
    const int32_t dx=std::abs(x1-x0),sx=x0<x1?1:-1,dy=-std::abs(y1-y0),sy=y0<y1?1:-1;
    int32_t err=dx+dy;
    for(;;){pixel(x0,y0,c);if(x0==x1&&y0==y1)break;const int32_t e2=2*err;if(e2>=dy){err+=dy;x0+=sx;}if(e2<=dx){err+=dx;y0+=sy;}}
  }
  void fillTriangle(int32_t x0,int32_t y0,int32_t x1,int32_t y1,int32_t x2,int32_t y2,uint32_t c) {
    const int32_t minX=std::max<int32_t>(0,std::min(x0,std::min(x1,x2))),maxX=std::min<int32_t>(width_-1,std::max(x0,std::max(x1,x2)));
    const int32_t minY=std::max<int32_t>(0,std::min(y0,std::min(y1,y2))),maxY=std::min<int32_t>(height_-1,std::max(y0,std::max(y1,y2)));
    for(int32_t y=minY;y<=maxY;++y)for(int32_t x=minX;x<=maxX;++x){
      const int64_t a=(x1-x0)*(int64_t)(y-y0)-(y1-y0)*(int64_t)(x-x0);
      const int64_t b=(x2-x1)*(int64_t)(y-y1)-(y2-y1)*(int64_t)(x-x1);
      const int64_t d=(x0-x2)*(int64_t)(y-y2)-(y0-y2)*(int64_t)(x-x2);
      if((a>=0&&b>=0&&d>=0)||(a<=0&&b<=0&&d<=0))pixel(x,y,c);
    }
  }
  void resize(int16_t w,int16_t h){width_=w;height_=h;pixels_.assign(static_cast<size_t>(w)*h,TFT_BLACK);}
  void blit(TFT_eSPI& target,int32_t x,int32_t y) const {
    for(int32_t py=0;py<height_;++py)for(int32_t px=0;px<width_;++px)target.pixel(x+px,y+py,pixels_[static_cast<size_t>(py)*width_+px]);
  }
  bool writePpm(const char* path) const {
    std::ofstream out(path,std::ios::binary);if(!out)return false;
    out<<"P6\n"<<width_<<" "<<height_<<"\n255\n";
    for(uint16_t c:pixels_){const char rgb[3]={static_cast<char>(((c>>11)&31)*255/31),static_cast<char>(((c>>5)&63)*255/63),static_cast<char>((c&31)*255/31)};out.write(rgb,3);}
    return static_cast<bool>(out);
  }
 protected:
  void pixel(int32_t x,int32_t y,uint32_t c){if(x>=0&&y>=0&&x<width_&&y<height_)pixels_[static_cast<size_t>(y)*width_+x]=static_cast<uint16_t>(c);}
 private:
  int16_t width_,height_;
  std::vector<uint16_t> pixels_;
};

class TFT_eSprite : public TFT_eSPI {
 public:
  explicit TFT_eSprite(TFT_eSPI* parent):parent_(parent){}
  void* setColorDepth(int8_t){return this;}
  void* createSprite(int16_t w,int16_t h,uint8_t=1){resize(w,h);return this;}
  void deleteSprite(){}
  void fillSprite(uint32_t c){fillScreen(static_cast<uint16_t>(c));}
  void pushSprite(int32_t x,int32_t y){if(parent_)blit(*parent_,x,y);}
 private:TFT_eSPI* parent_;
};
