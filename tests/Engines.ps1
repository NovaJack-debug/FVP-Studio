# Offline validation only. Never starts any game.
param([Parameter(Mandatory=$true)][string[]]$Games,[switch]$Corpus)
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
$Cli=Join-Path $Root 'build\FvpCli.exe'
$Mod=Join-Path $Root 'build\Example\Hello.fvpmod'
$TestHome=Join-Path $Root 'build\EngineTests'
if(!(Test-Path -LiteralPath $Mod)){throw 'Run build.ps1 -Test first.'}
if($Corpus){
    & "$Root\build\Corpus.exe" @Games
    if($LASTEXITCODE){throw 'Script roundtrip failed'}
}
foreach($Game in $Games){
    $hashes=@()
    $staged=@()
    foreach($mode in 'base','text','plugins','both'){
        $opts=@('prepare',$Game,'--home',$TestHome,'--sample','--cp','936','--size','2160')
        $wantsText=$mode -in 'text','both'
        $wantsPlugins=$mode -in 'plugins','both'
        if($wantsText){$opts+='--sharp'}
        if($wantsPlugins){$opts+=@('--mod',$Mod,'--early-dpi','--window-fix')}
        $output=& $Cli @opts
        if($LASTEXITCODE){throw ('Prepare failed '+$mode)}
        $file=$output[-1]
        $work=Split-Path -LiteralPath $file
        $cfg=Get-Content -LiteralPath "$work\FvHD.ini" -Encoding Unicode
        if(($cfg -contains 'Text=1') -ne $wantsText){throw 'Wrong text mode'}
        if($cfg -notcontains 'Scene=3840' -or $cfg -notcontains 'Logic=1920'){throw 'Wrong composition mode'}
        $image=[IO.File]::ReadAllBytes($file)
        if(($image[0x3249a] -eq 0x56) -ne $wantsText){throw 'Unexpected text path'}
        if(([BitConverter]::ToInt32($image,0x4847f) -eq 0x47e5c0) -ne $wantsPlugins){throw 'Unexpected plugin path'}
        if($wantsPlugins){
            $loaded=Get-ChildItem -LiteralPath "$work\.studio-plugins" -File -Filter '*.plugin.dll'
            if($loaded.Count -ne 3){throw 'Missing staged plugins'}
            foreach($dll in $loaded){
                $source=if($dll.Name -eq 'Hello.plugin.dll'){"$Root\build\Example\Hello\$($dll.Name)"}else{"$Root\build\$($dll.Name)"}
                if((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $dll.FullName).Hash){throw 'Staged plugin mismatch'}
            }
        }
        if(@(Get-ChildItem -LiteralPath $work -File -Filter '*.bin').Count){throw 'Unexpected game archive'}
        $hashes+=(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
        $staged+=(Get-FileHash -LiteralPath "$work\Studio.hcb" -Algorithm SHA256).Hash
    }
    if(@($hashes|Sort-Object -Unique).Count -ne 4){throw 'Player modes did not differ'}
    if(@($staged|Sort-Object -Unique).Count -ne 1){throw 'Script unexpectedly changed when toggling features'}
    Write-Output ("PASS "+(Split-Path -Path $Game -Leaf)+" | 4 modes, 1 script, 3 plugins")
}
