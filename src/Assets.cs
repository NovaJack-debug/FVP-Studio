using System;
using System.IO;
using System.Linq;
using System.Text;
using System.IO.Compression;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace FvpStudio {
internal sealed class BinItem {
    public string Name {get;set;}
    public int Index {get;set;}
    public long Offset {get;set;}
    public long Size {get;set;}
    public string Dims {get;set;}
    public string Kind {get;set;}
    public string Archive {get;set;}
    public int Frames {get;set;}
    internal byte[] RawName;
    internal string FileName;
    public override string ToString(){return Name;}
    internal byte[] Read(){
        Binary.Check(Size>0&&Size<=268435456,"仅支持 256 MiB 以内的单项预览。");
        using(var f=File.OpenRead(FileName)){
            f.Position=Offset;return ArchiveBin.ReadExact(f,(int)Size);
        }
    }
    internal void Export(string path){
        Files.Atomic(path,dest=>{
            using(var f=File.OpenRead(FileName)){f.Position=Offset;ArchiveBin.Copy(f,dest,Size);}
        },false);
    }
}
internal static class ArchiveBin {
    internal static byte[] ReadExact(Stream f,int length){
        byte[] b=new byte[length];int pos=0;
        while(pos<length){int r=f.Read(b,pos,length-pos);if(r==0)throw new EndOfStreamException("资源文件不完整。");pos+=r;}
        return b;
    }
    internal static void Copy(Stream input,Stream target,long length){
        byte[] buf=new byte[Math.Min(131072,length)];
        while(length>0){int n=input.Read(buf,0,(int)Math.Min(length,buf.Length));if(n==0)throw new EndOfStreamException();target.Write(buf,0,n);length-=n;}
    }
    internal static List<BinItem> Index(string path,int cp,bool headers=true){
        var entries=new List<BinItem>(); Encoding enc=Binary.Codec(cp);
        using(var f=File.OpenRead(path)){
            byte[] head=ReadExact(f,8);int count=Binary.I32(head,0),len=Binary.I32(head,4);
            Binary.Check(count>0&&count<=300000&&len>=count&&len<=33554432&&8L+count*12L+len<=f.Length,"BIN 目录无效。");
            var table=ReadExact(f,12*count);var names=ReadExact(f,len);
            long start=f.Position;
            for(int i=0;i<count;i++){
                int name=Binary.I32(table,i*12);
                long offset=BitConverter.ToUInt32(table,i*12+4),size=BitConverter.ToUInt32(table,i*12+8);
                Binary.Check(name>=0&&name<len&&offset>=start&&offset+size<=f.Length,"BIN 条目偏移无效。");
                int end=Array.IndexOf<byte>(names,0,name,Math.Min(len-name,1024));
                Binary.Check(end>name,"资源名为空或过长。");
                byte[] raw=new byte[end-name];Buffer.BlockCopy(names,name,raw,0,raw.Length);
                var item=new BinItem{Index=i,Name=Binary.Display(raw,0,raw.Length,enc),RawName=raw,Offset=offset,Size=size,FileName=path,Archive=Path.GetFileName(path),Kind="原始",Dims="—"};
                if(headers&&size>=44){
                    f.Position=offset;byte[] h=ReadExact(f,44);
                    if(HImage.Is(h)){
                        item.Frames=Math.Max(1,Binary.I32(h,32));item.Kind="NVSG";
                        item.Dims=Binary.U16(h,20)+" × "+Binary.U16(h,22)+(item.Frames>1?" · "+item.Frames+" 帧":"");
                    }else{
                        string signature=Encoding.ASCII.GetString(h,0,4);
                        if(signature=="OggS")item.Kind="OGG";
                        if(signature=="RIFF")item.Kind="RIFF";
                    }
                }
                entries.Add(item);
            }
        }
        return entries;
    }
    internal static void Pack(string directory,string output,int cp){
        Encoding enc=Binary.Codec(cp);
        var files=new DirectoryInfo(directory).GetFiles().Where(x=>(x.Attributes&(FileAttributes.Hidden|FileAttributes.ReparsePoint))==0).OrderBy(x=>x.Name,StringComparer.OrdinalIgnoreCase).ToArray();
        Binary.Check(files.Length>0&&files.Length<=300000,"素材目录为空或条目过多。");
        var names=files.Select(x=>enc.GetBytes(x.Name)).ToArray();
        int len=names.Sum(x=>x.Length+1);
        long off=8L+files.Length*12L+len;int pos=0;
        Binary.Check(off+files.Sum(x=>x.Length)<=uint.MaxValue,"单个 BIN 不能超过 4 GiB。");
        Files.Atomic(output,dest=>{
            using(var w=new BinaryWriter(dest,Encoding.UTF8,true)){
                w.Write(files.Length);w.Write(len);
                for(int i=0;i<files.Length;i++){
                    w.Write(pos);w.Write((uint)off);w.Write((uint)files[i].Length);
                    pos+=names[i].Length+1;off+=files[i].Length;
                }
                foreach(var name in names){w.Write(name);w.Write((byte)0);}
                foreach(var file in files)using(var f=file.OpenRead())Copy(f,dest,file.Length);
            }
        },false);
    }
}
internal sealed class HImage {
    internal int W,H,Frames,Type,Depth,OffsetX,OffsetY;
    internal byte[] Pixels;
    internal static bool Is(byte[] b){return b.Length>=44&&Binary.I32(b,0)==0x31637a68&&Binary.I32(b,12)==0x4753564e;}
    static uint Adler(byte[] b){
        uint a=1,c=0;int i=0;
        while(i<b.Length){int end=Math.Min(i+5552,b.Length);while(i<end){a+=b[i++];c+=a;}a%=65521;c%=65521;}
        return (c<<16)|a;
    }
    internal static HImage Decode(byte[] b){
        Binary.Check(Is(b),"需要 HZC1 / NVSG 资源。");
        int n=Binary.I32(b,4),skip=Binary.I32(b,8);
        var image=new HImage{Type=Binary.U16(b,18),W=Binary.U16(b,20),H=Binary.U16(b,22),OffsetX=BitConverter.ToInt16(b,24),OffsetY=BitConverter.ToInt16(b,26),Frames=Binary.I32(b,32)};
        if(image.Frames==0)image.Frames=1;
        Binary.Check(image.Type<=4&&image.Frames>0&&image.Frames<=8192,"图像类型或帧数不支持。");
        image.Depth=image.Type==0?3:image.Type<=2?4:1;
        Binary.Check(skip>=32&&skip<b.Length-18&&n>0&&n<=268435456&&(long)image.W*image.H*image.Depth*image.Frames==n,"NVSG 解压尺寸无效或大于 256 MiB。");
        int pos=12+skip;
        Binary.Check((b[pos]&15)==8&&((b[pos]*256+b[pos+1])%31)==0&&(b[pos+1]&32)==0,"无效的 Zlib 头。");
        using(var src=new MemoryStream(b,pos+2,b.Length-pos-6,false))
        using(var z=new DeflateStream(src,CompressionMode.Decompress)){
            image.Pixels=ArchiveBin.ReadExact(z,n);Binary.Check(z.ReadByte()==-1,"数据大于声明长度。");
        }
        int last=b.Length-4;
        uint expected=(uint)(b[last]<<24|b[last+1]<<16|b[last+2]<<8|b[last+3]);
        Binary.Check(Adler(image.Pixels)==expected,"NVSG 像素校验不通过。");
        return image;
    }
    internal BitmapSource Frame(int index){
        Binary.Check(index>=0&&index<Frames,"帧号超出范围。");
        int count=W*H*Depth;
        byte[] data=Pixels;
        if(Frames>1||Type==4){
            data=new byte[count];Buffer.BlockCopy(Pixels,index*count,data,0,count);
            if(Type==4)for(int i=0;i<count;i++)if(data[i]==1)data[i]=255;
        }
        var fmt=Depth==4?PixelFormats.Bgra32:Depth==3?PixelFormats.Bgr24:PixelFormats.Gray8;
        var image=BitmapSource.Create(W,H,96,96,fmt,null,data,W*Depth);image.Freeze();return image;
    }
    internal static BitmapSource Load(string path){
        using(var f=File.OpenRead(path)){
            Binary.Check(f.Length>0&&f.Length<=268435456,"素材太大或为空。");
            var prefix=ArchiveBin.ReadExact(f,(int)Math.Min(f.Length,44));f.Position=0;
            if(Is(prefix))return Decode(ArchiveBin.ReadExact(f,(int)f.Length)).Frame(0);
            var decoder=BitmapDecoder.Create(f,BitmapCreateOptions.PreservePixelFormat,BitmapCacheOption.OnLoad);
            var first=decoder.Frames[0];Binary.Check((long)first.PixelWidth*first.PixelHeight<=67108864,"图像尺寸太大。");
            first.Freeze();return first;
        }
    }
    internal static byte[] Encode(BitmapSource image,int x=0,int y=0,bool opaque=false){
        int width=image.PixelWidth,height=image.PixelHeight;
        Binary.Check(width>0&&height>0&&width<=16384&&height<=16384&&(long)width*height<=67108864,"导出尺寸超出限制。");
        int depth=opaque?3:4;
        var source=new FormatConvertedBitmap(image,opaque?PixelFormats.Bgr24:PixelFormats.Bgra32,null,0);
        var raw=new byte[width*height*depth];source.CopyPixels(raw,width*depth,0);
        using(var s=new MemoryStream())using(var w=new BinaryWriter(s)){
            w.Write(0x31637a68);w.Write(raw.Length);w.Write(32);w.Write(0x4753564e);
            w.Write((ushort)0x100);w.Write((ushort)(opaque?0:1));w.Write((ushort)width);w.Write((ushort)height);
            w.Write(checked((short)x));w.Write(checked((short)y));w.Write(new byte[16]);
            w.Write((byte)0x78);w.Write((byte)0x9c);
            using(var z=new DeflateStream(s,CompressionLevel.Optimal,true))z.Write(raw,0,raw.Length);
            uint adler=Adler(raw);for(int j=24;j>=0;j-=8)w.Write((byte)(adler>>j));
            return s.ToArray();
        }
    }
    internal static void Png(BitmapSource source,string dest,bool replace=false){
        Files.Atomic(dest,f=>{var e=new PngBitmapEncoder();e.Frames.Add(BitmapFrame.Create(source));e.Save(f);},replace);
    }
}
}
