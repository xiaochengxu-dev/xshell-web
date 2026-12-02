# XShell 站点（xshell.xiaochengxu.dev）

XShell 的产品页 + 唯一安装入口。**没有版本列表，没有历史包**：`/xshell.exe` 永远是最新构建。

## 目录

```
index.html          产品页
latest.json         版本 / sha256 / 大小 / 下载地址（发布时生成）
assets/             css / js / 图标
404.html
robots.txt / sitemap.xml
```

## 二进制放哪

二进制**不入库**。放在香港：

```
/srv/sites/xiaochengxu/xshell/bin/xshell.exe
```

nginx 把 `https://xshell.xiaochengxu.dev/xshell.exe` alias 到该文件；站点发布不覆盖它。

## 发布最新版

```powershell
pwsh tools/publish-xshell.ps1 -Exe ..\xshell\target\release\xshell.exe
```

脚本会：

1. 读 `xshell.exe --version`（版本 / commit）；
2. 计算 SHA256；
3. 更新 `latest.json`；
4. 上传 exe 到香港 `bin/xshell.exe`；
5. 提交 `latest.json`（push 后由 CI 发布站点）。

不保留旧版本；回滚只在服务器内部做备份，不对外暴露。

> վ����������� webhook.xiaochengxu.dev ��������������ʷ�汾��


> ���´���һ�Σ���һ�α� webhook �Ը���������ϣ���

