/* Regression tests on an artificial surface. No game binary or window needed. */
#define FVP_TEXT_FIXTURE
#include "../native/draw.h"
#include <assert.h>
#define REQUIRE(cond) do { if(!(cond)){fprintf(stderr,"FAIL %s:%d : %s\n",__FILE__,__LINE__,#cond);return 1;} }while(0)

static void store16(void *ptr,int at,int16_t n){memcpy((uint8_t*)ptr+at,&n,2);}
static void store32(void *ptr,int at,uint32_t n){memcpy((uint8_t*)ptr+at,&n,4);}
static void storeptr(void *ptr,int at,void *v){memcpy((uint8_t*)ptr+at,&v,4);}

static uint32_t sample_reference(const uint8_t *b,const uint32_t *color,int size){
    uint32_t target=0;
    for(int k=0;k<4;k++){
        int total=0;
        for(int y=0;y<size;y++)for(int x=0;x<size;x++)
            total+=(color[b[y*384+x]]>>(k*8))&255;
        target|=(uint32_t)(total/(size*size))<<(8*k);
    }
    return target;
}
static uint32_t filter_reference(const uint8_t *mask,const uint32_t *ink,int x,int y,int w,int h){
    const int weights[4]={1,3,3,1};
    uint32_t out=0;
    for(int channel=0;channel<4;channel++){
        int value=0;
        for(int dy=0;dy<4;dy++)for(int dx=0;dx<4;dx++){
            int sx=x+dx-1,sy=y+dy-1;
            if(sx<0||sy<0||sx>=w||sy>=h)continue;
            int sample=mask[sx+384*sy];
            value+=((ink[sample]>>(channel*8))&255)*weights[dx]*weights[dy];
        }
        out|=(uint32_t)((value+32)/64)<<(channel*8);
    }
    return out;
}
static int coverage(void){
    uint8_t mask[384*4]={0};
    const uint32_t ink[]={0,0xffe8fdfa,0xff364459,0x8c002255};
    for(int k=0;k<256;k++){
        for(int y=0;y<4;y++)for(int x=0;x<4;x++)mask[y*384+x]=(k>>(2*((x+y)%4)))&3;
        for(int y=0;y<4;y++)for(int x=0;x<4;x++){
            REQUIRE(hd_sample(mask,ink,x,y,4,4)==filter_reference(mask,ink,x,y,4,4));
        }
    }
    for(unsigned a=0;a<256;a++){
        uint32_t fg=0x00ac774a|(a<<24),bg=0x9b347721;
        uint32_t out=hd_over(bg,fg);
        for(int c=0;c<3;c++){
            unsigned f=(fg>>(c*8))&255,b=(bg>>(c*8))&255;
            REQUIRE(((out>>(c*8))&255)==(f*a+b*(255-a))/255);
        }
        REQUIRE((out>>24)==255-(255-0x9b)*(255-a)/255);
    }
    REQUIRE(hd_over(0x44556677,0u)==0x44556677);
    REQUIRE(hd_over(0x44556677,0xffababab)==0xffababab);
    puts("PASS 256 face/outline/shadow combinations, 256 alpha levels");
    return 0;
}
static int pages_test(void){
    uint8_t *slots[32]={0};uint32_t *src[32]={0};
    uint8_t font[0x6800]={0},style[0x30]={0},mask[384*272]={0};
    uint32_t palette[4]={0,0xffdcddee,0xff132231,0xaf030303};
    FvpBytes glyph=font+0x2c;storeptr(font,0x14,mask);
    int gw=39,gh=39;
    for(int y=0;y<gh*4;y++)for(int x=0;x<gw*4;x++)mask[y*384+x]=(y/5+2*x/7)%4;
    for(int y=0;y<gh;y++)for(int x=0;x<gw;x++)
        store32(glyph,(y*96+x)*4,sample_reference(mask+4*y*384+4*x,palette,4));
    store32(glyph,0x6600,gw);store32(glyph,0x6604,gh);style[2]=gh;style[4]=19;
    REQUIRE(hd_matches(mask,palette,(uint32_t*)glyph,gw,gh));
    REQUIRE(!hd_matches(mask,palette,(uint32_t*)glyph,97,gh));
    mask[0]=12;REQUIRE(!hd_matches(mask,palette,(uint32_t*)glyph,gw,gh));mask[0]=0;
    scale_text=1;frame=1;
    int values[]={0,20,21,22,23,24};
    for(int q=0;q<6;q++){
        int id=values[q],w=1024,h=id==0?540:1012;
        FvpBytes slot=slots[id]=calloc(1,0x680);
        REQUIRE(slot);src[id]=calloc((size_t)w*h,4);REQUIRE(src[id]);
        storeptr(slot,8,slot);storeptr(slot,0x520,src[id]);store16(slot,0x5dc,w);store16(slot,0x5de,h);
        store32(slot,0x40c,1024);store32(slot,0x44c,1024);
        for(int off=0x524;off<=0x54c;off+=0x28){
            store32(slot,off+0x10,palette[1]);store32(slot,off+0xc,palette[2]);store32(slot,off+0x14,palette[3]);
        }
        TextPage *p=get_page(id,slot);REQUIRE(p);
        for(int line=0;line<3;line++)for(int col=0;col<22;col++){
            int left=10+col*44,top=12+line*48;
            store16(slot,0x5e8,left);store16(slot,0x5ea,top);
            GlyphRegion clipped;REQUIRE(raster(p,slot,style,glyph,0,&clipped));
            REQUIRE(clipped.r==left+gw&&clipped.b==top+gh);
            REQUIRE(hd_over(0,filter_reference(mask,palette,4,0,gw*4,gh*4))==p->high[top*w*4+left*2+2]);
            for(int y=top;y<top+gh;y++)for(int x=left;x<left+gw;x++){
                p->low[y*w+x]=src[id][y*w+x]=hd_over(0,*(uint32_t*)(glyph+4*((y-top)*96+x-left)));
            }
        }
        REQUIRE(p->rows==256);
        REQUIRE(sync_other(p,src[id]));
        REQUIRE(p->high[12*w*4+22]!=0);
        REQUIRE(p->high[255*w*4]==0);
    }
    REQUIRE(allocated<=(112u<<20)&&hd_fallback==0);
    printf("PASS body and five backlog buffers | %u glyphs, %u KiB, %u fallbacks\n",hd_letters,allocated/1024,hd_fallback);
    for(int q=0;q<6;q++){
        int id=values[q];TextPage *p=pages+id;
        memset(src[id],0,(size_t)p->width*p->height*4);
        REQUIRE(sync_other(p,src[id]));
        for(int i=0;i<p->width*p->rows*4;i++)REQUIRE(p->high[i]==0);
    }
    TextPage *p=&pages[0];FvpBytes slot=slots[0];GlyphRegion clipped;
    store16(slot,0x5e8,-9);store16(slot,0x5ea,-12);
    REQUIRE(raster(p,slot,style,glyph,1,&clipped));
    REQUIRE(clipped.t==0&&clipped.l==0&&clipped.r==30&&clipped.b==7&&hd_ruby==1);
    store16(slot,0x5e8,1015);store16(slot,0x5ea,535);frame++;
    REQUIRE(raster(p,slot,style,glyph,0,&clipped));REQUIRE(clipped.r==1024&&clipped.b==540);
    store16(slot,0x5e8,1024);REQUIRE(!raster(p,slot,style,glyph,0,&clipped));
    REQUIRE(p->rows==1024);
    hd_reset();REQUIRE(!allocated);
    for(int i=0;i<32;i++){free(slots[i]);free(src[i]);}
    puts("PASS clear, transparent margins, ruby, negative origin, right/bottom clipping and disposal");
    return 0;
}
/* A padded texture and a device that can reject a high-resolution bind.
   Neither a GPU nor a visible window is required for this test. */
typedef struct {
    IDirect3DTexture9 tex;
    UINT w,h,pitch;
    uint32_t *bits;
    int unlock_error;
} TestTexture;
static TestTexture stock,high;
static IDirect3DBaseTexture9 *active;
static int fail_bind,bind_calls;
static D3DRESOURCETYPE WINAPI kind(IDirect3DTexture9 *t){(void)t;return D3DRTYPE_TEXTURE;}
static ULONG WINAPI discard(IDirect3DTexture9 *t){
    TestTexture *tex=(TestTexture*)t;free(tex->bits);tex->bits=NULL;return 0;
}
static HRESULT WINAPI size_of(IDirect3DTexture9 *t,UINT level,D3DSURFACE_DESC *d){
    if(level)return E_INVALIDARG;
    TestTexture *a=(TestTexture*)t;
    d->Width=a->w;d->Height=a->h;d->Format=D3DFMT_A8R8G8B8;return S_OK;
}
static HRESULT WINAPI lock(IDirect3DTexture9 *t,UINT level,D3DLOCKED_RECT *dst,const RECT *r,DWORD flags){
    (void)flags;
    TestTexture *a=(TestTexture*)t;
    if(level||!a->bits)return E_FAIL;
    if(r&&(r->left<0||r->top<0||r->right>(int)a->w||r->bottom>(int)a->h))return E_INVALIDARG;
    dst->Pitch=(INT)a->pitch*4;dst->pBits=a->bits+(r?r->left+r->top*a->pitch:0);return S_OK;
}
static HRESULT WINAPI unlock(IDirect3DTexture9 *t,UINT level){
    (void)level;return ((TestTexture*)t)->unlock_error?E_FAIL:S_OK;
}
static IDirect3DTexture9Vtbl table={.Release=discard,.GetType=kind,.GetLevelDesc=size_of,.LockRect=lock,.UnlockRect=unlock};
static HRESULT WINAPI new_texture(IDirect3DDevice9 *dev,UINT w,UINT h,UINT levels,DWORD usage,D3DFORMAT format,D3DPOOL pool,IDirect3DTexture9 **t,HANDLE *shared){
    (void)dev;(void)shared;
    if(levels!=1||usage||format!=D3DFMT_A8R8G8B8||pool!=D3DPOOL_MANAGED||high.bits)return E_FAIL;
    high.w=w;high.h=h;high.pitch=w+8;high.tex.lpVtbl=&table;
    high.bits=malloc(high.pitch*high.h*4);
    if(!high.bits)return E_OUTOFMEMORY;
    memset(high.bits,0xab,high.pitch*high.h*4);
    *t=&high.tex;return S_OK;
}
static HRESULT WINAPI try_set(IDirect3DDevice9 *dev,DWORD stage,IDirect3DBaseTexture9 *value){
    (void)dev;bind_calls++;
    if(!stage&&fail_bind&&value==(IDirect3DBaseTexture9*)&high.tex)return E_FAIL;
    if(!stage)active=value;return S_OK;
}
static int device_test(void){
    IDirect3DDevice9Vtbl vtbl={.CreateTexture=new_texture,.SetTexture=try_set};
    IDirect3DDevice9 mock={&vtbl};
    uint8_t slot[0x680]={0};
    uint32_t pixels[48*120]={0};stock.w=64;stock.h=128;stock.tex.lpVtbl=&table;
    IDirect3DBaseTexture9 *base=(IDirect3DBaseTexture9*)&stock.tex;
    storeptr(fake_manager,0x98,slot);storeptr(slot,8,base);storeptr(slot,0x520,pixels);
    store16(slot,0x5dc,48);store16(slot,0x5de,120);
    store32(slot,0x40c,64);store32(slot,0x44c,128);scale_text=1;
    TextPage *p=get_page(0,slot);REQUIRE(p&&ensure_rows(p,22));
    unsigned start=hd_bound,fails=hd_fallback;
    pixels[5*48+7]=0xff112233;
    fail_bind=1;REQUIRE(SUCCEEDED(bind_texture(&mock,0,base)));
    REQUIRE(hd_bound==start&&hd_fallback==fails+1&&active==base&&bind_calls==2&&hd_uv==1.f);
    fail_bind=0;REQUIRE(SUCCEEDED(bind_texture(&mock,0,base)));
    REQUIRE(hd_bound==start+1&&active==(IDirect3DBaseTexture9*)&high.tex&&hd_uv==4.f);
    REQUIRE(tex.Width==128&&tex.Height==64&&high.bits[10*high.pitch+14]==0xff112233);
    REQUIRE(high.bits[10*high.pitch+110]==0&&high.bits[10*high.pitch+129]==0xabababab);
    REQUIRE(SUCCEEDED(bind_texture(&mock,1,NULL))&&hd_uv==4.f);
    /* Scaled positions, V coordinates and half-texel convention. */
    float quad[28]={0},scratch[42];quad[0]=12.5f;quad[1]=5.5f;quad[5]=.25f;quad[6]=.75f;
    sampling=0;rt.Width=rt.Height=4096;rt.Usage=D3DUSAGE_RENDERTARGET;factor=2;
    const float *mapped=adjust_draw(&mock,quad,28,D3DPT_TRIANGLESTRIP,2,scratch);
    REQUIRE(mapped==scratch&&mapped[0]==25.5f&&mapped[1]==11.5f&&mapped[5]==.25f&&mapped[6]==3.f);
    REQUIRE(quad[0]==12.5f&&quad[6]==.75f);
    ++frame;pixels[9*48+11]=0xff123456;
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,base))&&high.bits[18*high.pitch+22]==0xff123456);
    REQUIRE(high.bits[19*high.pitch+23]==0xff123456&&high.bits[10*high.pitch+14]==0xff112233);
    ++frame;high.unlock_error=1;pixels[9*48+11]=0;
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,base))&&active==base&&p->sharp==NULL&&hd_uv==1.f);
    high.unlock_error=0;
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,base))&&hd_uv==4.f&&high.bits[19*high.pitch+23]==0);
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,NULL))&&hd_uv==1.f&&!active);
    unsigned old=hd_budget;hd_budget=allocated;
    REQUIRE(!ensure_rows(p,90)&&p->rows==32);
    hd_budget=old;REQUIRE(ensure_rows(p,90)&&p->rows==128&&!high.bits);
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,base))&&hd_uv==1.f&&high.h==256);
    REQUIRE(high.bits[10*high.pitch+14]==0xff112233&&high.bits[177*high.pitch+14]==0);
    storeptr(fake_manager,0x98,NULL);
    REQUIRE(SUCCEEDED(bind_texture(&mock,0,base))&&active==base&&!allocated&&!high.bits);
    puts("PASS device fallback, pitched uploads, UV mapping, dirty rectangles, recovery, budget and slot recycling");
    return 0;
}
int main(void){
    if(sizeof(void*)!=4)return 2;
    return coverage()||pages_test()||device_test();
}
