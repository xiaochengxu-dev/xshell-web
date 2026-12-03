param(
  [string]$Release = '',          # tag，例如 v0.4.1；留空 = 取远端 latest release
  [string]$Exe = '',              # 指定本地 exe（仅调试用；默认从 GitHub Release 取官方资产）
  [string]$Repo = 'xiaochengxu-dev/XShell',
  [string]$HkHost = 'root@190.92.241.251',
  [string]$HkKey  = 'D:\xiaozhai.dev\qcloud\autional-hk\autional.pem',
  [string]$HkBin  = '/srv/sites/xiaochengxu/xshell/bin/xshell.exe',
  [switch]$NoUpload,
  [switch]$NoCommit,
  [switch]$DryRun
)

# 把「GitHub Release 的官方资产」同步到站点：最新版页面 / 下载文件永远与 Release 同一份。
# 早先的做法是拿本地 target/release 的构建去发布，结果站点上的 exe 与 Release 资产不是同一个
# 二进制（大小、SHA256 都不同）——两个哈希同时在传，用户没法校验。

$ErrorActionPreference = 'Stop'
$site = Split-Path $PSScriptRoot -Parent
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-ExeVersion([string]$path) {
  $out = Join-Path $env:TEMP ('xs-ver-' + [guid]::NewGuid().ToString('N') + '.txt')
  Start-Process -FilePath $path -ArgumentList '--version' -Wait -NoNewWindow -RedirectStandardOutput $out
  return (Get-Content $out -Raw)
}

# ---- 1. 取二进制 ----
if ($Exe) {
  $Exe = [IO.Path]::GetFullPath($Exe)
  if (-not (Test-Path -LiteralPath $Exe)) { throw "exe 不存在：$Exe" }
  $text = Get-ExeVersion $Exe
  $version = ([regex]::Match($text, 'XShell\s+([0-9]+\.[0-9]+\.[0-9]+)')).Groups[1].Value
  $commit = ([regex]::Match($text, 'commit\s+([0-9a-f]+)')).Groups[1].Value
  $releasedAt = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
  $tag = "v$version"
  Write-Host "来源：本地构建 $Exe"
}
else {
  if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw '需要 gh CLI（或改用 -Exe 指定本地文件）' }
  $tag = if ($Release) { $Release } else { (gh release view -R $Repo --json tagName | ConvertFrom-Json).tagName }
  $meta = gh release view $tag -R $Repo --json tagName,publishedAt,assets | ConvertFrom-Json
  $tmp = Join-Path $env:TEMP ('xshell-publish-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  gh release download $tag -R $Repo -D $tmp -p xshell.exe -p SHA256SUMS.txt --clobber
  $Exe = Join-Path $tmp 'xshell.exe'
  $expected = (((Get-Content (Join-Path $tmp 'SHA256SUMS.txt') -Raw).Trim()) -split '\s+')[-1]
  $actual = (Get-FileHash $Exe -Algorithm SHA256).Hash.ToLower()
  if ($expected -ne $actual) { throw "Release 资产与 SHA256SUMS 不一致：$expected vs $actual" }
  $version = $tag.TrimStart('v')
  $commit = ([regex]::Match((Get-ExeVersion $Exe), 'commit\s+([0-9a-f]+)')).Groups[1].Value
  $releasedAt = ([datetime]$meta.publishedAt).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
  Write-Host "来源：GitHub Release $tag（资产哈希已与 SHA256SUMS.txt 对上）"
}

$sha = (Get-FileHash -LiteralPath $Exe -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item -LiteralPath $Exe).Length
Write-Host "version=$version commit=$commit size=$size"
Write-Host "sha256=$sha"

if ($DryRun) { Write-Host 'DryRun：不写 latest.json、不上传、不提交'; return }

# ---- 2. latest.json（站点唯一的数据来源：版本 / 大小 / SHA256 / 下载地址）----
$latest = [ordered]@{
  version    = $version
  tag        = $tag
  commit     = $commit
  releasedAt = $releasedAt
  file       = '/xshell.exe'
  url        = 'https://xshell.xiaochengxu.dev/xshell.exe'
  sha256     = $sha
  size       = $size
  minWindows = 'Windows 10 1809+'
  webview2   = $true
}
$latestPath = Join-Path $site 'latest.json'
[System.IO.File]::WriteAllText($latestPath, (($latest | ConvertTo-Json) + "`n"), $utf8)
Write-Host "已更新 latest.json"

# ---- 3. 上传二进制到香港服务器（nginx alias 到 /xshell.exe）----
if (-not $NoUpload) {
  if (-not (Test-Path -LiteralPath $HkKey)) { throw "HK 密钥不存在：$HkKey" }
  # ssh/scp 会把「known_hosts 已更新」这类提示打到 stderr；PowerShell 5.1 在
  # $ErrorActionPreference='Stop' 下会把它当终止错误，所以这一段临时放宽、自己看退出码。
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & ssh -i $HkKey -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null $HkHost "mkdir -p $(Split-Path $HkBin -Parent)"
    if ($LASTEXITCODE -ne 0) { throw '远程建目录失败' }
    & scp -i $HkKey -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null $Exe "${HkHost}:$HkBin"
    if ($LASTEXITCODE -ne 0) { throw '上传失败' }
    Write-Host "uploaded -> ${HkHost}:$HkBin"
  }
  finally {
    $ErrorActionPreference = $prev
  }
}

# ---- 4. 提交 latest.json（push 后由 webhook 发布站点）----
if (-not $NoCommit) {
  git -C $site add latest.json
  git -C $site -c user.name='xiaochengxu-bot' -c user.email='bot@xiaochengxu.dev' commit -m "release: XShell $version" | Out-Null
  Write-Host '已提交 latest.json（记得 git push）'
}
