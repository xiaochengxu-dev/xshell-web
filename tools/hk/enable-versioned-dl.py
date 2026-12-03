#!/usr/bin/env python3
"""把 /xshell.exe 改成「版本化文件 + 302」：/xshell.exe → /dl/xshell-<version>.exe

为什么这么改：
  * 每个版本一个**不可变**文件，下载中的连接不会被换版本影响（续传/断点也安全）；
  * 302 让日志和分享链接都能看出是哪个版本；
  * /dl/ 可以给一年 immutable 缓存，重复下载走浏览器缓存。

一次性操作（幂等）：
  1. 把当前 bin/xshell.exe 复制成 dl/xshell-<ver>.exe；
  2. 写 live/redirect.conf（内容由 xshell-sync 后续维护）；
  3. 把 nginx.conf 里的 /xshell.exe alias 换成 include + /dl/ 静态段；
  4. nginx -t 通过才 reload，失败自动回滚配置。
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

SITE = "/srv/sites/xiaochengxu/xshell"
BIN = os.path.join(SITE, "bin", "xshell.exe")
DL = os.path.join(SITE, "dl")
LIVE = os.path.join(SITE, "live")
CONF = "/srv/sites/xiaochengxu/nginx.conf"
BACKUP = CONF + ".bak-20261203-versioned-dl"

OLD_BLOCK = """    location = /xshell.exe {
        alias /srv/sites/xiaochengxu/xshell/bin/xshell.exe;
        default_type application/octet-stream;
        add_header Content-Disposition 'attachment; filename="xshell.exe"';
        add_header Cache-Control "no-store";
        add_header X-Content-Type-Options nosniff always;
    }"""

NEW_BLOCK = """    # 版本化下载：/xshell.exe → 302 → /dl/xshell-<version>.exe（不可变文件，可缓存、可续传）。
    # live/redirect.conf 由 xshell-sync 维护：版本变了才重写并 reload。
    include /srv/sites/xiaochengxu/xshell/live/redirect.conf;

    location /dl/ {
        alias /srv/sites/xiaochengxu/xshell/dl/;
        default_type application/octet-stream;
        add_header Content-Disposition 'attachment';
        add_header Cache-Control "public, max-age=31536000, immutable";
        add_header X-Content-Type-Options nosniff always;
    }"""


def write_redirect(version: str) -> None:
    path = os.path.join(LIVE, "redirect.conf")
    body = ("    location = /xshell.exe {\n"
            "        add_header Cache-Control \"no-store\";\n"
            "        return 302 /dl/xshell-%s.exe;\n"
            "    }\n" % version)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main(apply: bool) -> int:
    os.makedirs(DL, exist_ok=True)
    os.makedirs(LIVE, exist_ok=True)

    with open(os.path.join(LIVE, "latest.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]

    target = os.path.join(DL, "xshell-%s.exe" % version)
    if not os.path.exists(target):
        shutil.copy2(BIN, target)
        os.chmod(target, 0o644)
    with open(target, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    print("dl: %s sha256=%s" % (target, digest))

    write_redirect(version)
    print("redirect.conf -> /dl/xshell-%s.exe" % version)

    with open(CONF, encoding="utf-8") as f:
        text = f.read()

    if "live/redirect.conf" in text:
        print("nginx 已包含 redirect include（跳过配置改动）")
    else:
        if text.count(OLD_BLOCK) != 1:
            print("找不到要替换的 /xshell.exe 段，放弃", file=sys.stderr)
            return 2
        if not apply:
            print("dry-run：nginx 会替换 1 处")
            return 0
        shutil.copy2(CONF, BACKUP)
        with open(CONF, "w", encoding="utf-8") as f:
            f.write(text.replace(OLD_BLOCK, NEW_BLOCK))
        print("已改 %s（备份 %s）" % (CONF, BACKUP))

    if not apply:
        print("dry-run：不 reload")
        return 0

    test = subprocess.run(["docker", "exec", "xiaochengxu-static", "nginx", "-t"],
                          capture_output=True, text=True)
    sys.stdout.write(test.stdout)
    sys.stderr.write(test.stderr)
    if test.returncode != 0:
        if os.path.exists(BACKUP):
            shutil.copy2(BACKUP, CONF)
            print("nginx -t 失败，已回滚配置", file=sys.stderr)
        return 3
    reload_ = subprocess.run(["docker", "exec", "xiaochengxu-static", "nginx", "-s", "reload"],
                             capture_output=True, text=True)
    sys.stdout.write(reload_.stdout)
    sys.stderr.write(reload_.stderr)
    print("reloaded" if reload_.returncode == 0 else "reload 失败")
    return 0 if reload_.returncode == 0 else 4


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
