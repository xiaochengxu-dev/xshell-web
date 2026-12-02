param(
  [string]$Exe = (Join-Path $PSScriptRoot '..\..\xshell\target\release\xshell.exe'),
  [string]$HkHost = 'root@190.92.241.251',
  [string]$HkKey  = 'D:\xiaozhai.dev\qcloud\autional-hk\autional.pem',
  [string]$HkBin  = '/srv/sites/xiaochengxu/xshell/bin/xshell.exe',
  [switch]$NoUpload,
  [switch]$NoCommit
)

$ErrorActionPreference = 'Stop'
$site = Split-Path $PSScriptRoot -Parent
$Exe = [IO.Path]::GetFullPath($Exe)
if (-not (Test-Path $Exe)) { throw "exe 不存在：$Exe" }

$ver = (& $Exe --version) -join "`n"
if ($LASTEXITCODE -ne 0) { throw "读取版本失败" }
$version = ([regex]::Match($ver, 'XShell\s+([0-9]+\.[0-9]+\.[0-9]+)')).Groups[1].Value
if (-not $version) { throw "无法解析版本：$ver" }
$commit = ([regex]::Match($ver, 'commit\s+([0-9a-f]+)')).Groups[1].Value

$sha = (Get-FileHash $Exe -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item $Exe).Length
$now = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')

$latest = [ordered]@{
  version   = $version
  commit    = $commit
  releasedAt = $now
  file      = '/xshell.exe'
  url       = 'https://xshell.xiaochengxu.dev/xshell.exe'
  sha256    = $sha
  size      = $size
  minWindows = 'Windows 10 1809+'
  webview2  = $true
}
[IO.File]::WriteAllText((Join-Path $site 'latest.json'), (($latest | ConvertTo-Json) + "`n"), (New-Object System.Text.UTF8Encoding($false)))

Write-Host "version=$version commit=$commit size=$size"
Write-Host "sha256=$sha"

if (-not $NoUpload) {
  if (-not (Test-Path $HkKey)) { throw "HK 密钥不存在：$HkKey" }
  & ssh -i $HkKey -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null $HkHost "mkdir -p $(Split-Path $HkBin -Parent)"
  if ($LASTEXITCODE -ne 0) { throw "远程建目录失败" }
  & scp -i $HkKey -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null $Exe "${HkHost}:$HkBin"
  if ($LASTEXITCODE -ne 0) { throw "上传失败" }
  Write-Host "uploaded -> ${HkHost}:$HkBin"
}

if (-not $NoCommit) {
  git -C $site add latest.json
  git -C $site -c user.name='xiaochengxu-bot' -c user.email='bot@xiaochengxu.dev' commit -m "release: XShell $version"
  Write-Host "committed latest.json"
}
