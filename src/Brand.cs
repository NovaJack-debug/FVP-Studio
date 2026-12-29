using System;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.IO;
namespace FvpStudio {
internal static class Brand {
    internal static BitmapSource Icon(int n){
        var visual=new DrawingVisual();
        using(var d=visual.RenderOpen()){
            d.PushTransform(new ScaleTransform(n/64.0,n/64.0));
            d.DrawRoundedRectangle(new LinearGradientBrush(Color.FromRgb(27,66,83),Color.FromRgb(19,42,70),60),null,new Rect(1,1,62,62),15,15);
            d.PushTransform(new TranslateTransform(9,12));
            d.PushTransform(new ScaleTransform(1.17,1.17));
            Action<string,string> shape=(color,geo)=>d.DrawGeometry(new SolidColorBrush((Color)ColorConverter.ConvertFromString(color)),null,Geometry.Parse(geo));
            shape("#70CEC8","M0,13 L40,2 15,23 Z");shape("#409797","M15,23 L40,2 16,35 Z");
            shape("#D4E7E0","M16,35 L20,26 26,29 Z");shape("#FFFFFF","M20,26 L40,2 32,37 Z");
            d.Pop();d.Pop();d.Pop();
        }
        var image=new RenderTargetBitmap(n,n,96,96,PixelFormats.Pbgra32);image.Render(visual);image.Freeze();
        return image;
    }
    [STAThread]public static void Main(string[] args){
        int[] sizes={16,24,32,48,64,128,256};
        using(var w=new BinaryWriter(File.Create(args[0]))){
            w.Write((short)0);w.Write((short)1);w.Write((short)sizes.Length);
            int offset=6+16*sizes.Length;
            var blobs=new byte[sizes.Length][];
            for(int i=0;i<sizes.Length;i++){
                int n=sizes[i];var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(Icon(n)));
                using(var buf=new MemoryStream()){enc.Save(buf);blobs[i]=buf.ToArray();}
                w.Write((byte)n);w.Write((byte)n);w.Write((short)0);w.Write((short)1);w.Write((short)32);
                w.Write(blobs[i].Length);w.Write(offset);offset+=blobs[i].Length;
            }
            foreach(var blob in blobs)w.Write(blob);
        }
    }
}
}
