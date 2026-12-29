using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Diagnostics;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.ComponentModel;

namespace FvpStudio {
internal sealed class Launch {
    public string Game="",Script="",Home="",Slot="main",Font="",Assets="",Plugin="";
    public int CodePage=0,Scene=17;
    public bool Fullscreen=true,Trace=false,Loose=true,AllowCopy=false,SharpText=false;
    public bool CustomOnly=false,WindowFix=false,EarlyDpi=false,External=false;
    public string TrustedPlugins="";
    internal static int Guess(string path) {
        const string backup=".fvp-jump.original";
        if(path.EndsWith(backup,StringComparison.OrdinalIgnoreCase))path=path.Substring(0,path.Length-backup.Length);
        if(path.EndsWith(".u8.hcb",StringComparison.OrdinalIgnoreCase))return 65001;
        return Path.GetFileName(path).StartsWith(".")||path.EndsWith(".chb",StringComparison.OrdinalIgnoreCase)||path.EndsWith(".cn.hcb",StringComparison.OrdinalIgnoreCase)?936:932;
    }
    internal string DefaultHome(){return String.IsNullOrWhiteSpace(Home)?Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"StudioData"):Files.Full(Home);}
}
internal sealed class Prepared {
    internal string Root,Player,Description,PluginSession;
    internal bool CompareText;
    internal ProcessStartInfo StartInfo() {
        var info=new ProcessStartInfo(Player){UseShellExecute=false,WorkingDirectory=Root};
        info.EnvironmentVariables.Remove("FVP_STUDIO_ABI1");
        info.EnvironmentVariables.Remove("FVP_STUDIO_TEXTSAMPLE");
        if(!String.IsNullOrEmpty(PluginSession))info.EnvironmentVariables["FVP_STUDIO_ABI1"]=PluginSession;
        return info;
    }
    internal Process Start(TextComparison result=null){
        var info=StartInfo();
        if(CompareText&&result!=null)info.EnvironmentVariables["FVP_STUDIO_TEXTSAMPLE"]=result.Key;
        return Process.Start(info);
    }
}
internal static class Workspace {
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool CreateHardLink(string name,string source,IntPtr reserved);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern uint GetShortPathName(string path,StringBuilder result,uint size);
    static readonly HashSet<string> Media=new HashSet<string>(StringComparer.OrdinalIgnoreCase){"movie","movei","meffect","font","graph","graph_bs","graph_bg","graph_vis","graph_vis1","graph_vis2","graph_vis3","graph_sd","se","se_env","se_sys","voice","voice_sv","bgm","bgm2","art"};
    static readonly HashSet<string> Block=new HashSet<string>(StringComparer.OrdinalIgnoreCase){".exe",".cmd",".com",".bat",".dll",".sys",".ps1",".vbs",".lnk",".hcb",".chb",".msi",".scr",".ini",".url",".js",".cpl",".hta"};
    internal static string SafeAsset(string name){
        Files.SafeName(name);
        Binary.Check(!Block.Contains(Path.GetExtension(name)),"不能导出可执行文件、脚本或配置文件。");
        return name;
    }
    static bool Asset(string s){
        string ext=Path.GetExtension(s);
        return (ext.Equals(".bin",StringComparison.OrdinalIgnoreCase)&&!s.Equals("save.bin",StringComparison.OrdinalIgnoreCase)&&!System.Text.RegularExpressions.Regex.IsMatch(s,@"^s\d+\.bin$",System.Text.RegularExpressions.RegexOptions.IgnoreCase))
            ||ext.Equals(".ani",StringComparison.OrdinalIgnoreCase)||ext.Equals(".ttf",StringComparison.OrdinalIgnoreCase)||ext.Equals(".otf",StringComparison.OrdinalIgnoreCase);
    }
    static void Link(string source,string dest,bool allowCopy){
        if(File.Exists(dest)){
            var a=new FileInfo(dest);var b=new FileInfo(source);
            Binary.Check((a.Attributes&FileAttributes.ReparsePoint)==0&&a.Length==b.Length&&a.LastWriteTimeUtc==b.LastWriteTimeUtc,"工作区已存在不同的素材 "+a.Name+"。请使用新的工作区。");
            return;
        }
        if(CreateHardLink(dest,source,IntPtr.Zero))return;
        int error=Marshal.GetLastWin32Error();
        if(!allowCopy)throw new IOException("无法建立只读用途的资源硬链接。请把工作区放在与素材相同的 NTFS 卷上，或勾选允许复制。"+new Win32Exception(error).Message);
        File.Copy(source,dest,false);
    }
    static void SyncDir(string source,string dest,bool root,bool allowCopy,int depth=0){
        Binary.Check(depth<12,"资源目录嵌套太深。");
        if(!Directory.Exists(source))return;
        Files.NoLink(dest);Directory.CreateDirectory(dest);
        foreach(var f in new DirectoryInfo(source).EnumerateFileSystemInfos()){
            if((f.Attributes&FileAttributes.ReparsePoint)!=0||f.Name.StartsWith("."))continue;
            string to=Path.Combine(dest,f.Name);
            if(f is DirectoryInfo){
                if(!root||Media.Contains(f.Name))SyncDir(f.FullName,to,false,allowCopy,depth+1);
            }else if((!root||Asset(f.Name))&&!Block.Contains(f.Extension)&&!File.Exists(to+".fvp-local"))Link(f.FullName,to,allowCopy);
        }
    }
    static void LooseNames(string root,string path,Action<string> status){
        // Keep the bytes in graph_bs.bin intact. A CP936 system resolves Japanese paths
        // differently in the archive. Offer native loose-file lookup in this replica.
        if(Encoding.Default.CodePage==932||!File.Exists(path))return;
        var info=new FileInfo(path);
        string mark=Path.Combine(root,".bust-"+info.Length+"-"+info.LastWriteTimeUtc.Ticks);
        if(File.Exists(mark))return;
        var items=ArchiveBin.Index(path,932,false);
        string dir=Path.Combine(root,"graph_bs");Files.NoLink(dir);Directory.CreateDirectory(dir);
        int done=0;
        foreach(var a in items){
            if(a.RawName.All(ch=>ch<128))continue;
            if(++done%50==1)status("准备立绘文件  "+done+" / "+items.Count);
            string name=SafeAsset(Encoding.Default.GetString(a.RawName));
            Binary.Check(Encoding.Default.GetBytes(name).SequenceEqual(a.RawName),"系统代码页不能表示此立绘文件名。");
            string dest=Path.Combine(dir,name);
            if(!File.Exists(dest))a.Export(dest);
        }
        Files.Text(mark,done.ToString());
    }
    static string AnsiFolder(string root){
        if(Encoding.Default.GetString(Encoding.Default.GetBytes(root))==root&&Encoding.Default.GetByteCount(root)<180)return root;
        var buf=new StringBuilder(512);
        uint n=GetShortPathName(root,buf,512);string s=buf.ToString();
        if(n>0&&n<180&&Encoding.Default.GetString(Encoding.Default.GetBytes(s))==s)return s;
        throw new InvalidDataException("FVP 需要较短的系统代码页路径，请将工作区设为同盘英文目录。");
    }
    internal static string ScriptTitle(Profile profile,Hcb h,Launch c){
        string title=h.Title(c.CodePage==0?Launch.Guess(c.Script):c.CodePage);
        return c.CustomOnly?(title=="FVP Studio"?"FVP Studio  ·  Story":title+"  ·  FVP Studio"):profile.Title+"  ·  FVP Studio";
    }
    internal static byte[] PlayerScript(Hcb h,string title,bool full){
        int pos=h.TitleAt;int next=pos+1+h.Data[pos];
        byte[] name=Encoding.Default.GetBytes(title);
        if(name.Length>230)name=Encoding.ASCII.GetBytes("FVP Studio");
        using(var s=new MemoryStream())using(var w=new BinaryWriter(s)){
            int mode=h.Lookup("WindowMode");
            bool wrap=full&&mode>=0&&h.Data[h.Entry+1]==0;
            w.Write(h.Data,0,h.End);
            if(wrap){
                // Reuse the main frame's exact local count. No nested call during save/load.
                w.Write(h.Data,h.Entry,3);
                w.Write(new byte[]{12,1,3});w.Write((ushort)mode);
                w.Write((byte)6);w.Write(h.Entry+3);
            }
            int end=(int)s.Length;
            w.Write(wrap?h.End:h.Entry);w.Write(h.Data,h.End+4,pos-h.End-4);
            Binary.WriteS(w,name);w.Write(h.Data,next,h.Data.Length-next);
            byte[] result=s.ToArray();Binary.Put32(result,0,end);
            return new Hcb(result).Data;
        }
    }
    internal static Prepared Prepare(Launch c,Action<string> status,Hcb sample=null){
        status("核对原引擎和 HCB");
        string game=Files.Full(c.Game);var profile=Profile.Find(game);
        var plugins=PluginPlan.Read(c,profile);
        Binary.Check(plugins.ExternalKey==""||c.TrustedPlugins==plugins.ExternalKey,"外部插件有变化。请重新核对插件和摘要。");
        var exe=profile.Player(game,c.SharpText,plugins.Items.Count>0);
        string path=String.IsNullOrWhiteSpace(c.Script)?profile.SelectScript(game,false):Path.GetFullPath(c.Script);
        int cp=c.CodePage==0?Launch.Guess(path):c.CodePage;Binary.Codec(cp);
        var script=sample??Hcb.Open(path);
        Binary.Check(script.Calls.Length>0&&script.Calls.Length<=148&&Binary.U16(script.Data,script.Tail)==0,"当前原版引擎不支持该脚本的系统调用表。");
        if(cp==65001){script=ScriptDocument.RuntimeEncoding(script,ref cp);status("UTF-8 剧本已无损转换为 "+cp+" 运行副本");}
        string baseScript=profile.SelectScript(game,false);
        if(sample!=null||!String.Equals(path,baseScript,StringComparison.OrdinalIgnoreCase))script=ScriptDocument.LinkCalls(script,Hcb.Open(baseScript));
        int width=Profile.Width(script.Mode);
        int scene=script.Mode==14?Profile.Width(c.Scene):width;
        string family=(c.Font??"").Trim();
        Binary.Check(family.Length<32&&family.IndexOfAny(new[]{'\r','\n','[',']','\0'})<0,"字体名称不合法。");
        Binary.Check(!String.IsNullOrWhiteSpace(c.Slot)&&c.Slot.Length<=36,"请输入 1 至 36 字符的存档分组名。");
        string home=c.DefaultHome();
        string assets=string.IsNullOrWhiteSpace(c.Assets)?(c.CustomOnly?Path.GetDirectoryName(path):game):Files.Full(c.Assets);
        Binary.Check(Directory.Exists(assets),"资源目录不存在。");
        Binary.Check(!Files.Within(home,game)&&!Files.Within(home,assets),"工作区请放在游戏与素材目录之外。");
        string id=profile.Id+"-"+Files.Hash(Encoding.UTF8.GetBytes(game.ToUpperInvariant()+"|"+assets.ToUpperInvariant())).Substring(0,10);
        string key=(sample!=null?"sample-":c.CustomOnly?"project-":"game-")+Files.Hash(script.Data).Substring(0,12);
        string root=Path.Combine(home,id,key,Files.SafeName(c.Slot));
        Files.RequireOutput(Path.Combine(root,".studio"));Files.NoLink(root);
        string marker=Path.Combine(root,".studio");
        string owner="FVP Studio 1\n"+id+"\n"+key;
        if(Directory.Exists(root)){
            Binary.Check(File.Exists(marker)&&File.ReadAllText(marker)==owner,"该目录含非本工具创建的文件。请换用新的存档分组。");
        }else{Directory.CreateDirectory(root);Files.Text(marker,owner);}
        Files.NoLink(Path.Combine(root,"save"));Directory.CreateDirectory(Path.Combine(root,"save"));
        string active=AnsiFolder(root);
        string enginePath=Path.Combine(root,"FvpPlay.exe");
        string config="[FVP]\r\nLogic="+width+"\r\nScene="+scene+"\r\nCodePage="+cp+"\r\nFamily="+family+"\r\nTrace="+(c.Trace?1:0)+"\r\nFullscreen="+(c.Fullscreen?1:0)+"\r\nText="+(c.SharpText?1:0)+"\r\n";
        using(var guard=new FileStream(Path.Combine(root,".prepare"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None)){
            if(File.Exists(enginePath)){
                using(var test=new FileStream(enginePath,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){}
            }
            Binary.Check(!Directory.EnumerateFiles(root,"*.hcb").Any(x=>!Path.GetFileName(x).Equals("Studio.hcb",StringComparison.OrdinalIgnoreCase)),"副本根目录有其他 HCB，无法确定实际加载目标。");
            status("准备独立工作区");
            if(c.CustomOnly){
                foreach(string cur in new[]{"cursor1.ani","cursor2.ani","cursor3.ani"}){
                    string f=Path.Combine(game,cur);if(File.Exists(f)&&!File.Exists(Path.Combine(root,cur)))File.Copy(f,Path.Combine(root,cur));
                }
                if(sample==null)SyncDir(assets,root,true,true);
            }else{
                SyncDir(assets,root,true,c.AllowCopy);
                if(c.Loose)LooseNames(root,Path.Combine(assets,"graph_bs.bin"),status);
            }
            if(plugins.Items.Count>0){status("校验插件  "+plugins.Summary);plugins.Stage(root);}
            status("写入专用引擎副本");
            Files.Write(Path.Combine(root,"Studio.hcb"),PlayerScript(script,ScriptTitle(profile,script,c),c.Fullscreen),true);
            Files.Write(Path.Combine(root,"FvHD.dll"),Files.Resource("FvHD.dll"),true);
            Files.Write(Path.Combine(root,"FvHD.ini"),Encoding.Unicode.GetBytes("\uFEFF"+config),true);
            Files.Write(enginePath,exe,true);
        }
        return new Prepared{Root=root,Player=Path.Combine(active,"FvpPlay.exe"),PluginSession=plugins.Session,Description=profile.Title+" · "+width+"×"+width*9/16+" → "+scene+"×"+scene*9/16+(c.SharpText?" · 高清文字":"")+(plugins.Items.Count>0?" · "+plugins.Items.Count+" 个插件":"")};
    }
}
}
