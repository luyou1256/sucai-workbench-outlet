# sucai-workbench-outlet

「虚拟商品素材工作台（taobao-vdemo）」的自动更新分发仓库，**不是完整项目**。

- `latest.json`：版本清单（版本号、更新说明、每个文件的 sha256）
- `releases/v<版本>/files/`：更新用的程序文件（二进制文件存成 `.b64`）

客户端顶栏「检查更新」按 `latest.json` 的版本号与文件 sha256 比对，只覆盖清单里列出的程序文件，
不动各台电脑自己的 `.env`（API Key）、千牛登录态、设置、商品数据。

全新电脑第一次安装：到 Releases 下载 `sucai-workbench-outlet-full-vX.Y.Z.zip` 全量包解压即用。
