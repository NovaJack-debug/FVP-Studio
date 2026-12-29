#ifndef STUDIO_COVERAGE
#define STUDIO_COVERAGE
#include <stdint.h>
#include <string.h>

/* FVP HD rasterizes each character onto a 384 x 272 mask. Its four indices are
   transparent / face / outline / shadow. Downsample the original mask directly
   at 2x, with a separable [1 3 3 1] filter centered on each output pixel.
   This gives 65 levels of coverage along a diagonal instead of five. Pixels
   beyond the current glyph are transparent, never stale neighbouring bytes. */
static uint32_t hd_sample(const uint8_t *mask,const uint32_t color[4],int x,int y,int w,int h){
    unsigned rb=0,ag=0;
    for(int j=-1;j<=2;j++){
        if((unsigned)(y+j)>=(unsigned)h)continue;
        const uint8_t *row=mask+384*(y+j);
        unsigned r=0,a=0;
        for(int i=-1;i<=2;i++){
            if((unsigned)(x+i)>=(unsigned)w)continue;
            uint32_t c=color[row[x+i]&3u];
            unsigned weight=(i==0||i==1)?3:1;
            r+=weight*(c&0xff00ffu);a+=weight*((c>>8)&0xff00ffu);
        }
        unsigned vertical=(j==0||j==1)?3:1;
        rb+=r*vertical;ag+=a*vertical;
    }
    return (((rb+0x200020u)>>6)&0xff00ffu)|((((ag+0x200020u)>>6)&0xff00ffu)<<8);
}
static uint32_t hd_over(uint32_t dst,uint32_t src){
    unsigned a=src>>24, back=255-a;
    if(!a)return dst;
    if(a==255)return src;
    unsigned out=(255-((255-(dst>>24))*back)/255)<<24;
    for(unsigned shift=0;shift<24;shift+=8)
        out|=((((src>>shift)&255)*a+((dst>>shift)&255)*back)/255)<<shift;
    return out;
}
/* Reject unexpected palette / mask formats instead of guessing a glyph. */
static int hd_matches(const uint8_t *mask,const uint32_t palette[4],const uint32_t *glyph,int w,int h){
    if(!mask||w<1||h<1||w>96||h>68)return 0;
    for(int y=0;y<h;y++)for(int x=0;x<w;x++){
        uint32_t expected=glyph[y*96+x];
        unsigned rb=0,ag=0;
        for(int j=0;j<4;j++){
            const uint8_t *row=mask+(y*4+j)*384+x*4;
            for(int i=0;i<4;i++){
                if(row[i]>3)return 0;
                uint32_t c=palette[row[i]];
                rb+=c&0xff00ffu;ag+=(c>>8)&0xff00ffu;
            }
        }
        if((((rb>>4)&0xff00ffu)|(((ag>>4)&0xff00ffu)<<8))!=expected)return 0;
    }
    return 1;
}
#endif
