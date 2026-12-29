using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Collections.Generic;

namespace FvpStudio {
internal static class AssetFiles {
    internal static void ListFile(List<BinItem> rows,string path){
        string cols="index\tname\tbytes\tkind\tdimensions\tframes\toffset\traw_name";
        string text=String.Join("\r\n",rows.Select(x=>x.Index+"\t"+Clean(x.Name)+"\t"+x.Size+"\t"+x.Kind+"\t"+x.Dims+"\t"+x.Frames+"\t"+x.Offset+"\t"+Binary.Hex(x.RawName,0,x.RawName.Length)));
        Files.Text(path,"\uFEFF"+cols+"\r\n"+text);
    }
    static string Clean(string s){
        s=s.Replace('\n',' ').Replace('\r',' ').Replace('\t',' ');
        return s.Length!=0&&"=+-@".IndexOf(s[0])>=0?"'"+s:s;
    }
    internal static void Extract(List<BinItem> items,string dir,Action<string> note){
        Files.RequireOutput(Path.Combine(dir,"entry"));
        Binary.Check(!Directory.Exists(dir)||!Directory.EnumerateFileSystemEntries(dir).Any(),"请选择独立的空目录。");
        Binary.Check(items.Count>0,"没有待解包的资源。");
        var set=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var names=new List<string>();
        foreach(var v in items){
            var name=Workspace.SafeAsset(v.Name);
            Binary.Check(set.Add(name),"目录含同名资源，请先导出清单检查编码。");
            names.Add(name);
        }
        for(int i=0;i<items.Count;i++){
            if(i%80==0)note("正在解包  "+(i+1)+" / "+items.Count);
            items[i].Export(Path.Combine(dir,names[i]));
        }
    }
}
internal static partial class Desktop {
    static List<BinItem> contents=new List<BinItem>();
    static BinItem selected;
    static string imagePath,archive;
    static HImage decoded;
    static BitmapSource picture;
    static int frame;
    static DispatcherTimer imageDelay;
    static int AssetCp(){return AllCp[List("BinCp").SelectedIndex+1];}
    static void FilterBins(){
        string query=Box("BinSearch").Text.Trim();bool pictures=Is("Pictures");
        var rows=contents.Where(x=>(!pictures||x.Frames>0)&&(query==""||x.Name.IndexOf(query,StringComparison.OrdinalIgnoreCase)>=0||x.Dims.Contains(query))).ToList();
        Get<DataGrid>("Items").ItemsSource=rows;
        Label("BinCount").Text=rows.Count.ToString("N0")+" / "+contents.Count.ToString("N0")+" 项";
    }
    static void OpenBin(){
        string file=Browse("选择 FVP 资源包","资源包|*.bin|所有文件|*.*",SourceDir());
        if(file==null)return;
        int cp=AssetCp();
        Work("读取目录和图像尺寸",()=>ArchiveBin.Index(file,cp),rows=>{
            archive=file;contents=rows;selected=null;imagePath=null;
            Label("BinFile").Text=Path.GetFileName(file);Label("BinFile").ToolTip=file;
            Box("BinSearch").Text="";Check("Pictures",false);
            FilterBins();ClearPic();Note("已读取 "+rows.Count+" 项，识别到 "+rows.Count(x=>x.Frames>0)+" 项图像。");
        });
    }
    static void ClearPic(){
        decoded=null;frame=0;picture=null;Get<Image>("Picture").Source=null;
        Label("PicInfo").Text="选中 NVSG 资源预览画面。";Label("PicFrame").Text="—";
        Label("PicName").Text="图像预览";
        foreach(string id in new[]{"PrevFrame","NextFrame","Raw","AsBg","AsActor","ToPng","ToHzc"})Get<Button>(id).IsEnabled=false;
    }
    static void PutFrame(int index){
        if(decoded!=null)picture=decoded.Frame(index);
        frame=index;int count=decoded==null?1:decoded.Frames;
        Get<Image>("Picture").Source=picture;
        Label("PicFrame").Text="第 "+(frame+1)+" / "+count+" 帧";
        Label("PicInfo").Text=picture.PixelWidth+" × "+picture.PixelHeight+"    ·    "+picture.Format.ToString()
            +(decoded==null?"":"    ·    偏移 ("+decoded.OffsetX+", "+decoded.OffsetY+")");
        Get<Button>("PrevFrame").IsEnabled=index>0;Get<Button>("NextFrame").IsEnabled=index+1<count;
        foreach(string id in new[]{"AsBg","AsActor","ToPng","ToHzc"})Get<Button>(id).IsEnabled=true;
    }
    static void InspectSelected(){
        imageDelay.Stop();var item=Get<DataGrid>("Items").SelectedItem as BinItem;
        if(item==null)return;
        ClearPic();imagePath=null;selected=item;
        Label("PicName").Text=item.Name;Label("PicName").ToolTip=item.Name;
        Label("PicInfo").Text=item.Kind+"    ·    "+item.Size.ToString("N0")+" 字节    ·    偏移 0x"+item.Offset.ToString("X");
        Get<Button>("Raw").IsEnabled=true;
        if(item.Frames<=0)return;
        try{decoded=HImage.Decode(item.Read());PutFrame(0);}
        catch(Exception ex){Label("PicInfo").Text=ex.Message;Note(ex.Message,true);}
    }
    static void ImportPicture(){
        string path=Browse("打开单独图像或 NVSG",Images,SourceDir());if(path==null)return;
        Get<DataGrid>("Items").SelectedItem=null;imageDelay.Stop();selected=null;ClearPic();
        using(var f=File.OpenRead(path)){
            Binary.Check(f.Length<=268435456,"单项图像超过 256 MiB。");
            if(f.Length>=44&&HImage.Is(ArchiveBin.ReadExact(f,44)))decoded=HImage.Decode(File.ReadAllBytes(path));
            else picture=HImage.Load(path);
        }
        imagePath=path;Label("PicName").Text=Path.GetFileName(path);Label("PicName").ToolTip=path;
        PutFrame(0);Note("已载入 "+path);
    }
    static void ExportPicture(bool png){
        Binary.Check(picture!=null,"请先打开图像。");
        string stem=selected==null?Path.GetFileNameWithoutExtension(imagePath):selected.Name;
        if(decoded!=null&&decoded.Frames>1)stem+="-"+(frame+1).ToString("D3");
        string path=png?Dest("导出当前帧","PNG 图像|*.png",stem+".png"):Dest("将当前帧转为 HZC","NVSG 图像|*.hzc",stem+".hzc");
        if(path==null)return;
        if(png)HImage.Png(picture,path);
        else Files.Write(path,HImage.Encode(picture,decoded==null?0:decoded.OffsetX,decoded==null?0:decoded.OffsetY));
        Note("已导出当前帧  "+path);
    }
    static void LayerFromPicture(bool bg){
        Binary.Check(picture!=null,"请先打开图像。");
        string file=imagePath;
        if(file==null||frame!=0){
            string dir=Path.Combine(Home(),"Imported");
            file=Path.Combine(dir,"Frame-"+Guid.NewGuid().ToString("N").Substring(0,12)+".png");
            HImage.Png(picture,file);
        }
        UseLayer(file,bg);Note("已导入当前工程  "+file);
    }
    static void InitLibrary(){
        ClearPic();Click("OpenBin",OpenBin);Click("OpenImage",ImportPicture);
        Box("BinSearch").TextChanged+=(s,e)=>FilterBins();Get<CheckBox>("Pictures").Click+=(s,e)=>FilterBins();
        imageDelay=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(140)};imageDelay.Tick+=(s,e)=>InspectSelected();
        Get<DataGrid>("Items").SelectionChanged+=(s,e)=>{
            imageDelay.Stop();ClearPic();selected=null;
            if(Get<DataGrid>("Items").SelectedItem!=null)imageDelay.Start();
        };
        Click("PrevFrame",()=>PutFrame(frame-1));Click("NextFrame",()=>PutFrame(frame+1));
        Click("ToPng",()=>ExportPicture(true));Click("ToHzc",()=>ExportPicture(false));
        Click("AsBg",()=>LayerFromPicture(true));Click("AsActor",()=>LayerFromPicture(false));
        Click("Raw",()=>{
            Binary.Check(selected!=null,"请先选择一个 BIN 条目。");
            string file=Dest("提取单项资源","原始数据|*.*",Workspace.SafeAsset(selected.Name));
            if(file!=null){Workspace.SafeAsset(Path.GetFileName(file));selected.Export(file);Note("已提取 "+file);}
        });
        Click("BinIndex",()=>{
            Binary.Check(archive!=null,"请先打开资源包。");
            string file=Dest("导出尺寸与偏移清单","制表符分隔文本|*.tsv",Path.GetFileNameWithoutExtension(archive)+".tsv");
            if(file!=null){AssetFiles.ListFile(contents,file);Note("已导出 "+contents.Count+" 条记录  "+file);}
        });
        Click("Unpack",()=>{
            Binary.Check(archive!=null,"请先打开资源包。");
            string dir=Folder("选择空目录以解包整个 BIN",Home(),true);
            if(dir==null)return;
            var rows=contents;
            Work("准备解包",()=>{AssetFiles.Extract(rows,dir,msg=>Note(msg));return dir;},x=>Note("已解包到 "+x));
        });
        Click("Pack",()=>{
            string dir=Folder("选择含有原始格式素材的目录，仅打包本层文件",Home());if(dir==null)return;
            string file=Dest("创建新的 BIN","FVP 资源包|*.bin",new DirectoryInfo(dir).Name+".bin");if(file==null)return;
            int cp=AssetCp();Work("打包素材",()=>{ArchiveBin.Pack(dir,file,cp);return ArchiveBin.Index(file,cp,false).Count;},n=>Note("已写入 "+n+" 项   "+file));
        });
    }
}
}
