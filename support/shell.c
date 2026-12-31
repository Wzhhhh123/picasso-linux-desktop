#define _GNU_SOURCE
#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <X11/extensions/XTest.h>
#include <linux/input.h>
#include <sys/utsname.h>
#include <sys/sysinfo.h>
#include <sys/statvfs.h>
#include <sys/time.h>
#include <sys/types.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <poll.h>
#include <time.h>
#include "paint.h"
static Display *d;
static Window root,home,top,nav;
static int kb,shift,sym,ctrl,page=-1;
static int confirm=-1;
static unsigned long confirm_at;
static int old_min=-1,bright=820,sleeping=0;
static unsigned long last_event;
static char result[64]="0";
static double operand=0;
static char operation=0;
static int newnum=1;
static Atom atom(const char *s){return XInternAtom(d,s,False);}
static long getnumber(const char *path,long def){
 FILE *f=fopen(path,"r"); long n=def;
 if(f){if(fscanf(f,"%ld",&n)!=1)n=def;fclose(f);}return n;
}
static void light(int v){
 FILE *f=fopen("/sys/class/backlight/backlight/brightness","w");if(f){fprintf(f,"%d\n",v);fclose(f);}
}
static unsigned long monotime(void){struct timespec ts;clock_gettime(CLOCK_MONOTONIC,&ts);return ts.tv_sec;}
static int ignoreX(Display *display,XErrorEvent *e){return 0;}
static void prop(Window w,const char *name,Atom type,unsigned long *items,int count){
 XChangeProperty(d,w,atom(name),type,32,PropModeReplace,(unsigned char *)items,count);
}
static unsigned long getprop(Window w,const char *name){
 Atom type;int fmt;unsigned long n,tail,res=0;unsigned char *data=0;
 if(XGetWindowProperty(d,w,atom(name),0,1,False,AnyPropertyType,&type,&fmt,&n,&tail,&data)==Success && n>0 && fmt==32)res=*(unsigned long*)data;
 if(data)XFree(data);
 return res;
}
static void sendmsg(Window w,const char *name,long a,long b,long v){
 XEvent x;memset(&x,0,sizeof x);x.xclient.type=ClientMessage;x.xclient.window=w;
 x.xclient.message_type=atom(name);x.xclient.format=32;
 x.xclient.data.l[0]=a;x.xclient.data.l[1]=b;x.xclient.data.l[2]=v;
 XSendEvent(d,root,False,SubstructureRedirectMask|SubstructureNotifyMask,&x);XFlush(d);
}
static void reserve(Window w,int height,int istop){
 unsigned long s[12]={0}; s[istop?2:3]=height;s[istop?9:11]=WIDTH-1;
 prop(w,"_NET_WM_STRUT",XA_CARDINAL,s,4);prop(w,"_NET_WM_STRUT_PARTIAL",XA_CARDINAL,s,12);
}
static Window panel(const char *name,int y,int h,int ishome){
 Window w=XCreateSimpleWindow(d,root,0,y,WIDTH,h,0,0,0x112337);
 XStoreName(d,w,name);
 XSizeHints hints={0};hints.flags=USPosition|PPosition|PSize|PWinGravity;
 hints.x=0;hints.y=y;hints.width=WIDTH;hints.height=h;hints.win_gravity=NorthWestGravity;
 XSetWMNormalHints(d,w,&hints);
 unsigned long t=atom(ishome?"_NET_WM_WINDOW_TYPE_DESKTOP":"_NET_WM_WINDOW_TYPE_DOCK");
 prop(w,"_NET_WM_WINDOW_TYPE",XA_ATOM,&t,1);
 unsigned long states[]={atom(ishome?"_NET_WM_STATE_BELOW":"_NET_WM_STATE_ABOVE"),atom("_NET_WM_STATE_SKIP_TASKBAR"),atom("_NET_WM_STATE_STICKY")};
 prop(w,"_NET_WM_STATE",XA_ATOM,states,3);
 XWMHints *wm=XAllocWMHints();wm->flags=InputHint;wm->input=False;XSetWMHints(d,w,wm);XFree(wm);
 XSelectInput(d,w,ExposureMask|ButtonPressMask|StructureNotifyMask);
 if(!ishome)reserve(w,h,y==0);
 XMapWindow(d,w);return w;
}
static Pixmap drawing;
static cairo_surface_t *surface;
static void begin(Window win,int height){
 drawing=XCreatePixmap(d,win,WIDTH,height,DefaultDepth(d,0));
 surface=cairo_xlib_surface_create(d,drawing,DefaultVisual(d,0),WIDTH,height);
 c=cairo_create(surface);cairo_set_line_cap(c,CAIRO_LINE_CAP_ROUND);cairo_set_line_join(c,CAIRO_LINE_JOIN_ROUND);
}
static void finish(Window win,int height){
 cairo_destroy(c);cairo_surface_flush(surface);
 XCopyArea(d,drawing,win,DefaultGC(d,0),0,0,WIDTH,height,0,0);
 cairo_surface_destroy(surface);XFreePixmap(d,drawing);XFlush(d);
}
static const char *titles[]={"终端","文件","便笺","计算器","进程","亮度","系统","使用指南","浏览器","Wi-Fi","图形","电源"};
static const int order[]={8,9,0,1,2,3,4,5,10,6,7,11};
static const int icon0=1378,rowspace=296;
static int accelerated(void){return access("/run/picasso-gpu",F_OK)==0;}
static int wireless(void){return getnumber("/sys/class/net/wlan0/carrier",0)>0?2:(access("/sys/class/net/wlan0",F_OK)==0);}
static void clocktext(char *tm,char *date){
 time_t now=time(0);struct tm *v=localtime(&now);
 const char *days[]={"日","一","二","三","四","五","六"};
 if(v->tm_year+1900<2025){snprintf(tm,24,"--:--");snprintf(date,96,"时间待同步");}
 else{strftime(tm,24,"%H:%M",v);snprintf(date,96,"%d 月 %d 日   星期%s",v->tm_mon+1,v->tm_mday,days[v->tm_wday]);}
}
static void drawTop(void){
 char b[64],tm[24],dt[96];clocktext(tm,dt);
 begin(top,BAR);box(0,0,WIDTH,BAR,0,0x14243e,1);
 type(48,71,39,tm,WHITE,2,0);
 int power=(int)getnumber("/sys/class/power_supply/pm7250b-battery/capacity",-1);
 int usb=(int)getnumber("/sys/class/net/usb0/carrier",0);
 disk(260,56,9,usb?MINT:0x8a9aaf,1);
 type(284,68,28,usb?"USB":"本机",WHITE,0,0);
 int wifi=wireless();disk(427,56,9,wifi==2?MINT:0x8a9aaf,1);
 type(450,68,28,wifi?"Wi-Fi":"等待",wifi==2?MINT:WHITE,0,0);
 if(power>=0){
  snprintf(b,sizeof b,"%d%%",power);type(648,69,32,b,WHITE,2,1);
  box(710,40,70,34,9,WHITE,.85);box(716,46,58,22,5,0x14243e,1);
  box(719,49,52*power/100.,16,3,power>15?MINT:0xff726d,1);box(784,49,6,16,3,WHITE,.85);
 }
 finish(top,BAR);
}
static void calc_draw(void);
static void drawHome(void){
 begin(home,HEIGHT);
 if(page<0){
  char tm[24],dt[96];clocktext(tm,dt);wallpaper();
  type(540,420,178,tm,WHITE,2,1);type(540,514,48,dt,WHITE,0,1);
  type(540,615,28,"A L P I N E    /    L I N U X",0xe7ecfb,2,1);
  for(int i=0;i<12;i++){
   int x=153+i%4*258,y=icon0+i/4*rowspace;icon(x,y,order[i]);type(x,y+151,41,titles[order[i]],WHITE,0,1);
  }
 }else{
  gradient(0,HEIGHT,0x152740,0x101d2c);
  type(82,282,90,titles[page],WHITE,1,0);
  box(74,344,932,4,2,WHITE,.14);
  if(page==3)calc_draw();
  else if(page==5){
   type(80,496,48,"屏幕亮度",MUTED,0,0);
   char b[32];snprintf(b,sizeof b,"%d%%",(bright*100+2047)/4095);
   type(540,866,148,b,WHITE,2,1);
   box(90,1060,900,36,18,WHITE,.22);box(90,1060,900*bright/4095.,36,18,MINT,1);disk(90+900*bright/4095.,1078,38,WHITE,1);
   type(90,1248,40,"轻点滑条调整亮度",MUTED,0,0);
   type(90,1510,41,"短按电源键可关闭或点亮背光。",WHITE,0,0);
   type(90,1600,37,"息屏后系统继续运行，不进入休眠。",MUTED,0,0);
  }else if(page==6){
   struct sysinfo si;sysinfo(&si);struct utsname uts;uname(&uts);
   char mem[80],run[80],kernel[96],ver[60]="Alpine Linux";
   FILE *f=fopen("/etc/alpine-release","r");if(f){char v[25];if(fscanf(f,"%24s",v)==1)snprintf(ver,sizeof ver,"Alpine Linux %s",v);fclose(f);}
   snprintf(mem,sizeof mem,"%.1f GiB",si.totalram*si.mem_unit/1073741824.0);
   snprintf(run,sizeof run,"%ld 分钟",si.uptime/60);snprintf(kernel,sizeof kernel,"%.26s",uts.release);
   struct statvfs st;char store[96]="机身存储";
   if(!statvfs("/",&st))snprintf(store,sizeof store,"%.1f GiB 可用 · ext4",st.f_bavail*(double)st.f_frsize/1073741824.);
   const char *keys[]={"设备","系统","内核","架构","物理内存","屏幕","连续运行","机身存储"};
   const char *vals[]={"Redmi K30 5G",ver,kernel,uts.machine,mem,"1080 × 2400",run,store};
   for(int i=0;i<8;i++){
    int y=480+i*205;type(82,y,35,keys[i],MUTED,0,0);type(82,y+74,47,vals[i],WHITE,0,0);
   }
  }else if(page==10){
   int gpu=accelerated();
   type(82,522,40,"图形处理器",MUTED,0,0);
   type(82,630,76,"Adreno 620",WHITE,2,0);
   box(78,753,920,250,40,0x23384d,1);
   disk(139,835,15,gpu?MINT:0xffbf82,1);
   type(180,851,48,gpu?"桌面硬件加速已启用":"桌面使用软件绘图",gpu?MINT:WHITE,0,0);
   type(123,938,36,gpu?"Mesa · Freedreno · Glamor":"Framebuffer · CPU",MUTED,0,0);
   type(82,1190,38,"驱动检测",MUTED,0,0);
   type(82,1295,51,access("/run/picasso-render",F_OK)==0?"OpenGL ES · FD620":"未通过离屏绘图测试",WHITE,0,0);
   type(82,1490,38,"GPU 当前频率",MUTED,0,0);
   char freq[48];snprintf(freq,sizeof freq,"%ld MHz",getnumber("/sys/class/devfreq/3d00000.gpu/cur_freq",0)/1000000);
   type(82,1595,51,freq,WHITE,2,0);
   type(82,1820,36,"在终端运行以下命令复查渲染结果",MUTED,0,0);
   type(82,1920,44,"picasso-gpu-check",MINT,3,0);
  }else if(page==11){
   type(82,540,45,"操作前请保存文件。",WHITE,0,0);
   type(82,630,36,"短按侧边电源键只开关背光。",MUTED,0,0);
   const char *buttons[]={"重新启动","关机","返回桌面"};
   for(int j=0;j<3;j++){
    int y=790+310*j;
    box(80,y,920,238,42,j==confirm?0x9c4051:(j==2?0x22364a:0x2a4759),1);
    type(540,y+143,54,j==confirm?(j?"确认关机":"确认重启"):buttons[j],WHITE,0,1);
   }
   type(540,1880,37,confirm<0?"选择操作后需要再次确认":"请在 6 秒内再次轻点确认",MUTED,0,1);
  }else{
   const char *a[]={"连接无线网络","中文输入","在应用间切换","机身存储","连接电脑","屏幕与电源"};
   const char *b[]={"打开 Wi-Fi，选择网络并输入密码。","点底栏键盘，再点中/英切换拼音。","用底栏切换窗口，轻点圆圈返回桌面。","文档已保存在本机，重启后仍可使用。","插入 USB 线，用电脑端工具通过 SSH 登录。","短按电源键控制背光，重启请点电源图标。"};
   for(int i=0;i<6;i++){
    int y=483+i*279;type(82,y,50,a[i],WHITE,1,0);type(82,y+86,36,b[i],MUTED,0,0);
   }
  }
 }
 finish(home,HEIGHT);
}

static const char *calc_keys="C~%/789*456-123+0.==";
static void calc_draw(void){
 type(540,590,strlen(result)>12?68:100,result,MINT,2,1);
 for(int i=0;i<20;i++){
  int x=62+(i%4)*244,y=758+i/4*280;
  if(i==19)continue;
  char s[2]={calc_keys[i],0};
  box(x,y,i==18?466:222,254,49,i==18?0x72dfbf:i%4==3?0x367c78:0x223a50,1);
  type(x+(i==18?233:111),y+150,74,i==1?"±":s,i==18?INK:WHITE,2,1);
 }
}
static void calc_press(int x,int y){
 if(x<62||x>=1038||y<758||y>=2158)return;
 char k=calc_keys[(x-62)/244+4*((y-758)/280)];
 if(!strcmp(result,"Error")){operation=0;strcpy(result,"0");newnum=1;}
 double v=atof(result);
 if((k>='0'&&k<='9')||k=='.'){
  if(newnum){strcpy(result,"0");newnum=0;}
  if(k=='.'&&strchr(result,'.'))return;
  if(k!='.'&&!strcmp(result,"0"))result[0]=0;
  size_t n=strlen(result);
  if(n<14){result[n]=k;result[n+1]=0;}
 }else if(k=='C'){strcpy(result,"0");operand=0;operation=0;newnum=1;}
 else if(k=='%'||k=='~'){snprintf(result,sizeof result,"%.11g",k=='%'?v/100:-v);}
 else{
  if(!newnum||k=='='){
   if(operation=='/'&&v==0){strcpy(result,"Error");newnum=1;operation=0;drawHome();return;}
   if(operation=='+')v=operand+v;
   else if(operation=='-')v=operand-v;
   else if(operation=='*')v=operand*v;
   else if(operation=='/')v=operand/v;
   snprintf(result,sizeof result,"%.11g",v);
  }
  operand=v;operation=k=='='?0:k;newnum=1;
 }
 drawHome();
}
static void fake(KeySym key,int down){
 KeyCode kc=XKeysymToKeycode(d,key);if(kc)XTestFakeKeyEvent(d,kc,down,CurrentTime);
}
static void emit(KeySym key,int up){
 if(ctrl)fake(XK_Control_L,1);
 if(up)fake(XK_Shift_L,1);
 fake(key,1);fake(key,0);
 if(up)fake(XK_Shift_L,0);
 if(ctrl)fake(XK_Control_L,0);
 shift=ctrl=0;XFlush(d);
}
static void keys(int xx,int yy,int paint){
 const char *normal[]={"1234567890","qwertyuiop","asdfghjkl;","zxcvbnm,./"};
 const char *special[]={"!@#$%^&*()","-_=+[]{}\\|","~\x60:;\"'<>/?","zxcvbnm,./"};
 const char *func[]={"Esc","Tab","Ctrl","Shift","#+=","退格","中/英","空格","←","↑","↓","→","回车"};
 const KeySym key[]={XK_Escape,XK_Tab,0,0,0,XK_BackSpace,0,XK_space,XK_Left,XK_Up,XK_Down,XK_Right,XK_Return};
 for(int row=0;row<6;row++){
  int count=row<4?10:(row==4?6:7);
  int w=WIDTH/count;
  for(int j=0;j<count;j++){
   int xx0=j*w,yy0=13+row*130,index=(row-4)*6+j;
   char ch=0,label[3]={0};int active=(index==2&&ctrl)||(index==3&&shift)||(index==4&&sym);
   if(row<4){
    ch=(sym?special:normal)[row][j];
    if(shift&&ch>='a'&&ch<='z')ch-=32;
    label[0]=ch;
   }
   if(paint){
    box(xx0+5,yy0,w-10,118,18,active?MINT:(index==12?0x2d8179:(row<4?0x334458:0x22364a)),1);
    type(xx0+w/2,yy0+76,row<4?48:40,row<4?label:func[index],active?INK:WHITE,row<4?2:0,1);
   }else if(xx>=xx0&&xx<xx0+w&&yy>=yy0-6&&yy<yy0+124){
    if(row<4){
     const char *upper="~!@#$%^&*()_+{}|:\"<>?";
     const char *lower="\x60""1234567890-=[]\\;',./";
     const char *f=strchr(upper,ch);
     if(f)emit(lower[f-upper],1);
     else if(ch>='A'&&ch<='Z')emit(ch+32,1);
     else emit(ch,0);
    }else if(index==2)ctrl=!ctrl;
    else if(index==3)shift=!shift;
    else if(index==4)sym=!sym;
    else if(index==6){ctrl=1;emit(XK_space,0);}
    else emit(key[index],0);
    return;
   }
  }
 }
}
static void drawNav(void){
 int off=kb?KEYS:0;begin(nav,NAV+off);
 box(0,0,WIDTH,NAV+off,0,0x0c192a,1);
 if(kb)keys(0,0,1);
 line(0,off+2,WIDTH,off+2,2,WHITE,.12);
 int y=off+80;
 for(int i=-1;i<=1;i++)line(135+i*16,y-20,135+i*16,y+20,7,WHITE,1);
 cairo_arc(c,405,y,24,0,2*PI);cairo_set_line_width(c,7);col(WHITE,1);cairo_stroke(c);
 box(636,y-23,78,46,7,kb?MINT:WHITE,1);
 for(int i=0;i<10;i++)disk(649+i%5*13,y-11+i/5*11,3,INK,1);
 line(658,y+12,692,y+12,4,INK,1);
 line(926,y-19,964,y+19,7,WHITE,1);line(926,y+19,964,y-19,7,WHITE,1);
 finish(nav,NAV+off);
}
static void keyboard(int show){
 kb=show;sym=shift=ctrl=0;
 int h=NAV+(kb?KEYS:0);reserve(nav,h,0);
 XMoveResizeWindow(d,nav,0,HEIGHT-h,WIDTH,h);drawNav();
}
static void run(const char *cmd){
 pid_t p=fork();
 if(p==0){setsid();execl("/bin/sh","sh","-c",cmd,(char*)NULL);_exit(127);}
}
static void task(void){
 Atom t;int fmt;unsigned long n,rest;unsigned char *data=0;
 Window active=getprop(root,"_NET_ACTIVE_WINDOW");
 if(XGetWindowProperty(d,root,atom("_NET_CLIENT_LIST"),0,256,False,XA_WINDOW,&t,&fmt,&n,&rest,&data)==Success&&n){
  Window *w=(Window *)data;int q=-1;
  for(int i=0;i<n;i++)if(w[i]==active)q=i;
  for(int i=1;i<=n;i++){
   Window b=w[(q+i)%n];if(b==top||b==nav||b==home)continue;
   sendmsg(root,"_NET_SHOWING_DESKTOP",0,0,0);sendmsg(b,"_NET_ACTIVE_WINDOW",2,CurrentTime,active);break;
  }
 }
 if(data)XFree(data);
}
static void press(Window win,int x,int y){
 last_event=monotime();
 if(sleeping){sleeping=0;light(bright);return;}
 if(win==top){if(x>=395&&x<=560){sendmsg(root,"_NET_SHOWING_DESKTOP",0,0,0);keyboard(0);run("exec picasso-open-wifi");return;}page=6;drawHome();keyboard(0);sendmsg(root,"_NET_SHOWING_DESKTOP",1,0,0);return;}
 if(win==nav){
  if(kb&&y<KEYS){keys(x,y,0);drawNav();return;}
  Window a=getprop(root,"_NET_ACTIVE_WINDOW");
  switch(x/270){
   case 0:keyboard(0);task();break;
   case 1:keyboard(0);page=-1;drawHome();sendmsg(root,"_NET_SHOWING_DESKTOP",1,0,0);break;
   case 2:keyboard(!kb);break;
   case 3:keyboard(0);if(a&&a!=top&&a!=nav&&a!=home&&!getprop(root,"_NET_SHOWING_DESKTOP"))sendmsg(a,"_NET_CLOSE_WINDOW",CurrentTime,2,0);else{page=-1;drawHome();}break;
  }
  return;
 }
 if(win!=home)return;
 if(page==3){calc_press(x,y);return;}
 if(page==11){
  for(int j=0;j<3;j++){
   if(x<80||x>=1000||y<790+310*j||y>=1028+310*j)continue;
   if(j==2){page=-1;confirm=-1;}
   else if(confirm==j&&monotime()-confirm_at<6){
    int fd=open("/run/picasso-power",O_WRONLY|O_NONBLOCK|O_CLOEXEC);
    if(fd>=0){const char *cmd=j?"poweroff\n":"reboot\n";write(fd,cmd,strlen(cmd));close(fd);}
    confirm=-1;
   }else{confirm=j;confirm_at=monotime();}
   drawHome();return;
  }
  confirm=-1;drawHome();return;
 }
 if(page==5&&y>=950&&y<=1200){
  bright=(x-90)*4095/900;if(bright<100)bright=100;if(bright>4095)bright=4095;light(bright);
  FILE *s=fopen(".config/picasso-brightness","w");if(s){fprintf(s,"%d\n",bright);fclose(s);}
  drawHome();return;
 }
 if(page>=0){page=-1;drawHome();return;}
 if(y<icon0-120||y>=icon0-120+3*rowspace||x<24||x>=1056)return;
 int i=order[(x-24)/258+4*((y-icon0+120)/rowspace)];confirm=-1;
 static const char *apps[]={
  "exec xterm -T 'Terminal' -fa 'DejaVu Sans Mono' -fs 11 -bg '#102138' -fg '#d4f9eb' -cr '#85dfd0' -b 18 -e /bin/sh -l",
  "exec pcmanfm --new-win \"$HOME\"",
  "exec mousepad --disable-server",
  NULL,
  "exec xterm -T 'Processes' -fa 'DejaVu Sans Mono' -fs 9 -bg '#102138' -fg '#d4f9eb' -e htop",
  NULL,NULL,NULL,"exec firefox-esr","exec picasso-open-wifi",NULL,NULL
 };
 if(apps[i]){
  sendmsg(root,"_NET_SHOWING_DESKTOP",0,0,0);run(apps[i]);keyboard(i==0||i==2);
 }else{page=i;drawHome();}
}

static int powerfd(void){
 for(int i=0;i<20;i++){
  char p[96],name[80]={0};snprintf(p,sizeof p,"/dev/input/event%d",i);
  int fd=open(p,O_RDONLY|O_NONBLOCK|O_CLOEXEC);
  if(fd<0)continue;
  ioctl(fd,EVIOCGNAME(sizeof name),name);
  if(strstr(name,"pwrkey"))return fd;
  close(fd);
 }
 return -1;
}
int main(void){
 signal(SIGCHLD,SIG_IGN);d=XOpenDisplay(NULL);if(!d)return 2;
 XSetErrorHandler(ignoreX);root=DefaultRootWindow(d);
 if(DisplayWidth(d,0)!=WIDTH||DisplayHeight(d,0)!=HEIGHT)return 3;
 home=panel("Picasso",0,HEIGHT,1);top=panel("Status",0,BAR,0);nav=panel("Navigation",HEIGHT-NAV,NAV,0);
 XSync(d,False);
 XMoveWindow(d,top,0,0);XMoveWindow(d,nav,0,HEIGHT-NAV);
 int pwr=powerfd();last_event=monotime();
 bright=getnumber(".config/picasso-brightness",820);
 if(bright<80||bright>4095)bright=820;
 light(bright);
 struct pollfd fds[2]={{ConnectionNumber(d),POLLIN,0},{pwr,POLLIN,0}};
 int prevPower=-1,prevWifi=-1,prevUsb=-1;
 for(;;){
  while(XPending(d)){
   XEvent e;XNextEvent(d,&e);
   if(e.type==Expose&&e.xexpose.count==0){
    if(e.xexpose.window==home)drawHome();
    if(e.xexpose.window==top)drawTop();
    if(e.xexpose.window==nav)drawNav();
   }else if(e.type==ButtonPress&&e.xbutton.button==1)press(e.xbutton.window,e.xbutton.x,e.xbutton.y);
  }
  time_t now=time(NULL);int min=now/60;
  int pct=getnumber("/sys/class/power_supply/pm7250b-battery/capacity",-1);
  int wifi=wireless(),usb=getnumber("/sys/class/net/usb0/carrier",0);
  if(confirm!=-1&&monotime()-confirm_at>=6){confirm=-1;if(page==11)drawHome();}
  if(min!=old_min||pct!=prevPower||wifi!=prevWifi||usb!=prevUsb){
   drawTop();if((page<0||page==6)&&min!=old_min)drawHome();old_min=min;prevPower=pct;prevWifi=wifi;prevUsb=usb;
  }
  XFlush(d);
  if(poll(fds,2,1000)>0&&(fds[1].revents&POLLIN)){
   struct input_event e;
   while(read(pwr,&e,sizeof e)==sizeof e)if(e.type==EV_KEY&&e.code==KEY_POWER&&e.value==1){
    sleeping=!sleeping;light(sleeping?0:bright);last_event=monotime();
   }
  }
 }
}
