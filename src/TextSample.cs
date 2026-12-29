using System;
using System.Text;
using System.IO;
using System.Collections.Generic;

namespace FvpStudio {
// Two original pages exercise FVP's own text path, including the large
// surfaces used for backlog entries. No scenario assets or save are needed.
internal sealed class TextSample {
    readonly StringBuilder code=new StringBuilder();
    readonly SortedDictionary<string,int> apis=new SortedDictionary<string,int>(StringComparer.Ordinal);
    void Call(string name,params object[] args){
        apis[name]=args.Length;
        foreach(var arg in args){
            if(arg==null)code.AppendLine("  nil");
            else if(arg is string)code.AppendLine("  str "+Binary.Quote((string)arg));
            else{int n=(int)arg;code.AppendLine((n>=-128&&n<=127?"  i8 ":"  i16 ")+n);}
        }
        code.AppendLine("  sys "+name);
    }
    void Line(int slot,int y,int height,int size,int color){
        int id=551+slot;
        Call("PrimSetNull",id);Call("PrimSetText",id,slot,448,y);
        Call("PrimGroupIn",id,0);Call("PrimSetDraw",id,1);
        Call("TextBuff",slot,1024,height);Call("TextFont",slot,-1,null);
        Call("TextColor",slot,color,11,100);Call("TextFunction",slot,1,2,2);
        Call("TextSize",slot,size,size/2);Call("TextOutSize",slot,size>32?5:3,3);
        Call("TextShadowDist",slot,4);Call("TextFormat",slot,-3,5,12,16,-2,-2);
        Call("TextSpeed",slot,0);
    }
    void Print(int slot,string text){Call("TextClear",slot);Call("TextPrint",slot,text);}
    internal Hcb Build(int cp){
        bool jp=cp==932;
        code.Clear();apis.Clear();
        Call("ExitMode",2);
        Call("ColorSet",10,254,246,226,255);Call("ColorSet",11,38,67,86,255);
        Call("ColorSet",20,125,223,209,255);Call("ColorSet",21,212,225,241,255);
        Call("ColorSet",100,0,0,0,210);
        Line(0,132,540,39,10);
        for(int i=0;i<5;i++)Line(20+i,384+i*110,1012,i==0?31:29,i==0?20:21);
        string[][] scenes=jp?new[]{
            new[]{"[とうだい|灯台]の向こうから風が吹いてきた。白い波がゆっくりと光を取り戻した。","01     /     初夏の海","風が止んだ。","小さな舟が二つ、港を出ていく。","遠くの空に雲が浮かんでいた。","手紙をそっと本に挟んだ。"},
            new[]{"石段を降りると、[ほしぞら|星空]が目の前に広がった。水面の光が静かに揺れていた。","02     /     夜の海","灯りが一つずつ消えていく。","丘の上まで歩いてみよう。","振り返ると、月が見えた。","明日もここで会おう。"}
        }:new[]{
            new[]{"晚风从[とうだい|灯塔]的方向吹来，远处的波浪一层层变成银白色。我们把写好的信折起来，放进书里。","01     /     初夏的海岸","风停了，海面上只剩下细小的波纹。","两条小船一前一后地驶出了港湾。","天边还留着一朵橙色的云。","书页之间，多了一枚贝壳。"},
            new[]{"沿着海岸，踏过石阶，抬头就是一整片[ほしぞら|星空]。最明亮的那颗星静静地落在水面上。","02     /     夜色渐深","窗前的灯一盏接一盏地熄灭了。","我们沿着坡道向上走。","回过头，月亮已经升到了树梢。","明天，还在这里见吧。"}
        };
        foreach(string[] scene in scenes){
            Print(0,scene[0]);
            for(int i=0;i<5;i++)Print(20+i,scene[i+1]);
            Call("ThreadNext");Call("ThreadWait",3500);
        }
        Call("ThreadExit",0);code.AppendLine("  ret");
        var src=new StringBuilder();
        src.AppendLine(".fvas 1\n.encoding "+cp+"\n.entry start\n.globals 16 16\n.mode 14 0\n.title \"FVP Studio - Text\"\n.tail 0000");
        foreach(var pair in apis)src.AppendLine(".api "+pair.Key+" "+pair.Value);
        src.AppendLine(".code\nstart:\n  init 0 0");src.Append(code);
        return AssemblySource.Assemble(new StringReader(src.ToString()));
    }
    internal static Prepared Prepare(Launch input,Action<string> status){
        int cp=input.CodePage==0?Launch.Guess(input.Script??""):input.CodePage;
        if(cp!=932)cp=936;
        var c=new Launch{Game=input.Game,Home=input.Home,Font=input.Font,Scene=input.Scene,
            CodePage=cp,Slot="TextSample",Fullscreen=false,Trace=true,CustomOnly=true,
            SharpText=input.SharpText,EarlyDpi=input.EarlyDpi,WindowFix=input.WindowFix,
            Plugin=input.Plugin,External=input.External,TrustedPlugins=input.TrustedPlugins};
        var sample=Workspace.Prepare(c,status,new TextSample().Build(cp));
        sample.CompareText=c.SharpText;
        return sample;
    }
}
}
