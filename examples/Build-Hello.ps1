param([string]$Zig='zig',[string]$Out=[IO.Path]::Combine($PSScriptRoot,'Hello'))
$ErrorActionPreference='Stop'
$Include=Join-Path (Split-Path $PSScriptRoot -Parent) 'native'
New-Item -ItemType Directory -Path $Out -Force |Out-Null
$Dll=Join-Path $Out 'Hello.plugin.dll'
& $Zig cc -target x86-windows-gnu -shared -O2 -s "-I$Include" "$PSScriptRoot\Hello.c" -o $Dll
if($LASTEXITCODE){throw 'Cannot compile Hello.plugin.dll'}
$Info=[ordered]@{
  id='Hello'
  version='0.1.0'
  interface='FvpPlugin'
  abi_version=1
  arch='x86'
  games=@('iroseka-hd','irohika-hd','akaseka-hd','hoshimemo-hd','hoshimemo-eh-hd','astralair-fhd','astralair-finale-fhd')
  sha256=(Get-FileHash -LiteralPath $Dll -Algorithm SHA256).Hash.ToLowerInvariant()
}
$Info|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $Out 'plugin.json') -Encoding UTF8
Write-Output ('Hello.plugin.dll  '+$Info.sha256)
