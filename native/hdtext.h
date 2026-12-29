#ifndef STUDIO_HD_TEXT
#define STUDIO_HD_TEXT
#include "coverage.h"

/* This adapter is for the allowlisted 32-bit FVP HD 2.6 player only.
   Its caller supplies the text slot, style, and already measured 1x glyph.
   The stock compositor is ALWAYS called exactly once. It alone owns the
   original buffers, timing, cursor, line wrapping, ruby and dirty regions. */
typedef unsigned char *FvpBytes;
typedef void (__attribute__((thiscall)) *StockCompose)(FvpBytes,FvpBytes,FvpBytes,int);
static const StockCompose stock_compose=(StockCompose)(uintptr_t)0x424550;
static int rd16(FvpBytes p,unsigned at){int16_t v;memcpy(&v,p+at,2);return v;}
static uint32_t rd32(FvpBytes p,unsigned at){uint32_t v;memcpy(&v,p+at,4);return v;}
static void *pointer(FvpBytes p,unsigned at){void *v;memcpy(&v,p+at,4);return v;}
#ifdef FVP_TEXT_FIXTURE
static unsigned char fake_manager[0x200];
static FvpBytes manager(void){return fake_manager;}
#else
static FvpBytes manager(void){return *(FvpBytes volatile *)(uintptr_t)0x481368;}
#endif

typedef struct TextPage {
    FvpBytes slot;
    IDirect3DBaseTexture9 *base;
    IDirect3DTexture9 *sharp;
    uint32_t *low,*high;
    int width,height,tw,th,rows;
    RECT dirty;
    unsigned checked,last,bytes;
} TextPage;
static TextPage pages[32];
static float hd_uv=1.0f;
static unsigned allocated,hd_letters,hd_ruby,hd_bound,hd_uploads,hd_fallback,hd_detail,hd_ticks,hd_changes;
static unsigned hd_budget=112u<<20;
static void drop_page(TextPage *p){
    if(p->sharp)p->sharp->lpVtbl->Release(p->sharp);
    free(p->low);free(p->high);
    allocated-=p->bytes;
    memset(p,0,sizeof *p);
}
static void hd_reset(void){
    hd_uv=1.0f;
    for(int i=0;i<32;i++)drop_page(pages+i);
}
static void hd_report(void){
    if(!scale_text||!out)return;
    if((hd_changes&&(hd_ticks<6||GetTickCount()-hd_ticks>1250))||(sampling&&hd_letters)){
        note("TextHD glyphs=%u ruby=%u detail=%u binds=%u uploads=%u fallback=%u budgetKiB=%u",
            hd_letters,hd_ruby,hd_detail,hd_bound,hd_uploads,hd_fallback,allocated/1024);
        hd_changes=0;hd_ticks=GetTickCount();fflush(out);
    }
}
static void unsupported(const char *reason){
    if(hd_fallback++<5)note("TextHD fallback %s",reason);
    hd_changes=1;
}
static void dirty_area(TextPage *p,int left,int top,int right,int bottom){
    if(p->dirty.left>left)p->dirty.left=left;
    if(p->dirty.top>top)p->dirty.top=top;
    if(p->dirty.right<right)p->dirty.right=right;
    if(p->dirty.bottom<bottom)p->dirty.bottom=bottom;
}
static int slot_number(FvpBytes m,FvpBytes slot){
    if(m)for(int i=0;i<32;i++)if(pointer(m,0x98+i*4)==slot)return i;
    return -1;
}
static BOOL reserve(TextPage *p,unsigned bytes){
    while(allocated-p->bytes+bytes>hd_budget){
        TextPage *old=NULL;
        for(int i=1;i<32;i++){
            if(p==&pages[i]||!pages[i].base||pages[i].last==frame)continue;
            if(!old||pages[i].last<old->last)old=&pages[i];
        }
        if(!old)return FALSE;
        drop_page(old);
    }
    return TRUE;
}
/* Backlog slots can each reserve a full 1024x1024 surface to display a
   single line. Allocate rows as text is written; a transparent guard row
   and a temporary V clamp preserve the rest of the unmodified quad. */
static BOOL ensure_rows(TextPage *p,int bottom){
    if(bottom<p->rows||p->rows==p->th)return TRUE;
    int rows=32;
    while(rows<=bottom&&rows<p->th)rows*=2;
    rows=min(rows,p->th);
    unsigned bytes=p->width*p->height*4u+p->width*rows*16u+p->tw*rows*32u;
    if(!reserve(p,bytes))return FALSE;
    uint32_t *more=realloc(p->high,(size_t)p->width*rows*16);
    if(!more)return FALSE;
    memset(more+p->width*p->rows*4,0,(size_t)p->width*(rows-p->rows)*16);
    if(p->sharp){p->sharp->lpVtbl->Release(p->sharp);p->sharp=NULL;}
    p->high=more;p->rows=rows;
    allocated=allocated-p->bytes+bytes;p->bytes=bytes;
    p->dirty=(RECT){0,0,p->width,min(p->rows,p->height)};
    return TRUE;
}
static TextPage *get_page(int id,FvpBytes slot){
    if(id<0||id>=32)return NULL;
    int w=rd16(slot,0x5dc), h=rd16(slot,0x5de);
    IDirect3DBaseTexture9 *tex0=pointer(slot,8);
    if(w<=0||h<=0||w>1024||h>1024||!tex0||!pointer(slot,0x520))return NULL;
    TextPage *p=&pages[id];
    if(p->base!=tex0||p->slot!=slot||p->width!=w||p->height!=h){
        drop_page(p);
        unsigned tw=rd32(slot,0x40c),th=rd32(slot,0x44c);
        if(tw<(unsigned)w||th<(unsigned)h||tw>1024||th>1024)return NULL;
        unsigned bytes=w*h*4u;
        if(!reserve(p,bytes))return NULL;
        p->low=calloc((size_t)w*h,4);
        if(!p->low)return NULL;
        p->tw=tw;p->th=th;
        p->base=tex0;p->slot=slot;p->width=w;p->height=h;p->bytes=bytes;
        p->dirty=(RECT){0,0,w,h};p->checked=~0u;allocated+=bytes;
        if(verbose||id==0)note("TextHD page=%d layout=%dx%d texture=%ux%u",id,w,h,tw,th);
    }
    p->last=frame;
    return p;
}
static void sync_pixel(TextPage *p,int x,int y,uint32_t color){
    int n=y*p->width+x;
    if(p->low[n]==color)return;
    p->low[n]=color;
    uint32_t *q=p->high+4*y*p->width+2*x;
    q[0]=q[1]=q[p->width*2]=q[p->width*2+1]=color;
    dirty_area(p,x,y,x+1,y+1);
}
/* The game's own clear, gaiji, save/load and partial redraws may have updated
   pixels without passing through the regular glyph path. Respect those bytes. */
static BOOL sync_other(TextPage *p,const uint32_t *pixels){
    int end=(p->checked==~0u||frame%12==0)?p->height:min(p->rows,p->height);
    for(int y=0;y<end;y++){
        int off=y*p->width;
        if(!memcmp(p->low+off,pixels+off,p->width*4u))continue;
        if(y+1>=p->rows&&p->rows!=p->th&&!ensure_rows(p,y+1))return FALSE;
        for(int x=0;x<p->width;x++)sync_pixel(p,x,y,pixels[off+x]);
    }
    return TRUE;
}
typedef struct GlyphRegion {int x,y,l,t,r,b;} GlyphRegion;
static int raster(TextPage *p,FvpBytes slot,FvpBytes style,FvpBytes glyph,int ruby,GlyphRegion *rect){
    int w=(int)rd32(glyph,0x6600),h=(int)rd32(glyph,0x6604);
    if(!w||!h)return 0;
    FvpBytes font=slot+(ruby?0x54c:0x524);
    const uint32_t colors[4]={0,rd32(font,0x10),rd32(font,0xc),rd32(font,0x14)};
    const uint8_t *mask=pointer(glyph-0x2c,0x14);
    if(!hd_matches(mask,colors,(const uint32_t*)glyph,w,h)){unsupported("mask");return 0;}
    int x=rd16(slot,0x5e8),y=rd16(slot,0x5ea);
    if(!ruby&&style[0x14]==2)y+=style[4]+rd16(style,0x24);
    int l=x<0?0:x,t=y<0?0:y;
    int r=min(x+w,p->width),b=min(y+min(h,style[ruby?4:2]),p->height);
    if(l>=r||t>=b)return 0;
    if(!ensure_rows(p,b)){unsupported("budget");return 0;}
    uint32_t *pixels=pointer(slot,0x520);
    for(int j=t;j<b;j++){
        for(int i=l;i<r;i++){
            sync_pixel(p,i,j,pixels[j*p->width+i]);
            /* Never paint a halo in a cell the stock compositor skips. A
               later TextClear cannot signal a change for an empty 1x cell. */
            if(!glyph[4*((j-y)*96+i-x)+3])continue;
            int mx=(i-x)*4,my=(j-y)*4;
            uint32_t *dst=p->high+j*p->width*4+i*2;
            uint32_t a=hd_sample(mask,colors,mx,my,w*4,h*4),b0=hd_sample(mask,colors,mx+2,my,w*4,h*4);
            uint32_t c=hd_sample(mask,colors,mx,my+2,w*4,h*4),d=hd_sample(mask,colors,mx+2,my+2,w*4,h*4);
            if(a!=b0||a!=c||a!=d)hd_detail++;
            dst[0]=hd_over(dst[0],a);dst[1]=hd_over(dst[1],b0);
            dst+=p->width*2;
            dst[0]=hd_over(dst[0],c);dst[1]=hd_over(dst[1],d);
        }
    }
    *rect=(GlyphRegion){x,y,l,t,r,b};dirty_area(p,l,t,r,b);
    hd_letters++;hd_ruby+=!!ruby;hd_changes=1;p->checked=~0u;
    return 1;
}
void WINAPI FvpCompose(FvpBytes slot,FvpBytes style,FvpBytes glyph,int ruby){
    TextPage *p=NULL;GlyphRegion r={0};
    if(scale_text&&slot&&style&&glyph){
        FvpBytes m=manager();
        if(m&&pointer(m,0x90)==glyph-0x2c){
            int id=slot_number(m,slot);
            p=get_page(id,slot);
            if(!p)unsupported(id<0?"slot":"buffer");
            else if(!raster(p,slot,style,glyph,ruby&255,&r)){p->checked=~0u;p=NULL;}
        }else unsupported("font");
    }
    stock_compose(slot,style,glyph,ruby);
    if(p){
        const uint32_t *src=pointer(slot,0x520);
        for(int j=r.t;j<r.b;j++){
            int i=j*p->width+r.l;
            memcpy(p->low+i,src+i,(r.r-r.l)*4u);
        }
    }
}
static BOOL send_page(IDirect3DDevice9 *dev,TextPage *p){
    D3DLOCKED_RECT lock;
    if(!p->sharp){
        D3DSURFACE_DESC d=tex_desc(p->base);
        if(d.Format!=D3DFMT_A8R8G8B8||d.Width!=p->tw||d.Height!=p->th||!p->rows)return FALSE;
        HRESULT hr=dev->lpVtbl->CreateTexture(dev,d.Width*2,p->rows*2,1,0,D3DFMT_A8R8G8B8,D3DPOOL_MANAGED,&p->sharp,NULL);
        if(FAILED(hr))return FALSE;
        if(FAILED(p->sharp->lpVtbl->LockRect(p->sharp,0,&lock,NULL,0))){
            p->sharp->lpVtbl->Release(p->sharp);p->sharp=NULL;return FALSE;
        }
        for(int j=0;j<p->rows*2;j++)memset((uint8_t*)lock.pBits+j*lock.Pitch,0,d.Width*8);
        if(FAILED(p->sharp->lpVtbl->UnlockRect(p->sharp,0))){
            p->sharp->lpVtbl->Release(p->sharp);p->sharp=NULL;return FALSE;
        }
        p->dirty=(RECT){0,0,p->width,min(p->rows,p->height)};
        note("TextHD texture source=%ux%u replacement=%ux%u scale=2 rows=%d",d.Width,d.Height,d.Width*2,p->rows*2,p->rows);
    }
    RECT d=p->dirty;
    if(d.left>=d.right||d.top>=d.bottom)return TRUE;
    RECT target={d.left*2,d.top*2,d.right*2,d.bottom*2};
    if(FAILED(p->sharp->lpVtbl->LockRect(p->sharp,0,&lock,&target,0)))return FALSE;
    for(int j=target.top;j<target.bottom;j++)
        memcpy((uint8_t*)lock.pBits+(j-target.top)*lock.Pitch,
            p->high+j*2*p->width+target.left,(target.right-target.left)*4u);
    if(FAILED(p->sharp->lpVtbl->UnlockRect(p->sharp,0))){
        p->sharp->lpVtbl->Release(p->sharp);p->sharp=NULL;return FALSE;
    }
    p->dirty=(RECT){p->width,p->height,0,0};
    hd_uploads++;return TRUE;
}
/* Only the opt-in built-in reading test creates this anonymous page-file
   mapping. Return the first text layer, never a screen or game framebuffer. */
static void sample_layers(TextPage *p){
    if(!sample_key[0]||p!=pages||p->width!=1024||p->height!=540||p->rows<64||hd_letters<60)return;
    char name[80];snprintf(name,sizeof name,"Local\\FvpStudioSample-%s",sample_key);
    sample_key[0]=0;
    HANDLE map=OpenFileMappingA(FILE_MAP_WRITE,FALSE,name);
    if(!map)return;
    const size_t low=1024u*128u*4u;
    uint8_t *b=MapViewOfFile(map,FILE_MAP_WRITE,0,0,4+low*5);
    if(b){
        memcpy(b+4,p->low,low);
        memcpy(b+4+low,p->high,1024u*(size_t)min(p->rows,128)*16u);
        InterlockedExchange((volatile LONG*)b,0x31505854);
        UnmapViewOfFile(b);note("TextHD sample layers ready");
    }
    CloseHandle(map);
}
static IDirect3DBaseTexture9 *hd_texture(IDirect3DDevice9 *dev,IDirect3DBaseTexture9 *src){
    hd_uv=1.0f;
    if(!scale_text||!src||!allocated)return src;
    for(int i=0;i<32;i++){
        TextPage *p=&pages[i];
        if(p->base!=src)continue;
        FvpBytes m=manager(),slot=p->slot;
        if(!m||pointer(m,0x98+i*4)!=slot||pointer(slot,8)!=src||
            p->width!=rd16(slot,0x5dc)||p->height!=rd16(slot,0x5de)||!pointer(slot,0x520)){
            drop_page(p);continue;
        }
        if(p->checked!=frame){
            if(!sync_other(p,pointer(slot,0x520))){unsupported("sync");return src;}
            p->checked=frame;
        }
        if(!p->rows)return src;
        if(!send_page(dev,p)){unsupported("texture");return src;}
        hd_uv=(float)p->th/p->rows;
        p->last=frame;
        return (IDirect3DBaseTexture9*)p->sharp;
    }
    return src;
}
static HRESULT bind_texture(IDirect3DDevice9 *dev,DWORD stage,IDirect3DBaseTexture9 *src){
    if(stage)return dev->lpVtbl->SetTexture(dev,stage,src);
    float old=hd_uv;
    IDirect3DBaseTexture9 *effective=hd_texture(dev,src);
    HRESULT hr=dev->lpVtbl->SetTexture(dev,0,effective);
    if(effective!=src){
        if(FAILED(hr)){
            unsupported("bind");hd_uv=1.f;effective=src;
            hr=dev->lpVtbl->SetTexture(dev,0,src);
        }else{
            hd_bound++;
            if(sample_key[0]&&effective==(IDirect3DBaseTexture9*)pages[0].sharp)sample_layers(pages);
        }
    }
    if(SUCCEEDED(hr))tex=tex_desc(effective);
    else hd_uv=old;
    return hr;
}
#endif
