using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Globalization;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Web.Script.Serialization;

namespace FvpStudio {
public class Page {
    public string Speaker="", Dialogue="", Back="", Actor="";
    public int X=1240,Y=520,Height=420,FromX=-280,FromY=80,Duration=1100,Light=0;
    public Page Clone(){return (Page)MemberwiseClone();}
}
public class Story {
    public string Title="风从海岸来", Font="Microsoft YaHei UI";
    public int Size=38,Mode=17;
    public List<Page> Pages=new List<Page>();
    public static Story Demo(){
        return new Story{Pages=new List<Page>{
            new Page{Speaker="阿澄",Dialogue="潮水翻过防波堤的那天，我在窗台上捡到了一架纸飞机。",X=1240,Y=443,Height=315,FromX=-600,FromY=220,Duration=1550,Light=0},
            new Page{Speaker="纸上的字",Dialogue="「如果你也想看灯塔亮起来，今天傍晚，沿着海岸一直走。」",X=865,Y=386,Height=470,FromX=320,FromY=-140,Duration=1250,Light=1},
            new Page{Speaker="阿澄",Dialogue="远处闪了一下，又闪了一下。我把回信折好，交给了风。",X=1440,Y=284,Height=155,FromX=-750,FromY=380,Duration=2100,Light=2}
        }};
    }
    static JavaScriptSerializer Json(){return new JavaScriptSerializer{MaxJsonLength=4194304,RecursionLimit=16};}
    public string Serialize(){return Json().Serialize(this);}
    public static Story Parse(string text){
        var s=Json().Deserialize<Story>(text);Binary.Check(s!=null,"工程为空。");s.Check();return s;
    }
    internal void Check(){
        Profile.Width(Mode);
        Binary.Check(!String.IsNullOrWhiteSpace(Title)&&Title.Length<=80&&Size>=16&&Size<=76&&!string.IsNullOrWhiteSpace(Font)&&Font.Length<=64,"请检查标题、字体和字号。");
        Binary.Check(Pages!=null&&Pages.Count>=1&&Pages.Count<=600,"工程需要 1 到 600 个场景。");
        foreach(var p in Pages){
            Binary.Check(p!=null&&p.Speaker!=null&&p.Dialogue!=null&&p.Actor!=null&&p.Back!=null&&p.Speaker.Length<=36&&p.Dialogue.Length<=1000,"存在空字段或对话过长。");
            Binary.Check(p.X>=-3840&&p.X<=5760&&p.Y>=-2160&&p.Y<=3240&&p.Height>=1&&p.Height<=3240&&p.Duration>=0&&p.Duration<=60000&&p.Light>=0&&p.Light<=2&&p.FromX>=-3840&&p.FromX<=3840&&p.FromY>=-2160&&p.FromY<=2160,"立绘位置、大小或时间超出范围。");
        }
    }
    public void Save(string path,bool overwrite){Check();Files.Text(path,Serialize(),overwrite);}
}
internal static class Art {
    internal static Color C(string hex){return (Color)ColorConverter.ConvertFromString(hex);}
    static SolidColorBrush B(string hex){return new SolidColorBrush(C(hex));}
    static LinearGradientBrush Gradient(string a,string b){
        return new LinearGradientBrush(C(a),C(b),new Point(0,0),new Point(0,1));
    }
    static void Shape(DrawingContext dc,string geom,Brush fill){dc.DrawGeometry(fill,null,Geometry.Parse(geom));}
    static void Hill(DrawingContext dc,string points,string hex){Shape(dc,points+" L1920,1080 0,1080 Z",B(hex));}
    static void Background(DrawingContext d,int time){
        string[] pal=new[]{
          "#508ac8 #eaf5ed #cae9fc #ffffff #87bbca #619aaf #437c94 #3d899c #88c3ca #296b7c #17465d #123348",
          "#725283 #ffb894 #f4c2a5 #fff1c3 #c89095 #a97082 #825677 #865677 #f39477 #633f63 #422e4e #281e3e",
          "#0a143c #778bcc #7f98cd #fff5c7 #546498 #3c5184 #223865 #243867 #5a7aa0 #1d3157 #122340 #0b172f"
        }[time].Split(' ');
        d.DrawRectangle(Gradient(pal[0],pal[1]),null,new Rect(0,0,1920,680));
        var rng=new Random(1001);
        if(time==2)for(int i=0;i<190;i++){
            double x=rng.Next(1920),y=rng.Next(480),r=.4+rng.NextDouble()*1.6;
            d.DrawEllipse(B("#B8FFF8DE"),null,new Point(x,y),r,r);
        }
        double sx=time==2?1350:535,sy=time==0?236:time==1?433:190;
        d.DrawEllipse(B("#20FFEDC7"),null,new Point(sx,sy),173,173);
        d.DrawEllipse(B("#36FFF3C4"),null,new Point(sx,sy),132,132);
        d.DrawEllipse(B(pal[3]),null,new Point(sx,sy),99,99);
        var haze=B(time==2?"#1AC6D9F7":"#60FFF9EB");
        for(int i=0;i<18;i++){
            d.PushTransform(new TranslateTransform(rng.Next(-380,1900),rng.Next(60,470)));
            d.PushTransform(new ScaleTransform(.2+rng.NextDouble()*1.2,.15+rng.NextDouble()*.67));
            Shape(d,"M0,46 Q80,19 180,24 Q226,-26 316,20 Q444,14 550,46 Z",haze);
            d.Pop();d.Pop();
        }
        Hill(d,"M0,485 L136,450 228,463 390,501 530,557 667,561 800,535 922,481 1050,459 1201,487 1302,525 1500,542 1611,526 1772,491 1920,535",pal[4]);
        Hill(d,"M0,557 L245,528 318,539 451,582 632,611 778,608 969,556 1119,540 1257,562 1449,606 1765,535 1920,513",pal[5]);
        d.DrawRectangle(Gradient(pal[8],pal[7]),null,new Rect(0,609,1920,471));
        for(int i=0;i<450;i++){
            int y=rng.Next(610,1080);double len=rng.Next(2,60)*(1+(y-610)/250.0);
            int x=rng.Next(0,1920);
            d.DrawRoundedRectangle(B(Math.Abs(x-sx)<50+(y-609)*.73?"#76FFE3BD":"#25FFFFFF"),null,new Rect(x,y,len,rng.Next(1,4)),2,2);
        }
        Hill(d,"M0,496 L114,498 250,533 346,590 455,602 619,633 752,663 904,665 1028,685 1920,1080",pal[6]);
        // Far headland, beacon and lightkeeper's cottage.
        Shape(d,"M1320,712 L1390,665 1451,658 1504,606 1542,611 1590,574 1710,551 1858,572 1920,530 1920,715 Z",B(pal[9]));
        d.PushTransform(new TranslateTransform(1648,315));
        Shape(d,"M-40,246 L-23,57 24,57 44,246 Z",B(time==2?"#9CABCE":"#FFF1D4"));
        Shape(d,"M-27,102 L28,102 32,143 -31,143 Z",B("#DB5741"));
        Shape(d,"M4,59 L24,59 44,246 10,246 Z",B("#38252E50"));
        d.DrawRectangle(B(pal[11]),null,new Rect(-37,49,74,12));
        d.DrawRectangle(B(pal[11]),null,new Rect(-24,7,48,44));
        d.DrawRectangle(B("#FFEC91"),null,new Rect(-19,13,38,29));
        Shape(d,"M-34,8 L0,-19 34,8 Z",B("#C34436"));
        d.DrawRectangle(B(pal[11]),null,new Rect(-2,-32,4,19)); d.DrawRectangle(B(pal[9]),null,new Rect(-7,177,14,24));
        if(time!=0)Shape(d,"M-18,18 L-1060,-145 -1060,99 -18,40 Z",B("#28FFF0A3"));
        d.Pop();
        var dark=B(pal[10]);
        Shape(d,"M1714,580 L1714,514 1809,514 1809,573 Z",B(pal[2]));
        Shape(d,"M1701,521 L1741,480 1795,480 1824,521 Z",dark);
        for(int i=0;i<3;i++)d.DrawRectangle(B("#FFF0AE"),null,new Rect(1728+i*25,531,11,15));
        Hill(d,"M0,701 Q280,660 560,754 T1092,889 Q1504,812 1755,749 L1920,700",pal[10]);
        Hill(d,"M0,797 Q464,672 898,942 Q1582,921 1920,761",pal[11]);
        for(int i=0;i<7;i++){
            d.PushTransform(new TranslateTransform(165+i*77,180+Math.Sin(i*.72)*55));
            d.PushTransform(new ScaleTransform(.75+i*.04,.75+i*.04));
            Shape(d,"M-21,0 Q-7,-2 0,7 Q7,-6 22,-9 Q6,-7 0,2 Q-7,-5 -21,0",dark);
            d.Pop();d.Pop();
        }
    }
    static void Plane(DrawingContext d){
        Shape(d,"M10,83 L610,5 205,246 159,152 Z",B("#EEE6D7"));
        Shape(d,"M159,152 L610,5 232,186 205,246 Z",B("#7697AE"));
        Shape(d,"M205,246 L232,186 293,208 Z",B("#476784"));
        Shape(d,"M10,83 L610,5 159,152 Z",B("#FFF9E8"));
        Shape(d,"M232,186 L610,5 359,261 Z",B("#FFFFFF"));
        Shape(d,"M305,229 L426,136 318,236 Z",B("#F0B492"));
    }
    internal static FormattedText Text(string text,string font,double size,string color,bool bold){
        return new FormattedText(text,CultureInfo.GetCultureInfo("zh-CN"),FlowDirection.LeftToRight,
            new Typeface(new FontFamily(font),FontStyles.Normal,bold?FontWeights.SemiBold:FontWeights.Normal,FontStretches.Normal),size,B(color),1.0);
    }
    static void Dialogue(DrawingContext d,Story s,Page p){
        if(String.IsNullOrEmpty(p.Speaker)&&String.IsNullOrEmpty(p.Dialogue))return;
        d.DrawRoundedRectangle(B("#E6142034"),new Pen(B("#507788AB"),1.5),new Rect(132,756,1656,267),24,24);
        d.DrawRoundedRectangle(B("#F8C893"),null,new Rect(188,799,6,37),3,3);
        d.DrawText(Text(p.Speaker,s.Font,34,"#FFDBAE",true),new Point(212,792));
        var t=Text(p.Dialogue,s.Font,s.Size,"#FFFDF7",false);t.MaxTextWidth=1490;t.LineHeight=s.Size*1.36;
        double top=string.IsNullOrEmpty(p.Speaker)?797:855;
        Binary.Check(top+t.Height<=1012,"对白超出文本框，请减少文字或缩小字号。");
        d.DrawText(t,new Point(190,top));
        Shape(d,"M1693,960 L1721,960 1707,976 Z",B("#F8C893"));
    }
    internal static BitmapSource Render(double w,double h,double scale,Action<DrawingContext> paint){
        int ww=Math.Max(1,(int)Math.Round(w*scale)),hh=Math.Max(1,(int)Math.Round(h*scale));
        Binary.Check(ww<=8192&&hh<=8192&&(long)ww*hh<=33554432,"图层过大，请缩小图层。");
        var v=new DrawingVisual();
        using(var d=v.RenderOpen()){
            d.PushTransform(new ScaleTransform(ww/w,hh/h));paint(d);d.Pop();
        }
        var b=new RenderTargetBitmap(ww,hh,96,96,PixelFormats.Pbgra32);b.Render(v);b.Freeze();return b;
    }
    internal static string Resolve(string folder,string path){
        if(Path.IsPathRooted(path))return path;
        return Path.GetFullPath(Path.Combine(folder,path));
    }
    internal static BitmapSource Layer(Story story,Page p,string folder,int part,double scale){
        if(part==0){
            var bg=String.IsNullOrWhiteSpace(p.Back)?null:HImage.Load(Resolve(folder,p.Back));
            return Render(1920,1080,scale,d=>{
                if(bg==null){Background(d,p.Light);return;}
                double z=Math.Max(1920.0/bg.PixelWidth,1080.0/bg.PixelHeight);
                double w=bg.PixelWidth*z,h=bg.PixelHeight*z;
                d.DrawImage(bg,new Rect((1920-w)/2,(1080-h)/2,w,h));
            });
        }
        if(part==1){
            if(p.Actor=="-")return Render(1,1,1,d=>{});
            var actor=String.IsNullOrWhiteSpace(p.Actor)?null:HImage.Load(Resolve(folder,p.Actor));
            double w=p.Height*(actor==null?620.0/270:(double)actor.PixelWidth/actor.PixelHeight);
            return Render(w,p.Height,scale,d=>{
                if(actor==null){d.PushTransform(new ScaleTransform(w/620,p.Height/270.0));Plane(d);d.Pop();}
                else d.DrawImage(actor,new Rect(0,0,w,p.Height));
            });
        }
        return Render(1920,360,scale,d=>{d.PushTransform(new TranslateTransform(0,-720));Dialogue(d,story,p);d.Pop();});
    }
    internal static BitmapSource Preview(Story story,Page p,string folder,double scale,double progress=1){
        var bg=Layer(story,p,folder,0,scale);var actor=Layer(story,p,folder,1,scale);var text=Layer(story,p,folder,2,scale);
        return Render(1920,1080,scale,d=>{
            d.DrawImage(bg,new Rect(0,0,1920,1080));
            double w=actor.PixelWidth/scale,h=actor.PixelHeight/scale;
            d.DrawImage(actor,new Rect(p.X-w*.5+p.FromX*(1-progress),p.Y-h*.5+p.FromY*(1-progress),w,h));
            d.DrawImage(text,new Rect(0,720,1920,360));
        });
    }
}
}
