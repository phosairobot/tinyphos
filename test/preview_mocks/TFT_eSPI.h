#pragma once
#include <Arduino.h>
#include <stdint.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <cctype>
#include <vector>

#define TFT_BLACK 0x0000
#define TFT_WHITE 0xFFFF
#define TFT_CYAN 0x07FF
#define TFT_CYAN 0x07FF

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
  void drawCircle(int32_t cx,int32_t cy,int32_t r,uint32_t c) {
    int32_t x=r,y=0,error=1-r;
    while(x>=y){pixel(cx+x,cy+y,c);pixel(cx+y,cy+x,c);pixel(cx-y,cy+x,c);pixel(cx-x,cy+y,c);
      pixel(cx-x,cy-y,c);pixel(cx-y,cy-x,c);pixel(cx+y,cy-x,c);pixel(cx+x,cy-y,c);
      ++y;if(error<0)error+=2*y+1;else{--x;error+=2*(y-x)+1;}}
  }
  void drawRoundRect(int32_t x,int32_t y,int32_t w,int32_t h,int32_t,uint32_t c) {
    drawLine(x+2,y,x+w-3,y,c);drawLine(x+2,y+h-1,x+w-3,y+h-1,c);
    drawLine(x,y+2,x,y+h-3,c);drawLine(x+w-1,y+2,x+w-1,y+h-3,c);
    pixel(x+1,y+1,c);pixel(x+w-2,y+1,c);pixel(x+1,y+h-2,c);pixel(x+w-2,y+h-2,c);
  }
  void setTextColor(uint16_t foreground,uint16_t) { textColor_=foreground; }
  int16_t textWidth(const char* text,uint8_t font=1) const { return static_cast<int16_t>((text?std::strlen(text):0)*(font==2?12:6)); }
  int16_t drawString(const char* text,int32_t x,int32_t y,uint8_t font=1) {
    if(!text)return 0;const int32_t scale=font==2?2:1;
    for(size_t i=0;text[i];++i){const char c=static_cast<char>(std::toupper(static_cast<unsigned char>(text[i])));
      const uint8_t* bits=glyph(c);for(int col=0;col<5;++col)for(int row=0;row<7;++row)
        if(bits[col]&(1u<<row))for(int sy=0;sy<scale;++sy)for(int sx=0;sx<scale;++sx)
          pixel(x+static_cast<int32_t>(i)*6*scale+col*scale+sx,y+row*scale+sy,textColor_);
    }
    return textWidth(text,font);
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
  uint16_t pixelAt(int16_t x,int16_t y) const { return x>=0&&y>=0&&x<width_&&y<height_?pixels_[static_cast<size_t>(y)*width_+x]:TFT_BLACK; }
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
  static const uint8_t* glyph(char c) {
    static const uint8_t blank[5]={0,0,0,0,0};
    static const uint8_t table[26][5]={
      {0x7e,0x11,0x11,0x11,0x7e},{0x7f,0x49,0x49,0x49,0x36},{0x3e,0x41,0x41,0x41,0x22},
      {0x7f,0x41,0x41,0x22,0x1c},{0x7f,0x49,0x49,0x49,0x41},{0x7f,0x09,0x09,0x09,0x01},
      {0x3e,0x41,0x49,0x49,0x7a},{0x7f,0x08,0x08,0x08,0x7f},{0x00,0x41,0x7f,0x41,0x00},
      {0x20,0x40,0x41,0x3f,0x01},{0x7f,0x08,0x14,0x22,0x41},{0x7f,0x40,0x40,0x40,0x40},
      {0x7f,0x02,0x0c,0x02,0x7f},{0x7f,0x04,0x08,0x10,0x7f},{0x3e,0x41,0x41,0x41,0x3e},
      {0x7f,0x09,0x09,0x09,0x06},{0x3e,0x41,0x51,0x21,0x5e},{0x7f,0x09,0x19,0x29,0x46},
      {0x46,0x49,0x49,0x49,0x31},{0x01,0x01,0x7f,0x01,0x01},{0x3f,0x40,0x40,0x40,0x3f},
      {0x1f,0x20,0x40,0x20,0x1f},{0x3f,0x40,0x38,0x40,0x3f},{0x63,0x14,0x08,0x14,0x63},
      {0x07,0x08,0x70,0x08,0x07},{0x61,0x51,0x49,0x45,0x43}};
    static const uint8_t digits[10][5]={
      {0x3e,0x45,0x49,0x51,0x3e},{0x00,0x21,0x7f,0x01,0x00},
      {0x23,0x45,0x49,0x51,0x21},{0x22,0x41,0x49,0x49,0x36},
      {0x0c,0x14,0x24,0x7f,0x04},{0x72,0x51,0x51,0x51,0x4e},
      {0x1e,0x29,0x49,0x49,0x06},{0x40,0x47,0x48,0x50,0x60},
      {0x36,0x49,0x49,0x49,0x36},{0x30,0x49,0x49,0x4a,0x3c}};
    if(c>='A'&&c<='Z')return table[c-'A'];
    if(c>='0'&&c<='9')return digits[c-'0'];
    return blank;
  }
  int16_t width_,height_;
  uint16_t textColor_=TFT_WHITE;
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
