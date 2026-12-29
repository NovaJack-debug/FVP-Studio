using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Globalization;
using System.Collections.Generic;

namespace FvpStudio {
// FVAS is deliberately lossless. Call IDs, raw float bits and non-roundtrippable strings survive editing.
internal static class AssemblySource {
    static string Label(int p){return "L"+p.ToString("X6");}
    static string Literal(byte[] b,int p,Encoding enc) {
        int len=b[p]-1;
        try {
            string s=enc.GetString(b,p+1,len);
            if(s.IndexOf('\0')<0&&!s.Any(c=>char.IsControl(c)&&c!='\n'&&c!='\t'&&c!='\r')){
                byte[] test=enc.GetBytes(s);
                if(test.Length==len&&test.SequenceEqual(new ArraySegment<byte>(b,p+1,len)))return Binary.Quote(s);
            }
        }catch(DecoderFallbackException){}catch(EncoderFallbackException){}
        return "hex:"+Binary.Hex(b,p+1,len);
    }
    static byte[] Bytes(string s,Encoding enc){return s.StartsWith("hex:",StringComparison.Ordinal)?Binary.ReadHex(s.Substring(4)):Binary.StringArg(Binary.Unquote(s),enc);}
    static int Parse(string s){return s.StartsWith("0x",StringComparison.OrdinalIgnoreCase)?int.Parse(s.Substring(2),NumberStyles.HexNumber,CultureInfo.InvariantCulture):int.Parse(s,CultureInfo.InvariantCulture);}
    static readonly Dictionary<string,int> Codes=Hcb.Ops.Select((k,i)=>new {k,i}).ToDictionary(x=>x.k,x=>x.i,StringComparer.OrdinalIgnoreCase);
    internal static void Disassemble(Hcb h,int cp,TextWriter dst){
        var enc=Binary.Codec(cp);var b=h.Data;
        var labels=new bool[h.End];labels[h.Entry]=true;
        for(int p=4;p<h.End;p=h.Next(p))if(h.IsPointer(p))labels[h.Target(p)]=true;
        dst.WriteLine(".fvas 1");
        dst.WriteLine(".encoding "+cp);dst.WriteLine(".entry "+Label(h.Entry));
        dst.WriteLine(".globals "+h.Globals+" "+h.Volatile);
        dst.WriteLine(".mode "+h.Mode+" "+h.Reserved);
        dst.WriteLine(".title "+Literal(b,h.TitleAt,enc));
        dst.WriteLine(".tail "+Binary.Hex(b,h.Tail,b.Length-h.Tail));
        foreach(var a in h.Calls)dst.WriteLine(".api "+a.Name+" "+a.Args);
        dst.WriteLine(".code");
        for(int p=4;p<h.End;p=h.Next(p)){
            int op=b[p];if(op==1)dst.WriteLine();
            if(labels[p]||op==1)dst.WriteLine(Label(p)+":");
            dst.Write("  ");dst.Write(Hcb.Ops[op]);
            if(h.IsPointer(p)){dst.Write(" @");dst.Write(Label(h.Target(p)));}
            else switch(op){
                case 1: dst.Write(" "+b[p+1]+" "+b[p+2]);break;
                case 3: int id=Binary.U16(b,p+1); dst.Write(" "+id+" "+h.Name(id));break;
                case 10:case 11:case 12: dst.Write(" "+h.Number(p));break;
                case 13: dst.Write(" 0x"+h.Target(p).ToString("X8"));break;
                case 14: dst.Write(" "+Literal(b,p+1,enc));break;
                case 15:case 17:case 21:case 23: dst.Write(" "+Binary.U16(b,p+1));break;
                case 16:case 18:case 22:case 24: dst.Write(" "+(sbyte)b[p+1]);break;
            }
            dst.WriteLine();
        }
    }
    static string[] Args(string s,int n){
        var a=s.Split(new[]{' ','\t'},StringSplitOptions.RemoveEmptyEntries);
        Binary.Check(a.Length==n,"需要 "+n+" 个参数。");return a;
    }
    static string Ident(string s){
        Binary.Check(s.Length>0&&s.Length<100&&s.All(c=>char.IsLetterOrDigit(c)||c=='_'),"标签或名称无效。");return s;
    }
    internal static Hcb Assemble(TextReader reader) {
        int line=0;var refs=new List<Tuple<int,string,int>>();var symbols=new Dictionary<string,int>();
        var api=new List<Api>(); string entry=null;var fields=new HashSet<string>();
        byte[] title=null,tail={0,0}; int globals=0,vol=0,mode=14,res=0;
        bool code=false; Encoding enc=Binary.Codec(932);
        using(var stream=new MemoryStream())using(var w=new BinaryWriter(stream)){
            w.Write(0);
            try{
                string s;
                while((s=reader.ReadLine())!=null){
                    line++;s=s.Trim();if(s.Length==0||s.StartsWith("#"))continue;
                    Binary.Check(stream.Length<Hcb.Max&&s.Length<=1048576,"源文件过大。");
                    if(code&&s.EndsWith(":",StringComparison.Ordinal)&&!s.Contains(" ")){
                        symbols.Add(Ident(s.Substring(0,s.Length-1)),(int)stream.Position);continue;
                    }
                    int cut=s.IndexOfAny(new[]{' ','\t'});
                    string k=cut<0?s:s.Substring(0,cut),v=cut<0?"":s.Substring(cut+1).Trim();
                    string[] a;
                    if(!code){
                        Binary.Check(k==".api"||fields.Add(k),"重复的头字段 "+k);
                        switch(k){
                            case ".fvas":Binary.Check(v=="1","版本不匹配。");break;
                            case ".encoding":enc=Binary.Codec(Parse(v));break;
                            case ".entry":entry=Ident(v);break;
                            case ".globals":a=Args(v,2);globals=Parse(a[0]);vol=Parse(a[1]);break;
                            case ".mode":a=Args(v,2);mode=Parse(a[0]);res=Parse(a[1]);break;
                            case ".title":title=Bytes(v,enc);break;
                            case ".tail":tail=Binary.ReadHex(v);break;
                            case ".api":a=Args(v,2);api.Add(new Api(Ident(a[0]),checked((byte)Parse(a[1]))));break;
                            case ".code":code=true;break;
                            default:throw new InvalidDataException("未知的头字段 "+k);
                        }
                        continue;
                    }
                    int op;
                    if(!Codes.TryGetValue(k,out op))throw new InvalidDataException("未知指令 "+k);
                    w.Write((byte)op);
                    if(op==2||op==6||op==7||(op==10&&v.StartsWith("@"))){
                        Binary.Check(v.StartsWith("@"),"目标应为 @标签。");
                        refs.Add(Tuple.Create((int)stream.Position,Ident(v.Substring(1)),line));w.Write(0);continue;
                    }
                    checked{
                        switch(op){
                            case 1:a=Args(v,2);w.Write((byte)Parse(a[0]));w.Write((byte)Parse(a[1]));break;
                            case 3:
                                int id;
                                if(v.Contains(" ")||v.Contains("\t")){
                                    a=Args(v,2);id=Parse(a[0]);
                                    Binary.Check(id>=0&&id<api.Count&&api[id].Name==a[1],"系统调用编号与名称不匹配。");
                                }else id=api.FindIndex(x=>x.Name==v);
                                Binary.Check(id>=0,"没有声明调用 "+v);w.Write((ushort)id);break;
                            case 10:w.Write(Parse(v));break;
                            case 11:w.Write((short)Parse(v));break;
                            case 12:w.Write((sbyte)Parse(v));break;
                            case 13:
                                if(v.StartsWith("0x"))w.Write(Parse(v));
                                else w.Write(float.Parse(v,CultureInfo.InvariantCulture));break;
                            case 14:Binary.WriteS(w,Bytes(v,enc));break;
                            case 15:case 17:case 21:case 23:w.Write((ushort)Parse(v));break;
                            case 16:case 18:case 22:case 24:w.Write((sbyte)Parse(v));break;
                            default:Binary.Check(v.Length==0,"此指令没有参数。");break;
                        }
                    }
                }
                Binary.Check(code&&fields.Contains(".fvas")&&title!=null&&entry!=null&&symbols.ContainsKey(entry),"缺少 FVAS 头、标题、代码或入口。");
                int end=(int)stream.Length;
                foreach(var fix in refs){
                    line=fix.Item3;Binary.Check(symbols.ContainsKey(fix.Item2),"未定义标签 "+fix.Item2);
                    stream.Position=fix.Item1;w.Write(symbols[fix.Item2]);
                }
                stream.Position=0;w.Write(end);stream.Position=end;w.Write(symbols[entry]);
                checked{
                    w.Write((ushort)globals);w.Write((ushort)vol);w.Write((byte)mode);w.Write((byte)res);
                    Binary.WriteS(w,title);w.Write((ushort)api.Count);
                    foreach(var fn in api){w.Write(fn.Args);Binary.WriteS(w,Encoding.ASCII.GetBytes(fn.Name));}
                }
                w.Write(tail);
                return new Hcb(stream.ToArray());
            }catch(Exception ex){throw new InvalidDataException("FVAS 第 "+line+" 行 · "+ex.Message,ex);}
        }
    }
}
}
