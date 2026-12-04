# AGENTS.md · XShell 站点

> 打开本仓先读这一页。**公开仓库**：`git push main` = 发布页面到 <https://xshell.xiaochengxu.dev>
> （流水线 `webhook/projects/xshell-web.sh`）。它是 XShell 的**唯一安装入口**。

## 发版：不用手动跑任何东西

xshell 仓库打 tag 之后，站点会自动跟上，两条路：

- **秒级**：GitHub 的 `release` 事件 → `webhook.xiaochengxu.dev` → mf01 跑
  `webhook` 仓的 `projects/xshell-release.sh`，它只 `systemctl start xshell-sync.service`
  再验证线上版本（**不搬二进制**）。
- **兜底**：香港 systemd timer 每 15 分钟自己跑 `ops/servers/hk/xshell/sync/xshell-sync-release.py`：

1. 拉 `releases/latest`，tag 与本地 state 相同就直接退出；
2. 下载 `xshell.exe` + `SHA256SUMS.txt`，哈希对不上就不动线上文件；
3. 原子替换 `/srv/sites/xiaochengxu/xshell/bin/xshell.exe`；
4. 重写 `/srv/sites/xiaochengxu/xshell/live/latest.json`（nginx 的 `/latest.json` 指向它）。

所以本仓的 `latest.json` **不再是线上数据源**，只是「nginx 配置丢了时的兜底」。

手动兜底（不想等 15 分钟、或服务器同步坏了）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1            # 取 GitHub latest release
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1 -DryRun    # 只看会写什么
powershell -NoProfile -ExecutionPolicy Bypass -File tools/publish-xshell.ps1 -Release v0.4.1
```

脚本会下载 Release 资产、与 `SHA256SUMS.txt` 对哈希、上传到香港、更新 `latest.json`、提交。
推上去之后页面由流水线发布。

平时只改页面 / 文案不需要跑门禁，但要知道发布第 2 步会校验：`index.html`、`latest.json`、
`assets/site.css`、`assets/site.js` 存在，且 `latest.json` 有 `version/sha256/size/url`、`sha256` 是 64 位。

## 坑

- **二进制不入仓，且按版本不可变**：`/srv/sites/xiaochengxu/xshell/dl/xshell-<version>.exe`；
  `/xshell.exe` 由 `live/redirect.conf` 302 过去（`no-store`），`/dl/` 给一年 `immutable`；仓库里不放 exe。
- **没有历史版本**：`/xshell.exe` 永远是最新构建，回滚只能在服务器内部做备份。不要在前端假装有版本列表。
- **页面版本号别写死**：`index.html` 里的 `v—` 是 JS 没跑起来时的占位，真值来自 `latest.json`。
- 版本号源头在 `xshell/Cargo.toml`，这里只是展示，不要在本仓改版本号。
- **更新日志**来自 GitHub Release 的 body：同步脚本截断 4000 字写进 `latest.json.notes`，页面用
  「本次更新内容」折叠块展示；`notesUrl` 指向完整发布页。别在前端另写一份。
- 服务器侧改动要留备份：`/srv/sites/xiaochengxu/nginx.conf` 改过 `/latest.json` 的 location
  （备份 `nginx.conf.bak-20261203-live-latest`），改完必须 `docker exec xiaochengxu-static nginx -t` 再 reload。
- **图标别在本仓改**：`assets/xshell-256.png` / `xshell-512.png` 是 XShell 仓 `src/icon.rs` 的产物
  （`cargo run --example gen_icon` 生成后拷过来），口径是「匣」家族的橙底 `>_`。要换图标去 XShell 仓改几何，
  再造一份拷回来；`assets/icon.png` 是三个站点共用的小程标（与 `www/assets/icons/www-192.png` 同一个字节）。
- **外壳与 www / plugins 是同一套，但三仓各存一份 `assets/site.css`（没有共享文件）**：容器宽度（1120）、
  `--radius` / `--shadow`、hero 间距、明暗主题（`xcx-theme` + `.theme-btn` + head 内联脚本）、页脚粘底、
  顶栏条目（应用 / 插件 / XShell + GitHub 图标，当前页 `aria-current`）、页脚版权与链接、窄屏（≤420px 折两行）
  ——改任何一样都要 **三仓同一次一起改**。根仓 `node tools/webapp-audit.mjs` 的 WEB-05 会逐站比对暗/明两套
  token、`.wrap`、`.hero` 间距、页脚粘底、导航/页脚文案，只改一边就红（抓不到 token 也判红）。
  2026-12-03 已把本仓完全对齐 www：页头品牌也换成小程橙标 +「小程 XShell」。
  按钮同理：四个动词的等级（`安装` = primary，`打开` / `详情` / `源码` = ghost）定义在三份 CSS 里，改等级要三仓同改。

