using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Security.Cryptography;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.Threading;

namespace FvpStudio {
internal sealed class Profile {
    internal readonly string Id, Title, Exe, Script, Chinese, Digest;
    Profile(string id,string title,string exe,string jp,string hash,string cn=null){
        Id=id;Title=title;Exe=exe+".exe";Script=jp+".hcb";Digest=hash;
        Chinese=cn??"."+Script;
    }
    internal static readonly Profile[] All={
        new Profile("iroseka","五彩斑斓的世界 HD","iroseka_HD","iroseka","CACDBE6BA9BB90B3818E0AC748B391681D5483DB406B90EA7319204E0C3AB90A"),
        new Profile("irohika","五彩斑斓的曙光 HD","irohika_HD","irohika","ADB556478AD608A3A0321F7D3B6E7E3C8394C648CA4758FEA80E2AC0C683A492"),
        new Profile("akaseka","你朱眸里的五彩世界 HD","akaseka_HD","akaseka","1747E616FD567CF08C038342422B1707A799DB409D6772413FF38A010D0CF74F"),
        new Profile("hoshi","星空的记忆 HD","Hoshimemo_HD","Hoshimemo_HD","D195C8916BA32089347B79E0EE24C505A6CD2CD230C6F3B1D97584C9FA9F8B0C"),
        new Profile("hoshi-eh","星空的记忆 Eternal Heart HD","HoshimemoEH_HD","HoshimemoEH_HD","91AD9F6B0A87A48E5DB088EA87E4DDB02A72E0BE9468266068996A5BFD6B98F0"),
        new Profile("astral","星辰恋曲的白色永恒 FHD","WhiteEternity_FHD","WhiteEternity","844AA56F149D0459A9862060F9B810B45AB64600C21E6DC09B261F7BFBB3FCC5","WhiteEternity-CN.chb"),
        new Profile("finale","星辰恋曲的白色永恒 Finale FHD","AstralAir_FHD_Finale","AstralAirFinale","F98CA060CBE6D410AC95B81B60406517741F402E2C8AC89803D9293A25BF52C5","AstralAir_FHD_Finale-CN.chb")
    };
    internal static Profile Find(string path){
        var matches=All.Where(x=>File.Exists(Path.Combine(path,x.Exe))).ToArray();
        Binary.Check(matches.Length==1,"请选择仅含一款受支持的原版 FVP HD 引擎的目录。");
        return matches[0];
    }
    internal string SelectScript(string path,bool chinese){
        string script=Path.Combine(path,chinese?Chinese:Script);
        if(chinese&&File.Exists(script+".fvp-jump.original"))script+=".fvp-jump.original";
        Binary.Check(File.Exists(script),"未找到对应脚本 "+Path.GetFileName(script));return script;
    }
    internal byte[] Engine(string path){
        foreach(string name in new[]{Exe,Path.Combine(".rwbench",Path.GetFileNameWithoutExtension(Exe)+".original"),Path.Combine(".fvp-host","engine.original")}){
            string file=Path.Combine(path,name);if(!File.Exists(file)||new FileInfo(file).Length>2097152)continue;
            byte[] image=File.ReadAllBytes(file);
            if(Files.Hash(image)==Digest)return image;
        }
        throw new InvalidDataException(Title+" 的 EXE 版本未通过校验。请使用支持的原版文件。");
    }
    internal static int Width(int mode){switch(mode){case 14:return 1920;case 16:return 2560;case 17:return 3840;default:throw new InvalidDataException("运行支持 0x0E、0x10、0x11。当前脚本为 0x"+mode.ToString("X2"));}}
    internal static int Height(int mode){return Width(mode)*9/16;}
    static void Expect(byte[] b,int pos,string bytes){Binary.Check(Binary.Hex(b,pos,bytes.Length/2)==bytes,"引擎布局不匹配，位置 "+pos.ToString("X"));}
    // Use a named static renderer import in the Studio copy only. These sites are
    // identical in the seven SHA-256 allowlisted builds. No live process changes.
    static void RendererImports(byte[] b,int sec,bool text,bool extensions){
        const int at=0x7cfa8, rva=0x7e5a8, img=0x400000;
        Expect(b,at,new string('0',128));
        Expect(b,0x7bdbc,"68D70700000000000000000034D80700F8D20500");
        Expect(b,0x7c168,"22D8070000000000");
        Expect(b,0x45b2c,"FF25F8D24500");
        Expect(b,0x1d8,"00D005003C030000");
        // Keep the .rdata tail read-only after import resolution.
        Binary.Put32(b,sec+8,0x215a8+64);
        Binary.Put32(b,0x1dc,rva+32-0x5d000);
        Binary.Put32(b,0x7bdbc,rva);
        Binary.Put32(b,0x7bdcc,rva+16);
        foreach(int off in new[]{at,at+16}){
            Binary.Put32(b,off,0x7d822);
            Binary.Put32(b,off+4,rva+32);
            Binary.Put32(b,off+8,rva+48);
        }
        Encoding.ASCII.GetBytes("FvpCompose\0").CopyTo(b,at+34);
        Encoding.ASCII.GetBytes("FvpStartup\0").CopyTo(b,at+50);
        Binary.Put32(b,0x45b2e,img+rva+16);
        if(extensions){
            Expect(b,0x4847d,"FF15ACD14500");
            Binary.Put32(b,0x4847f,img+rva+24);
        }
        if(!text)return;
        Expect(b,0x23950,"83EC14807C2420008B54241C");
        // Three built-in glyph calls (ruby, base, plain). Leave image glyphs alone.
        foreach(int pos in new[]{0x3249a,0x325ae,0x328a0}){
            Expect(b,pos,"8BCEE8");
            Binary.Check(pos+0x400c00+7+Binary.I32(b,pos+3)==0x424550,"字形合成函数不匹配。");
            b[pos]=0x56;b[pos+1]=0xff;b[pos+2]=0x15;
            Binary.Put32(b,pos+3,img+rva+20);
        }
    }
    internal byte[] Player(string path,bool text=false,bool extensions=false){
        var b=Engine(path);
        // FVP HD 2.6, fixed-base x86. Use zero padding in the read-only constant section.
        int sec=Binary.I32(b,60)+248+40;
        Expect(b,sec,"2E72646174610000");
        Binary.Check(Binary.I32(b,sec+12)==0x5d000&&Binary.I32(b,sec+20)==0x5ba00&&Binary.I32(b,sec+16)==0x21600&&Binary.I32(b,sec+8)<=0x21560,"只读数据段无法容纳扩展表。");
        const int dest=0x7cf60, va=0x47e560;
        Expect(b,0x5c588,"800738048007B004"); Expect(b,dest,new string('0',144));
        Expect(b,0x3840d,"7C0583F810720233C0");
        Buffer.BlockCopy(b,0x5c550,b,dest,64);
        Binary.Put16(b,dest+64,2560); Binary.Put16(b,dest+66,1440);
        Binary.Put16(b,dest+68,3840); Binary.Put16(b,dest+70,2160);
        Binary.Put32(b,sec+8,0x21560+72);
        foreach(int at in new[]{0x3841a,0x3842b,0x38438,0x3844b}){
            int add=at==0x3842b||at==0x3844b?2:0;
            Binary.Check(Binary.I32(b,at)==0x45db50+add,"分辨率引用不匹配。");
            Binary.Put32(b,at,va+add);
        }
        b[0x38411]=18;
        // Preserve the existing module-directory branch, including /save subfolder.
        Expect(b,0x41bba,"803F00747B53"); b[0x41bbd]=0xeb;
        // Explicitly import the bundled game renderer only in the private copy.
        Expect(b,0x7c234,"643364392E646C6C00");
        Expect(b,0x7cb1c,"47444933322E646C6C00");
        var dll=Encoding.ASCII.GetBytes("FvHD.dll\0");
        dll.CopyTo(b,0x7c234);dll.CopyTo(b,0x7cb1c);
        if(text||extensions)RendererImports(b,sec,text,extensions);
        // The native exit prompt is ANSI, independent of the scenario code page.
        Expect(b,0x5cef8,"8F4997B982B582C482E082E682EB82B582A282C582B782A9814800");
        if(Encoding.Default.CodePage!=932){
            byte[] msg=Encoding.Default.GetBytes(Encoding.Default.CodePage==936||Encoding.Default.CodePage==65001?"确定退出游戏？":"Exit game?");
            Array.Clear(b,0x5cef8,27);msg.CopyTo(b,0x5cef8);
        }
        return b;
    }
}
internal static class Files {
    internal static string Hash(byte[] b){using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(b)).Replace("-","");}
    internal static string Full(string path){
        Binary.Check(!string.IsNullOrWhiteSpace(path),"路径不能为空。");
        string full=Path.GetFullPath(path.Trim());
        return full.Length==Path.GetPathRoot(full).Length?full:full.TrimEnd(Path.DirectorySeparatorChar,Path.AltDirectorySeparatorChar);
    }
    internal static bool Within(string path,string root){
        string p=Full(path),d=Full(root);return p.Equals(d,StringComparison.OrdinalIgnoreCase)||p.StartsWith(d.TrimEnd('\\')+"\\",StringComparison.OrdinalIgnoreCase);
    }
    internal static void NoLink(string path){
        for(DirectoryInfo dir=new DirectoryInfo(Path.GetFullPath(path));dir!=null;dir=dir.Parent){
            if(dir.Exists&&(dir.Attributes&FileAttributes.ReparsePoint)!=0)throw new IOException("工作区含目录链接，请选用独立的本地目录。");
        }
    }
    internal static void RequireOutput(string path){
        Binary.Check(!Within(path,Path.Combine(Path.GetPathRoot(Path.GetFullPath(path)),"galgame")),"此游戏库仅供读取，请把输出保存到独立目录。");
        NoLink(Path.GetDirectoryName(Path.GetFullPath(path)));
        if(File.Exists(path))Binary.Check((File.GetAttributes(path)&FileAttributes.ReparsePoint)==0,"不能写入文件链接。");
    }
    internal static void Atomic(string path,Action<Stream> write,bool replace){
        path=Path.GetFullPath(path);RequireOutput(path);
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        string temp=path+"."+Guid.NewGuid().ToString("N").Substring(0,10)+".tmp";
        try{
            using(var f=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){write(f);f.Flush(true);}
            if(replace&&File.Exists(path))File.Replace(temp,path,null);
            else File.Move(temp,path);
        }finally{if(File.Exists(temp))File.Delete(temp);}
    }
    internal static void Write(string path,byte[] data,bool replace=false){
        Atomic(path,s=>s.Write(data,0,data.Length),replace);
    }
    internal static void Text(string path,string text,bool replace=false){Write(path,new UTF8Encoding(false).GetBytes(text),replace);}
    internal static byte[] Resource(string name){
        using(var stream=typeof(Files).Assembly.GetManifestResourceStream(name)){
            Binary.Check(stream!=null,"缺少内置组件 "+name);
            using(var buffer=new MemoryStream()){stream.CopyTo(buffer);return buffer.ToArray();}
        }
    }
    internal static string SafeName(string s){
        Binary.Check(!string.IsNullOrWhiteSpace(s)&&s.Length<68&&s!="."&&s!=".."&&s.IndexOfAny(Path.GetInvalidFileNameChars())<0&&s.TrimEnd(' ','.')==s,"文件名或存档分组不合法。");
        string stem=s.Split('.')[0].ToUpperInvariant();
        Binary.Check(!System.Text.RegularExpressions.Regex.IsMatch(stem,@"^(AUX|CON|NUL|PRN|COM[0-9]|LPT[0-9])$"),"不能使用系统保留名称。");
        return s;
    }
}
}
