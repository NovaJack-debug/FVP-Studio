// Generate forwarding methods from the local Zig MinGW D3D9 header.
const fs=require('fs')
const header=fs.readFileSync(process.argv[2],'utf8')
let c='#include "draw.h"\n'
for (const [p,I] of [['dev','IDirect3DDevice9'],['api','IDirect3D9']]){
 const block=header.split('DECLARE_INTERFACE_('+I+',')[1].split('};')[0],names=[]
 c+='typedef struct {'+I+' obj;'+I+' *real;} '+p+'_wrap;\n'
 for(const [,ret,n,a] of block.matchAll(/STDMETHOD(?:_\((\w+),\s*|\()(\w+)\)\(THIS(_[\s\S]*?)?\) PURE;/g)){
  const args=a?a.slice(1).trim().replace(/^D3DPRIMITIVETYPE,/, "D3DPRIMITIVETYPE kind,").replace(/D3DLIGHT9\*$/,"D3DLIGHT9* light").split(','):[]
  const ps=args.map(x=>x.trim().match(/(\w+)$/)[1]);names.push(p+n)
  const rt=ret||'HRESULT'
  c+='static '+rt+' WINAPI '+p+n+'('+I+' *self'+args.map(x=>','+x).join('')+'){'+I+' *real=(('+p+'_wrap*)self)->real;\n'
  const start={
   Present:'present(real);',
   DrawPrimitiveUP:'float temp[6*7];const void *orig=data;data=adjust_draw(real,data,stride,primitive_type,primitive_count,temp);DWORD prev=0;BOOL clamp=(hd_uv!=1.0f&&SUCCEEDED(IDirect3DDevice9_GetSamplerState(real,0,D3DSAMP_ADDRESSV,&prev))&&prev!=D3DTADDRESS_CLAMP);if(clamp)IDirect3DDevice9_SetSamplerState(real,0,D3DSAMP_ADDRESSV,D3DTADDRESS_CLAMP);',
   SetViewport:'D3DVIEWPORT9 vp;viewport=view(viewport,&vp);',
   CreateTexture:'grow(&Width,&Height,Usage);',
   CreateRenderTarget:'grow(&Width,&Height,D3DUSAGE_RENDERTARGET);',
   CreateDepthStencilSurface:'grow(&Width,&Height,D3DUSAGE_RENDERTARGET);',
   SetScissorRect:'RECT c;rect=scaled_rect(rt,rect,&c);',
   StretchRect:'RECT sr,dr;src_rect=stretch_rect(src_surface,src_rect,&sr);dst_rect=stretch_rect(dst_surface,dst_rect,&dr);',
   Clear:'D3DRECT tmp[64];if(scaled(rt)&&rects&&rect_count<=64){for(UINT i=0;i<rect_count;i++){D3DRECT a=rects[i];tmp[i]=(D3DRECT){px(a.x1),px(a.y1),px(a.x2),px(a.y2)};}rects=tmp;}',
  }
  if(start[n])c+=start[n]+'\n'
  if(n==='GetRenderTargetData')c+='HRESULT result=readback(real,pRenderTarget,pDestSurface);\n'
  else if(n==='SetTexture')c+='HRESULT result=bind_texture(real,Stage,pTexture);\n'
  else c+=(rt!='void'?rt+' result=':'')+'real->lpVtbl->'+n+'(real'+ps.map(x=>','+x).join('')+');\n'
  const end={
   DrawPrimitiveUP:'if(clamp)IDirect3DDevice9_SetSamplerState(real,0,D3DSAMP_ADDRESSV,prev);if(data!=temp&&data!=orig)free((void*)data);',
   SetRenderTarget:'if(!RenderTargetIndex&&SUCCEEDED(result))rt=description(pRenderTarget);',
   CreateDevice:'if(SUCCEEDED(result)){new_device(*ppReturnedDeviceInterface,pPresentationParameters);*ppReturnedDeviceInterface=dev_wrap_new(*ppReturnedDeviceInterface);}else note("Device error %08lx",result);',
   Reset:'if(SUCCEEDED(result))new_device(real,pPresentationParameters);',
   CreateTexture:'if(FAILED(result)||(Usage&1))note("Texture %ux%u usage=%lx hr=%08lx",Width,Height,Usage,result);',
   Release:'if(!result)free(self);'
  }
  if(end[n])c+=end[n]+'\n'
  c+=(rt!='void'?'return result;':'')+'}\n'
 }
 if(names.length!==(p==='dev'?119:17))throw Error('interface mismatch')
 c+='static '+I+'Vtbl '+p+'_vt={'+names.join(',')+'};\nstatic '+I+' *'+p+'_wrap_new('+I+' *real){'+p+'_wrap *w=calloc(1,sizeof(*w));if(!w)return real;w->obj.lpVtbl=&'+p+'_vt;w->real=real;return &w->obj;}\n'
}
c+='#include "entry.h"\n'
fs.writeFileSync('build/forward.c',c)
