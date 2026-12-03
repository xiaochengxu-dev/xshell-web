param(
  [string]$Release = '',            # tag，如 v0.4.1；留空 = GitHub latest release
  [string]$Repo = 'xiaochengxu-dev/XShell',
  [string]$SiteHost = 'xshell.xiaochengxu.dev',
  [string]$HkHost = 'root@190.92.241.251',
  [string]$HkKey = 'D:\xiaozhai.dev\qcloud\autional-hk\autional.pem',
  [switch]$DryRun
)

# 手动兜底：不等 webhook / timer，直接让香港同步一次并验证。
#
# 现在二进制是「版本化 + 302」：/xshell.exe 302 到 /dl/xshell-<version>.exe（不可变）。
# 所以本地构建**不再直接发布**——先打 tag 发 GitHub Release，再由服务器从 Release 资产同步，
# 避免出现「站点上的 exe 和 Release 资产不是同一份字节」的老问题。

$ErrorActionPreference = 'Stop'

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw '需要 gh CLI' }
$tag = if ($Release) { $Release } else { (gh release view -R $Repo --json tagName | ConvertFrom-Json).tagName }
if (-not $tag) { throw '拿不到 tag' }
$version = $tag.TrimStart('v')
Write-Host "目标：$tag（version=$version）"

# 期望的 SHA256 直接取 Release 资产里的 SHA256SUMS.txt（本机能连 GitHub）
$sums = (curl.exe -fsSL --max-time 60 "https://github.com/$Repo/releases/download/$tag/SHA256SUMS.txt") -join "`n"
$expected = ($sums.Trim() -split '\s+')[-1].ToLower()
if ($expected.Length -ne 64) { throw "SHA256SUMS.txt 解析异常：$sums" }
Write-Host "Release 资产 sha256=$expected"

if ($DryRun) { Write-Host "DryRun：会 ssh $HkHost 'systemctl start xshell-sync.service' 并轮询 $SiteHost"; return }

$sshOpts = @('-i', $HkKey, '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null')
& ssh @sshOpts $HkHost 'systemctl start xshell-sync.service'
if ($LASTEXITCODE -ne 0) { throw '触发同步失败（ssh）' }

$deadline = (Get-Date).AddSeconds(120)
$live = $null
while ((Get-Date) -lt $deadline) {
  try {
    $live = (Invoke-WebRequest "https://$SiteHost/latest.json?t=$([guid]::NewGuid().ToString('N'))" -UseBasicParsing -TimeoutSec 15).Content | ConvertFrom-Json
    if ($live.version -eq $version) { break }
  } catch { }
  Start-Sleep -Seconds 5
}
if (-not $live -or $live.version -ne $version) { throw "站点版本还是 $(if ($live) { $live.version } else { '未知' })（期望 $version）" }
if ($live.sha256 -ne $expected) { throw "站点 sha256=$($live.sha256) 与 Release 的 $expected 不一致" }

# 跟随 302 实际下载一次，确认下载链与清单一致
$tmp = Join-Path $env:TEMP ("xshell-" + [guid]::NewGuid().ToString('N') + ".exe")
& curl.exe -fsSL --max-time 180 -o $tmp "https://$SiteHost/xshell.exe"
$got = (Get-FileHash $tmp -Algorithm SHA256).Hash.ToLower()
Remove-Item $tmp -Force
if ($got -ne $expected) { throw "下载文件 sha256=$got 与 Release 的 $expected 不一致" }

Write-Host "同步完成：$SiteHost -> $version（sha256=$got，302 -> /dl/xshell-$version.exe）"
