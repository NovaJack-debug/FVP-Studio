using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;

namespace FvpStudio {
internal static partial class Desktop {
    static Window main;
    static Grid host;
    static readonly List<FrameworkElement> views=new List<FrameworkElement>();
    static readonly Dictionary<string,object> names=new Dictionary<string,object>();
    static readonly string[] Layouts={"Player","Editor","Script","Library","History"};
    static readonly string[] Titles={"启动游戏","场景编辑","脚本编辑","素材管理","运行记录"};
    static readonly string[] Subtitles={
        "使用原版 FVP HD 引擎，在独立副本中运行。",
        "拖动前景调整构图，设置入场动画，再将故事编译为 HCB。",
        "编辑字符串或导出完整指令。原文件会保留。",
        "浏览 BIN、预览 NVSG 帧，在游戏格式与 PNG 之间转换。",
        "对照逻辑坐标、合成区域和游戏送往屏幕的画面尺寸。"
    };
    internal static object LoadView(string name){
        using(var s=new MemoryStream(Files.Resource(name+".xaml")))return XamlReader.Load(s);
    }
    static T Get<T>(string key) where T:class{
        object obj;
        if(!names.TryGetValue(key,out obj)){
            obj=main.FindName(key);
            foreach(var v in views)if(obj==null)obj=v.FindName(key);
            if(obj==null)throw new InvalidDataException("缺少界面控件 "+key);
            names.Add(key,obj);
        }
        return (T)obj;
    }
    static TextBox Box(string id){return Get<TextBox>(id);}
    static TextBlock Label(string id){return Get<TextBlock>(id);}
    static ComboBox List(string id){return Get<ComboBox>(id);}
    static bool Is(string id){return Get<System.Windows.Controls.Primitives.ToggleButton>(id).IsChecked==true;}
    static void Check(string id,bool flag){Get<System.Windows.Controls.Primitives.ToggleButton>(id).IsChecked=flag;}
    static bool busy;
    static int section=-1;
    static string DialogTitle="FVP Studio";
    static void Error(Exception ex){
        string msg=ex.Message;
        if(ex is EncoderFallbackException)msg="所选编码不能表示部分字符，请更换编码或检查文本。";
        if(ex is UnauthorizedAccessException)msg="无法访问所选位置。请使用有写入权限的独立工作区。\n"+msg;
        Note(msg,true);
        MessageBox.Show(main,msg,DialogTitle,MessageBoxButton.OK,MessageBoxImage.Warning);
    }
    static bool Confirm(string msg){return MessageBox.Show(main,msg,DialogTitle,MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;}
    static void Guard(Action action){try{action();}catch(Exception ex){Error(ex);}}
    static void Click(string id,Action action){Get<Button>(id).Click+=(s,e)=>Guard(action);}
    static void Note(string msg,bool caution=false){
        if(!main.Dispatcher.CheckAccess()){main.Dispatcher.BeginInvoke(new Action(()=>Note(msg,caution)));return;}
        Label("Status").Text=msg.Replace("\n"," ");Label("Status").ToolTip=msg;
        Get<System.Windows.Shapes.Ellipse>("Dot").Fill=ArtBrush(caution?"#CC754B":busy?"#3C80C2":"#2C9686");
        var log=Box("SessionLog");if(log.Text.Length>30000)log.Text=log.Text.Substring(14000);
        log.AppendText(DateTime.Now.ToString("HH:mm:ss")+"    "+msg+Environment.NewLine);
        log.ScrollToEnd();
    }
    static Brush ArtBrush(string hex){return new SolidColorBrush(Art.C(hex));}
    static void Lock(bool on){
        busy=on;host.IsEnabled=!on;
        for(int j=0;j<views.Count;j++)Get<RadioButton>("Nav"+j).IsEnabled=!on;
        Get<ProgressBar>("Progress").Visibility=on?Visibility.Visible:Visibility.Collapsed;
    }
    static void Work<T>(string label,Func<T> task,Action<T> done){
        if(busy)return;
        Lock(true);Note(label);
        var t=new Thread(()=>{
            Exception problem=null;T result=default(T);
            try{result=task();}catch(Exception ex){problem=ex;}
            main.Dispatcher.BeginInvoke(new Action(()=>{
                Lock(false);if(problem!=null){Error(problem);return;}
                Guard(()=>done(result));
            }));
            Dispatcher.CurrentDispatcher.InvokeShutdown();
        });
        t.IsBackground=true;t.SetApartmentState(ApartmentState.STA);t.Start();
    }
    static string Browse(string title,string filter,string dir=null){
        var d=new OpenFileDialog{Title=title,Filter=filter,Multiselect=false,CheckFileExists=true};
        if(Directory.Exists(dir))d.InitialDirectory=dir;
        return d.ShowDialog(main)==true?d.FileName:null;
    }
    static string Dest(string title,string filter,string name,string folder=null,bool replace=false){
        var d=new SaveFileDialog{Title=title,Filter=filter,FileName=name,AddExtension=true,OverwritePrompt=replace};
        if(Directory.Exists(folder))d.InitialDirectory=folder;
        if(d.ShowDialog(main)!=true)return null;
        Files.RequireOutput(d.FileName);
        Binary.Check(replace||!File.Exists(d.FileName),"请使用新的文件名，已有文件不会被覆盖。");
        return d.FileName;
    }
    static string Folder(string title,string current=null,bool create=false){
        using(var d=new System.Windows.Forms.FolderBrowserDialog{Description=title,ShowNewFolderButton=create}){
            if(Directory.Exists(current))d.SelectedPath=current;
            return d.ShowDialog(new Owner(main))==System.Windows.Forms.DialogResult.OK?d.SelectedPath:null;
        }
    }
    sealed class Owner:System.Windows.Forms.IWin32Window {
        public IntPtr Handle {get;private set;}
        internal Owner(Window w){Handle=new System.Windows.Interop.WindowInteropHelper(w).Handle;}
    }
    static void OpenFolder(string path){
        Binary.Check(Directory.Exists(path),"请先生成或选择运行副本。");
        Process.Start(new ProcessStartInfo{FileName=Path.GetFullPath(path),UseShellExecute=true});
    }
    static void Go(int index){
        section=index;
        for(int j=0;j<views.Count;j++)views[j].Visibility=j==index?Visibility.Visible:Visibility.Collapsed;
        Check("Nav"+index,true);
        Label("Title").Text=Titles[index];Label("Subtitle").Text=Subtitles[index];
        if(index==1)RefreshStage();
        if(index==4)ReadLog(false);
    }
    static void InstallFonts(){
        string[] all=Fonts.SystemFontFamilies.Select(x=>x.Source).Distinct().OrderBy(x=>x).ToArray();
        List("GameFont").ItemsSource=new[]{"自动选择"}.Concat(all).ToList();
        List("StoryFont").ItemsSource=all;
    }
    internal static Window Initialize(){
        var app=Application.Current??new Application();
        app.Resources=(ResourceDictionary)LoadView("Theme");
        main=(Window)LoadView("Shell");
        main.Height=Math.Min(main.Height,SystemParameters.WorkArea.Height-35);
        main.Width=Math.Min(main.Width,SystemParameters.WorkArea.Width-35);
        main.MinHeight=Math.Min(680,Math.Max(520,main.Height));
        main.MinWidth=Math.Min(1040,Math.Max(840,main.Width));
        main.Icon=Brand.Icon(64);
        Label("Version").Text="v"+Program.Version;
        host=Get<Grid>("ViewHost");
        foreach(string file in Layouts){
            var v=(FrameworkElement)LoadView(file);views.Add(v);host.Children.Add(v);
            v.Visibility=Visibility.Collapsed;
        }
        InstallFonts();
        InitPlayer();InitStory();InitScript();InitLibrary();
        for(int j=0;j<views.Count;j++){
            int k=j;Get<RadioButton>("Nav"+j).Checked+=(s,e)=>{if(section!=k)Guard(()=>Go(k));};
        }
        main.PreviewKeyDown+=(s,e)=>{
            if(busy||Keyboard.Modifiers!=ModifierKeys.Control)return;
            if(e.Key==Key.S){
                e.Handled=true;
                Guard(()=>{if(section==1)SaveStory(false);else if(section==2)WriteHcb();else if(section==0)SaveProfile(true);});
            }
            if(e.Key==Key.O&&section>0&&section<4){
                e.Handled=true;
                Guard(()=>{if(section==1)OpenStory();if(section==2)OpenScript();if(section==3)OpenBin();});
            }
        };
        main.Closing+=(s,e)=>{
            if(busy){e.Cancel=true;Note("仍在处理文件，请等待本次操作完成。",true);return;}
            if(!CanDiscardStory()||!CanDiscardScript()){e.Cancel=true;return;}
            try{SaveProfile(false);}catch(Exception ex){if(!Confirm("无法保存本机配置。\n"+ex.Message+"\n仍然退出？"))e.Cancel=true;}
        };
        Go(0);
        return main;
    }
    internal static int Start(){
        Window w=Initialize();
        Application.Current.DispatcherUnhandledException+=(s,e)=>{e.Handled=true;Error(e.Exception);};
        return Application.Current.Run(w);
    }
}
}
