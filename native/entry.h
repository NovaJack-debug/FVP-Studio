#include "extensions.h"
// Only the selected FVP copy imports FvHD.dll. Other programs keep their own D3D9 and GDI imports.
IDirect3D9 * WINAPI Direct3DCreate9(UINT sdk){
 init_config();SetProcessDPIAware();
 IDirect3D9 *(WINAPI *create)(UINT)=NULL;
 WCHAR sys[MAX_PATH];
 UINT len=GetSystemDirectoryW(sys,MAX_PATH);
 if(!len||len>MAX_PATH-16)return NULL;
 wcscat(sys,L"\\d3d9.dll");
 HMODULE dll=LoadLibraryW(sys); if(!dll)return NULL;
 create=(void*)GetProcAddress(dll,"Direct3DCreate9");if(!create)return NULL;
 IDirect3D9 *real=create(sdk);
 return real?api_wrap_new(real):NULL;
}
HFONT WINAPI StudioFont(int height,int width,int escapement,int orientation,int weight,DWORD italic,DWORD underline,DWORD strike,DWORD cs,DWORD op,DWORD clip,DWORD quality,DWORD pitch,LPCSTR face){
 init_config();
 WCHAR name[LF_FACESIZE]={0};
 if(family[0])wcscpy(name,family);
 else if(cp==936)wcscpy(name,L"Microsoft YaHei");
 else if(face&&!MultiByteToWideChar(932,MB_ERR_INVALID_CHARS,face,-1,name,LF_FACESIZE))name[0]=0;
 if(first_font++<8)note("Font requested height=%d charset=%lu override=%d",height,cs,family[0]!=0);
 return CreateFontW(height,width,escapement,orientation,weight,italic,underline,strike,
    (family[0]||cp==936)?DEFAULT_CHARSET:cs,op,clip,ANTIALIASED_QUALITY,pitch,name);
}
DWORD WINAPI StudioGlyph(HDC dc,UINT code,UINT format,LPGLYPHMETRICS metrics,DWORD size,LPVOID buffer,const MAT2 *mat){
 init_config();glyphs++;
 if(code>0xffff||(format&GGO_GLYPH_INDEX))return GetGlyphOutlineW(dc,code,format,metrics,size,buffer,mat);
 char bytes[2]={(char)(code>>8),(char)(code&255)};WCHAR c=0;
 if(code<128)c=(WCHAR)code;
 else if(!MultiByteToWideChar(cp,MB_ERR_INVALID_CHARS,bytes+(code<256),code<256?1:2,&c,1))
    return GetGlyphOutlineA(dc,code,format,metrics,size,buffer,mat);
 return GetGlyphOutlineW(dc,c,format,metrics,size,buffer,mat);
}
