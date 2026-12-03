#!/usr/bin/env python3
"""把 GitHub Release 的最新 XShell 同步到本站（香港服务器本地执行）。

链路：打 tag → GitHub Release → 本脚本 → /xshell.exe（302）与 /latest.json

设计要点：
  * **版本化 + 302**：二进制永远落在 `dl/xshell-<version>.exe`（不可变），`/xshell.exe`
    由 `live/redirect.conf` 302 过去。这样下载中的连接不会被换版本影响，
    续传/断点也安全，`/dl/` 还能给一年 immutable 缓存；
  * 写任何文件都走「同目录 .tmp → fsync → os.replace」，读方永远看到完整文件；
  * `flock` 串行化：timer 与「release webhook 触发」撞在一起时不会互相踩；
  * 顺序是「先落二进制 → 再切 302 → 最后写 latest.json」：任何一步失败，
    页面上的版本都不会先于真实文件变化；
  * 不降级：Release 比本地旧就直接跳过；
  * 带更新日志：Release 的 body 截断后写进 latest.json（notes / notesUrl）。

手动跑：python3 /srv/sites/xiaochengxu/xshell/sync/xshell-sync-release.py
"""
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

REPO = os.environ.get("XSHELL_REPO", "xiaochengxu-dev/XShell")
SITE = os.environ.get("XSHELL_SITE", "/srv/sites/xiaochengxu/xshell")
DL = os.path.join(SITE, "dl")
LIVE = os.path.join(SITE, "live")
STATE = os.path.join(LIVE, ".state.json")
REDIRECT = os.path.join(LIVE, "redirect.conf")
LATEST = os.path.join(LIVE, "latest.json")
UA = "xshell-site-sync/1.0 (+https://xshell.xiaochengxu.dev/)"
NOTES_MAX = 4000


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_json(url):
    return json.loads(fetch(url).decode("utf-8"))


def vtuple(version):
    parts = []
    for chunk in version.split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def write_atomic(path, data, mode=0o644):
    """同目录写 `.tmp` → fsync → os.replace；读方永远看到完整文件。"""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def prune_stale_tmp():
    for name in (".state.json", "redirect.conf", "latest.json"):
        path = os.path.join(LIVE, name + ".tmp")
        try:
            os.unlink(path)
            print("清理残留 %s" % path, file=sys.stderr)
        except FileNotFoundError:
            pass


def acquire_lock(timeout=180):
    """和 timer / webhook 触发互斥；拿不到就等，超时才放弃。"""
    handle = open(os.path.join(LIVE, ".sync.lock"), "w")
    deadline = time.time() + timeout
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            if time.time() >= deadline:
                handle.close()
                raise SystemExit("另一个同步进程仍持有锁，放弃")
            time.sleep(1)


def reload_nginx():
    result = subprocess.run(["docker", "exec", "xiaochengxu-static", "nginx", "-s", "reload"],
                            capture_output=True, text=True)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        raise SystemExit("nginx reload 失败（rc=%d）：redirect.conf 已写但未生效" % result.returncode)


def main():
    os.makedirs(DL, exist_ok=True)
    os.makedirs(LIVE, exist_ok=True)
    lock = acquire_lock()      # noqa: F841 —— 进程存活期间持有
    prune_stale_tmp()

    state = {}
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        pass

    release = fetch_json(f"https://api.github.com/repos/{REPO}/releases/latest")
    tag = release.get("tag_name") or ""
    if not tag.startswith("v"):
        print("skip: 意外的 tag %r" % tag, file=sys.stderr)
        return 0
    version = tag[1:]

    dl_path = os.path.join(DL, "xshell-%s.exe" % version)
    if tag == state.get("tag") and os.path.exists(dl_path) and os.path.exists(LATEST):
        print("up-to-date: %s" % tag)
        return 0
    if state.get("version") and vtuple(version) <= vtuple(state["version"]):
        print("skip: %s 不比本地 %s 新" % (tag, state["version"]))
        return 0

    assets = {a.get("name"): a for a in release.get("assets", [])}
    for needed in ("xshell.exe", "SHA256SUMS.txt"):
        if needed not in assets:
            print("skip: Release %s 缺资产 %s" % (tag, needed), file=sys.stderr)
            return 0

    exe = fetch(assets["xshell.exe"]["browser_download_url"], timeout=300)
    sums = fetch(assets["SHA256SUMS.txt"]["browser_download_url"]).decode("utf-8").strip()
    expected = sums.split()[-1].lower()        # 格式是「文件名  哈希」
    actual = hashlib.sha256(exe).hexdigest()
    if expected != actual:
        print("fail: 资产哈希不符 expected=%s actual=%s" % (expected, actual), file=sys.stderr)
        return 1
    if assets["xshell.exe"].get("size") not in (None, len(exe)):
        print("fail: 资产大小不符 api=%s got=%d"
              % (assets["xshell.exe"].get("size"), len(exe)), file=sys.stderr)
        return 1

    # 1) 不可变的版本文件（已存在且哈希一致就复用）
    if os.path.exists(dl_path):
        with open(dl_path, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() == actual:
                print("dl 已存在且一致：%s" % dl_path)
            else:
                write_atomic(dl_path, exe, mode=0o644)
    else:
        write_atomic(dl_path, exe, mode=0o644)
    print("dl: %s sha256=%s size=%d" % (dl_path, actual, len(exe)))

    # 2) 切 302（版本变了才写 + reload）
    redirect_body = ("    location = /xshell.exe {\n"
                     "        add_header Cache-Control \"no-store\";\n"
                     "        return 302 /dl/xshell-%s.exe;\n"
                     "    }\n" % version).encode("utf-8")
    current = b""
    try:
        with open(REDIRECT, "rb") as f:
            current = f.read()
    except FileNotFoundError:
        pass
    if current != redirect_body:
        write_atomic(REDIRECT, redirect_body)
        print("redirect.conf -> /dl/xshell-%s.exe（reload nginx）" % version)
        reload_nginx()

    # 3) 最后写 latest.json（页面上的版本只会指向已经就位的文件）
    commit = ""
    try:
        commit = fetch_json(f"https://api.github.com/repos/{REPO}/commits/{tag}").get("sha", "")
    except Exception as exc:  # noqa: BLE001 - 拿不到 commit 不影响发布
        print("warn: 取 commit 失败: %s" % exc, file=sys.stderr)

    manifest = {
        "version": version,
        "tag": tag,
        "commit": commit,
        "releasedAt": release.get("published_at", ""),
        "file": "/xshell.exe",
        "url": "https://xshell.xiaochengxu.dev/xshell.exe",
        "versionedUrl": "https://xshell.xiaochengxu.dev/dl/xshell-%s.exe" % version,
        "sha256": actual,
        "size": len(exe),
        "minWindows": "Windows 10 1809+",
        "webview2": True,
        "notes": (release.get("body") or "").strip()[:NOTES_MAX],
        "notesUrl": release.get("html_url", ""),
        "source": "github-release",
    }
    write_atomic(LATEST, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"tag": tag, "version": version, "sha256": actual}, f)

    print("synced: %s sha256=%s size=%d" % (tag, actual, len(exe)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
