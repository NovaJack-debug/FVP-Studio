# Build from a clean checkout with build.ps1 -Test before packaging.
param([string]$OutputDirectory)
$ErrorActionPreference='Stop'
$version=(Get-Content -Raw -LiteralPath "$PSScriptRoot\VERSION").Trim()
if($version -notmatch '^[0-9]+\.[0-9]+$'){throw 'Invalid release version'}
if(!$OutputDirectory){$OutputDirectory=Join-Path $PSScriptRoot "dist\FVP-Studio-$version"}
$exe=Join-Path $PSScriptRoot 'out\FVP-Studio.exe'
if((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion -ne $version){throw 'Rebuild the launcher first'}
$files=[ordered]@{'FVP-Studio.exe'=$exe}
foreach($p in 'README.md','BUILD.md','CHANGELOG.md','PLUGIN.md','LICENSE','VERSION','docs/text-zh.png','docs/text-ja.png','native/fvp_plugin.h','native/LICENSE-Text-Jump.txt','examples/Hello.c','examples/Build-Hello.ps1','examples/Hello.fvpmod'){
    $files[$p]=Join-Path $PSScriptRoot $p
}
foreach($p in 'Hello.plugin.dll','plugin.json'){
    $files["examples/Hello/$p"]=Join-Path $PSScriptRoot "build\Example\Hello\$p"
}
$plugin=Get-Content -Raw -LiteralPath $files['examples/Hello/plugin.json'] |ConvertFrom-Json
if($plugin.sha256 -ne (Get-FileHash -LiteralPath $files['examples/Hello/Hello.plugin.dll']).Hash){throw 'Rebuild the plugin example'}
foreach($file in $files.Values){
    $item=Get-Item -LiteralPath $file
    if($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw "Unexpected input $file"}
}
if(Test-Path -LiteralPath $OutputDirectory){throw 'Choose a new output folder to preserve previous files'}
$dir=(New-Item -ItemType Directory -Path $OutputDirectory).FullName
$zip=Join-Path $dir "FVP-Studio-$version-Windows-x64.zip"
$single=Join-Path $dir 'FVP-Studio.exe'
Copy-Item -LiteralPath $exe -Destination $single
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::Open($zip,[IO.Compression.ZipArchiveMode]::Create)
try{
    foreach($key in $files.Keys){
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$files[$key],$key)|Out-Null
    }
}finally{$archive.Dispose()}
$archive=[IO.Compression.ZipFile]::OpenRead($zip)
try{
    if($archive.Entries.Count -ne $files.Count){throw 'Unexpected file count'}
    foreach($key in $files.Keys){
        $stream=$archive.GetEntry($key).Open()
        try{$hash=(Get-FileHash -InputStream $stream -Algorithm SHA256).Hash}finally{$stream.Dispose()}
        if($hash -ne (Get-FileHash -LiteralPath $files[$key] -Algorithm SHA256).Hash){throw "Invalid archive entry $key"}
    }
}finally{$archive.Dispose()}
$lines=foreach($file in $single,$zip){
    (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()+'  '+[IO.Path]::GetFileName($file)
}
[IO.File]::WriteAllLines((Join-Path $dir 'SHA256SUMS.txt'),[string[]]$lines,[Text.Encoding]::ASCII)
$lines
