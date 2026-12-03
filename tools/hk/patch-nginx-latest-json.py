#!/usr/bin/env python3
"""把 xshell 站点的 /latest.json 指向服务器定时同步出来的 live 文件。

站点静态文件来自 releases/<build>/（部署时按 git 仓库重建），而版本信息由
xshell-sync-release.py 定时写入 live/latest.json —— 两者分开，部署站点不会把
版本信息回滚成仓库里的旧值。
"""
import shutil
import subprocess
import sys

CONF = "/srv/sites/xiaochengxu/nginx.conf"
BACKUP = CONF + ".bak-20261203-live-latest"
OLD = '    location = /latest.json { add_header Cache-Control "no-store"; try_files $uri =404; }'
NEW = """    # 版本 / 大小 / SHA256 由服务器定时任务从 GitHub Release 同步（tools/hk/xshell-sync-release.py），
    # 不再依赖站点仓库里的 latest.json：站点部署不会把版本信息回滚成仓库里的旧值。
    location = /latest.json {
        root /srv/sites/xiaochengxu/xshell/live;
        try_files /latest.json =404;
        default_type application/json;
        add_header Cache-Control "no-store";
    }"""


def main(apply: bool) -> int:
    with open(CONF, encoding="utf-8") as f:
        text = f.read()
    if OLD not in text:
        if "xshell/live" in text:
            print("already patched")
            return 0
        print("找不到要替换的那一行，放弃", file=sys.stderr)
        return 2
    if text.count(OLD) != 1:
        print(f"待替换行出现 {text.count(OLD)} 次，放弃", file=sys.stderr)
        return 2

    patched = text.replace(OLD, NEW)
    if not apply:
        print("dry-run：会替换 1 处，未写盘")
        return 0

    shutil.copy2(CONF, BACKUP)
    with open(CONF, "w", encoding="utf-8") as f:
        f.write(patched)

    test = subprocess.run(["docker", "exec", "xiaochengxu-static", "nginx", "-t"], capture_output=True, text=True)
    sys.stdout.write(test.stdout)
    sys.stderr.write(test.stderr)
    if test.returncode != 0:
        shutil.copy2(BACKUP, CONF)
        print("nginx -t 失败，已回滚配置", file=sys.stderr)
        return 3

    reload_ = subprocess.run(["docker", "exec", "xiaochengxu-static", "nginx", "-s", "reload"], capture_output=True, text=True)
    sys.stdout.write(reload_.stdout)
    sys.stderr.write(reload_.stderr)
    if reload_.returncode != 0:
        print("reload 失败（配置已改，需人工确认）", file=sys.stderr)
        return 4
    print(f"patched -> {CONF}（备份 {BACKUP}）")
    return 0


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
