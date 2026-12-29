using System;
using System.Linq;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Text;
using System.Diagnostics;
using System.Collections.Generic;
using System.Web.Script.Serialization;

namespace FvpStudio {
internal static class Verify {
    static int assertions;
    static string sandbox;
    static void Expect(bool ok,string what){
        if(!ok)throw new Exception(what);
        assertions++;
    }
    static void Reject(Action action,string what){
        try{action();}
        catch(InvalidDataException){assertions++;return;}
        catch(IOException){assertions++;return;}
        throw new Exception("Did not reject "+what);
    }
    static Hcb Assemble(string src){return AssemblySource.Assemble(new StringReader(src));}
    static void Scripts(){
        string src=File.ReadAllText("tests/Dialogue.fvas");
        var first=Assemble(src);
        foreach(int language in new[]{932,936}){
            var sample=new TextSample().Build(language);
            Expect(sample.Mode==14&&sample.Strings==12&&sample.Lookup("TextBuff")>=0&&sample.Lookup("ThreadExit")>=0,"text sample");
        }
        var copy=new StringWriter();AssemblySource.Disassemble(first,936,copy);
        Expect(Assemble(copy.ToString()).Data.SequenceEqual(first.Data),"HCB roundtrip");
        Expect(first.Mode==14&&first.Lookup("TextPrint")>=0,"dynamic text script");
        var doc=ScriptDocument.Load("tests/Dialogue.fvas",0);
        Expect(doc.Codec.CodePage==936&&doc.Rows.Count==8&&doc.Changes==0,"read text rows");
        var row=doc.Rows[1];
        string longer=row.Initial+"新的一行";
        row.Change(longer,doc.Codec);
        var edited=doc.Result();
        Expect(edited.String(row.Position,doc.Codec)==longer&&doc.Changes==1,"edit");
        row.Change(row.Initial,doc.Codec);
        Expect(doc.Changes==0&&doc.Result().Data.SequenceEqual(first.Data),"undo");
        Reject(()=>row.Change(new string('字',128),doc.Codec),"too long");
        Reject(()=>Assemble(src.Replace("sys TextPrint","sys Invalid")),"unknown syscall");
        Reject(()=>ScriptDocument.LinkCalls(first,Assemble(src.Replace(".api TextPrint 2",".api TextPrint 1"))),"wrong parameter count");
        var abi=Assemble(src.Replace(".api ColorSet 5",".api WindowMode 1\n.api ColorSet 5"));
        var linked=ScriptDocument.LinkCalls(first,abi);
        Expect(linked.Lookup("TextPrint")==first.Lookup("TextPrint")+1,"link table");
        for(int p=4;p<first.End;p=first.Next(p))if(first.Data[p]==3)
            Expect(linked.Name(Binary.U16(linked.Data,p+1))==first.Name(Binary.U16(first.Data,p+1)),"link operand");
        var full=new Hcb(Workspace.PlayerScript(linked,"Studio",true));
        Expect(full.Entry==linked.End&&full.Count>linked.Count&&full.Title(932)=="Studio","window wrapper");
        var utf=src.Replace(".encoding 936",".encoding 65001");
        int cp=65001;var converted=ScriptDocument.RuntimeEncoding(Assemble(utf),ref cp);
        Expect(cp==936&&converted.Data.SequenceEqual(first.Data),"UTF-8 to engine bytes");
        cp=65001;
        Reject(()=>ScriptDocument.RuntimeEncoding(Assemble(utf.Replace("星光","\U0001f4a1")),ref cp),"lossy UTF-8");
        Expect(Launch.Guess(".Test.hcb")==936&&Launch.Guess("test.cn.hcb")==936&&Launch.Guess("test.hcb")==932,"encoding selection");
        Expect(Launch.Guess("test.chb.fvp-jump.original")==936&&Launch.Guess("test.u8.hcb.fvp-jump.original")==65001,"encoding of script backups");
        Expect(Profile.Width(16)==2560&&Profile.Width(17)==3840&&Profile.Height(17)==2160,"native modes");
        Reject(()=>Profile.Width(15),"unsupported native mode");
        Console.WriteLine("PASS scripts, linking, window wrapper, text edits and code pages");
    }
    static void Media(){
        var s=Story.Parse(Story.Demo().Serialize());
        s.Mode=17;s.Pages=s.Pages.Take(1).ToList();
        string story=Path.Combine(sandbox,"Story");
        string hcb=StoryCompiler.Export(s,sandbox,story,null,x=>{});
        Expect(Hcb.Open(hcb).Mode==17&&Program.AssembleFile(Path.Combine(story,"Story.fvas")).Data.SequenceEqual(File.ReadAllBytes(hcb)),"story output");
        Reject(()=>StoryCompiler.Export(s,sandbox,story,null,x=>{}),"existing story");
        string art=Path.Combine(story,"art");
        var text=HImage.Decode(File.ReadAllBytes(Path.Combine(art,"tx0000")));
        Expect(text.W==3840&&text.H==720&&text.Depth==4,"4K text layer");
        var test=HImage.Encode(text.Frame(0),-5,10);
        var decoded=HImage.Decode(test);
        Expect(decoded.OffsetX==-5&&decoded.OffsetY==10&&text.Pixels.SequenceEqual(decoded.Pixels),"NVSG pixels and offsets");
        test[test.Length-1]^=1;
        Reject(()=>HImage.Decode(test),"invalid NVSG checksum");
        string archive=Path.Combine(sandbox,"demo.bin");
        ArchiveBin.Pack(art,archive,932);
        var list=ArchiveBin.Index(archive,932);
        Expect(list.Count==3&&list.All(x=>x.Kind=="NVSG"&&x.Read().SequenceEqual(File.ReadAllBytes(Path.Combine(art,x.Name)))),"BIN assets");
        Reject(()=>Workspace.SafeAsset("unsafe.exe"),"executable resource");
        Reject(()=>Files.SafeName("con.bin"),"reserved device name");
        Reject(()=>Files.SafeName(".."),"relative parent");
        string root=Path.GetPathRoot(sandbox);
        Expect(Files.Full(root)==root&&Files.Within(sandbox,root)&&!Files.Within(sandbox+"2",sandbox),"folder boundaries");
        Console.WriteLine("PASS 4K story, NVSG, BIN and output validation");
    }
    static string Host(string session){
        var instance=new Prepared{Root=sandbox,Player=Path.Combine(sandbox,"FvpPlay.exe"),PluginSession=session};
        var info=instance.StartInfo();info.CreateNoWindow=true;info.RedirectStandardOutput=true;
        using(var child=Process.Start(info)){
            if(!child.WaitForExit(8000))throw new Exception("Host timeout");
            string output=child.StandardOutput.ReadToEnd();
            Expect(child.ExitCode==0,"native test host "+child.ExitCode+" "+output);
            return output;
        }
    }
    static void Plugins(){
        string example="build/Example/Hello.fvpmod";
        var launch=new Launch{EarlyDpi=true,WindowFix=true,External=true,Plugin=example};
        var ids=Profile.All.Select(PluginPlan.GameId).ToArray();
        Expect(ids.Length==7&&ids.Distinct().Count()==7,"game IDs");
        var profile=Profile.All[0];
        foreach(var p in Profile.All){
            var spec=PluginPlan.Read(launch,p);
            Expect(spec.Items.Count==3&&spec.Items[0].Id=="HighDPI"&&spec.Items[1].Id=="Hello","load order");
            Expect(spec.ExternalKey.Length==64&&spec.Session.StartsWith(PluginPlan.GameId(p)+"|"+p.Exe+"|"),"session identity");
        }
        var plan=PluginPlan.Read(launch,profile);
        string manifest=Path.GetFullPath("build/Example/Hello/plugin.json");
        var js=new JavaScriptSerializer();
        var sample=js.Deserialize<PluginManifest>(File.ReadAllText(manifest));
        var ext=plan.Items.Single(x=>x.Id=="Hello");
        byte[] dll=ext.GetBytes();
        Expect(Files.Hash(dll).ToLowerInvariant()==sample.sha256,"external example digest");
        string file=Path.Combine(sandbox,"plugin.json"),source=Path.Combine(sandbox,"Hello.plugin.dll");
        Files.Write(source,dll);
        Action save=()=>Files.Text(file,js.Serialize(sample),true);
        save();launch.Plugin=file;
        Expect(PluginPlan.Read(launch,profile).ExternalKey==plan.ExternalKey,"individual manifest");
        sample.id="Text-Jump";save();
        Reject(()=>PluginPlan.Read(launch,profile),"snapshot service absent");
        sample.id="CON";save();Reject(()=>PluginPlan.Read(launch,profile),"reserved ID");
        sample.id="Hello";sample.arch="x64";save();Reject(()=>PluginPlan.Read(launch,profile),"architecture");
        sample.arch="x86";sample.games=new[]{"unknown"};save();Reject(()=>PluginPlan.Read(launch,profile),"game");
        sample.games=ids;sample.abi_version=2;save();Reject(()=>PluginPlan.Read(launch,profile),"ABI");
        sample.abi_version=1;sample.sha256=new string('0',64);save();Reject(()=>PluginPlan.Read(launch,profile),"digest");
        sample.sha256=ext.Digest;save();
        var wrong=(byte[])dll.Clone();Binary.Put16(wrong,Binary.I32(wrong,60)+4,0x8664);
        Reject(()=>Extension.VerifyImage(wrong),"wrong machine in PE");
        Reject(()=>Extension.VerifyImage(Files.Resource("FvHD.dll")),"missing entry point");
        string list=Path.Combine(sandbox,"mods.fvpmod");
        launch.Plugin=list;
        string ref1="{\"manifest\":\"plugin.json\"}";
        Files.Text(list,"{\"format\":1,\"plugins\":["+ref1+","+ref1+"]}");
        Reject(()=>PluginPlan.Read(launch,profile),"duplicates");
        Files.Text(list,"{\"format\":1,\"plugins\":[{\"manifest\":\"missing.json\",\"enabled\":false}]}",true);
        launch.EarlyDpi=launch.WindowFix=false;
        Expect(PluginPlan.Read(launch,profile).Session=="","disabled manifest");
        launch.Plugin="";Reject(()=>PluginPlan.Read(launch,profile),"missing manifest");
        launch.External=false;
        Expect(PluginPlan.Read(launch,profile).Session=="","off by default");
        plan.Stage(sandbox);
        Files.Write(Path.Combine(sandbox,"FvpPlay.exe"),File.ReadAllBytes("build/HostTest.exe"));
        string result=Host(plan.Session);
        foreach(string id in new[]{"HighDPI","Hello","WindowFix"}){
            string ready="Plugin "+id+" ready";
            Expect(result.Contains(ready)&&result.IndexOf(ready)==result.LastIndexOf(ready),"one init "+id+" "+result);
        }
        Expect(result.Contains("Plugin Hello iroseka-hd")&&result.Contains("Plugin Host finished"),"external init");
        Expect(Host("").Trim()=="Plugin Host No active session","no stale plugins");
        Expect(Host(plan.Session+";bad").Trim()=="Plugin Host invalid session","invalid session");
        string loaded=Path.Combine(sandbox,".studio-plugins","Hello.plugin.dll");
        var changed=(byte[])dll.Clone();changed[changed.Length-1]^=1;
        Files.Write(loaded,changed,true);
        string rejected=Host(plan.Session);
        Expect(rejected.Contains("Plugin Hello E13-digest")&&!rejected.Contains("Hello ready")&&rejected.Contains("WindowFix ready"),"reject changed plugin only");
        Console.WriteLine("PASS x86 plugin host, manifest checks, opt-in, load once, changed DLL rejection");
    }
    static void Comparison(){
        // Blank and ready states for Studio's own sample-only memory transfer.
        var colors=new byte[]{0,0,0,255,240,120,80,255};
        var sample=TextComparison.Bilinear(colors,2,1);
        var line=new byte[32];sample.CopyPixels(line,16,0);
        Expect(sample.PixelWidth==4&&line[0]==0&&line[4]==60&&line[8]==180&&line[12]==240,"bilinear centers");
        using(var proof=new TextComparison()){
            Expect(proof.Save(sandbox)==null,"stale proof");
            using(var mm=MemoryMappedFile.OpenExisting(TextComparison.Prefix+proof.Key))
            using(var area=mm.CreateViewAccessor()){
                area.WriteArray(4,colors,0,8);area.WriteArray(4+TextComparison.Low,line,0,16);
                area.Write(0,0x31505854);
            }
            string file=proof.Save(sandbox);
            var result=HImage.Load(file);
            Expect(result.PixelWidth==1482&&result.PixelHeight==576,"proof composition");
            Expect(proof.Save(sandbox)==file,"refresh proof");
        }
        Console.WriteLine("PASS proof buffer, reference filtering and comparison sheet");
    }
    static void Logging(){
        string log=Path.Combine(sandbox,"sample.log");
        string head="FVP Studio | logic=1920x1080 scene=3840x2160 cp=936 text=1\n"+
            "Plugin Hello ready\nTextHD glyphs=313 ruby=5 detail=2323 binds=41 uploads=26 fallback=4 budgetKiB=16384\n"+
            "Frame 12 display=2560x1600 client=1920x1080 buffer=1920x1080 draws=14 glyphs=4\n";
        foreach(string instruction in new[]{"Copy 4096x4096 [0,0 3840,2160]\nCopy 1920x1080 [0,0 1920,1080]\n",
              "Draw RT=1920x1080 vp=1920x1080 tex=4096x4096 src=3840.00x2160.00 at=-0.5,-0.5 size=1920.0x1080.0\n"}){
            Files.Text(log,head+instruction,true);var result=LogInfo.Read(log);
            Expect(result.Logic==result.Buffer&&result.Display=="2560 × 1600"&&result.Source.Contains("3840 × 2160"),"actual scene sample");
            Expect(result.HD.Contains("313")&&result.HD.Contains("回退 4")&&result.Plugins.Contains("Hello ready"),"status display");
        }
        Console.WriteLine("PASS runtime logs, native draws and StretchRect");
    }
    [STAThread]public static int Main(){
        try{
            sandbox=Path.GetFullPath(Path.Combine("build","spec-"+Guid.NewGuid().ToString("N").Substring(0,8)));
            Directory.CreateDirectory(sandbox);
            Scripts();Plugins();Logging();Comparison();Media();
            Console.WriteLine("PASS {0} managed assertions",assertions);return 0;
        }catch(Exception e){Console.Error.WriteLine(e);return 1;}
    }
}
}
