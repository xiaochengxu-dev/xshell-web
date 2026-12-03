#!/usr/bin/env python3
"""把 GitHub Release 的最新 XShell 同步到本站（香港服务器本地执行）。

由 systemd timer（xshell-sync.timer）每 15 分钟跑一次，链路因此变成：
    打 tag → GitHub Release → 本脚本拉资产 → 站点 /xshell.exe 与 /latest.json

要点：
  * 页面版本、SHA256、下载文件**永远是同一份字节**（都来自 Release 资产）；
  * 二进制先写同目录的 `.tmp` 再 `os.replace`（同文件系统 → 原子 rename），
    读方（nginx）只会看到完整的旧文件或完整的新文件，绝不会读到半截；
  * 用 `flock` 串行化：timer 与「release webhook 触发」撞在一起时不会互相踩；
  * 不降级：Release 比本地旧就直接跳过；
  * 一次例行运行只花 1 次 GitHub API（tag 没变就退出），不会触发限流。

手动跑：python3 /srv/sites/xiaochengxu/xshell/sync/xshell-sync-release.py
"""
import fcntl
import hashlib
import json
import os
import sys
import time
import urllib.request

REPO = os.environ.get("XSHELL_REPO", "xiaochengxu-dev/XShell")
SITE = os.environ.get("XSHELL_SITE", "/srv/sites/xiaochengxu/xshell")
BIN = os.path.join(SITE, "bin", "xshell.exe")
LIVE = os.path.join(SITE, "live", "latest.json")
STATE = os.path.join(SITE, "live", ".state.json")
UA = "xshell-site-sync/1.0 (+https://xshell.xiaochengxu.dev/)"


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
    """同目录写 `.tmp` → fsync → os.replace，读方永远看到完整文件。

    * 同一文件系统内的 rename(2) 是原子的：nginx 已经打开的句柄仍指向旧 inode，
      正在下载的人不会读到半截；新请求拿到新 inode。
    * fsync 是给「断电」用的：rename 只保证目录项原子，不保证数据已落盘，
      不 fsync 的话极端情况会留下一个 0 字节的新文件。
    """
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def prune_stale_tmp():
    """清掉上次崩溃留下的 .tmp（持锁之后调用，不会删到别人正在写的文件）。"""
    for path in (BIN + ".tmp", LIVE + ".tmp"):
        try:
            os.unlink(path)
            print("清理残留 %s" % path, file=sys.stderr)
        except FileNotFoundError:
            pass


def acquire_lock(timeout=180):
    """和 timer / webhook 触发互斥；拿不到就等，超时才放弃。"""
    lock_path = os.path.join(SITE, "live", ".sync.lock")
    handle = open(lock_path, "w")
    deadline = time.time() + timeout
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            if time.time() >= deadline:
                handle.close()
                raise SystemExit("另一个同步进程仍持有锁（%s），放弃" % lock_path)
            time.sleep(1)


def main():
    os.makedirs(os.path.join(SITE, "live"), exist_ok=True)
    lock = acquire_lock()          # noqa: F841 —— 进程存活期间持有，退出自动释放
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
        print(f"skip: 意外的 tag {tag!r}", file=sys.stderr)
        return 0
    version = tag[1:]

    if tag == state.get("tag") and os.path.exists(BIN) and os.path.exists(LIVE):
        print(f"up-to-date: {tag}")
        return 0
    if state.get("version") and vtuple(version) <= vtuple(state["version"]):
        print(f"skip: {tag} 不比本地 {state['version']} 新")
        return 0

    assets = {a.get("name"): a for a in release.get("assets", [])}
    for needed in ("xshell.exe", "SHA256SUMS.txt"):
        if needed not in assets:
            print(f"skip: Release {tag} 缺资产 {needed}", file=sys.stderr)
            return 0

    exe = fetch(assets["xshell.exe"]["browser_download_url"], timeout=300)
    # SHA256SUMS.txt 的格式是「文件名  哈希」（按文件名排在前），取最后一个字段。
    sums = fetch(assets["SHA256SUMS.txt"]["browser_download_url"]).decode("utf-8").strip()
    expected = sums.split()[-1].lower()
    actual = hashlib.sha256(exe).hexdigest()
    if expected != actual:
        print(f"fail: 下载的资产哈希不符 expected={expected} actual={actual}", file=sys.stderr)
        return 1
    if assets["xshell.exe"].get("size") not in (None, len(exe)):
        print(f"fail: 资产大小不符 api={assets['xshell.exe'].get('size')} got={len(exe)}", file=sys.stderr)
        return 1

    write_atomic(BIN, exe, mode=0o755)

    commit = ""
    try:
        commit = fetch_json(f"https://api.github.com/repos/{REPO}/commits/{tag}").get("sha", "")
    except Exception as exc:  # noqa: BLE001 - 拿不到 commit 不影响发布
        print(f"warn: 取 commit 失败: {exc}", file=sys.stderr)

    manifest = {
        "version": version,
        "tag": tag,
        "commit": commit,
        "releasedAt": release.get("published_at", ""),
        "file": "/xshell.exe",
        "url": "https://xshell.xiaochengxu.dev/xshell.exe",
        "sha256": actual,
        "size": len(exe),
        "minWindows": "Windows 10 1809+",
        "webview2": True,
        "source": "github-release",
    }
    write_atomic(LIVE, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"tag": tag, "version": version, "sha256": actual}, f)

    print(f"synced: {tag} sha256={actual} size={len(exe)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
