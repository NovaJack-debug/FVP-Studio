param([string]$ZigRoot=$env:ZIG_ROOT,[switch]$NativeOnly,[switch]$ManagedOnly,[switch]$Test)
$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
try{
 foreach($p in 'build','out'){New-Item -Path $p -ItemType Directory -Force |Out-Null}
 if(!$ManagedOnly){
    if(!$ZigRoot){$ZigRoot=Split-Path -Parent (Get-Command zig.exe -CommandType Application -ErrorAction Stop).Source}
    $ZigRoot=(Resolve-Path -LiteralPath $ZigRoot).Path
    if(!(Test-Path "$ZigRoot\zig.exe")){ throw 'Pass -ZigRoot pointing to Zig 0.14.x' }
    $env:ZIG_GLOBAL_CACHE_DIR="$PSScriptRoot\build\zig"
    node native/generate.cjs "$ZigRoot\lib\libc\include\any-windows-any\d3d9.h"
    if($LASTEXITCODE){throw 'D3D9 interfaces'}
    & "$ZigRoot\zig.exe" cc -target x86-windows-gnu -O2 -s -shared -Inative build/forward.c native/exports.def -luser32 -lgdi32 -lbcrypt -o build/FvHD.dll
    if($LASTEXITCODE){throw 'FVP renderer compile'}
    node native/verify-exports.cjs
    if($LASTEXITCODE){throw 'FVP renderer exports'}
    foreach($entry in @(@("high_dpi","HighDPI"),@("window_fix","WindowFix"))){
        & "$ZigRoot\zig.exe" cc -target x86-windows-gnu -O2 -s -shared -Inative "native/$($entry[0]).c" -luser32 -o "build/$($entry[1]).plugin.dll"
        if($LASTEXITCODE){throw 'Built-in plugin compile'}
    }
    if($Test){
        & "$ZigRoot\zig.exe" cc -target x86-windows-gnu -O2 -s -Inative tests/TextTests.c -luser32 -lgdi32 -o build/TextTests.exe
        if($LASTEXITCODE){throw 'Text tests compile'}
        & .\build\TextTests.exe
        if($LASTEXITCODE){throw 'Text tests failed'}
        & "$ZigRoot\zig.exe" cc -target x86-windows-gnu -O2 -s -Inative tests/Host.c -lbcrypt -o build/HostTest.exe
        if($LASTEXITCODE){throw 'Host fixture compile'}
        & .\examples\Build-Hello.ps1 -Zig "$ZigRoot\zig.exe" -Out "$PSScriptRoot\build\Example\Hello"
        Copy-Item -LiteralPath .\examples\Hello.fvpmod -Destination .\build\Example\Hello.fvpmod -Force
    }
 }
 if($NativeOnly){return}
 $fx="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
 $opts=@('/nologo','/optimize+','/platform:x64','/codepage:65001','/warn:4',"/lib:$fx\WPF",
   '/r:PresentationCore.dll','/r:PresentationFramework.dll','/r:WindowsBase.dll','/r:System.Xaml.dll','/r:System.Drawing.dll',
   '/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll',
   '/resource:build\FvHD.dll,FvHD.dll','/resource:VERSION,VERSION','/resource:native\LICENSE-Text-Jump.txt,LICENSE-Text-Jump.txt','/resource:LICENSE,LICENSE',
   '/resource:build\HighDPI.plugin.dll,HighDPI.plugin.dll','/resource:build\WindowFix.plugin.dll,WindowFix.plugin.dll')
 Get-ChildItem src -Filter '*.xaml' |ForEach-Object {$opts+=('/resource:'+$_.FullName+','+$_.Name)}
 $files=@(Get-ChildItem src -Filter '*.cs' |ForEach-Object {$_.FullName})
 & "$fx\csc.exe" /nologo /platform:x64 "/lib:$fx\WPF" /r:PresentationCore.dll /r:PresentationFramework.dll /r:WindowsBase.dll /r:System.Xaml.dll /out:build\MakeIcon.exe src\Brand.cs
 if($LASTEXITCODE){throw 'Icon utility'}
 & .\build\MakeIcon.exe build\Studio.ico
 if($LASTEXITCODE){throw 'Icon generation'}
 $opts+='/win32icon:build\Studio.ico'
 & "$fx\csc.exe" @opts /target:winexe /out:out\FVP-Studio.exe /main:FvpStudio.Program @files
 if($LASTEXITCODE){throw 'Studio compile'}
 & "$fx\csc.exe" @opts /target:exe /out:build\FvpCli.exe /main:FvpStudio.Program @files
 if($LASTEXITCODE){throw 'Console compile'}
 if($Test){
    & "$fx\csc.exe" /nologo /codepage:65001 /optimize+ /out:build\Corpus.exe src\Hcb.cs src\Assembly.cs tests\Corpus.cs
    if($LASTEXITCODE){throw 'Corpus compile'}
    & "$fx\csc.exe" @opts /target:exe /out:build\Verify.exe /main:FvpStudio.Verify @files tests\Verify.cs
    if($LASTEXITCODE){throw 'Test compile'}
    & .\build\Verify.exe
    if($LASTEXITCODE){throw 'Self-test failure'}
 }
}finally{Pop-Location}
