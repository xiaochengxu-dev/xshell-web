# XShell 站点（xshell.xiaochengxu.dev）

XShell 的产品页 + 唯一安装入口。**没有版本列表，没有历史包**：`/xshell.exe` 永远是最新构建。

## 目录

```
index.html          产品页
latest.json         版本 / sha256 / 大小 / 下载地址（**服务器定时生成**；仓库里这份只是兜底）
assets/             css / js / 图标
tools/publish-xshell.ps1   手动兜底（触发香港同步并校验）
404.html
robots.txt / sitemap.xml
```

## 二进制放哪（版本化 + 302）

二进制**不入库**，每个版本一个**不可变**文件：

```
/srv/sites/xiaochengxu/xshell/dl/xshell-0.4.1.exe   ← 一次写入，之后永不改动
/srv/sites/xiaochengxu/xshell/live/redirect.conf    ← /xshell.exe → 302 → /dl/xshell-<version>.exe
/srv/sites/xiaochengxu/xshell/live/latest.json      ← 版本 / 大小 / sha256 / 下载地址 / 更新日志
```

好处：下载中的连接不会被换版本影响、断点续传安全、`/dl/` 可给一年 `immutable` 缓存；
`/xshell.exe` 的 302 带 `no-store`，永远指向当前版本。nginx 改动见文末「一次性改动记录」。

## 发布最新版（自动，无需每次手动跑）

```
xshell 仓库打 tag → GitHub Release
  ├─ 秒级：GitHub release 事件 → webhook.xiaochengxu.dev → mf01 触发下面的同步脚本
  └─ 兜底：香港 systemd timer 每 15 分钟自己拉一次
       → 下载 Release 资产 + SHA256SUMS.txt → 校验哈希 → 原子替换 bin/xshell.exe
       → 重写 live/latest.json → 页面上的版本 / 大小 / SHA256 与下载文件永远一致
```

触发方在 webhook 仓（`config/projects.json` 的 `xshell` 项目，`events: ["release"]`，
流水线 `projects/xshell-release.sh`）；它只发 `systemctl start xshell-sync.service` 并验证线上版本，
**不搬二进制**——mf01 在境内，拉 github.com 的资产会超时。

`ops/servers/hk/xshell/sync/xshell-sync-release.py`（服务器上位于 `/srv/sites/xiaochengxu/xshell/sync/`）：

- tag 与本地 state 相同 → 直接退出（例行一次只花 1 次 GitHub API，不会触发限流）；
- 哈希对不上 / 资产缺失 → 不动线上文件；
- Release 比本地旧 → 跳过，不降级。

排障与手动触发：

```bash
systemctl list-timers xshell-sync.timer --all   # 下一次触发时间
systemctl start xshell-sync.service             # 立刻同步一次
journalctl -u xshell-sync.service -n 30         # 最近的日志
```

手动兜底（不等 webhook / timer，或排查时）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1                  # 取 GitHub latest release，校验后上传并更新 latest.json
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1 -DryRun          # 只打印会写什么，不动线上
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1 -Release v0.4.1  # 指定某个 tag
```

## 一次性改动记录（2026-12-03）

- `latest.json` 从「站点仓库里的静态文件」改为「服务器 `live/` 下的生成文件」：
  `/srv/sites/xiaochengxu/nginx.conf` 的 `location = /latest.json` 指向 `live/`，
  备份 `nginx.conf.bak-20261203-live-latest`。
- `/xshell.exe` 从「alias 到 bin 文件」改为「`include live/redirect.conf` + 302 到 `/dl/`」，
  并新增 `/dl/` 静态段（一年 immutable）；备份 `nginx.conf.bak-20261203-versioned-dl`。
  两次改动都在 `xiaochengxu-static` 容器里 `nginx -t` 通过后 reload。
- 页面新增「本次更新内容」折叠块：`latest.json.notes`（Release body 截断 4000 字）+ `notesUrl`。
- 站点静态文件由 webhook.xiaochengxu.dev 部署（push → 边缘 nginx → 静态容器），不保留历史版本。
