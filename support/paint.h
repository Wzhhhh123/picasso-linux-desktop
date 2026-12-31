/* Original vector wallpaper and controls. Coordinates are panel pixels. */
#include <cairo.h>
#include <cairo-xlib.h>
#include <math.h>
#define PI 3.14159265358979323846
#define WHITE 0xf6f9ff
#define INK 0x112337
#define MUTED 0xb4c8da
#define MINT 0x88e5cb
#define WIDTH 1080
#define HEIGHT 2400
#define BAR 112
#define NAV 162
#define KEYS 800
static cairo_t *c;
static void col(int color, double a){
 cairo_set_source_rgba(c,((color>>16)&255)/255.,((color>>8)&255)/255.,(color&255)/255.,a);
}
static void box(double x,double y,double w,double h,double r,int color,double a){
 cairo_new_path(c);
 if(r<0.1)cairo_rectangle(c,x,y,w,h);
 else{
  cairo_arc(c,x+w-r,y+r,r,-PI/2,0);cairo_arc(c,x+w-r,y+h-r,r,0,PI/2);
  cairo_arc(c,x+r,y+h-r,r,PI/2,PI);cairo_arc(c,x+r,y+r,r,PI,3*PI/2);cairo_close_path(c);
 }
 col(color,a);cairo_fill(c);
}
static void disk(double x,double y,double r,int color,double a){
 cairo_new_path(c);cairo_arc(c,x,y,r,0,2*PI);col(color,a);cairo_fill(c);
}
static void line(double x,double y,double u,double v,double w,int color,double a){
 cairo_move_to(c,x,y);cairo_line_to(c,u,v);cairo_set_line_width(c,w);col(color,a);cairo_stroke(c);
}
static void type(double x,double y,double size,const char *s,int color,int bold,int mid){
 cairo_select_font_face(c,bold==2?"DejaVu Sans":(bold==3?"DejaVu Sans Mono":"WenQuanYi Zen Hei"),CAIRO_FONT_SLANT_NORMAL,bold==1?CAIRO_FONT_WEIGHT_BOLD:CAIRO_FONT_WEIGHT_NORMAL);
 cairo_set_font_size(c,size);
 cairo_text_extents_t e;cairo_text_extents(c,s,&e);
 cairo_move_to(c,mid?x-e.width/2-e.x_bearing:x,y);
 col(color,1);cairo_show_text(c,s);
}
static void stop(cairo_pattern_t *p,double t,int color,double a){
 cairo_pattern_add_color_stop_rgba(p,t,((color>>16)&255)/255.,((color>>8)&255)/255.,(color&255)/255.,a);
}
static void gradient(int y,int h,int top,int bottom){
 cairo_pattern_t *p=cairo_pattern_create_linear(0,y,0,y+h);
 stop(p,0,top,1);stop(p,1,bottom,1);cairo_set_source(c,p);cairo_rectangle(c,0,y,WIDTH,h);cairo_fill(c);cairo_pattern_destroy(p);
}
static unsigned seed=135;
static double rnd(void){seed=1664525u*seed+1013904223u;return (seed>>8)/16777216.;}
static void mountain(int base,int rise,int color,int depth,double phase){
 double y=base;
 cairo_move_to(c,-1,HEIGHT);
 for(int x=-2;x<=WIDTH+6;x+=4){
  double n=sin(x*.005+phase)*.43+sin(x*.013+phase*3)*.15+sin(x*.023+phase)*.065+sin(x*.053+phase*5)*.025;
  double v=base-rise*(n+.36*fabs(x-600)/540.);
  y=x<0?v:y*.4+v*.6+(rnd()-.5)*depth;
  cairo_line_to(c,x,y);
 }
 cairo_line_to(c,WIDTH+2,HEIGHT);cairo_close_path(c);col(color,1);cairo_fill(c);
}
static void wallpaper(void){
 seed=7;
 cairo_pattern_t *p=cairo_pattern_create_linear(0,0,0,1250);
 stop(p,0,0x14243e,1);stop(p,.36,0x365b77,1);stop(p,.68,0xf6a17c,1);stop(p,.84,0xffda99,1);stop(p,1,0xffc996,1);
 cairo_set_source(c,p);cairo_paint(c);cairo_pattern_destroy(p);
 for(int i=0;i<85;i++){double x=rnd()*WIDTH,y=rnd()*645;disk(x,y,.8+1.7*rnd(),WHITE,(1-y/750)*.66*rnd()+.04);}
 p=cairo_pattern_create_radial(708,930,36,708,930,620);
 stop(p,0,0xffde9b,.85);stop(p,.43,0xffae71,.28);stop(p,1,0xffbd93,0);
 cairo_set_source(c,p);cairo_paint(c);cairo_pattern_destroy(p);
 disk(708,925,142,0xffedb9,.14);disk(708,925,116,0xfff2cd,1);
 for(int i=0;i<52;i++){double x=rnd()*1200-180,y=660+350*rnd();line(x,y,x+60+260*rnd(),y-6,2+6*rnd(),0xffdda8,.05+.095*rnd());}
 for(int i=0;i<5;i++){double x=194+i*54,y=811-18*i+sin(i*2.)*31,r=9+7*rnd();cairo_move_to(c,x-r,y-5);
  cairo_curve_to(c,x-r*.6,y-7,x-3,y-2,x,y+4);cairo_curve_to(c,x+5,y-1,x+12,y-4,x+r,y-2);
  col(0x402f47,.84);cairo_set_line_width(c,3.7);cairo_stroke(c);}
 mountain(1052,164,0xc77b78,7,.46);mountain(1110,215,0x9d6574,8,1.3);
 mountain(1170,235,0x634f68,9,2.1);mountain(1260,258,0x3b415e,8,1.9);
 gradient(1260,430,0x9f7681,0x11273b);
 for(int i=0;i<260;i++){double x=713+(rnd()-.5)*255,y=1260+rnd()*267;line(x,y,x+18+rnd()*49,y,1+3*rnd(),0xffdeac,.2*(1-(y-1260)/290));}
 for(int k=0;k<2;k++){
  cairo_save(c);if(k){cairo_translate(c,1080,0);cairo_scale(c,-1,1);}
  cairo_move_to(c,-5,1070+75*k);cairo_curve_to(c,90,1170,130,1230,230,1260+60*k);
  cairo_line_to(c,443-140*k,1352);cairo_line_to(c,0,1352);cairo_close_path(c);col(0x25364d,1);cairo_fill(c);
  for(int i=0;i<65;i++){
   double x=rnd()*253,y=1070+75*k+x*.89,h=(36+rnd()*118)*(1-x/300);
   for(int j=0;j<3;j++){double dx=h*(.09+j*.03);
    cairo_move_to(c,x,y-h+h*j*.21);cairo_line_to(c,x+dx,y-h*.4+h*j*.24);cairo_line_to(c,x-dx,y-h*.4+h*j*.24);cairo_close_path(c);col(0x25364d,1);cairo_fill(c);}
  }
  cairo_restore(c);
 }
 for(int i=0;i<115;i++){double y=1355+rnd()*200,x=rnd()*WIDTH;line(x,y,x+rnd()*140,y,1+2*rnd(),0xd5ddee,.13*rnd());}
 cairo_pattern_t *veil=cairo_pattern_create_linear(0,1110,0,1670);
 stop(veil,0,0x11273b,0);stop(veil,.52,0x11273b,.66);stop(veil,1,0x11273b,1);
 cairo_set_source(c,veil);cairo_paint(c);cairo_pattern_destroy(veil);
 gradient(1670,730,0x11273b,0x0c192a);
}
static void icon(double x,double y,int id){
 int swatches[]={0x224b57,0x4189e6,0xebaa54,0x987ae8,0x399d91,0x3f627c,0x5f7bc8,0xb58252,0x236ccc,0x148578,0x6754b7,0xbf515e};
 cairo_save(c);cairo_translate(c,x,y);
 box(-93,-84,186,179,46,0x04101b,.17);box(-88,-88,176,176,44,swatches[id],1);
 box(-85,-85,170,83,39,WHITE,.055);
 switch(id){
  case 0:line(-44,-29,-15,-3,12,MINT,1);line(-15,-3,-44,25,12,MINT,1);line(5,33,43,33,11,WHITE,1);break;
  case 1:box(-52,-37,47,35,10,0xbad9ff,1);box(-52,-24,104,65,10,0xc2dfff,1);box(-52,-12,104,53,10,WHITE,1);break;
  case 2:box(-41,-51,82,102,10,0xfff9ee,1);for(int i=0;i<3;i++)line(-21,-22+i*21,i==2?3:20,-22+i*21,6,0xb66430,.8);break;
  case 3:box(-42,-51,84,102,12,WHITE,1);box(-29,-38,58,19,5,swatches[id],1);for(int i=0;i<6;i++)disk(-23+i%3*23,-1+i/3*25,7,swatches[id],1);break;
  case 4:for(int i=0;i<4;i++){int heights[]={38,69,51,89};box(-47+26*i,43-heights[i],16,heights[i],6,WHITE,.95);}break;
  case 5:disk(0,0,26,0xffdf99,1);for(int i=0;i<8;i++){line(40,0,51,0,8,0xffeac0,1);cairo_rotate(c,PI/4);}break;
  case 6:for(int i=0;i<8;i++){line(34,0,46,0,17,WHITE,1);cairo_rotate(c,PI/4);}disk(0,0,41,WHITE,1);disk(0,0,19,swatches[id],1);break;
  case 7:disk(0,0,49,WHITE,1);type(0,29,80,"?",swatches[id],2,1);break;
  case 8:
   col(WHITE,1);cairo_set_line_width(c,7);cairo_arc(c,0,0,49,0,2*PI);cairo_stroke(c);
   cairo_save(c);cairo_scale(c,.46,1);cairo_set_line_width(c,11);cairo_arc(c,0,0,48,0,2*PI);cairo_stroke(c);cairo_restore(c);
   line(-45,-17,45,-17,6,WHITE,.9);line(-45,17,45,17,6,WHITE,.9);break;
  case 9:
   for(int i=0;i<3;i++){col(WHITE,1);cairo_set_line_width(c,11);cairo_arc(c,0,40,29+25*i,PI*1.245,PI*1.755);cairo_stroke(c);}
   disk(0,40,9,WHITE,1);break;
  case 10:
   box(-40,-40,80,80,16,WHITE,1);box(-29,-29,58,58,10,swatches[id],1);
   for(int j=0;j<4;j++){for(int i=-1;i<=1;i++)line(i*23,-51,i*23,-41,7,WHITE,1);cairo_rotate(c,PI/2);}
   box(-18,-18,36,36,5,MINT,1);break;
  case 11:
   col(WHITE,1);cairo_set_line_width(c,13);cairo_arc(c,0,6,44,-PI*.31,PI*1.31);cairo_stroke(c);line(0,-50,0,2,13,WHITE,1);break;
 }
 cairo_restore(c);
}
