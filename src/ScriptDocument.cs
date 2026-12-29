using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;
namespace FvpStudio {
internal sealed class Literal {
    internal int Position;
    internal byte[] Edit;
    internal string Initial;
    internal int OldLength;
    internal bool Ambiguous;
    internal string Text;
    public string Address {get{return "0x"+Position.ToString("X6");}}
    public int Length {get{return Edit==null?OldLength:Edit.Length;}}
    public string State {get{return Edit!=null?"已修改":Ambiguous?"原字节":"原文";}}
    public string Preview {get{return Text.Replace("\r","").Replace("\n","  ↵  ").Replace('\0','·');}}
    internal void Change(string s,Encoding enc){
        byte[] next=s==Initial?null:Binary.StringArg(s,enc);
        Edit=next;Text=s;
    }
}
internal sealed class ScriptDocument {
    internal string FileName;
    internal Hcb Script;
    internal Encoding Codec;
    internal List<Literal> Rows=new List<Literal>();
    internal static ScriptDocument Load(string file,int cp){
        bool source=file.EndsWith(".fvas",StringComparison.OrdinalIgnoreCase);
        var doc=new ScriptDocument{FileName=file};
        if(source){
            doc.Script=Program.AssembleFile(file);
            if(cp==0){
                foreach(var ln in File.ReadLines(file)){
                    string line=ln.Trim();if(line==".code")break;
                    if(line.StartsWith(".encoding")){int.TryParse(line.Substring(9).Trim(),out cp);break;}
                }
            }
        }else doc.Script=Hcb.Open(file);
        var h=doc.Script;
        var enc=doc.Codec=Binary.Codec(cp==0?Launch.Guess(file):cp);
        for(int p=4;p<h.End;p=h.Next(p))if(h.Data[p]==14){
            int n=h.Data[p+1]-1;
            string text=h.String(p,enc);
            bool raw=text.IndexOf('\0')>=0;
            if(!raw)try{raw=!enc.GetBytes(text).SequenceEqual(new ArraySegment<byte>(h.Data,p+2,n));}
            catch(EncoderFallbackException){raw=true;}
            doc.Rows.Add(new Literal{Position=p,OldLength=n,Initial=text,Text=text,Ambiguous=raw});
        }
        return doc;
    }
    internal int Changes{get{return Rows.Count(x=>x.Edit!=null);}}
    internal Hcb Result(){
        if(Changes==0)return Script;
        return new Hcb(Script.Rewrite(Rows.Where(x=>x.Edit!=null).ToDictionary(x=>x.Position,x=>Hcb.StrOp(x.Edit)),Script.Mode));
    }
    internal static Hcb RuntimeEncoding(Hcb script,ref int cp){
        if(cp!=65001)return script;
        var utf=Binary.Codec(65001);
        foreach(int target in new[]{936,932}){
            var codec=Binary.Codec(target);
            var patches=new Dictionary<int,byte[]>();
            try{
                for(int p=4;p<script.End;p=script.Next(p))if(script.Data[p]==14){
                    int n=script.Data[p+1]-1;
                    if(n==0)continue;
                    string s=utf.GetString(script.Data,p+2,n);
                    if(s.All(c=>c<128))continue;
                    var bytes=Binary.StringArg(s,codec);
                    if(codec.GetString(bytes)!=s)throw new EncoderFallbackException();
                    patches.Add(p,Hcb.StrOp(bytes));
                }
                var result=new Hcb(script.Rewrite(patches,script.Mode));cp=target;return result;
            }catch(EncoderFallbackException){}
            catch(DecoderFallbackException){throw new InvalidDataException("脚本包含非 UTF-8 字节，请指定正确的原始编码。");}
        }
        throw new InvalidDataException("当前 UTF-8 文本包含原版引擎代码页无法表示的字符。可用场景工程导出透明文字层。");
    }
    internal static Hcb LinkCalls(Hcb h,Hcb abi){
        var ids=new int[h.Calls.Length];var seen=new HashSet<string>();
        bool same=h.Calls.Length==abi.Calls.Length;
        for(int j=0;j<h.Calls.Length;j++){
            var a=h.Calls[j];int id=abi.Lookup(a.Name);
            Binary.Check(id>=0&&abi.Calls[id].Args==a.Args&&seen.Add(a.Name),"原版引擎不兼容此调用或参数个数  "+a.Name);
            ids[j]=id;if(id!=j)same=false;
        }
        if(same)return h;
        // Supply the registered table in the chosen engine's native order.
        int at=h.TitleAt+h.Data[h.TitleAt]+1,refAt=abi.TitleAt+abi.Data[abi.TitleAt]+1;
        var bytes=new byte[at+abi.Tail-refAt+h.Data.Length-h.Tail];
        Buffer.BlockCopy(h.Data,0,bytes,0,at);
        Buffer.BlockCopy(abi.Data,refAt,bytes,at,abi.Tail-refAt);
        Buffer.BlockCopy(h.Data,h.Tail,bytes,at+abi.Tail-refAt,h.Data.Length-h.Tail);
        for(int p=4;p<h.End;p=h.Next(p))if(h.Data[p]==3)Binary.Put16(bytes,p+1,ids[Binary.U16(h.Data,p+1)]);
        return new Hcb(bytes);
    }
}
}
