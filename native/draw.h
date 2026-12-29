#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <stdio.h>
#include <wchar.h>
#include <math.h>
#include <stdarg.h>
#include <string.h>
#include <io.h>
#include <fcntl.h>

static WCHAR settings[MAX_PATH],log_name[MAX_PATH],family[LF_FACESIZE];
static char sample_key[33];
static int initialized,verbose,cp=932,scale_text,first_font,force_full;
static UINT logic=1920,scene=1920,scene_h=1080;
static float factor=1.f,uv_factor=1.f;
static unsigned frame,draws,tick,sampling=1,rows,alpha_fonts,glyphs;
static D3DSURFACE_DESC rt,tex;
static HWND window;
static FILE *out;
/* Avoid truncating an unrelated file if render.log is a link. */
static FILE *open_log(const WCHAR *path){
 HANDLE fd=CreateFileW(path,GENERIC_WRITE,FILE_SHARE_READ,NULL,OPEN_ALWAYS,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
 if(fd==INVALID_HANDLE_VALUE)return NULL;
 BY_HANDLE_FILE_INFORMATION info;
 if(!GetFileInformationByHandle(fd,&info)||info.nNumberOfLinks!=1||
    (info.dwFileAttributes&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_DIRECTORY))||!SetEndOfFile(fd)){
  CloseHandle(fd);return NULL;
 }
 int handle=_open_osfhandle((intptr_t)fd,_O_WRONLY|_O_BINARY);
 if(handle<0){CloseHandle(fd);return NULL;}
 FILE *stream=_fdopen(handle,"wb");
 if(!stream)_close(handle);
 return stream;
}
static void note(const char *fmt,...){
 if(!out||rows>21000)return;
 va_list ap;va_start(ap,fmt);vfprintf(out,fmt,ap);va_end(ap);
 fputc('\n',out); rows++;
}
static void init_config(void){
 if(initialized)return;
 initialized=1;
 WCHAR path[MAX_PATH];
 DWORD len=GetModuleFileNameW(NULL,path,MAX_PATH);
 if(!len||len>MAX_PATH-32||!wcsrchr(path,L'\\'))return;
 wcsrchr(path,L'\\')[1]=0;
 wcscpy(settings,path);wcscat(settings,L"FvHD.ini");
 wcscpy(log_name,path);wcscat(log_name,L"render.log");
 #define CFG(key,defaultValue) GetPrivateProfileIntW(L"FVP",L##key,defaultValue,settings)
 cp=CFG("CodePage",932);
 logic=CFG("Logic",1920); scene=CFG("Scene",logic);
 verbose=CFG("Trace",0);
 scale_text=CFG("Text",0);
 force_full=CFG("Fullscreen",0);
 GetPrivateProfileStringW(L"FVP",L"Family",L"",family,LF_FACESIZE,settings);
 if(logic!=1920&&logic!=2560&&logic!=3840)logic=1920;
 if(scene!=1920&&scene!=2560&&scene!=3840)scene=logic;
 if(logic!=1920)scene=logic;
 scene_h=scene*9/16;factor=(float)scene/logic;
 uv_factor=(logic==1920&&scene>1920)?factor*0.5f:1.0f;
 DWORD sample_len=GetEnvironmentVariableA("FVP_STUDIO_TEXTSAMPLE",sample_key,sizeof sample_key);
 if(sample_len!=32||strspn(sample_key,"0123456789abcdef")!=32)sample_key[0]=0;
 if(sample_len)SetEnvironmentVariableA("FVP_STUDIO_TEXTSAMPLE",NULL);
 out=open_log(log_name);
 note("FVP Studio | logic=%ux%u scene=%ux%u cp=%d text=%d",logic,logic*9/16,scene,scene_h,cp,scale_text);
 if(out)fflush(out);
}
static D3DSURFACE_DESC description(IDirect3DSurface9 *s) {
 D3DSURFACE_DESC d={0};if(s)s->lpVtbl->GetDesc(s,&d);return d;
}
static D3DSURFACE_DESC tex_desc(IDirect3DBaseTexture9 *t) {
 D3DSURFACE_DESC d={0};
 if(t&&t->lpVtbl->GetType(t)==D3DRTYPE_TEXTURE)IDirect3DTexture9_GetLevelDesc((IDirect3DTexture9*)t,0,&d);
 return d;
}
static BOOL is_scene(D3DSURFACE_DESC d){return d.Width==4096&&d.Height==4096&&(d.Usage&D3DUSAGE_RENDERTARGET);}
static BOOL scaled(D3DSURFACE_DESC d){return factor!=1.0f&&is_scene(d);}
#include "hdtext.h"
static IDirect3DDevice9 *last_device;
static void new_device(IDirect3DDevice9 *dev,D3DPRESENT_PARAMETERS* p){
 if(dev!=last_device)hd_reset();
 last_device=dev;
 hd_uv=1.0f;
 window=p->hDeviceWindow;
 IDirect3DSurface9 *s=NULL;
 dev->lpVtbl->GetRenderTarget(dev,0,&s);rt=description(s);if(s)s->lpVtbl->Release(s);
 ZeroMemory(&tex,sizeof(tex)); sampling=1;
 note("Device buffer=%ux%u windowed=%d",rt.Width,rt.Height,p->Windowed);
 if(out)fflush(out);
}
static void present(IDirect3DDevice9 *d){
 hd_report();
 if(sampling){
  IDirect3DSurface9 *bb=NULL; D3DDISPLAYMODE m={0};RECT area={0};
  d->lpVtbl->GetBackBuffer(d,0,0,D3DBACKBUFFER_TYPE_MONO,&bb);
  D3DSURFACE_DESC b=description(bb);if(bb)bb->lpVtbl->Release(bb);
  d->lpVtbl->GetDisplayMode(d,0,&m);GetClientRect(window,&area);
  note("Frame %u display=%ux%u client=%ldx%ld buffer=%ux%u draws=%u glyphs=%u",frame,m.Width,m.Height,area.right,area.bottom,b.Width,b.Height,draws,glyphs);
  if(out)fflush(out);
 }
 draws=0;frame++;
 sampling=rows<19500&&(frame==2||frame==15||GetTickCount()-tick>(verbose&&rows<4200?1400u:10000u));
 if(sampling)tick=GetTickCount();
}
static void grow(UINT *w,UINT *h,DWORD use){
 if(factor!=1.0f&&(use&D3DUSAGE_RENDERTARGET)&&*w==2048&&*h==2048)*w=*h=4096;
}
static LONG px(LONG v){return (LONG)lroundf(v*factor);}
static const RECT *scaled_rect(D3DSURFACE_DESC d,const RECT *r,RECT *c){
 if(!r||!scaled(d))return r;
 *c=(RECT){px(r->left),px(r->top),px(r->right),px(r->bottom)};
 if(r->right==2048&&r->bottom==2048&&r->left==0&&r->top==0)c->right=c->bottom=4096;
 return c;
}
static const RECT *stretch_rect(IDirect3DSurface9 *s,const RECT*r,RECT*c){
 D3DSURFACE_DESC d=description(s);const RECT *p=scaled_rect(d,r,c);
 if(sampling&&p)note("Copy %ux%u [%ld,%ld %ld,%ld]",d.Width,d.Height,p->left,p->top,p->right,p->bottom);
 return p;
}
static const D3DVIEWPORT9 *view(const D3DVIEWPORT9 *v,D3DVIEWPORT9 *copy){
 if(v&&scaled(rt)&&v->Width<=2048&&v->Height<=2048){
  *copy=*v;copy->X=px(v->X);copy->Y=px(v->Y);copy->Width=px(v->Width);copy->Height=px(v->Height);
  if(v->Width==2048&&v->Height==2048)copy->Width=copy->Height=4096;
  return copy;
 }
 return v;
}
static const void *adjust_draw(IDirect3DDevice9 *dev,const void *data,UINT stride,D3DPRIMITIVETYPE type,UINT primitives,void *temp){
 if(!data||primitives==0||primitives>4096||(stride!=20&&stride!=28))return data;
 UINT count;
 switch(type){
  case D3DPT_TRIANGLELIST:count=primitives*3;break;
  case D3DPT_TRIANGLESTRIP:case D3DPT_TRIANGLEFAN:count=primitives+2;break;
  default:return data;
 }
 BOOL xy=scaled(rt),uv=uv_factor!=1.0f&&stride==28&&is_scene(tex);
 if(xy||uv||hd_uv!=1.0f){
  unsigned size=stride*count;
  if(size>6*28)temp=malloc(size);
  if(!temp)return data;
  memcpy(temp,data,size);
  for(UINT i=0;i<count;i++){
   float *v=(float*)((char*)temp+i*stride);
   if(xy){v[0]=(v[0]+.5f)*factor-.5f;v[1]=(v[1]+.5f)*factor-.5f;}
   if(uv){v[5]*=uv_factor;v[6]*=uv_factor;}
   if(stride==28&&hd_uv!=1.0f)v[6]*=hd_uv;
  }
  data=temp;
 }
 if(sampling&&(draws==0||is_scene(tex)||(verbose&&rows<4200&&draws<180))){
  D3DVIEWPORT9 vp={0};dev->lpVtbl->GetViewport(dev,&vp);
  const float *v=data;unsigned step=stride/4;
  float sw=stride==28?(v[step+5]-v[5])*tex.Width:0;
  float sh=stride==28?(v[step*2+6]-v[6])*tex.Height:0;
  note("Draw RT=%ux%u vp=%lux%lu tex=%ux%u src=%.2fx%.2f at=%.1f,%.1f size=%.1fx%.1f",rt.Width,rt.Height,vp.Width,vp.Height,tex.Width,tex.Height,sw,sh,v[0],v[1],v[step]-v[0],v[2*step+1]-v[1]);
 }
 draws++;
 return data;
}
static HRESULT readback(IDirect3DDevice9 *dev,IDirect3DSurface9 *src,IDirect3DSurface9 *dst){
 D3DSURFACE_DESC a=description(src),b=description(dst);
 if(scaled(a)&&b.Width==2048&&b.Height==2048){
  IDirect3DSurface9 *small=NULL;
  HRESULT hr=dev->lpVtbl->CreateRenderTarget(dev,b.Width,b.Height,b.Format,D3DMULTISAMPLE_NONE,0,FALSE,&small,NULL);
  if(FAILED(hr))return hr;
  RECT r={0,0,(LONG)scene,(LONG)scene_h},q={0,0,1920,1080};
  hr=dev->lpVtbl->StretchRect(dev,src,&r,small,&q,D3DTEXF_LINEAR);
  if(SUCCEEDED(hr))hr=dev->lpVtbl->GetRenderTargetData(dev,small,dst);
  small->lpVtbl->Release(small);
  note("Readback %08lx",hr);
  return hr;
 }
 return dev->lpVtbl->GetRenderTargetData(dev,src,dst);
}
