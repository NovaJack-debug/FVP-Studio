using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

namespace FvpStudio {
internal static partial class Desktop {
    static ScriptDocument doc;
    static Literal literal;
    static bool scriptEdited,editingText,scriptSelecting;
    static DispatcherTimer scriptSearch;
    static string compiled;
    static DataGrid Strings{get{return Get<DataGrid>("StringList");}}
    static bool CanDiscardScript(){
        if(doc==null)return true;
        return (!scriptEdited&&(literal==null||Box("EditString").Text==literal.Text))||Confirm("当前脚本有尚未生成 HCB 的改动。确定放弃？");
    }
    static void OpenScript(){
        var file=Browse("打开脚本或汇编文本","FVP 脚本与汇编|*.hcb;*.chb;*.fvas;*.original|所有文件|*.*",SourceDir());
        if(file!=null)LoadScript(file,AllCp[List("EditCp").SelectedIndex]);
    }
    static void LoadScript(string file,int cp){
        if(!CanDiscardScript())return;
        Work("解析 HCB 指令与字符串",()=>ScriptDocument.Load(file,cp),result=>{
            doc=result;literal=null;scriptEdited=false;compiled=null;scriptSearch.Stop();
            Box("StrSearch").Text="";Check("ChangedOnly",false);Get<Button>("LoadExport").IsEnabled=false;
            Label("HcbName").Text=Path.GetFileName(file);Label("HcbName").ToolTip=file;
            Summary();FilterStrings();Note("已载入 "+file);
        });
    }
    static void Summary(){
        var h=doc.Script;
        Label("HcbSummary").Text=String.Format("0x{0:X2}    ·    CP {1}    ·    {2:N0} 条指令    ·    {3} 个系统调用    ·    {4:N0} 处长句还原    ·    {5:N0} 处修改",h.Mode,doc.Codec.CodePage,h.Count,h.Calls.Length,h.Relocated,doc.Changes);
    }
    static void SetLiteral(Literal item){
        literal=item;editingText=true;
        var input=Box("EditString");input.IsEnabled=item!=null;
        input.Text=item==null?"":item.Text;editingText=false;
        Label("StrTitle").Text=item==null?"选中一行进行编辑":"字符串    "+item.Address;
        Label("StringHelp").Text=item!=null&&item.Ambiguous?"当前编码无法完整还原这一行。未修改时会保留原始字节。":"列表含资源名和控制字符串。修改后切换行会自动应用。";
        CountBytes();
    }
    static void CountBytes(){
        var label=Label("StrBytes");
        try{
            int count=literal==null?0:literal.Text==Box("EditString").Text?literal.Length:doc.Codec.GetByteCount(Box("EditString").Text);
            label.Text=count+" / 254 字节";label.Foreground=ArtBrush(count>254?"#B74438":"#546F89");
        }catch(EncoderFallbackException){label.Text="包含不支持的字符";label.Foreground=ArtBrush("#B74438");}
    }
    static void ApplyEdit(){
        if(literal==null||editingText||literal.Text==Box("EditString").Text)return;
        literal.Change(Box("EditString").Text,doc.Codec);
        scriptEdited=true;Summary();Get<Button>("LoadExport").IsEnabled=false;
    }
    static void FilterStrings(){
        scriptSearch.Stop();if(doc==null)return;
        ApplyEdit();string q=Box("StrSearch").Text.Trim();bool only=Is("ChangedOnly");
        var rows=doc.Rows.Where(x=>(!only||x.Edit!=null)&&(q==""||x.Text.IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0||x.Address.IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0)).ToList();
        Label("HitCount").Text=rows.Count.ToString("N0")+" / "+doc.Rows.Count.ToString("N0")+" 条";
        var next=literal!=null&&rows.Contains(literal)?literal:rows.FirstOrDefault();
        scriptSelecting=true;Strings.ItemsSource=rows;Strings.SelectedItem=next;
        if(next!=null)Strings.ScrollIntoView(next);
        scriptSelecting=false;SetLiteral(next);
    }
    static void WriteHcb(){
        Binary.Check(doc!=null,"请先打开脚本或汇编文本。");ApplyEdit();
        string ext=doc.Codec.CodePage==936?".cn.hcb":doc.Codec.CodePage==65001?".u8.hcb":".hcb";
        string output=Dest("将已校验的脚本写入新文件","HCB 剧本|*.hcb","Edited"+ext);
        if(output==null)return;
        var model=doc;
        Work("重新计算指令跳转并验证结果",()=>{
            Hcb result=model.Result();Files.Write(output,result.Data);return result;
        },result=>{
            scriptEdited=false;compiled=output;Get<Button>("LoadExport").IsEnabled=true;
            Label("HcbName").Text=Path.GetFileName(doc.FileName)+"    →    "+Path.GetFileName(output);
            Note("已保存 "+output+"    ·    "+result.Count.ToString("N0")+" 条指令");
        });
    }
    static void InitScript(){
        scriptSearch=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(230)};
        scriptSearch.Tick+=(s,e)=>Guard(FilterStrings);
        Click("OpenHcb",OpenScript);
        Click("CurrentHcb",()=>{
            Binary.Check(current!=null,"请先在启动页选择游戏。");
            int cp=AllCp[List("EditCp").SelectedIndex];
            LoadScript(Box("GameScript").Text,cp==0?AllCp[List("GameCp").SelectedIndex]:cp);
        });
        Click("WriteHcb",WriteHcb);
        Click("LoadExport",()=>{
            Binary.Check(!scriptEdited&&compiled!=null&&(literal==null||literal.Text==Box("EditString").Text),"请先生成最新版本的脚本。");
            UseScript(compiled,doc.Codec.CodePage,false);
            if(File.Exists(Path.Combine(Path.GetDirectoryName(doc.FileName),"studio-story.txt"))){
                Check("CustomOnly",true);Box("GameAssets").Text=Path.GetDirectoryName(doc.FileName);
            }
            Go(0);Note("生成的脚本已载入启动页。请核对素材目录和语言。");
        });
        Click("Disassemble",()=>{
            Binary.Check(doc!=null,"请先载入脚本。");ApplyEdit();
            var path=Dest("导出可编辑指令","FVAS 汇编文本|*.fvas","Script.fvas");if(path==null)return;
            var model=doc;
            Work("正在导出汇编文本",()=>{Program.Disassemble(model.Result(),model.Codec.CodePage,path);return path;},x=>Note("已导出  "+x));
        });
        Click("ApplyString",()=>{if(literal==null)return;ApplyEdit();FilterStrings();Note("已应用本行。生成 HCB 后写入新文件。");});
        Click("ResetString",()=>{if(literal==null)return;Box("EditString").Text=literal.Initial;ApplyEdit();FilterStrings();});
        Box("StrSearch").TextChanged+=(s,e)=>{scriptSearch.Stop();scriptSearch.Start();};
        Get<CheckBox>("ChangedOnly").Click+=(s,e)=>Guard(FilterStrings);
        Box("EditString").TextChanged+=(s,e)=>{if(!editingText)CountBytes();};
        Strings.SelectionChanged+=(s,e)=>{
            if(scriptSelecting)return;
            var next=Strings.SelectedItem as Literal;bool edited=literal!=null&&literal.Text!=Box("EditString").Text;
            try{
                ApplyEdit();SetLiteral(next);
                if(edited){scriptSelecting=true;Strings.Items.Refresh();scriptSelecting=false;}
            }catch(Exception ex){
                scriptSelecting=true;Strings.SelectedItem=literal;scriptSelecting=false;Error(ex);
            }
        };
    }
}
}
