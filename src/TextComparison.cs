using System;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace FvpStudio {
// Only the built-in sample creates the short-lived shared buffer. The normal
// player never obtains a key. Neither the desktop nor the game scene is read.
internal sealed class TextComparison : IDisposable {
    internal const int Low=1024*128*4,Total=4+Low*5;
    internal const string Prefix=@"Local\FvpStudioSample-";
    internal readonly string Key=Guid.NewGuid().ToString("N");
    readonly MemoryMappedFile map;
    internal TextComparison(){map=MemoryMappedFile.CreateNew(Prefix+Key,Total);}
    public void Dispose(){map.Dispose();}
    internal static BitmapSource Bilinear(byte[] src,int w,int h){
        // Pixel centers at (x + 0.5) / 2 - 0.5. Clamp at the outer edge.
        var pixels=new byte[w*h*16];
        for(int y=0;y<h*2;y++){
            int t=Math.Max(0,(y-1)>>1)*w*4,b=Math.Min(h-1,(y+1)>>1)*w*4;
            int wy=(y&1)==0?3:1;
            for(int x=0;x<w*2;x++){
                int l=Math.Max(0,(x-1)>>1)*4,r=Math.Min(w-1,(x+1)>>1)*4;
                int wx=(x&1)==0?3:1;
                int at=(y*w*2+x)*4;
                for(int k=0;k<4;k++){
                    int a=src[t+l+k]*(4-wx)+src[t+r+k]*wx;
                    int c=src[b+l+k]*(4-wx)+src[b+r+k]*wx;
                    pixels[at+k]=(byte)((a*(4-wy)+c*wy+8)>>4);
                }
            }
        }
        var result=BitmapSource.Create(w*2,h*2,96,96,PixelFormats.Bgra32,null,pixels,w*8);
        result.Freeze();return result;
    }
    static int Gap(byte[] data,int w,bool horizontal,int first,int last,int count){
        int best=Int32.MaxValue,index=last;
        for(int i=last;i>=first;i--){
            int energy=0;
            for(int j=0;j<count;j++){
                int p=horizontal?i*w+j:j*w+i;
                energy+=data[4*p+3]+data[4*(p+(horizontal?w:1))+3];
            }
            if(energy<best){index=i;best=energy;}
            if(best==0)break;
        }
        return index;
    }
    static SolidColorBrush Brush(string color){return new SolidColorBrush(Art.C(color));}
    static void Caption(DrawingContext d,string text,double size,double x,double y,string color,bool bold=false){
        d.DrawText(Art.Text(text,"Microsoft YaHei UI",size,color,bold),new Point(x,y));
    }
    internal static BitmapSource Sheet(byte[] low,byte[] high){
        int bottom=Gap(low,1024,true,49,62,810);
        int end=Gap(low,1024,false,610,674,bottom);
        var reference=Bilinear(low,1024,128);
        var precise=BitmapSource.Create(2048,256,96,96,PixelFormats.Bgra32,null,high,8192);
        precise.Freeze();
        int width=end*2+134,height=bottom*4+328;
        return Art.Render(width,height,1,d=>{
            d.DrawRectangle(Brush("#F3F6FA"),null,new Rect(0,0,width,height));
            Caption(d,"FVP Studio",20,44,28,"#246B97",true);
            Caption(d,"原版引擎文字对比",32,43,57,"#182E45",true);
            Caption(d,"同一段原创试读     /     同一字体与字号",19,width-404,68,"#526680");
            for(int i=0;i<2;i++){
                int y=125+i*(bottom*2+81);
                d.DrawRoundedRectangle(Brush(i==0?"#637892":"#127B75"),null,new Rect(44,y+4,6,21),3,3);
                Caption(d,i==0?"原始文字层    ·    1× 字形经双线性放大":"高清文字层    ·    2× 字形逐像素显示",20,64,y,"#254260",true);
                d.DrawRoundedRectangle(Brush("#152539"),null,new Rect(42,y+37,width-84,bottom*2+17),10,10);
                var snippet=new CroppedBitmap(i==0?reference:precise,new Int32Rect(0,0,end*2,bottom*2));
                d.DrawImage(snippet,new Rect(50,y+55,end*2,bottom*2));
            }
            Caption(d,"取自游戏合成前的字形数据，按 100% 查看可比较笔画与注音细节。实际显示还会受到窗口和屏幕缩放影响。",17,44,height-49,"#50647B");
        });
    }
    internal string Save(string directory){
        var low=new byte[Low];var high=new byte[Low*4];
        using(var view=map.CreateViewAccessor(0,Total,MemoryMappedFileAccess.Read)){
            if(view.ReadInt32(0)!=0x31505854)return null;
            view.ReadArray(4,low,0,low.Length);view.ReadArray(4+Low,high,0,high.Length);
        }
        string file=Path.Combine(directory,"TextComparison.png");
        HImage.Png(Sheet(low,high),file,true);
        return file;
    }
}
}
