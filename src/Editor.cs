using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Diagnostics;
using System.Windows;
using System.Windows.Media;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using System.Windows.Media.Imaging;

namespace FvpStudio {
internal static partial class Desktop {
    static Story story;
    static Page active;
    static string storyPath,storySaved;
    static int page;
    static bool syncing,dragging,invalid;
    static string stageError;
    static Point origin;
    static int dragX,dragY;
    static DispatcherTimer redraw,animation;
    static Stopwatch playing=new Stopwatch();
    static readonly int[] Sizes={14,16,17};
    static string StoryDir{get{return String.IsNullOrWhiteSpace(storyPath)?AppDomain.CurrentDomain.BaseDirectory:Path.GetDirectoryName(storyPath);}}
    static int FromBox(string name,string label){
        int number;Binary.Check(int.TryParse(Box(name).Text.Trim(),out number),label+"需要整数。");return number;
    }
    static string ProjectName(){
        return String.IsNullOrEmpty(storyPath)?"未保存工程":Path.GetFileName(storyPath);
    }
    static string NamePage(Page p,int i){
        string snippet=(String.IsNullOrWhiteSpace(p.Speaker)?"":p.Speaker+"  ·  ")+p.Dialogue;
        return (i+1).ToString("D2")+"    "+(snippet==""?"空场景":snippet.Replace("\r","").Replace("\n"," ").Substring(0,Math.Min(24,snippet.Replace("\r","").Length)));
    }
    static void SceneChoices(){
        syncing=true;
        List("SceneList").ItemsSource=story.Pages.Select((p,i)=>NamePage(p,i)).ToList();List("SceneList").SelectedIndex=page;
        Get<Button>("DropPage").IsEnabled=story.Pages.Count>1;Get<Button>("UpPage").IsEnabled=page>0;
        Get<Button>("DownPage").IsEnabled=page+1<story.Pages.Count;syncing=false;
    }
    static void Edit(Story s,string path){
        story=s;storyPath=path;storySaved=s.Serialize();
        SelectPage(0);
    }
    static void SelectPage(int n){
        animation.Stop();redraw.Stop();playing.Reset();invalid=false;
        page=n;active=story.Pages[n];SceneChoices();syncing=true;
        Box("Speaker").Text=active.Speaker;Box("Dialogue").Text=active.Dialogue;
        Box("PosX").Text=active.X.ToString();Box("PosY").Text=active.Y.ToString();
        Box("ActorH").Text=active.Height.ToString();Box("FromX").Text=active.FromX.ToString();
        Box("FromY").Text=active.FromY.ToString();Box("Time").Text=active.Duration.ToString();
        Box("StoryTitle").Text=story.Title;Box("StorySize").Text=story.Size.ToString();
        List("StoryMode").SelectedIndex=Array.IndexOf(Sizes,story.Mode);
        List("Light").SelectedIndex=active.Light;List("StoryFont").Text=story.Font;
        syncing=false;RefreshStage();
    }
    static bool Dirty(){return invalid||story.Serialize()!=storySaved;}
    static bool CanDiscardStory(){return !Dirty()||Confirm("当前场景工程尚未保存。确定放弃这些改动？");}
    static void SetStageNote(string message,bool warning=false){
        var t=Label("StageStatus");t.Text=message;t.ToolTip=message;t.Foreground=ArtBrush(warning?"#A0492A":"#526B80");
    }
    static void StageTitle(){
        Label("StoryPath").Text=(Dirty()?"●  ":"")+ProjectName();Label("StoryPath").ToolTip=storyPath;
        Label("TextCount").Text=Box("Dialogue").Text.Length+" 字";
    }
    static void CapturePage(){
        if(syncing||active==null)return;
        invalid=true;active.Speaker=Box("Speaker").Text;active.Dialogue=Box("Dialogue").Text;
        story.Title=Box("StoryTitle").Text;story.Font=List("StoryFont").Text;
        active.X=FromBox("PosX","横坐标");active.Y=FromBox("PosY","纵坐标");active.Height=FromBox("ActorH","前景高度");
        active.FromX=FromBox("FromX","横向偏移");active.FromY=FromBox("FromY","纵向偏移");active.Duration=FromBox("Time","时长");
        active.Light=List("Light").SelectedIndex;story.Mode=Sizes[List("StoryMode").SelectedIndex];
        story.Size=FromBox("StorySize","字号");
        story.Check();invalid=false;
    }
    static void OnChange(object sender,EventArgs e){
        if(syncing||active==null)return;
        animation.Stop();playing.Reset();
        try{CapturePage();}catch(Exception ex){SetStageNote(ex.Message,true);}
        StageTitle();redraw.Stop();redraw.Start();
    }
    static void Position(double t){
        Image img=Get<Image>("Layer1");
        double x=active.X-img.Width/2+active.FromX*(1-t),y=active.Y-img.Height/2+active.FromY*(1-t);
        Canvas.SetLeft(img,x);Canvas.SetTop(img,y);
        var outline=Get<System.Windows.Shapes.Rectangle>("SelectionBox");
        Canvas.SetLeft(outline,x);Canvas.SetTop(outline,y);
        outline.Width=img.Width;outline.Height=img.Height;
        outline.Visibility=dragging?Visibility.Visible:Visibility.Collapsed;
    }
    static void RefreshStage(){
        if(active==null||section!=1)return;
        redraw.Stop();animation.Stop();playing.Reset();stageError=null;
        try{
            CapturePage();
            List("Light").IsEnabled=String.IsNullOrEmpty(active.Back);
            Label("BackName").Text=String.IsNullOrEmpty(active.Back)?"海岸背景":Path.GetFileName(active.Back);Label("BackName").ToolTip=active.Back;
            Label("ActorName").Text=active.Actor=="-"?"无前景":String.IsNullOrEmpty(active.Actor)?"纸飞机":Path.GetFileName(active.Actor);
            Label("ActorName").ToolTip=active.Actor;Get<Button>("ClearActor").Content=active.Actor=="-"?"恢复":"隐藏";
            string folder=StoryDir;
            var bg=Art.Layer(story,active,folder,0,1);
            var actor=Art.Layer(story,active,folder,1,1);
            var text=Art.Layer(story,active,folder,2,1);
            Get<Image>("Layer0").Source=bg;Get<Image>("Layer2").Source=text;
            Image fg=Get<Image>("Layer1");fg.Source=actor;fg.Width=actor.PixelWidth;fg.Height=actor.PixelHeight;
            fg.Visibility=active.Actor=="-"?Visibility.Hidden:Visibility.Visible;
            Position(1);
            SetStageNote((page+1)+" / "+story.Pages.Count+"    ·    "+Profile.Width(story.Mode)+" × "+Profile.Height(story.Mode)+"    ·    拖动前景调整位置");
            SceneChoices();
        }catch(Exception ex){stageError=ex.Message;SetStageNote(stageError,true);}
        StageTitle();
    }
    static void ChangePage(int op){
        CapturePage();
        int n=page;
        if(op==0){
            if(story.Pages.Count==1||!Confirm("删除当前场景？素材文件会保留。"))return;
            story.Pages.RemoveAt(n);n=Math.Min(n,story.Pages.Count-1);
        }else if(op==2||op==3){
            Binary.Check(story.Pages.Count<600,"最多支持 600 个场景。");
            var p=active.Clone();
            if(op==2){p.Dialogue="";p.Speaker="";p.FromX=0;p.FromY=0;p.Duration=0;}
            story.Pages.Insert(++n,p);
        }else{
            n+=op;if(n<0||n>=story.Pages.Count)return;
            story.Pages.RemoveAt(page);story.Pages.Insert(n,active);
        }
        SelectPage(n);
    }
    static void PickLayer(bool back){
        var path=Browse(back?"选择背景":"选择前景或透明立绘",Images,StoryDir);
        if(path!=null)UseLayer(path,back);
    }
    static string Portable(string dir,string path){
        if(String.IsNullOrEmpty(path)||path=="-")return path;
        string full=Files.Full(path);
        return Files.Within(full,dir)?full.Substring(Files.Full(dir).Length+1):full;
    }
    static void UseLayer(string path,bool back){
        HImage.Load(path);
        string file=Portable(StoryDir,path);
        if(back)active.Back=file;
        else{active.Actor=file;if(active.Height<550)active.Height=830;syncing=true;Box("ActorH").Text=active.Height.ToString();syncing=false;}
        Go(1);
    }
    static void OpenStory(){
        var path=Browse("打开工程","FVP 场景工程|*.fvpstory|JSON|*.json",StoryDir);
        if(path==null||!CanDiscardStory())return;
        Binary.Check(new FileInfo(path).Length<=4194304,"工程文件太大。");
        Edit(Story.Parse(File.ReadAllText(path)),path);Note("已打开 "+path);
    }
    static void SaveStory(bool saveAs){
        CapturePage();
        var path=!saveAs&&!String.IsNullOrEmpty(storyPath)?storyPath:Dest("保存场景工程","FVP 场景工程|*.fvpstory","Story.fvpstory",StoryDir,true);
        if(path==null)return;
        var copy=Story.Parse(story.Serialize());string dir=Path.GetDirectoryName(path);
        foreach(var p in copy.Pages){
            if(p.Back!="")p.Back=Portable(dir,Art.Resolve(StoryDir,p.Back));
            if(p.Actor!=""&&p.Actor!="-")p.Actor=Portable(dir,Art.Resolve(StoryDir,p.Actor));
        }
        copy.Save(path,true);storyPath=path;story=copy;storySaved=story.Serialize();SelectPage(page);
        Note("已保存工程  "+path);
    }
    static void PreviewPng(){
        CapturePage();string output=Dest("导出当前画面","PNG 图像|*.png","Scene-"+(page+1).ToString("D3")+".png",StoryDir);
        if(output==null)return;
        var s=Story.Parse(story.Serialize());var p=s.Pages[page];var folder=StoryDir;
        Work("绘制预览图",()=>{HImage.Png(Art.Preview(s,p,folder,Profile.Width(s.Mode)/1920.0),output);return output;},path=>Note("已保存画面  "+path));
    }
    static void ExportStory(bool play){
        CapturePage();string game=SourceDir();string baseDir=Home();
        if(play)Binary.Check(game!=null,"请先在启动页选择本机原版引擎。");
        var s=Story.Parse(story.Serialize());string folder=StoryDir;
        string output=play?Path.Combine(baseDir,"Exports","Story-"+DateTime.Now.ToString("yyyyMMdd-HHmmss-fff")):Folder("选择一个新的空目录。将写入 Story.hcb、Story.fvas 和 art 素材。",folder,true);
        if(output==null)return;
        bool trace=Is("Trace"),full=Is("Full");
        Work("开始编译工程",()=>{
            Hcb abi=game==null?null:Hcb.Open(Profile.Find(game).SelectScript(game,false));
            string hcb=StoryCompiler.Export(s,folder,output,abi,msg=>Note(msg));
            if(!play)return (Prepared)null;
            return Workspace.Prepare(new Launch{Game=game,Home=baseDir,Assets=output,Script=hcb,Scene=s.Mode,
                Fullscreen=full,Trace=trace,CustomOnly=true,Slot="preview"},msg=>Note(msg));
        },result=>{
            if(play)Ready(result,true);
            else{Note("已导出原生 HCB、FVAS 和独立图层  "+output);OpenFolder(output);}
        });
    }
    static void InitStory(){
        redraw=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(210)};
        redraw.Tick+=(s,e)=>{redraw.Stop();RefreshStage();};
        animation=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(16)};
        animation.Tick+=(s,e)=>{
            double t=Math.Min(1,playing.Elapsed.TotalMilliseconds/Math.Max(1,active.Duration));
            Position(t);
            if(t>=1){playing.Reset();animation.Stop();SetStageNote("入场结束    ·    "+active.Duration+" ms");}
        };
        foreach(string id in new[]{"Speaker","Dialogue","PosX","PosY","ActorH","FromX","FromY","Time","StoryTitle","StorySize"})
            Box(id).TextChanged+=OnChange;
        List("StoryMode").SelectionChanged+=OnChange;List("Light").SelectionChanged+=OnChange;
        List("StoryFont").AddHandler(System.Windows.Controls.Primitives.TextBoxBase.TextChangedEvent,new TextChangedEventHandler(OnChange));
        List("SceneList").SelectionChanged+=(s,e)=>{
            int n=List("SceneList").SelectedIndex;if(n<0||n==page||syncing)return;
            try{CapturePage();SelectPage(n);}catch(Exception ex){SceneChoices();Error(ex);}
        };
        var img=Get<Image>("Layer1");var stage=Get<Canvas>("Stage");
        img.MouseLeftButtonDown+=(s,e)=>{
            if(invalid||busy)return;
            animation.Stop();redraw.Stop();origin=e.GetPosition(stage);dragX=active.X;dragY=active.Y;
            dragging=img.CaptureMouse();Position(1);e.Handled=true;
        };
        img.MouseMove+=(s,e)=>{
            if(!dragging||e.LeftButton!=MouseButtonState.Pressed)return;
            var p=e.GetPosition(stage);int x=(int)Math.Round(dragX+p.X-origin.X),y=(int)Math.Round(dragY+p.Y-origin.Y);
            active.X=Math.Max(0,Math.Min(1920,x));active.Y=Math.Max(0,Math.Min(1080,y));
            syncing=true;Box("PosX").Text=active.X.ToString();Box("PosY").Text=active.Y.ToString();syncing=false;
            Position(1);SetStageNote("X "+active.X+"    Y "+active.Y);StageTitle();
        };
        img.MouseLeftButtonUp+=(s,e)=>{if(dragging)img.ReleaseMouseCapture();};
        img.LostMouseCapture+=(s,e)=>{dragging=false;Position(1);};
        Click("NewStory",()=>{if(CanDiscardStory())Edit(new Story{Title="新故事",Pages={new Page{Actor="-"}}},null);});
        Click("DemoStory",()=>{if(CanDiscardStory())Edit(Story.Demo(),null);});
        Click("OpenStory",OpenStory);Click("SaveStory",()=>SaveStory(false));Click("AsStory",()=>SaveStory(true));
        Click("AddPage",()=>ChangePage(2));Click("ClonePage",()=>ChangePage(3));Click("DropPage",()=>ChangePage(0));
        Click("UpPage",()=>ChangePage(-1));Click("DownPage",()=>ChangePage(1));
        Click("PickBackground",()=>PickLayer(true));Click("PickActor",()=>PickLayer(false));
        Click("ClearBackground",()=>{active.Back="";RefreshStage();});
        Click("ClearActor",()=>{active.Actor=active.Actor=="-"?"":"-";RefreshStage();});
        Click("PreviewMotion",()=>{
            RefreshStage();Binary.Check(stageError==null,stageError);
            if(active.Actor=="-"||active.Duration==0||(active.FromX==0&&active.FromY==0)){SetStageNote("请设置前景、起点偏移和非零时长。",true);return;}
            Position(0);playing.Restart();animation.Start();SetStageNote("播放中    ·    "+active.Duration+" ms");
        });
        Click("StoryPng",PreviewPng);Click("ExportStory",()=>ExportStory(false));Click("PlayStory",()=>ExportStory(true));
        Edit(Story.Demo(),null);
    }
}
}
