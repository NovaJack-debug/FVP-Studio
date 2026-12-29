using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Windows.Media.Imaging;
namespace FvpStudio {
internal static class StoryCompiler {
    static int Pos(double v){return checked((int)Math.Round(v));}
    static void Call(StringBuilder src,string sys,params object[] args){
        foreach(var a in args){
            if(a==null)src.AppendLine("  nil");
            else if(a is string)src.AppendLine("  str "+Binary.Quote((string)a));
            else{
                int v=(int)a;
                src.AppendLine((v>=-128&&v<=127?"  i8 ":v>=-32768&&v<=32767?"  i16 ":"  i32 ")+v);
            }
        }
        src.AppendLine("  sys "+sys);
    }
    static void Place(StringBuilder src,int id,string name,int x,int y){
        Call(src,"PrimSetNull",id);
        Call(src,"GraphLoad",id,name);
        Call(src,"PrimSetSprt",id,id,x,y);
        Call(src,"PrimGroupIn",id,0);
        Call(src,"PrimSetDraw",id,1);
    }
    internal static string Export(Story story,string sourceDir,string dir,Hcb abi,Action<string> status) {
        story.Check();dir=Files.Full(dir);Files.RequireOutput(Path.Combine(dir,"Story.hcb"));
        Binary.Check(!Directory.Exists(dir)||!Directory.EnumerateFileSystemEntries(dir).Any(),"请选择新的导出目录，已有文件不会被覆盖。");
        Directory.CreateDirectory(dir);string art=Path.Combine(dir,"art");Directory.CreateDirectory(art);
        int width=Profile.Width(story.Mode);double factor=width/1920.0;
        var src=new StringBuilder();
        src.AppendLine(".fvas 1\n.encoding 932\n.entry start\n.globals 16 16\n.mode "+story.Mode+" 0\n.title \"FVP Studio\"\n.tail 0000");
        if(abi!=null){
            foreach(var fn in abi.Calls)src.AppendLine(".api "+fn.Name+" "+fn.Args);
        } else {
            foreach(string fn in new[]{"ExitMode 1","GraphLoad 2","InputFlash 0","InputGetDown 0","MotionMove 8","MotionMoveStop 1","PrimGroupIn 2","PrimGroupOut 1","PrimSetDraw 2","PrimSetNull 1","PrimSetSprt 4","ThreadNext 0","WindowMode 1"})
                src.AppendLine(".api "+fn);
        }
        src.AppendLine(".code\nstart:\n  init 0 0");
        Call(src,"ExitMode",1);
        var bgs=new Dictionary<string,string>();
        for(int i=0;i<story.Pages.Count;i++){
            Page p=story.Pages[i];status("编译画面 "+(i+1)+" / "+story.Pages.Count);
            string num=i.ToString("D4");src.AppendLine("page_"+num+":");
            if(i!=0){
                Call(src,"MotionMoveStop",22);
                for(int j=21;j<=23;j++){Call(src,"PrimGroupOut",j);Call(src,"PrimSetNull",j);Call(src,"GraphLoad",j,null);}
            }
            string key=String.IsNullOrEmpty(p.Back)?"#"+p.Light:p.Back;
            string bg;
            if(!bgs.TryGetValue(key,out bg)){
                bg="bg"+num;bgs.Add(key,bg);
                var bgFrame=Art.Layer(story,p,sourceDir,0,factor);
                Files.Write(Path.Combine(art,bg),HImage.Encode(bgFrame,0,0,true));
            }
            var sprite=Art.Layer(story,p,sourceDir,1,factor);
            var text=Art.Layer(story,p,sourceDir,2,factor);
            Files.Write(Path.Combine(art,"fg"+num),HImage.Encode(sprite));
            Files.Write(Path.Combine(art,"tx"+num),HImage.Encode(text));
            int x=Pos(p.X*factor-sprite.PixelWidth/2.0),y=Pos(p.Y*factor-sprite.PixelHeight/2.0);
            int sx=x+Pos(p.FromX*factor),sy=y+Pos(p.FromY*factor);
            bool motion=p.Duration>0&&(sx!=x||sy!=y);
            Place(src,21,"art/"+bg,0,0);
            Place(src,22,"art/fg"+num,motion?sx:x,motion?sy:y);
            Place(src,23,"art/tx"+num,0,Pos(720*factor));
            if(motion)Call(src,"MotionMove",22,sx,sy,x,y,p.Duration,1,null);
            Call(src,"InputFlash");
            src.AppendLine("wait_"+num+":");
            Call(src,"ThreadNext");Call(src,"InputGetDown");
            src.AppendLine("  result\n  i8 0\n  ne\n  jz @wait_"+num);
        }
        // Loop the preview; Alt+F4 still uses the engine's normal exit processing.
        Call(src,"MotionMoveStop",22);
        for(int i=21;i<=23;i++)Call(src,"PrimGroupOut",i);
        src.AppendLine("  jmp @page_0000\n  ret");
        var textFile=src.ToString();var result=AssemblySource.Assemble(new StringReader(textFile));
        Files.Text(Path.Combine(dir,"Story.fvas"),textFile);
        string path=Path.Combine(dir,"Story.hcb");Files.Write(path,result.Data);
        Files.Text(Path.Combine(dir,"studio-story.txt"),"FVP Studio\n"+story.Title+"\n"+story.Pages.Count+"\n"+width+"x"+width*9/16);
        return path;
    }
}
}
