using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;
namespace FvpStudio {
class Corpus {
  public static int Main(string[] paths){
    int fails=0;
    foreach(string root in paths){
      foreach(string path in Directory.GetFiles(root,"*.hcb").Concat(Directory.GetFiles(root,"*.chb"))){
        string file=path;
        if(File.Exists(path+".fvp-jump.original"))file=path+".fvp-jump.original";
        try{
          var h=Hcb.Open(file);
          int cp=Path.GetFileName(file).StartsWith(".")||file.EndsWith(".chb")?936:932;
          var s=new StringWriter();
          AssemblySource.Disassemble(h,cp,s);
          var t=AssemblySource.Assemble(new StringReader(s.ToString()));
          Binary.Check(t.Data.SequenceEqual(h.Data),"Roundtrip mismatch");
          int threads=0;int refs=0;
          for(int p=4;p<h.End;p=h.Next(p)){
            if(h.Data[p]==10&&h.IsPointer(p))refs++;
            if(h.Data[p]==3&&h.Name(Binary.U16(h.Data,p+1))=="ThreadStart")threads++;
          }
          Console.WriteLine("PASS {0} {1} instructions {2} strings {3}/{4} thread refs {5} api {6} translations",Path.GetFileName(file),h.Count,h.Strings,refs,threads,h.Calls.Length,h.Relocated);
        }catch(Exception ex){Console.WriteLine("FAIL "+Path.GetFileName(file)+" "+ex.Message);fails++;}
      }
    }
    return fails;
  }
}
}
