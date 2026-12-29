using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Linq;
using System.Collections.Generic;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using System.Web.Script.Serialization;

namespace FvpStudio {
internal sealed class GamePrefs {
    public string Name {get;set;}
    public Launch Run=new Launch();
    public int Source=0;
    public string LastRoot="";
    public string LastSignature="";
    internal static GamePrefs New(string path,bool cn){
        var p=Profile.Find(path);p.Engine(path);
        return new GamePrefs{Name=p.Title,Run=new Launch{Game=Files.Full(path)},Source=cn&&File.Exists(Path.Combine(path,p.Chinese))?1:0};
    }
}
internal sealed class Preferences {
    public List<GamePrefs> Games=new List<GamePrefs>();
    public int Index=0;
    public string Home="",Recent="";
    internal static string FileName{get{return Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Studio.local.json");}}
    internal static Preferences Read(){
        if(!File.Exists(FileName))return new Preferences();
        var cfg=new JavaScriptSerializer().Deserialize<Preferences>(File.ReadAllText(FileName));
        Binary.Check(cfg!=null&&cfg.Games!=null&&cfg.Games.All(x=>x!=null&&x.Run!=null&&!string.IsNullOrWhiteSpace(x.Run.Game)),"本机配置无效。请检查 Studio.local.json。");
        return cfg;
    }
    internal void Save(){
        Files.Text(FileName,new JavaScriptSerializer().Serialize(this),true);
    }
}
internal sealed class LogInfo {
    internal string HD="尚无文字绘制记录",Plugins="尚无插件启动记录";
    internal string Logic="—",Scene="—",Buffer="—",Display="—",Source="等待场景取样记录",Detail="";
    internal static string Dims(string value){return value.Replace("x"," × ");}
    internal static LogInfo Read(string path){
        var info=new LogInfo();
        var lines=new List<string>();
        using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
        using(var r=new StreamReader(f,Encoding.UTF8,true)){
            Binary.Check(f.Length<8388608,"日志过大，请选择引擎生成的 render.log。");
            string s;var summary=new Regex(@"logic=(\d+x\d+) scene=(\d+x\d+)");
            var frame=new Regex(@"display=(\d+x\d+).*buffer=(\d+x\d+)");
            var sample=new Regex(@"^Draw RT=(\d+x\d+) vp=\d+x\d+ tex=(?:4096x(?:2048|4096)|2048x2048) src=(\d+)\.\d+x(\d+)\.");
            var copies=new Regex(@"^Copy (\d+x\d+) \[0,0 (\d+),(\d+)\]");
            string priorSurface="",priorRegion="";
            var samples=new List<KeyValuePair<string,string>>();
            while((s=r.ReadLine())!=null&&lines.Count<20000){
                lines.Add(s);Match m;
                if((m=summary.Match(s)).Success){info.Logic=Dims(m.Groups[1].Value);info.Scene=Dims(m.Groups[2].Value);}
                else if((m=frame.Match(s)).Success){info.Display=Dims(m.Groups[1].Value);info.Buffer=Dims(m.Groups[2].Value);}
                else if((m=sample.Match(s)).Success)samples.Add(new KeyValuePair<string,string>(Dims(m.Groups[1].Value),m.Groups[2].Value+" × "+m.Groups[3].Value));
                else if((m=copies.Match(s)).Success){
                    string surface=m.Groups[1].Value,region=m.Groups[2].Value+" × "+m.Groups[3].Value;
                    if((priorSurface=="4096x4096"||priorSurface=="4096x2048"||priorSurface=="2048x2048")&&priorRegion==info.Scene&&region==Dims(surface))
                        samples.Add(new KeyValuePair<string,string>(region,priorRegion));
                    priorSurface=surface;priorRegion=region;
                }else priorSurface="";
            }
            var hit=samples.LastOrDefault(x=>x.Key==info.Buffer);
            if(hit.Value!=null)info.Source="末次取样区域  "+hit.Value;
            if(info.Logic=="—")throw new InvalidDataException("未找到 FVP Studio 绘制日志头。");
            info.HD=lines.Any(v=>v.StartsWith("FVP Studio")&&v.EndsWith(" text=1"))?"高清文字已启用，等待动态字形":"高清文字已关闭";
            string stats=lines.LastOrDefault(v=>v.StartsWith("TextHD glyphs="));
            if(stats!=null){
                var counts=Regex.Match(stats,@"glyphs=(\d+) ruby=(\d+) detail=\d+ binds=(\d+) uploads=(\d+) fallback=(\d+)");
                if(counts.Success)info.HD=(counts.Groups[3].Value=="0"?"高清文字尚未绑定":"高清文字 2× 已绑定")+"    ·    字形 "+counts.Groups[1].Value+
                    "    ·    注音 "+counts.Groups[2].Value+"    ·    贴图更新 "+counts.Groups[4].Value+"    ·    回退 "+counts.Groups[5].Value;
            }
            var plugins=lines.Where(v=>v.StartsWith("Plugin ")&&!v.EndsWith("Host finished")).Select(v=>v.Substring(7)).Take(20).ToArray();
            info.Plugins=plugins.Length==0?"本次没有插件记录":"插件    "+String.Join("    ·    ",plugins);
            info.Detail=String.Join(Environment.NewLine,lines.Count<400?lines:lines.Take(8).Concat(new[]{"…"}).Concat(lines.Skip(lines.Count-385)));
        }
        return info;
    }
}
internal static partial class Desktop {
    static Preferences prefs;
    static GamePrefs current;
    static bool filling,preferencesOk=true;
    static string lastLog="",latestComparison="";
    static DateTime stamp;
    static DispatcherTimer monitor;
    const string HcbFiles="FVP 脚本|*.hcb;*.chb;*.original|所有文件|*.*";
    const string Images="图片和 NVSG|*.png;*.jpg;*.jpeg;*.bmp;*.hzc;*.nvsg|所有文件（包括无扩展名资源）|*.*";
    static readonly int[] AllCp={0,932,936,65001};
    static string Home(){
        string folder=Box("DataHome").Text.Trim();
        return new Launch{Home=folder}.DefaultHome();
    }
    static string SourceDir(){return current==null?null:current.Run.Game;}
    static int ModeSetting(){return Is("Size14")?14:Is("Size16")?16:17;}
    static string Signature(Launch c){return String.Join("|",new[]{c.Game,c.Script,c.Assets,c.DefaultHome(),c.Slot,c.Plugin,c.CustomOnly.ToString()});}
    static void InitPlayer(){
        try{prefs=Preferences.Read();}catch(Exception ex){prefs=new Preferences();preferencesOk=false;Note(ex.Message,true);}
        filling=true;Box("DataHome").Text=String.IsNullOrWhiteSpace(prefs.Home)?new Launch().DefaultHome():prefs.Home;
        List("GameList").ItemsSource=prefs.Games;List("GameFont").SelectedIndex=0;filling=false;
        List("GameList").SelectionChanged+=(s,e)=>{if(!filling)Guard(()=>Choose(List("GameList").SelectedIndex));};
        List("ScriptMode").SelectionChanged+=(s,e)=>{if(!filling){Check("CustomOnly",false);GuessSource();}};
        Click("BrowseGame",()=>{
            var path=Folder("选择包含原版 FVP HD 引擎的游戏目录",SourceDir());
            if(path==null)return;
            int index=prefs.Games.FindIndex(p=>String.Equals(p.Run.Game,Files.Full(path),StringComparison.OrdinalIgnoreCase));
            if(index<0){
                var item=GamePrefs.New(path,true);
                prefs.Games.Add(item);index=prefs.Games.Count-1;
                filling=true;List("GameList").Items.Refresh();filling=false;
            }
            Choose(index);SaveProfile(false);Note("已添加 "+current.Name);
        });
        Click("ForgetGame",()=>{
            if(current==null)return;
            prefs.Games.Remove(current);current=null;filling=true;List("GameList").Items.Refresh();filling=false;
            Choose(0);SaveProfile(false);Note("已移出列表，原文件及存档均保留。");
        });
        Click("PickHcb",()=>{
            string path=Browse("选择 HCB 或 CHB 剧本",HcbFiles,SourceDir());
            if(path!=null)UseScript(path,0,File.Exists(Path.Combine(Path.GetDirectoryName(path),"studio-story.txt")));
        });
        Click("PickAssets",()=>{var path=Folder("选择素材目录",SourceDir());if(path!=null)Box("GameAssets").Text=path;});
        Click("PickHome",()=>{var path=Folder("选择独立工作区的根目录",Home(),true);if(path!=null)Box("DataHome").Text=path;});
        Click("PickPlugin",()=>{var path=Browse("选择扩展配置","Studio 扩展|*.fvpmod;*.json");if(path!=null){Box("PluginPath").Text=path;Check("External",true);CheckPlan(false);}});
        Click("PluginCheck",()=>CheckPlan(false));
        Click("SampleText",()=>{
            if(!CheckPlan(true))return;
            SaveProfile(false);Launch c=current.Run;
            Work("正在准备独立文字试读",()=>TextSample.Prepare(c,msg=>Note(msg)),result=>{
                Ready(result,true);Go(4);
                Note("试读约 7 秒，结束后请查看文字和插件记录。");
            });
        });
        foreach(string box in new[]{"External","WindowFix","EarlyDpi"})Get<CheckBox>(box).Click+=(s,e)=>Label("PluginStatus").Text="设置已更改，启动时会重新校验。";
        Click("SaveOptions",()=>SaveProfile(true));Click("Prepare",()=>Play(false));Click("Launch",()=>Play(true));
        Click("BrowseSlot",()=>{
            SaveProfile(false);
            Binary.Check(current!=null&&current.LastSignature==Signature(current.Run),"请先为当前脚本和分组生成副本。");
            OpenFolder(Path.Combine(current.LastRoot,"save"));
        });
        Click("OpenRoot",()=>OpenFolder(Path.GetDirectoryName(lastLog)));
        Click("ViewProof",()=>{
            Binary.Check(File.Exists(latestComparison),"请勾选高清文字后重新试读。");
            var image=HImage.Load(latestComparison);
            var picture=new Image{Source=image,Stretch=Stretch.None,SnapsToDevicePixels=true,HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Center};
            var scroll=new ScrollViewer{Content=picture,HorizontalScrollBarVisibility=ScrollBarVisibility.Auto,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
            var dpi=PresentationSource.FromVisual(main).CompositionTarget.TransformToDevice;
            picture.LayoutTransform=new ScaleTransform(1.0/dpi.M11,1.0/dpi.M22);
            RenderOptions.SetBitmapScalingMode(picture,BitmapScalingMode.NearestNeighbor);
            var dialog=new Window{Owner=main,WindowStartupLocation=WindowStartupLocation.CenterOwner,UseLayoutRounding=true,
                Title="FVP Studio    ·    字形对比    ·    100%",Background=ArtBrush("#F3F6FA"),
                Width=Math.Min(SystemParameters.WorkArea.Width*.94,image.PixelWidth/dpi.M11+24),
                Height=Math.Min(SystemParameters.WorkArea.Height*.92,image.PixelHeight/dpi.M22+64),Content=scroll};
            dialog.KeyDown+=(s,e)=>{if(e.Key==System.Windows.Input.Key.Escape)dialog.Close();};
            dialog.ShowDialog();
        });
        Click("OpenRender",()=>{
            string p=Browse("读取 FVP Studio 的绘制记录","绘制日志|render.log;*.log",Home());
            if(p!=null){lastLog=p;ReadLog(true);}
        });
        Click("ReadRender",()=>ReadLog(true));
        monitor=new DispatcherTimer{Interval=TimeSpan.FromSeconds(2.2)};
        monitor.Tick+=(s,e)=>{if(section==4&&!busy&&File.Exists(lastLog)&&File.GetLastWriteTimeUtc(lastLog)!=stamp)ReadLog(false);};
        monitor.Start();
        Choose(prefs.Index);
        if(!String.IsNullOrWhiteSpace(prefs.Recent))lastLog=Path.Combine(prefs.Recent,"render.log");
        if(preferencesOk)Note(current==null?"请添加游戏目录，或直接打开场景编辑体验原创示例。":"已载入 "+prefs.Games.Count+" 个本机游戏配置。");
    }
    static void SetRecent(string root){
        lastLog=Path.Combine(root,"render.log");prefs.Recent=root;stamp=DateTime.MinValue;
        if(preferencesOk)try{prefs.Save();}catch(Exception ex){Note(ex.Message,true);}
    }
    static void ReadLog(bool notify){
        Get<Button>("ViewProof").Visibility=File.Exists(latestComparison)&&String.Equals(Path.GetDirectoryName(latestComparison),Path.GetDirectoryName(lastLog),StringComparison.OrdinalIgnoreCase)?Visibility.Visible:Visibility.Collapsed;
        Label("Recent").Text=String.IsNullOrWhiteSpace(lastLog)?"尚无运行记录":Path.GetDirectoryName(lastLog);
        Label("Recent").ToolTip=lastLog;
        try{
            var info=File.Exists(lastLog)?LogInfo.Read(lastLog):new LogInfo();
            Label("LogLogic").Text=info.Logic;Label("LogScene").Text=info.Scene;Label("LogBuffer").Text=info.Buffer;
            Label("LogDisplay").Text="显示模式  "+info.Display;Label("LogSource").Text=info.Source;
            Label("TextResult").Text=info.HD;Label("PluginResult").Text=info.Plugins;
            Box("RenderLog").Text=info.Detail==""?"尚无绘制数据。请先启动游戏，或手动选择 render.log。":info.Detail;
            Box("RenderLog").ScrollToEnd();stamp=File.GetLastWriteTimeUtc(String.IsNullOrEmpty(lastLog)?Preferences.FileName:lastLog);
            if(notify)Note(info.Detail==""?"没有找到绘制数据。":"已刷新运行记录。");
        }catch(Exception ex){if(notify)Error(ex);else Note(ex.Message,true);}
    }
    static void Choose(int i){
        if(current!=null)Capture();
        filling=true;
        if(i<0||i>=prefs.Games.Count)i=prefs.Games.Count==0?-1:0;
        prefs.Index=i;
        current=i<0?null:prefs.Games[i];List("GameList").SelectedIndex=i;
        Launch c=current==null?new Launch():current.Run;
        Label("TopLabel").Text=current==null?"未选择引擎":current.Name;
        Label("GameFolder").Text=current==null?"添加包含受支持原版 EXE 的游戏目录。":c.Game;
        Label("GameFolder").ToolTip=c.Game;
        foreach(string name in new[]{"ForgetGame","Prepare","Launch","BrowseSlot","SaveOptions","PickHcb","SampleText"})Get<Button>(name).IsEnabled=current!=null;
        List("ScriptMode").SelectedIndex=current==null?0:current.Source;
        List("GameCp").SelectedIndex=Math.Max(0,Array.IndexOf(AllCp,c.CodePage));
        List("GameFont").Text=String.IsNullOrWhiteSpace(c.Font)?"自动选择":c.Font;
        Box("GameScript").Text=c.Script??"";Box("GameAssets").Text=c.Assets??"";Box("PluginPath").Text=c.Plugin??"";
        Check("Size"+(c.Scene==14||c.Scene==16?c.Scene:17),true);
        Check("Full",c.Fullscreen);Check("Trace",c.Trace);Check("LooseNames",c.Loose);Check("AllowCopy",c.AllowCopy);
        Check("CustomOnly",c.CustomOnly);Check("Sharp",c.SharpText);
        Check("WindowFix",c.WindowFix);Check("EarlyDpi",c.EarlyDpi);Check("External",c.External);
        Label("PluginStatus").Text="支持 FvpPlugin ABI 1 普通 x86 插件。请通过 Studio 启动。回跳需要独立宿主。";
        Box("Slot").Text=c.Slot;filling=false;
        GuessSource();
    }
    static void GuessSource(){
        if(filling)return;
        int mode=List("ScriptMode").SelectedIndex;
        Label("ScriptInfo").Text="启动时校验脚本与引擎。";
        if(current==null)return;
        try{
            string source=current.Run.Game;
            string file=mode==2?current.Run.Script:Profile.Find(source).SelectScript(source,mode==1);
            Box("GameScript").Text=file??"";Box("GameScript").ToolTip=file;
            if(!File.Exists(file)){Label("ScriptInfo").Text="请选择要运行的脚本。";return;}
            using(var f=File.OpenRead(file))using(var b=new BinaryReader(f)){
                int pos=b.ReadInt32();Binary.Check(pos>4&&pos+10L<f.Length,"脚本头无效。");f.Position=pos+8;
                int value=f.ReadByte();int w=Profile.Width(value);
                Label("ScriptInfo").Text=String.Format("0x{0:X2}    ·    {1} × {2}    ·    {3}",value,w,w*9/16,Path.GetFileName(file));
                Label("SizeHint").Text=value==14?"保留 1080p 逻辑坐标与点击区域。显示尺寸随屏幕适配。":"此剧本自带 "+w+" × "+w*9/16+" 坐标。运行使用剧本原生尺寸。";
                foreach(var id in new[]{"Size14","Size16","Size17"})Get<RadioButton>(id).IsEnabled=value==14;
            }
        }catch(Exception ex){Box("GameScript").Text="";Label("ScriptInfo").Text=ex.Message;}
    }
    static void UseScript(string path,int cp,bool authored){
        Binary.Check(current!=null,"请先添加游戏目录。");
        current.Run.Script=path;List("ScriptMode").SelectedIndex=2;
        GuessSource();Check("CustomOnly",authored);List("GameCp").SelectedIndex=Math.Max(0,Array.IndexOf(AllCp,cp));
        if(authored)Box("GameAssets").Text="";
    }
    static void Capture(){
        prefs.Home=Box("DataHome").Text.Trim();
        if(current==null)return;
        int source=List("ScriptMode").SelectedIndex;
        var c=new Launch{Game=current.Run.Game,Script=Box("GameScript").Text.Trim(),Assets=Box("GameAssets").Text.Trim(),
            Slot=Box("Slot").Text.Trim(),Home=prefs.Home,Font=List("GameFont").Text.Trim(),CodePage=AllCp[Math.Max(0,List("GameCp").SelectedIndex)],
            Scene=ModeSetting(),Trace=Is("Trace"),Fullscreen=Is("Full"),SharpText=Is("Sharp"),Loose=Is("LooseNames"),AllowCopy=Is("AllowCopy"),
            CustomOnly=Is("CustomOnly"),Plugin=Box("PluginPath").Text.Trim(),WindowFix=Is("WindowFix"),EarlyDpi=Is("EarlyDpi"),
            External=Is("External"),TrustedPlugins=current.Run.TrustedPlugins};
        if(c.Font=="自动选择")c.Font="";
        current.Run=c;current.Source=source;
    }
    static void SaveProfile(bool notify){
        Capture();
        if(!preferencesOk){
            if(!notify||!Confirm("原配置文件无法读取。确定将当前设置写入新的配置并保留原文件备份？"))return;
            File.Copy(Preferences.FileName,Preferences.FileName+"."+Guid.NewGuid().ToString("N")+".bak");
            preferencesOk=true;
        }
        prefs.Save();if(notify)Note("已保存本机启动配置。");
    }
    static bool CheckPlan(bool launch){
        Binary.Check(current!=null,"请先选择游戏。");
        Capture();Launch c=current.Run;
        Binary.Check(!c.External||!String.IsNullOrWhiteSpace(c.Plugin),"已勾选外部插件，请选择插件清单或取消勾选。");
        Label("PluginStatus").Text="检查插件清单和文件…";
        var plan=PluginPlan.Read(c,Profile.Find(c.Game));
        Label("PluginStatus").Text=plan.Items.Count==0?"未启用插件。":"校验通过    "+plan.Summary;
        if(!launch){Note(Label("PluginStatus").Text);return true;}
        if(plan.ExternalKey!=""&&plan.ExternalKey!=c.TrustedPlugins){
            var list=String.Join(Environment.NewLine,plan.Items.Where(x=>!x.Builtin).Select(x=>x.Id+"  "+x.Version+"\n"+x.PathName+"\nSHA-256  "+x.Digest));
            if(!Confirm("以下插件会在游戏进程中执行本机代码，具有当前用户的权限。文件校验只能确认与清单一致。请确认你信任其来源。\n\n"+list+"\n\n允许本作使用这些版本？"))return false;
        }
        c.TrustedPlugins=plan.ExternalKey;return true;
    }
    static void Play(bool start){
        if(!CheckPlan(true))return;
        SaveProfile(false);
        Binary.Check(current!=null,"请先添加游戏目录。");
        Launch c=current.Run;
        Binary.Check(!String.IsNullOrWhiteSpace(c.Script)&&File.Exists(c.Script),"请先选择脚本文件。");
        Work("正在验证 "+current.Name,()=>Workspace.Prepare(c,msg=>Note(msg)),result=>{
            current.LastRoot=result.Root;current.LastSignature=Signature(c);
            Ready(result,start);
        });
    }
    static void Ready(Prepared result,bool start){
        SetRecent(result.Root);Note(result.Description+"    "+result.Root);
        if(start){
            TextComparison comparison=null;
            latestComparison="";
            if(result.CompareText){
                try{comparison=new TextComparison();}catch(Exception ex){Note("对比图准备失败  "+ex.Message,true);}
            }
            Process p;
            try{p=result.Start(comparison);}catch{if(comparison!=null)comparison.Dispose();throw;}
            Note("已启动  "+result.Description+"。可在运行记录中核对实际尺寸。");
            p.Exited+=(s,e)=>{
                if(main.Dispatcher.HasShutdownStarted){if(comparison!=null)comparison.Dispose();p.Dispose();return;}
                main.Dispatcher.BeginInvoke(new Action(()=>{
                    string proof=null;
                    if(comparison!=null){
                        try{proof=comparison.Save(result.Root);}
                        catch(Exception ex){Note("生成字形对比图失败  "+ex.Message,true);}
                        finally{comparison.Dispose();}
                    }
                    if(proof!=null)latestComparison=proof;
                    if(lastLog==Path.Combine(result.Root,"render.log"))ReadLog(false);
                    if(proof!=null)Note("试读已结束。点击“查看字形对比”查看原始与高清文字层。  "+proof);
                    else if(result.CompareText)Note("试读已退出，未取得完整文字层。请检查运行记录。",true);
                    else Note("引擎已退出。独立存档保留在副本的 save 目录。");
                    p.Dispose();
                }));
            };
            p.EnableRaisingEvents=true;
        }else{Go(4);Note("副本已生成。可选择“打开副本目录”查看文件。");}
    }
}
}
