using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;
using System.Globalization;

namespace FvpStudio {
internal static class Binary {
    internal static int U16(byte[] b,int p) { return BitConverter.ToUInt16(b,p); }
    internal static int I32(byte[] b,int p) { return BitConverter.ToInt32(b,p); }
    internal static void Put32(byte[] b,int p,int n) { Buffer.BlockCopy(BitConverter.GetBytes(n),0,b,p,4); }
    internal static void Put16(byte[] b,int p,int n) { Buffer.BlockCopy(BitConverter.GetBytes(checked((ushort)n)),0,b,p,2); }
    internal static void Check(bool ok,string msg) { if (!ok) throw new InvalidDataException(msg); }
    internal static string Hex(byte[] b,int p,int n) { return n==0?"":BitConverter.ToString(b,p,n).Replace("-",""); }
    internal static byte[] ReadHex(string s) {
        Check((s.Length&1)==0,"十六进制数据长度错误。");
        byte[] b=new byte[s.Length/2];
        for(int i=0;i<b.Length;i++) b[i]=byte.Parse(s.Substring(i*2,2),NumberStyles.HexNumber,CultureInfo.InvariantCulture);
        return b;
    }
    internal static Encoding Codec(int cp) {
        Check(cp==932||cp==936||cp==65001,"编码请使用 932、936 或 65001。");
        return Encoding.GetEncoding(cp,EncoderFallback.ExceptionFallback,DecoderFallback.ExceptionFallback);
    }
    internal static string Display(byte[] b, int p,int len,Encoding enc) {
        try {return enc.GetString(b,p,len);} catch(DecoderFallbackException) { return Encoding.GetEncoding(enc.CodePage).GetString(b,p,len); }
    }
    internal static byte[] StringArg(string text,Encoding enc) {
        Check(text.IndexOf('\0')<0,"字符串不能包含空字符。");
        byte[] b=enc.GetBytes(text);
        Check(b.Length<=254,"单条 HCB 字符串最长 254 字节，请拆分。");
        return b;
    }
    internal static void WriteS(BinaryWriter w,byte[] s) {
        Check(s.Length<=254,"字符串过长。");
        w.Write((byte)(s.Length+1)); w.Write(s); w.Write((byte)0);
    }
    internal static string Quote(string s) {
        return "\""+s.Replace("\\","\\\\").Replace("\"","\\\"").Replace("\r","\\r").Replace("\n","\\n").Replace("\t","\\t").Replace("\0","\\0")+"\"";
    }
    internal static string Unquote(string s) {
        Check(s.Length>=2 && s[0]=='"' && s[s.Length-1]=='"',"字符串需要英文双引号。");
        var b=new StringBuilder();
        for(int i=1;i<s.Length-1;i++){
            char c=s[i];
            Check(c!='"',"引号需要转义。");
            if(c=='\\'){
                Check(++i<s.Length-1,"转义不完整。");
                switch(s[i]){
                    case 't': c='\t';break;
                    case 'r': c='\r';break;
                    case 'n': c='\n';break;
                    case '0': c='\0';break;
                    case '"': c='"';break;
                    case '\\': c='\\';break;
                    default: throw new InvalidDataException("未知转义。");
                }
            }
            b.Append(c);
        }
        return b.ToString();
    }
}
internal class Api {
    internal string Name; internal byte Args;
    internal Api(string name,byte args){Name=name;Args=args;}
}
internal sealed class Hcb {
    internal const int Max=64*1024*1024;
    internal static readonly string[] Ops=("nop init call sys ret retv jmp jz nil true i32 i16 i8 f32 str global local gtable ltable dup result setglobal setlocal setgtable setltable neg add sub mul div mod bittest and or eq ne gt le lt ge").Split(' ');
    internal static readonly int[] Width={1,3,5,3,1,1,5,5,1,1,5,3,2,5,0,3,2,3,2,1,1,3,2,3,2,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1};
    internal byte[] Data;
    internal int End, Entry, Globals, Volatile, Mode, Reserved, TitleAt, Tail, Count, Strings;
    internal Api[] Calls;
    internal int[] Freq;
    internal bool[] Boundary;
    internal static Hcb Open(string path) {
        var f=new FileInfo(path);
        Binary.Check(f.Exists&&f.Length>=20&&f.Length<=Max,"找不到 HCB 或长度不支持。");
        byte[] data=File.ReadAllBytes(path);
        if(f.Name.StartsWith(".",StringComparison.Ordinal)){
            string name=f.Name.Substring(1);
            const string suffix=".fvp-jump.original";
            if(name.EndsWith(suffix,StringComparison.OrdinalIgnoreCase))name=name.Substring(0,name.Length-suffix.Length);
            string original=Path.Combine(f.DirectoryName,name);
            if(!name.StartsWith(".")&&File.Exists(original)&&new FileInfo(original).Length<data.Length){
                var jp=new Hcb(File.ReadAllBytes(original));
                if(Binary.I32(data,0)==jp.End)return Translation(data,jp);
            }
        }
        return new Hcb(data);
    }
    internal int Relocated;
    static Hcb Translation(byte[] b,Hcb jp) {
        // A translated string may be followed by NUL padding or by a jump to an appended literal.
        // Use the matched Japanese script only to establish instruction boundaries.
        var edits=new Dictionary<int,byte[]>();
        int jumps=0;
        for(int p=4;p<jp.End;p=jp.Next(p)){
            int q=jp.Next(p);
            if(jp.Data[p]!=14){
                for(int k=p;k<q;k++)if(jp.Data[k]!=b[k])
                    throw new InvalidDataException("此汉化还改动了非文本指令（0x"+p.ToString("X")+"）。请选择原始汉化或 .fvp-jump.original 备份。");
                continue;
            }
            int t=p;
            if(b[p]==6&&q-p>=5){
                t=Binary.I32(b,p+1);
                Binary.Check(t>=jp.Data.Length&&t<b.Length-2&&b[t]==14,"汉化长句目标不完整。");
                int back=SkipS(b,t+1);
                Binary.Check(back<=b.Length-4&&b[back]==6,"汉化长句返回指令缺失。");
                int address=back==b.Length-4?b[back+1]+(b[back+2]<<8)+(b[back+3]<<16):Binary.I32(b,back+1);
                Binary.Check(address==q,"汉化长句返回地址不匹配。");jumps++;
            }else Binary.Check(b[p]==14&&b[p+1]==jp.Data[p+1]&&b[q-1]==0,"译文与原文长度不一致。");
            int len=0;
            while(len<b[t+1]-1&&b[t+2+len]!=0)len++;
            var text=new byte[len];Buffer.BlockCopy(b,t+2,text,0,len);
            edits.Add(p,StrOp(text));
        }
        Binary.Check(jumps>0,"没有找到可识别的汉化长句。");
        return new Hcb(jp.Rewrite(edits,jp.Mode)){Relocated=jumps};
    }
    internal int Next(int p){return p+(Data[p]==14?2+Data[p+1]:Width[Data[p]]);}
    internal int Lookup(string name){
        for(int i=0;i<Calls.Length;i++) if(Calls[i].Name==name)return i;
        return -1;
    }
    internal string Name(int id){return Calls[id].Name;}
    internal string Title(int cp) {return Binary.Display(Data,TitleAt+1,Data[TitleAt]-1,Binary.Codec(cp));}
    internal string String(int p,Encoding enc){return Binary.Display(Data,p+2,Data[p+1]-1,enc);}
    internal bool IsEntry(int p){return p>=4&&p<End&&Boundary[p]&&Data[p]==1;}
    internal int Target(int p){ return Binary.I32(Data,p+1); }
    internal int Number(int p) {
        switch(Data[p]){
            case 10:return Target(p);
            case 11:return BitConverter.ToInt16(Data,p+1);
            case 12:return (sbyte)Data[p+1];
            default:throw new InvalidDataException("该指令不是整数常量。");
        }
    }
    static int SkipS(byte[] b,int at){
        Binary.Check(at<b.Length&&b[at]>0&&at+b[at]<b.Length&&b[at+b[at]]==0,"HCB 字符串损坏，偏移 0x"+at.ToString("X"));
        return 1+at+b[at];
    }
    internal Hcb(byte[] b){
        Data=b;
        Binary.Check(b.Length>=20&&b.Length<=Max,"HCB 长度无效。");
        End=Binary.I32(b,0);
        Binary.Check(End>=5&&End<=b.Length-14,"HCB 元数据偏移无效。");
        Entry=Binary.I32(b,End); Globals=Binary.U16(b,End+4); Volatile=Binary.U16(b,End+6);
        Mode=b[End+8]; Reserved=b[End+9];TitleAt=End+10;
        int t=SkipS(b,TitleAt);Binary.Check(t+2<=b.Length,"缺少系统调用表。");
        int n=Binary.U16(b,t);t+=2;Calls=new Api[n];Freq=new int[n];
        for(int i=0;i<n;i++){
            int k=SkipS(b,t+1);
            string name=Encoding.ASCII.GetString(b,t+2,k-t-3);
            Binary.Check(name.Length>0&&name.All(c=>c>=33&&c<=126),"不支持的系统调用名。");
            Calls[i]=new Api(name,b[t]); t=k;
        }
        Tail=t;Binary.Check(t+2<=b.Length,"系统调用表不完整。");
        Boundary=new bool[End+1];
        int p=4;
        for(;p<End;p=Next(p)){
            int op=b[p];
            if(op>=Width.Length||Next(p)>End)throw new InvalidDataException("指令损坏，偏移 0x"+p.ToString("X"));
            Boundary[p]=true;Count++;
            if(op==14){SkipS(b,p+1);Strings++;}
            if(op==3){
                int id=Binary.U16(b,p+1);
                if(id>=n)throw new InvalidDataException("未知系统调用，偏移 0x"+p.ToString("X"));
                Freq[id]++;
            }
        }
        Boundary[End]=true;
        Binary.Check(IsEntry(Entry),"HCB 主入口没有指向函数。");
        for(p=4;p<End;p=Next(p)){
            int op=b[p];
            if(op==2||op==6||op==7){
                int target=Target(p);
                if(target<4||target>=End||!Boundary[target]||(op==2&&!IsEntry(target)))
                    throw new InvalidDataException("无效的跳转地址，偏移 0x"+p.ToString("X"));
            }
        }
    }
    internal bool IsPointer(int p){
        int op=Data[p];
        if(op==2||op==6||op==7)return true;
        if(op!=10||!IsEntry(Target(p)))return false;
        // ThreadStart receives a function address pushed as an integer.
        int q=Next(p);
        return q<End&&Data[q]==3&&Name(Binary.U16(Data,q+1))=="ThreadStart";
    }
    internal byte[] Rewrite(Dictionary<int,byte[]> edits,int mode) {
        Binary.Check(mode>=0 && mode<=255,"模式超出范围。");
        if(edits==null||edits.Count==0){
            byte[] copy=(byte[])Data.Clone();copy[End+8]=(byte)mode;return copy;
        }
        int[] points=edits.Keys.OrderBy(x=>x).ToArray();
        int[] delta=new int[points.Length+1];
        for(int i=0;i<points.Length;i++){
            int p=points[i];
            Binary.Check(p>=4&&p<End&&Boundary[p]&&edits[p]!=null,"改动位置必须位于指令开头。");
            delta[i+1]=checked(delta[i]+edits[p].Length-(Next(p)-p));
        }
        Func<int,int> move=delegate(int v){int k=Array.BinarySearch(points,v);return v+delta[k<0?~k:k];};
        int end=move(End);
        Binary.Check(end>=5&&end+Data.Length-End<=Max,"改写后脚本长度不支持。");
        var b=new byte[end+Data.Length-End];Binary.Put32(b,0,end);
        int j=4;
        for(int p=4;p<End;p=Next(p)){
            byte[] v;
            if(edits.TryGetValue(p,out v)){Buffer.BlockCopy(v,0,b,j,v.Length);j+=v.Length;continue;}
            int len=Next(p)-p; Buffer.BlockCopy(Data,p,b,j,len);
            if(IsPointer(p))Binary.Put32(b,j+1,move(Target(p)));
            j+=len;
        }
        Buffer.BlockCopy(Data,End,b,end,Data.Length-End);Binary.Put32(b,end,move(Entry));b[end+8]=(byte)mode;
        return new Hcb(b).Data;
    }
    internal static byte[] StrOp(byte[] text) {
        using(var s=new MemoryStream())using(var w=new BinaryWriter(s)){
            w.Write((byte)14);Binary.WriteS(w,text);return s.ToArray();
        }
    }
}
}
