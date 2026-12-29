using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Reflection;
using System.Windows;
using System.Threading;

[assembly:AssemblyTitle("FVP Studio")]
[assembly:AssemblyDescription("FVP HD 原版引擎启动、脚本与场景编辑工具")]
[assembly:AssemblyProduct("FVP Studio · FVP 工坊")]
[assembly:AssemblyVersion("1.0.0.0")]
[assembly:AssemblyFileVersion("1.0.0.0")]
[assembly:AssemblyInformationalVersion("1.00")]

namespace FvpStudio {
internal static class Program {
    internal static readonly string Version=Encoding.UTF8.GetString(Files.Resource("VERSION")).Trim();
    static string[] args;
    static string Opt(string flag,string fallback=""){
        int j=Array.IndexOf(args,"--"+flag);
        if(j<0)return fallback;
        Binary.Check(j+1<args.Length&&!args[j+1].StartsWith("--"),"缺少 --"+flag+" 的值。");
        return args[j+1];
    }
    static int Number(string flag,int fallback){return int.Parse(Opt(flag,fallback.ToString()));}
    static bool Has(string flag){return args.Contains("--"+flag);}
    internal static int Mode(int size){
        switch(size){case 1080:return 14;case 1440:return 16;case 2160:return 17;default:throw new ArgumentException("请选择 1080、1440 或 2160。");}
    }
    static string Param(int i){Binary.Check(args.Length>i,"命令参数不完整。");return args[i];}
    internal static void Disassemble(Hcb h,int cp,string path) {
        Files.Atomic(path,stream=>{using(var sw=new StreamWriter(stream,new UTF8Encoding(false),65536,true))AssemblySource.Disassemble(h,cp,sw);},false);
    }
    internal static Hcb AssembleFile(string path){
        using(var s=new StreamReader(path,new UTF8Encoding(false,true),true))return AssemblySource.Assemble(s);
    }
    static int Cli(){
        string action=args[0].TrimStart('-').ToLowerInvariant();
        int cp=Number("cp",0);
        Action<string> status=Console.WriteLine;
        switch(action){
            case "inspect":case "disasm":case "normalize":{
                string file=Param(1);var h=Hcb.Open(file);if(cp==0)cp=Launch.Guess(file);
                Console.WriteLine("{0} | mode=0x{1:X2} entry=0x{2:X} instructions={3} strings={4} syscalls={5} relocated={6}",Path.GetFileName(file),h.Mode,h.Entry,h.Count,h.Strings,h.Calls.Length,h.Relocated);
                if(action=="disasm")Disassemble(h,cp,Param(2));
                if(action=="normalize")Files.Write(Param(2),h.Data);
                break;
            }
            case "asm":Files.Write(Param(2),AssembleFile(Param(1)).Data);break;
            case "index":{
                var entries=ArchiveBin.Index(Param(1),cp==0?932:cp);
                AssetFiles.ListFile(entries,Param(2));
                Console.WriteLine("Entries "+entries.Count);break;
            }
            case "unpack":{
                var entries=ArchiveBin.Index(Param(1),cp==0?932:cp,false);
                AssetFiles.Extract(entries,Param(2),status);break;
            }
            case "pack":ArchiveBin.Pack(Param(1),Param(2),cp==0?932:cp);break;
            case "png":HImage.Png(HImage.Decode(File.ReadAllBytes(Param(1))).Frame(Number("frame",0)),Param(2));break;
            case "hzc":Files.Write(Param(2),HImage.Encode(HImage.Load(Param(1)),Number("x",0),Number("y",0),Has("opaque")));break;
            case "demo":{var s=Story.Demo();s.Mode=Mode(Number("size",2160));s.Save(Param(1),false);break;}
            case "compile":case "preview":{
                string file=Path.GetFullPath(Param(1));Story story=Story.Parse(File.ReadAllText(file));
                if(Has("size"))story.Mode=Mode(Number("size",2160));
                string folder=Path.GetDirectoryName(file);
                if(action=="preview"){
                    var p=story.Pages[Number("page",0)];HImage.Png(Art.Preview(story,p,folder,Profile.Width(story.Mode)/1920.0),Param(2));break;
                }
                Hcb abi=Has("abi")?Hcb.Open(Opt("abi")):null;
                Console.WriteLine(StoryCompiler.Export(story,folder,Param(2),abi,status));break;
            }
            case "prepare":case "run":{
                string dir=Param(1);var profile=Profile.Find(dir);
                var c=new Launch{Game=dir,Home=Opt("home"),Assets=Opt("assets"),Script=Opt("script"),Slot=Opt("slot","main"),CodePage=cp,Scene=Mode(Number("size",2160)),Font=Opt("font"),Trace=Has("trace"),SharpText=Has("sharp"),AllowCopy=Has("copy"),Loose=!Has("packed"),Fullscreen=!Has("window"),CustomOnly=Has("project")};
                c.Plugin=Opt("mod");c.External=Has("mod");c.EarlyDpi=Has("early-dpi");c.WindowFix=Has("window-fix");
                if(c.External)c.TrustedPlugins=PluginPlan.Read(c,profile).ExternalKey;
                if(Has("cn"))c.Script=profile.SelectScript(dir,true);
                if(c.CustomOnly&&c.Assets=="")c.Assets=Path.GetDirectoryName(Path.GetFullPath(c.Script));
                var result=Has("sample")?TextSample.Prepare(c,status):Workspace.Prepare(c,status);Console.WriteLine(result.Description);Console.WriteLine(result.Player);
                if(action=="run"){
                    if(result.CompareText){
                        using(var comparison=new TextComparison())
                        using(var process=result.Start(comparison)){
                            process.WaitForExit();
                            var path=comparison.Save(result.Root);
                            Binary.Check(path!=null,"未取得试读文字层。请检查 render.log。");
                            Console.WriteLine(path);
                        }
                    }else result.Start();
                }
                break;
            }
            default:Console.WriteLine("FVP Studio "+Version+" · inspect, normalize, disasm, asm, demo, preview, compile, index, unpack, pack, png, hzc, prepare, run");break;
        }
        return 0;
    }
    [STAThread]public static int Main(string[] values){
        args=values;
        try{
            if(args.Length>0)return Cli();
            return Desktop.Start();
        }catch(Exception ex){
            if(values.Length==0)MessageBox.Show(ex.Message,"FVP Studio",MessageBoxButton.OK,MessageBoxImage.Warning);
            else Console.Error.WriteLine("FVP Studio · "+ex.ToString());
            return 1;
        }
    }
}
}
