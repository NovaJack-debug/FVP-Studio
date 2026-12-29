using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Collections.Generic;
using System.Web.Script.Serialization;

namespace FvpStudio {
internal sealed class PluginManifest {
    public string id {get;set;}
    public string version {get;set;}
    public string @interface {get;set;}
    public int abi_version {get;set;}
    public string arch {get;set;}
    public string[] games {get;set;}
    public string sha256 {get;set;}
}
internal sealed class ModReference {
    public string manifest {get;set;}
    public bool enabled {get;set;}
    public ModReference(){enabled=true;}
}
internal sealed class ModFile {
    public int format {get;set;}
    public ModReference[] plugins {get;set;}
}
internal sealed class Extension {
    internal string Id,Digest,PathName,Version;
    internal bool Builtin;
    internal byte[] GetBytes(){
        string file=Id+".plugin.dll";byte[] bytes;
        if(Builtin)bytes=Files.Resource(file);
        else{
            var info=new FileInfo(PathName);
            Binary.Check(info.Exists&&info.Length>=128&&info.Length<=32*1024*1024&&(info.Attributes&FileAttributes.ReparsePoint)==0,Id+" 需要 32 MiB 内的常规 DLL。");
            bytes=File.ReadAllBytes(PathName);
        }
        Binary.Check(String.Equals(Digest,Files.Hash(bytes),StringComparison.OrdinalIgnoreCase),Id+" 的 DLL 摘要与清单不符。");
        VerifyImage(bytes);
        return bytes;
    }
    static int Resolve(byte[] data,int section,int count,int rva,int length){
        Binary.Check(rva>=0&&length>0,"插件地址表无效。");
        for(int j=0;j<count;j++){
            int p=section+j*40;
            long delta=(long)rva-Binary.I32(data,p+12);
            if(delta<0||delta+length>Binary.I32(data,p+16))continue;
            long offset=Binary.I32(data,p+20)+delta;
            if(offset>=0&&offset+length<=data.Length)return (int)offset;
        }
        throw new InvalidDataException("插件导出信息损坏。");
    }
    internal static void VerifyImage(byte[] data){
        Binary.Check(data.Length>=128&&Binary.U16(data,0)==0x5a4d,"找不到 DLL 文件头。");
        int pe=Binary.I32(data,60);
        Binary.Check(pe>=64&&pe<data.Length-128&&Binary.I32(data,pe)==0x4550&&Binary.U16(data,pe+4)==0x14c&&
            (Binary.U16(data,pe+22)&0x2000)!=0&&Binary.U16(data,pe+24)==0x10b,"仅接受 32 位 Windows x86 DLL。");
        int count=Binary.U16(data,pe+6),sections=pe+24+Binary.U16(data,pe+20);
        Binary.Check(count>0&&count<=96&&sections+count*40<=data.Length,"插件节表无效。");
        int table=Resolve(data,sections,count,Binary.I32(data,pe+120),40);
        int n=Binary.I32(data,table+24);
        Binary.Check(n>0&&n<=65535,"插件缺少导出函数。");
        int names=Resolve(data,sections,count,Binary.I32(data,table+32),n*4);
        for(int j=0;j<n;j++){
            int ptr=Resolve(data,sections,count,Binary.I32(data,names+j*4),1);
            const string symbol="FvpPlugin_Init\0";
            if(ptr+symbol.Length<=data.Length&&Encoding.ASCII.GetString(data,ptr,symbol.Length)==symbol)return;
        }
        throw new InvalidDataException("插件缺少 FvpPlugin_Init 入口。");
    }
}
internal sealed class PluginPlan {
    internal List<Extension> Items=new List<Extension>();
    internal string Game,Exe;
    internal static string GameId(Profile profile){
        switch(profile.Id){
            case "hoshi":return "hoshimemo-hd";
            case "hoshi-eh":return "hoshimemo-eh-hd";
            case "astral":return "astralair-fhd";
            case "finale":return "astralair-finale-fhd";
            default:return profile.Id+"-hd";
        }
    }
    internal string Session {
        get{return Items.Count==0?"":Game+"|"+Exe+"|"+String.Join(";",Items.Select(x=>x.Id+":"+x.Digest));}
    }
    internal string ExternalKey {
        get{
            var a=Items.Where(x=>!x.Builtin).Select(x=>x.Id+":"+x.Digest).ToArray();
            return a.Length==0?"":Files.Hash(Encoding.UTF8.GetBytes(Game+"|"+String.Join(";",a)));
        }
    }
    internal string Summary{get{return Items.Count==0?"未启用插件":String.Join("、",Items.Select(x=>x.Id+" "+x.Version));}}
    static T Manifest<T>(string file) where T:class {
        var f=new FileInfo(file);
        Binary.Check(f.Exists&&f.Length>0&&f.Length<=131072&&(f.Attributes&FileAttributes.ReparsePoint)==0,
            "找不到有效的本地清单 "+f.Name);
        Binary.Check(!f.FullName.StartsWith(@"\\",StringComparison.Ordinal),"清单和扩展文件需放在本机。");
        Files.NoLink(f.DirectoryName);
        var js=new JavaScriptSerializer{MaxJsonLength=131072,RecursionLimit=8};
        var item=js.Deserialize<T>(File.ReadAllText(f.FullName,new UTF8Encoding(false,true)));
        Binary.Check(item!=null,"插件清单不能为空。");return item;
    }
    void Builtin(string id){
        var digest=Files.Hash(Files.Resource(id+".plugin.dll")).ToLowerInvariant();
        Items.Add(new Extension{Id=id,Digest=digest,Version="内置",Builtin=true});
    }
    void Add(string path){
        var m=Manifest<PluginManifest>(path);
        Binary.Check(m.@interface=="FvpPlugin"&&m.abi_version==1&&m.arch=="x86","扩展必须使用 FvpPlugin ABI 1 和 x86 架构。");
        Binary.Check(m.id!=null&&Regex.IsMatch(m.id,@"\A[A-Za-z][A-Za-z0-9_-]{0,31}\z"),"插件标识无效。");
        Files.SafeName(m.id);
        Binary.Check(!String.Equals(m.id,"Text-Jump",StringComparison.OrdinalIgnoreCase),"Text-Jump 需要专用快照服务和读写接口，请使用独立回跳宿主。");
        Binary.Check(!new[]{"HighDPI","WindowFix","Host"}.Contains(m.id,StringComparer.OrdinalIgnoreCase),"此插件名由内置组件保留。请直接使用内置开关。");
        Binary.Check(m.version!=null&&Regex.IsMatch(m.version,@"\A[A-Za-z0-9_.+-]{1,48}\z"),"插件版本字段无效。");
        Binary.Check(m.games!=null&&m.games.Contains(Game),m.id+" 的清单未声明支持 "+Game+"。");
        Binary.Check(m.sha256!=null&&Regex.IsMatch(m.sha256,@"\A[0-9a-fA-F]{64}\z"),"插件 SHA-256 格式不正确。");
        string dll=Path.Combine(Path.GetDirectoryName(path),m.id+".plugin.dll");
        var ext=new Extension{Id=m.id,Version=m.version,Digest=m.sha256.ToLowerInvariant(),PathName=dll};
        ext.GetBytes();
        Items.Add(ext);
    }
    internal static PluginPlan Read(Launch c,Profile profile){
        var p=new PluginPlan{Game=GameId(profile),Exe=profile.Exe};
        if(c.EarlyDpi)p.Builtin("HighDPI");
        if(c.WindowFix)p.Builtin("WindowFix");
        if(c.External){
            Binary.Check(!String.IsNullOrWhiteSpace(c.Plugin),"已勾选外部插件，请选择插件清单或取消勾选。");
            var file=Path.GetFullPath(c.Plugin.Trim());
            if(file.EndsWith(".fvpmod",StringComparison.OrdinalIgnoreCase)){
                var cfg=Manifest<ModFile>(file);
                Binary.Check(cfg.format==1&&cfg.plugins!=null&&cfg.plugins.Length<=64,".fvpmod 格式无效。");
                foreach(var entry in cfg.plugins){
                    Binary.Check(entry!=null&&!String.IsNullOrEmpty(entry.manifest),"插件列表缺少清单路径。");
                    if(!entry.enabled)continue;
                    Binary.Check(p.Items.Count<16,"最多启用 16 个插件。");
                    p.Add(Path.GetFullPath(Path.Combine(Path.GetDirectoryName(file),entry.manifest)));
                }
            }else p.Add(file);
        }
        p.Items=p.Items.OrderBy(x=>x.Id=="HighDPI"?0:1).ThenBy(x=>x.Id,StringComparer.OrdinalIgnoreCase).ToList();
        Binary.Check(p.Items.Count<=16&&p.Items.Select(x=>x.Id).Distinct(StringComparer.OrdinalIgnoreCase).Count()==p.Items.Count,"至多启用 16 个插件，名称不能重复。");
        return p;
    }
    internal void Stage(string root){
        if(Items.Count==0)return;
        string dir=Path.Combine(root,".studio-plugins");
        Files.NoLink(dir);Directory.CreateDirectory(dir);
        foreach(var x in Items)Files.Write(Path.Combine(dir,x.Id+".plugin.dll"),x.GetBytes(),true);
    }
}
}
