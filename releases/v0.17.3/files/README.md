# 淘宝虚拟商品素材工作台 · 三模块版（2026-12-29）

> 文档：**最新准确用法见 [`docs/使用说明.md`](docs/使用说明.md)**，完整迭代见 [`docs/版本记录.md`](docs/版本记录.md)。本文件下方标注历史日期的章节为早期迭代存档，其中旧规则以最新版本为准。
> 在线更新：顶栏「检查更新」从 GitHub 更新仓库 [`luyou1256/sucai-workbench-outlet`](https://github.com/luyou1256/sucai-workbench-outlet) 增量拉取程序（详见 `docs/使用说明.md` §12）；新电脑安装包在 Releases。发布脚本见 `tools/make_update.py`、`tools/make_deploy.py`，部署说明见 [`tools/README-部署.md`](tools/README-部署.md)。


> 下方「直接看结果 / 文件结构」为早期单商品阶段记录，保留作背景；当前用法看本节。

## 快速开始

- 启动方式（都不依赖 WorkBuddy，关掉 WorkBuddy 不影响工作台）：
  - **`后台启动工作台.vbs`**（日常推荐）：无黑窗口后台启动，等 `/api/ping` 确认服务就绪后再自动打开浏览器；已在运行时双击只打开网页。桌面没有指向本启动器的快捷方式时会自动创建「淘宝虚拟工作台.lnk」（服务启动时也会自动补齐），也可直接右键「发送到 → 桌面快捷方式」。
  - **`启动工作台.bat`**：带命令行窗口运行，方便看报错，关掉窗口即停止服务。
  - 命令行：`python scripts/serve.py`（加 `--open` 自动打开浏览器）。
- Python 运行环境（`runtime/`）查找顺序：`后台启动工作台.vbs`、`启动工作台.bat` 均优先使用本机外置目录 `D:\workbuddy\taobao-vdemo\runtime\`，找不到时回退项目内 `runtime\`，再回退系统 Python。其他电脑解压全量包（无 `D:\workbuddy`）会自动使用包内自带的 `runtime\`。
- 本机（Mike 家用电脑）目录外置约定：内置 Python/依赖/ffmpeg 共 383 MB 只存放于 `D:\workbuddy\taobao-vdemo\runtime\`，项目目录内**不保留 `runtime` 实体也不建目录联接**（避免跨机同步顺着联接把 383 MB 打包）；打包工具 `tools/make_deploy.py`、`tools/make_update.py` 在 D 盘可写时默认输出到 `D:\workbuddy\taobao-vdemo\build\dist` 和 `D:\workbuddy\taobao-vdemo\build\dist-update`（D 盘不可写时回退 `tools/dist`、`tools/dist-update`）。
- 需安装 **Google Chrome** 浏览器（采集、出图、登录、自动上架均以 `channel="chrome"` 启动 Chrome；仅 Chromium 内核的其它浏览器不会被自动识别）。
- 浏览器访问 `http://127.0.0.1:8765/`，顶部五个页签：**采集 · 编辑 · 发布 · 清理 · 发货台账**。
- 注意：若服务是在助手沙箱里启动的，「清空回收站」会被系统拦截并提示；双击 `启动工作台.bat` 启动后即可正常清空。

## 三个模块

### 1) 采集
- 顶部信息条（只读）：**淘宝登录**（已登录/未登录/检测失败 + 上次检测时间）、**默认模板**（当前默认风格与说明）、**部署环境自检**（通过/注意/异常 + 「详情」展开 7 项检查、可重新检测；有异常自动展开）；右侧「⚙ 设置」打开设置弹窗。
- 设置弹窗：采集间隔（默认 10 秒）、每批采集上限（默认 20 个）、**默认模板风格**（智能 + 7 套具体风格：暖色种草 / 商务蓝 / 知识教程 / 工具类 / 中国红 / 清新绿 / 古风水墨，默认暖色种草）、淘宝登录（检测登录态 / 扫码登录）；保存后统一生效。
- 默认模板只决定「新采集/待制作商品制作时」用哪套：选「智能」时按商品标题/文案/画面文字自动选一套；改默认模板时，仍跟随默认（没手动改过风格）的待制作商品自动同步，手动选过的保持不动。
- 链接输入框：一行一个（整段分享文案也能自动抠出 id），支持「导入 TXT」「导入 CSV」（自动识别 UTF-8/GBK；CSV 自动提取商品链接或商品 ID 列、跳过表头并去重）、清空；实时显示「解析到 N 条：可采集 / 已存在 / 无效」。
- 开始采集：逐条串行，只展示总进度条 + 当前项 + 失败商品 ID/原因（登录失效、风控验证页、下架无数据等），失败项可单条重试/全部重试；已采集过的自动跳过不覆盖。
- 任务控制：**暂停 / 继续 / 停止**。
  - 暂停：不打断正在采的那一条，等它做完（成功或失败都记入进度）后停下，剩余链接保持排队；按钮变「暂停中…」→「继续」。
  - 继续：从下一条排队的链接接着采；暂停状态写入 `jobs.json`，刷新页面或重启服务后仍可继续。
  - 停止：立即中断当前采集，剩余排队项标为已跳过；暂停中也能直接停止。
  - 暂停/运行中禁止提交新任务、换风格、制作；任务未结束（含暂停）时「开始采集」保持禁用。
- 采集完点「开始制作（N）」→ 确认弹窗 → 依次跑 AI 二次创作（逐商品显示阶段：识图 → 文案 → 模板文案 → 试看配置 → 出图 → 打包 → 工作台）；全部成功后自动跳到编辑页，有失败则留在采集页列出原因可重试。
- 任务持久化在 `products/jobs.json`，服务重启时未完成任务自动标记「服务重启中断，可点重试」；任务与编辑类重渲染互斥。

### 2) 编辑
- 所有宝贝集成一页（**仅未发布商品**：已发布商品从编辑页隐藏，需到「发布 → 已发布」点「改回未发布」后重现），每行：缩略图、ID + 推荐标题、状态、当前风格、主图/详情张数、试看图/热点数、占用、发布时间；支持搜索与筛选（全部/已完成/待制作/已清理）。搜索栏最右侧显示「共 X 个商品 / 可编辑 N 个商品」。
- 行内风格下拉：7 套具体风格 `暖色种草 / 商务蓝 / 知识教程 / 工具类 / 中国红 / 清新绿 / 古风水墨`（「智能」只在采集前的「默认模板」里选；商品由智能选出的，标签会标「（智能选择）」并显示实际采用的风格）。**只生成选中的那一套**；选好风格后先弹确认，确认才重出这一个商品的一套（不重跑 AI 文案）。
- 行内按钮只保留「编辑 ▾」（原「全屏」按钮与工作台内「全屏打开」已去掉）；点「编辑 ▾」在行内展开该商品的完整工作台（iframe 内嵌 `?embed=1`，隐藏顶部 logo 行）；保存后自动刷新外层行信息。工作台共 4 个编辑页签：**概览 / 预览编辑 / 标题 / 原图资源**（旧的文案、主图模板、详情页模板、文字编辑、试看视频、原图审核各自合并，详见文末「工作台重构 2026-12-30」）。
- 原图卡片上只有两个按钮：**复用**（把这张原图追加进出图清单末尾，可到「预览编辑」拖动排序）和 **✎ 编辑**（弹窗手动去水印/马赛克/模糊，见文末）。
- **试看热点卡按风格独立定制**（v0.16.0 起）：不再使用共用的 `preview_try.png`，而是每个试看视频生成 1 张与当前风格匹配的独立试看切片（`key=preview_XX`），卡上带版本主标题（自动推断原唱/伴奏/字幕版等）+ 一句话说明 + 清晰度与实测时长角标 + 大播放画面。热区按每张卡实际播放框坐标测量写入 `manifest.hotspots`；在工作台点中试看图可直接改分组/版本名/说明并重新生成。试看最多 4 个（`preview_cfg.py`）。
- 默认模板设置已移到采集页顶部「⚙ 设置」弹窗（原来编辑页的「设置 · 默认模板」按钮已去掉）。历史商品没有 selection.json 时固定视为暖色，不随默认变更追溯。
- 制作产物已清理的商品显示「已清理」+「重新出图」按钮（按当前风格重出，不重跑 AI 文案）。

### 3) 发布
- 发布设置：发布方式（现阶段仅「手动上架 + 上架清单」）、已发布提醒天数（默认 7 天）；「标记为已发布」记录发布时间与采用风格，可「取消已发布」；千牛自动上架（仓库中/草稿箱）、店铺分类按月、发布间隔、**试看热点**（上架时对已审核通过的试看视频自动按当前风格 manifest 定位对应试看卡，并按实测播放框坐标写入热点链接；匹配不到对应卡时直接跳过并写明原因，不按序号硬套；失败不阻断上架）
- 上架清单（可展开）：标题候选（字节数/校验/推荐，一键复制）、主图列表（序号 + 归档文件名 + 查看 + 主图 ZIP 下载）、详情图列表（含试看热点 ↔ 本地视频映射，标注视频是否已清理）、试看视频映射、上架步骤。
- 清理（独立页签，第 4 个，从发布页拆出）：按采集日期（`collected_at`，缺省用 `meta.created_at`）分组，日期倒序、组内按采集时间倒序。
  - 统一叫法（发布页 + 清理页）：**采集资料**（原图/视频/抓包）、**制作产物**（PNG/ZIP/编辑页）。
  - 顶部统计（全部占用 / 采集资料 / 制作产物 / 回收站）+ 每组「清理全天」按钮 + 每商品状态：上架状态（已上架 / 未上架）、采集资料（未清理·大小 / 已清理 / 无）、制作产物（未清理·大小 / 已清理 / 无）。
  - **点击「采集资料 / 制作产物」标签可打开本地文件夹**（发布页行内 pill、清理页行内标签都能点；`POST /api/open_folder {pid, scope: collected|outputs}` → Windows 资源管理器；失败时退化为浏览器内目录页）。已清理的商品点标签会提示文件夹不存在。
  - 清理采集资料：`assets/origin`、`assets/videos`、`cap_*.json` 移入回收站；保留文案/配置/制作产物。
  - 清理制作产物：`output/`（出图 PNG、ZIP）、`workbench.html` 移入回收站；保留 data 配置，可随时「重新出图」。
  - 清理按钮统一排在每行最右侧对齐（清理采集资料 / 清理制作产物 / 整件删除）。
  - **已上架商品点清理直接生效（不弹窗）；未上架商品清理前弹窗二次确认**；整件删除始终弹窗。
  - 「清理全天」：清理当天所有可清理项；当天全部已上架则直接清理，只要含未上架商品就弹窗列出 ID 确认。
  - 已清理判定 = `cleanup.json` 标记 + 对应目录确实为空（重新出图/再采集后自动恢复未清理）。
  - 文件先进入 `products/_trash/`（含 `_trash_meta.json`），确认无误再「清空回收站」。
- 已发布满 N 天且制作产物仍在的商品，在编辑页/发布页顶部提示「可清理」，点「去清理 →」跳到清理页。

## 新版文件结构

```
taobao-vdemo/
├─ 启动工作台.bat             # 双击启动：找 Python → serve.py --open
├─ app/                       # 统一前端（index.html / app.css / app.js）
├─ scripts/
│  ├─ serve.py                # 本地服务 + 全部 /api/*（采集/制作/任务/风格/发布/清理/回收站/登录态）
│  ├─ jobs.py                 # 后台单线程任务队列（collect / produce / restyle），jobs.json 持久化
│  ├─ config.py               # 全局设置 settings.json、每商品 selection.json、智能风格打分
│  ├─ build.py                # 单商品流水线；render 前按 selection 设置 VDEMO_STYLES
│  ├─ render.py               # 只渲染 VDEMO_STYLES 指定的风格；ZIP/manifest 只含所选风格
│  ├─ login.py                # 扫码登录 + --check 无界面检测登录态
│  ├─ health.py               # 部署环境自检（Python/依赖库/Chrome/AI 密钥/登录态/磁盘/目录权限），CLI 可直接运行
│  ├─ imgedit.py              # 原图手动编辑：inpaint/mosaic/blur + 原图备份/还原
│  ├─ layout.py               # 原图复用 + 排序：layout.json、有序成品 ordered/、单套 ZIP 重打包
│  ├─ workbench_template.html # 单商品工作台前端（build_workbench 只做数据注入）
│  └─ collect.py / analyze.py / gen_content.py / gen_tpl.py / preview_cfg.py / texts.py / tpl.py / build_workbench.py / extract*.py / paths.py / ai.py
├─ products/
│  ├─ settings.json           # collect_interval / batch_limit / default_style / remind_days
│  ├─ jobs.json               # 最近一个任务（含明细、日志）
│  ├─ login_state.json        # 最近一次登录态检测缓存
│  ├─ active.txt              # 当前商品（旧接口兼容）
│  ├─ _trash/                 # 应用内回收站
│  └─ <商品id>/
│     ├─ data/                # product.json、content.json、tpl.json、titles.json、preview.json、hot_videos.json、selection.json、publish.json、cleanup.json
│     ├─ assets/              # origin/（采集原图）、videos/（试看视频）
│     ├─ output/              # 只含已渲染风格（如 warm/）+ common/ + manifest.json + zips/
│     └─ workbench.html       # 单商品工作台（?embed=1 供编辑页内嵌）
```

## 接口速查（均 JSON，POST 带 `{"pid": ...}`）

- `GET /api/products`：商品摘要列表 + `pending_produce` + 当前 `job`
- `GET /api/product?id=`：上架清单详情（标题、主图/详情归档名、热点映射、ZIP、试看、发布/清理记录）
- `GET /api/job`、`POST /api/job/pause|resume|stop|retry|clear`、`GET/POST /api/settings`（任务 `state`：`running / pausing / paused / done / stopped`）
- `GET /api/login/status[?fresh=1]`、`POST /api/login/start`、`GET /api/health`（部署环境自检结果；`/api/settings` 的 GET 也附带 `health`）
- `POST /api/collect {text}`、`POST /api/produce {pids?}`、`POST /api/style {pid, style}`、`POST /api/publish {pid, action}`
- `POST /api/cleanup {pid, scope: collected|outputs|all}`、`GET /api/trash`、`POST /api/trash/empty`
- `GET /api/orig/meta?pid=`：每张原图是否改过 + 备份/还原状态
- `POST /api/orig/edit {pid, name, mode: inpaint|mosaic|blur, ops}`、`POST /api/orig/restore {pid, name}`：原图手动编辑/还原原图
- `POST /api/reuse {pid, group: main|detail, name, on}`：原图复用进主图/详情图清单（各归各队，追加到末尾）
- `POST /api/layout {pid, order: {main:[key], detail:[key]}}`：保存排序 → 立即重排编号并重打包 ZIP
- 旧接口保留：`/api/preview`、`/api/texts`、`/api/titles`、`/api/render`、`/api/switch`

## 智能风格规则（config.smart_style）

- 关键词打分，零 API 成本：文本 = 商品标题 + content 字段 + VL 识别文字，小写匹配。
- `tool`（PSD/模板/软件/插件/工具/素材包…）、`edu`（教程/课程/学习/培训…）、`business`（企业/年会/晚会/大屏/商务/领导…）、`warm`（母婴/儿童/宝宝/生日/相框/复古/婚礼…）。
- 最高分不明确或与默认风格差距在 15% 内 → 用默认风格（默认模板为「智能」时以暖色种草作倾向/兜底）；结果与原因写入 `selection.json`，编辑页 hover 风格标签可见原因。
- `selection.json` 的 `source`：`default` = 采集时跟随默认模板（改默认会同步），`user` = 在编辑页手动选过（不再跟随默认）。

---

# 淘宝虚拟商品素材工作台 · P0 DEMO（历史记录）

测试商品：`https://item.taobao.com/item.htm?id=1006547506202`（2026 马年《恭喜发财》LED 背景视频素材）

## 直接看结果

双击打开 `workbench.html`（或用预览面板）。包含 6 个页签：

- **概览**：流程状态、源商品信息、两个关键发现
- **主图模板**：4 套风格 × 5 张 1000×1000 PNG：01 封面 · 02 画面预览 · 03 服务模式(自动发货) · 04 发货与售后 · 05 白底图(纯白+底部提示文字，4 套共用 1 张)
- **详情页模板**：4 套风格，每套按主题拆成 15 张 790px 宽 PNG（封面 / 版本清单 / 试看预览 9 张 / 适用场景 / 常见问题 = 本商品专属 13 张；发货与售后 / 购买须知+页脚 = 通用复用 2 张）；试看预览 9 张每张左右 2 个图片热点，共 18 个热点，各映射 1 个本地试看视频
- **标题**：3 个候选（51 / 52 / 49 字节，≤60），可复制
- **文案**：卖点、版本清单、场景、发货、须知、FAQ
- **原图审核**：逐张选 复用 / 去水印 / 重制，可导出 JSON；每张图下「✎ 编辑去水印」打开弹窗编辑器：滚轮/按钮放大缩小、移动、框选或涂抹水印区，处理方式三选一（智能修补 OpenCV inpaint / 马赛克 / 模糊），保存写回原图并备份到 `assets/origin/_orig/`，可一键还原。当前仅是手动修图工具，出图产物仍走模板渲染，不直接使用原图

## 文件结构

```
taobao-vdemo/
├─ workbench.html          # 单页工作台（交付主文件）
├─ .env                    # DeepSeek / 千问 key（从旧项目配置复制，勿外发）
├─ .profile/               # 已扫码登录的 Chrome 配置（下次采集复用）
├─ scripts/
│  ├─ ai.py                # DeepSeek / 千问 VL 调用
│  ├─ login.py             # 扫码登录，保存登录态到 .profile
│  ├─ extract.py           # 从捕获的 mtop JSON 提取商品数据并下载原图/视频
│  ├─ gen_content.py       # DeepSeek 改写文案 + 标题候选
│  ├─ render.py            # 4 套风格主图 5 张 + 详情 7 切片 → Playwright 截图
│  ├─ main_extra.py        # 主图 02–05 模板（画面预览/服务模式/发货售后/白底图）
│  ├─ imgedit.py           # 原图手动编辑：去水印（inpaint/mosaic/blur）+ 原图备份还原
│  └─ build_workbench.py   # 生成 workbench.html
├─ data/                   # cap_*.json（接口原始响应）、ocr.json、vl.json、product.json、content.json、common.json（通用模块文案）
├─ assets/origin/          # 采集的原图 28 张 + 主图视频 205s
├─ assets/videos/          # 详情页试看视频 18 个（detail_XX_hotY.mp4，共 1.39 GB），由 scripts/extract_videos.py 下载
├─ data/hot_videos.json    # 视频清单：对应详情图、热点序号、位置、原始 URL、本地文件、大小
└─ output/
   ├─ manifest.json        # 4 套风格：主图 + 15 张详情切片（路径/高度/是否通用/热点坐标数组 hotspots）
   ├─ business/ warm/ edu/ tool/  # main_01 … main_04_after.png + detail_01_hero … detail_05_faq.png + 对应 HTML
   └─ common/                     # 通用缓存：whitebg_<normal|tryview>.png（白底图，4 套共用）；<风格>/delivery.png、notices.png（+ manifest.json）
```

## 重跑（改文案/改模板后）

```bash
cd taobao-vdemo
python scripts/gen_content.py     # 可选：让 DeepSeek 重新写文案
python scripts/extract_videos.py  # 下载详情页 18 个试看视频（热点 mp4），已存在同大小跳过
python scripts/render.py          # 重新出 4 套主图 + 详情切片（通用模块命中缓存直接复用，改 data/common.json 才会重生成）
python scripts/build_workbench.py # 重新生成工作台
```

采集部分本轮直接用了已保存的 `data/cap_*.json`（Playwright 监听 mtop 响应）。换新链接时需先用已登录的 `.profile` 重新抓包；P1 会抽成通用 `collect.py`。

## 关键结论

1. **详情页点击图跳视频**：不在基础发布页，而在详情装修的**图片热点**。采集到的结构是详情图节点下有 `desc_hot_area` 子节点，`jumpUrl` 指向 `https://cloud.video.taobao.com/vod/*.mp4`（该商品 23 张详情图共 18 个）。我们在模板里复刻了同样区域，热点坐标记录在每张试看切片的 `hotspots`（数组，含 x/y/w/h 与对应本地视频）。当前模板按同行版式做 9 张试看图 × 2 热点 = 18 个，与 18 个已下载视频一一对应。
2. **水印**：该商品主图/详情图经 OCR + 千问 VL 复核，未检出店铺名/联系方式水印；文案改写已剔除「刘德华」姓名和原店名，未逐字沿用原句。
3. **数据**：1920×1080、3 分 24 秒、2026 原唱/伴奏 + 动态歌词版 + 恭喜发财 1–7 款，共 9 套 / 18 个视频文件，单文件约 237–297MB。

## 详情拆图与通用复用（2026-12-29 调整）

- 详情页不再是一张长图，**一个主题一张 PNG**（790 宽），上传时按 `detail_01` → `detail_07` 顺序传即可。
- 专属 13 张：`detail_01_hero`（封面）、`detail_02_versions`（版本清单）、`detail_03_preview_01` … `detail_11_preview_09`（试看预览 9 张，每张 2 个热点 = 18 个）、`detail_12_scenes`（适用场景）、`detail_13_faq`（常见问题）。
- 通用 2 张：`delivery`（发货与售后）、`notices`（购买须知+页脚）。对应切片序号 14、15。文案源是 `data/common.json`，渲染结果按 `sha1(HTML)` 缓存在 `output/common/<风格>/`，换商品时直接复用；只有改了 `common.json` 或模板 CSS 才重新生成。
- 每个主题的图片高度自适应内容，渲染时按真实内容高度裁切（不补白）。

## 主图 5 张分工（2026-12-29 调整）

| # | 内容 | 文件 | 说明 |
|---|---|---|---|
| 01 | 封面主图 | `main_01.png` | 原有主视觉 |
| 02 | 效果 / 多版本预览 | `main_02_preview.png` | 9 套版本 6 宫格（CSS 舞台示意，不复制同行画面）+ 参数条，与 01 切换看效果 |
| 03 | 服务模式 · 自动发货 | `main_03_service.png` | 4 步流程：拍下付款 → 自动发链接 → 保存/下载 → 随时使用 |
| 04 | 发货与售后 | `main_04_after.png` | 失效补发 / 丢失即补 / 拍前确认 3 条保障 |
| 05 | 白底图 | `output/common/whitebg_tryview.png` / `whitebg_normal.png` | 纯白 #FFFFFF，主体为叠放视频屏幕+播放键居中，底部一行提示文字。有试看视频热点→「▶ 详情页可点击试看」(`tryview`)；普通商品→「更多介绍请看详情页」(`normal`)。按模式+哈希缓存，4 套风格共用 |

## 详情试看视频（2026-12-29 补）

- 该商品 23 张详情图里有 **9 张带视频热点，每张 2 个，共 18 个试看视频**，另有 1 个主图视频；全部已下载到 `assets/videos/`（`detail_<详情图序号>_hot<1|2>.mp4`），合计 1391 MB（单个 53–100 MB）。
- 下载方式：直链 `cloud.video.taobao.com/vod/*.mp4`，带 `Referer: https://item.taobao.com/` 即可 200，无需登录态；`spm` 查询串不影响。
- 清单 `data/hot_videos.json` 记录每个视频对应的详情图序号、热点位置（相对坐标）、原始 URL、文件大小；工作台新增「试看视频」页签可本地播放。

- **发货台账（v0.17.0）**：新增顶栏「发货台账」标签，集中管理上家采购链接与价格、替代货源关键词（一键淘宝搜索）、网盘链接与提取码（一键复制发货话术）、补货状态与多店铺出单计数；独立存于 `data/ledger.json`（不上传 GitHub、不随商品清理丢失）。

## 已知边界（DEMO 未含）

- 上架草稿（P2）、订单监控/首单补货（P3）、视频下载剪辑（仅下载了主图视频）、自动去水印算法（现为原图审核页手动框选/涂抹去水印，见「✎ 编辑去水印」弹窗；未接 AI 自动识别水印位置）、批量（当前单商品）。
- 模板字体用本机 Noto Sans SC，正式版需固定字体文件；页面里 `写死` 的数据来自本次采集。

## 试看数量可编辑（2026-12-29 补）

- 试看配置抽到 `data/preview.json`：`groups[]` 每组 = 1 张试看图（最多 2 个画面），每个画面 = 1 个热点 = 1 个视频；`groups: []` 则不做试看图，白底图提示自动切回「更多介绍请看详情页」。
- 工作台新增「试看设置」页签：选数量（0/2/4/…/18）、换视频、改分组名/画面名、增删/排序；`python scripts/serve.py` 后打开 `http://127.0.0.1:8765/` 点「应用并重新生成」即自动写配置 → 重渲染 → 重建工作台（约 25 秒）。
- 不启服务时：页内「应用」会导出 `preview.json`，覆盖 `data/preview.json` 后跑 `render.py && build_workbench.py`；或命令行 `python scripts/preview_cfg.py set 4`。
- 渲染时 TRYVIEW 进度、热点总数、页脚提示、白底图模式、工作台统计都跟着配置走；当前 demo 配置为 4 个试看（2 张试看图）。

## 文字编辑（界面预览，2026-12-29）

- 工作台新增「文字编辑」页签（`build_workbench.py` 内 `TEXT_EDITOR`）：左侧 12 个图片分组（主图 01–05、详情 封面/版本清单/试看预览/适用场景/常见问题、通用 发货与售后/购买须知+页脚），右侧字段与模板真实文字一一对应，带缩略图、字数计数、已改标记、搜索、按风格切换、全部恢复默认。
- 字段三种类型：单行/多行文本、列表（可增删）、成对行（名称/说明等）。
- 目前只做了界面与本地状态：输入、切风格、搜索、增删行都可用；「应用并重新生成」尚未接保存与重渲染（计划写 `data/texts.json` 覆盖 → 只重渲染受影响的图）。

## 文字编辑接入保存 + 重渲染 & 全部下载（2026-12-29 补）

- 新增 `scripts/texts.py`：覆盖值存 `data/texts.json`（`{字段key: 值}`），`tx(key, default)` 没改走模板默认；改错/删掉该文件即回默认。
- `render.py` / `main_extra.py` 里主图 01–05、详情封面的 4 套风格标题、版本清单、试看预览提示/进度前缀/说明、场景、FAQ、通用发货售后/购买须知/页脚、白底图提示全部改为可覆盖；`TEXT_EDITOR` 的 key 与模板一一对应。
- 工作台「文字编辑」点「应用并重新生成」→ `POST /api/texts`（`serve.py`）→ 写 `data/texts.json` → 重跑 render + build（约 25 秒）→ 自动刷新；状态显示「已改 N 处 · 已保存/未保存」，未改动字段走默认。file:// 打开时降级为导出 `texts.json`。
- 全部下载：`render.py` 末尾 `build_zips()` 生成 `output/zips/mains_all.zip`（4 套 × 5 张）和 `output/zips/details_all.zip`（4 套 × 各张 PNG + `上架顺序.txt` + `hotspots.json`）；工作台「主图模板」「详情页模板」顶部各一个金色下载按钮。
- 渲染不再直接删除旧切片（会触发批量删除拦截），改为移动到 `output/_stale/<风格>/`；下载包只含 manifest 里当前有效的图。

## 按风格单独打包下载（2026-12-29 补）

- 上架时只用一套模板，全部下载无意义：`build_zips()` 改为每套风格各出两个包 `output/zips/{风格}_mains.zip`（5 张主图 + 说明.txt）和 `{风格}_details.zip`（详情 PNG + 上架顺序.txt + hotspots.json），旧 `mains_all/details_all.zip` 不再生成。
- 工作台「主图模板」每套风格标题旁有「⬇ 下载这套主图」；「详情页模板」按钮跟随当前选中的风格切换（显示张数），文件名去掉子目录层级。

## ZIP 下载兜底（2026-12-29 补）

- 预览面板等只代理图片不代理 .zip 的环境里，点下载按钮会「无法从网站提取文件」。现在页面加载时 HEAD 探测 zip：取不到就在浏览器里现场打包（fetch 各 PNG → 无压缩 ZIP，含上架顺序.txt / hotspots.json / 说明.txt），文件名与现成包一致；已实测产物与 render.py 打包字节一致（782,965 B）。
- file:// 直接双击时浏览器禁止读本地文件打包，弹提示引导跑 `python scripts/serve.py` 后从 http://127.0.0.1:8765/ 下载。

## 包内命名调整（2026-12-29 补）

- 去掉 `上架顺序.txt` 与主图包的 `说明.txt`；详情包只留图片 + `hotspots.json`。
- 包内图片改为「顺序号_中文说明.png」：主图 `01_封面主图.png … 05_白底图（详情页可点击试看）.png`，详情 `01_封面.png … 08_购买须知.png`，按名称排序即上架顺序。Python 打包与浏览器兜底打包逻辑一致（已各自实测）。

## 预览面板里文字编辑也能生效（2026-12-29 补）

- 之前 `/api/texts`、`/api/preview` 只在 http://127.0.0.1:8765/ 同源下可用，WorkBuddy 预览面板（其它端口）点「应用」会请求 404 失败。
- 现在 `serve.py` 给 `/api/*` 加 CORS（含 OPTIONS 预检）与 `/api/ping`；工作台在非 8765 端口打开时把保存请求发到 `http://127.0.0.1:8765`，成功后自动跳到 `127.0.0.1:8765/workbench.html` 看最新结果（预览面板是静态快照不会变）。文字编辑页顶部有黄色提示说明。
- 前提：本机服务要在跑（`python scripts/serve.py`，窗口别关）。

## 文字编辑顶栏调整（2026-12-29 补）

- 风格切换从面板内移到顶栏最左侧（搜索框前），始终显示；当前图 4 套共用时按钮旁标注「本图 4 套共用」。搜索框收窄为固定 240px，占位文案改短。

## 标题可编辑 + ZIP 文件夹命名（2026-12-29 补）

- 标题页 3 条候选改为输入框直接改：实时算字节（淘宝口径：汉字 2 字节 / ASCII 1 字节，≤60）、超长标红并禁止保存、复制按钮复制当前值、恢复 DeepSeek 原候选。
- 保存走 `POST /api/titles`（`serve.py`）→ 写 `data/titles.json`（覆盖 `content.json` 候选）→ 只重建工作台（秒级，不重渲染图片）；改回与原候选一致时自动删除 `titles.json`；file:// 下导出 `titles.json`。
- ZIP 包内加一层文件夹：主图包 `01_主图/01_封面主图.png…`，详情包 `02_详情图/01_封面.png…`（`hotspots.json` 仍在详情包根目录）。Python 打包与浏览器兜底打包一致。

## 试看只放原唱（2026-12-29 补）

- 伴奏视频不进试看：`preview_cfg.py` 新增 `originals()`（只取 hot1），`default_groups(n)` 改为「n 张试看图，每张 1 个原唱画面」；工作台试看设置同步（数量按钮 0/2/4/6/8/9，+ 加一张只挑没用过的原唱，仍可手动「+ 加一个画面」放伴奏）。
- 当前配置：4 张试看图 × 1 个原唱 = 4 个热点（detail_07/09/11/13_hot1），详情每套 10 张。

## 上架实测：加试看热点的正确操作（2026-12-29 补）

- 不需要进「高级编辑」：新版详情编辑里把试看图从「基础模块 → 图片」单张插入，**直接右键图片 → 添加链接**，出现可移动的半透明热区框，把框拖到中间播放画面（790×569 图上约 左62 上175 宽666 高300）。
- 链接填视频的播放地址 `https://cloud.video.taobao.com/vod/xxx.mp4`（视频空间复制），不是选「宝贝链接」。
- 4 张试看图各设 1 个热区，分别对应 detail_07/09/11/13_hot1.mp4。

## 试看热点联调通过（2026-12-29）
- 用户实测：按单张图片模块 + 右键添加链接 + 拖热区框 + 填 cloud.video.taobao.com mp4 链接的方式，PC 网页版与手机 App 都能正常点开并播放试看视频。
- P0 链路闭环：采集 → AI 文案/标题 → 4 套模板出图 → 按风格打包下载 → 上传 → 热点框选 → 双端验证。

## 模板文案参数化（换商品自动换字）+ 试看上限 4 + 输出 1440（2026-12-29 补）

### 1. 写死的文案全部可跟随商品
- 取值优先级：`data/texts.json`（工作台人工改） > `data/tpl.json`（按商品生成） > 模板默认。
- 新增 `scripts/tpl.py`：`dyn(content)` 从 `content.json` 推导年份 / 核心词 / 版本数 / 视频数 / 时长 / 分辨率 / 规格，模板里的默认文案改用它（`main01.business.feats`、`warm.points`、`edu.stats`、`tool.chips/stats`、`main02.*`、`dhero.*.chips/meta`、`dpreview.spec` 等）。就算没有 `tpl.json` 也不会残留上一个商品字样。
- 新增 `scripts/gen_tpl.py`：`python scripts/gen_tpl.py` 调 DeepSeek 按 `content.json` 生成整套 `data/tpl.json`（SPEC 里逐字段写了说明与字数）；`--init` 把当前模板默认值固化成 tpl.json（不调 AI）；`--show` 查看。`gen_content.py` 末尾会提示接着跑它。
- 原模板外的两处写死文字也纳入文字编辑：`main01.business.watermark`（背景水印年份）、`main01.business.yline`（年份行，`[词]` 渲染成金色强调）。
- **换商品注意**：除 `content.json` / `tpl.json` 外，`texts.json`、`titles.json`、`preview.json` 是上一个商品的人工修改，要清空重来（目前没做自动隔离）。
- 当前 `data/tpl.json` = 原商品文案固化（85 个字段），现有出图文字与之前一致。

### 2. 试看最多 4 个
- `preview_cfg.MAX_TRYVIEW = 4`：`default_groups()`、`normalize()`（超出的直接截掉）、`load_groups()` 缺省都按 4 封顶；工作台数量按钮改 0/1/2/3/4，「+ 加一张试看图 / + 加一个画面」到 4 个就拦；恢复默认 = 4 张原唱。
- 默认只取原唱（hot1），伴奏仍不进取；想用伴奏在已有分组里改「选择视频」即可（占 1 个名额）。

### 3. 输出尺寸 1440
- 官方要求主图和详情宽度 ≥1440px：模板继续按逻辑尺寸排版（主图 1000、详情 790），截图时 `device_scale_factor` 放大（1.44 / 1.8228），文字矢量放大不发虚。
- 主图 1440×1440；详情 1440 宽、高度按内容（当前约 1019–1037 高）。`manifest` 里 `main_width/detail_width = 1440`，切片 `width=1440`、`height` 为实际像素高。
- 试看热点像素（1440 图）：商务蓝 left113 top318 w1214 h547；暖色 left106 top318 w1229 h547；知识教程 left109 top315 w1221 h547；工具类 left109 top300 w1221 h547（`hotspots.json` 仍是归一化比例，不会因分辨率变）。
- 包体积：主图 ZIP 约 1.5–3.4MB，详情 ZIP 约 2.3–2.9MB。

## 正式版：多商品隔离 + 一键流水线（阶段一，2026-12-29）

### 目录结构（每个商品一套，互不覆盖）
```
taobao-vdemo/
├─ scripts/            共享脚本（paths.py 统一解析当前商品路径）
├─ shared/common.json  通用库：发货与售后 / 购买须知 / 页脚（新商品自动拷一份）
├─ .env .profile       共享：API key、已扫码登录的 Chrome 配置
└─ products/
   ├─ active.txt       当前商品 id
   └─ <商品id>/
      ├─ data/         product.json content.json tpl.json texts.json titles.json
      │                preview.json hot_videos.json vl.json cap_*.json pipeline_report.json
      ├─ assets/origin/  采集原图 + 主图视频
      ├─ assets/videos/  详情试看视频
      ├─ output/         <风格>/ common/ zips/ manifest.json
      └─ workbench.html 工作台
```
- 旧根级 `data/ assets/ output/ workbench.html` 已由 `scripts/migrate_products.py` 整体挪进 `products/1006547506202/`，没删没复制。
- **换商品不用再手清 texts/titles/preview**：新商品是新目录，自然没有上一个商品的人工修改。
- 工作台顶部下拉可切换商品（走 `/p/<id>/workbench.html`）；本机服务 `/api/*` 都带 `pid`，`/api/switch` 切当前商品。

### 一键流水线
```bash
cd taobao-vdemo
python scripts/build.py <淘宝商品链接或id>          # 新商品全流程
python scripts/build.py <id> --from analyze         # 从某阶段继续
python scripts/build.py <id> --only render,workbench
python scripts/build.py <id> --caps-only            # 复用已有 cap_*.json，不打开浏览器
python scripts/build.py <id> --reset-preview        # 重置试看为默认（≤4 个 hot1）
python scripts/build.py --status                    # 列出商品与已有产物
```
阶段：`collect`（抓包+解析+下载原图/主图视频/试看视频）→ `analyze`（千问 VL 逐图识别）→ `content`（DeepSeek 文案/标题）→ `tpl`（DeepSeek 模板文案）→ `preview`（试看默认配置）→ `render`（4 套出图+ZIP）→ `workbench` → `report`（`data/pipeline_report.json` + 交付摘要）。

### 单阶段脚本
- `scripts/collect.py [链接]`：用 `.profile` 登录态无界面打开商品页，监听 mtop 响应并按 `api` 名存 `cap_<api>.json`（需要的 3 个：`pcdetail.data.adjust` 主数据、`detail.getdesc` 详情+热点、`cloudvideo.video.query` 主图视频；旧 cap 挪 `data/_stale_caps/`）。登录态失效先 `python scripts/login.py <链接>` 扫码；被风控用 `VDEMO_HEADLESS=0 python scripts/collect.py <链接>` 看页面过验证。实测本商品 6s 抓完 3 个接口。
- `scripts/extract.py`：按 api 名解析（不再依赖 cap 文件序号），店铺/卖家/价格来自响应，不再写死。
- `scripts/analyze.py [id] [--force] [--limit N]`：千问 VL 逐图输出 `all_text / watermark / role / info` 到 `vl.json`；**已有的图默认跳过**（省调用费），`--force` 重做。本机没有 OCR 库，统一走 VL；并发 `VDEMO_VL_WORKERS`（默认 4）。
- `scripts/gen_content.py`：给 DeepSeek 的事实材料由 `product.json + vl.json + hot_videos.json` 自动拼装；输出后做字数收敛（核心词 ≤4 字、副标题 ≤10、版本 ≤4 个等，超长截断），避免换商品压字。
- `scripts/gen_tpl.py`：SPEC 示例改中性版式样例（不含原商品词）；新增字数校验 `LIMITS`——模型文案超过版式容量就不采用，渲染时退回动态默认值；实测新商品 34/60 采用、其余回落默认，出图不压字。
- `scripts/preview_cfg.py`：去掉写死的 9 组 DEFAULT_PAIRS，`default_groups` 按 hot1 视频生成「试看 01…」通用组；`auto_setup(pid)` 供流水线调用。
- `scripts/serve.py`：`/` 跳当前商品；`/p/<id>/workbench.html` 302 到 `/products/<id>/workbench.html`；保存文字/试看/标题都按 pid 写目录；跨端口保存跳 `/p/<pid>/workbench.html`。

### 已知边界
- 新商品 AI 文案被字数校验丢掉的字段会显示动态默认值（年份/核心词/版本数等），可在工作台「文字编辑」按需改字后重新生成；默认试看组名是「试看 01」、画面名「试看」，可在「试看设置」改成真实版本名。
- 素材（试看视频/原图）下载量大的商品，`collect` 阶段耗时主要在下载视频（本商品 18 个约 1.4GB）。
- 阶段二（上架清单/字体固定）、阶段三（批量）未开始；`hotspots.json` 暂保留。

## 工作台重构 + 原图手动编辑（2026-12-30）

### 1. 编辑列表页（app/）
- 去掉行内「全屏」按钮、工作台内「全屏打开」链接；每行只留「编辑 ▾」。
- 行内风格下拉选好后先 `confirm` 确认，取消则下拉回滚，确认才 `/api/style` 重出。

### 2. 工作台 4 个页签（scripts/workbench_template.html，新）
- `概览` / `预览编辑` / `标题` / `原图资源`；当前页签存 sessionStorage `wb_tab`，保存/重渲染后停在原页签。
- 旧「文案」页签已删（无必要：生成结果都已在出图里可见）；「主图模板/详情页模板/文字编辑」合并为「预览编辑」；「试看视频/原图审核」合并为「原图资源」（小标签：主图 / 详情图 / 视频）。
- 预览编辑三栏：
  - 预览区：主图大图（滚轮或左右按钮切换、点图开灯箱看细节，滚轮缩放/拖动平移/双击还原/Esc 关闭）；详情图（左右按钮 + 滑块列表切换，点网格开灯箱，图上热点可播试看视频）。
  - 排序区：主图、详情图两组可拖拽列表（HTML5 拖拽，拖到谁前面谁后让），原图复用项带「原图」徽标。
  - 设置区：保存排序、全套下载（`<id>_全套素材.zip`，内含 `01_主图/`、`02_详情图/`、`hotspots.json`）、应用并重新生成；下方平铺当前风格（通用 + 当前风格）的文字字段，可改后保存。
- 原图资源：卡片只有「复用 / ✎ 编辑」两个按钮；复用的图追加到对应组末尾（主图→主图、详情→详情，默认不复用），编辑弹窗见下。

### 3. 复用 + 排序（scripts/layout.py，新）
- `products/<pid>/data/layout.json`：`{reuse:{main:[],detail:[]}, order:{main:[],detail:[]}}`。排序键 `g:<key>`（模板生成图）/ `o:<name>`（复用原图）；`order` 留空 = 默认顺序。
- 出图后 `layout.apply_to_manifest` 写入 manifest：复用项变成品 PNG（JPG 也转 PNG），重新连续编号（主图 `main_XX.png`、详情 `detail_XX.png`），写 `layout_key / reused / no / file`；有序成品在 `output/<style>/ordered/`，旧文件挪 `output/_stale/`。
- 保存排序（`POST /api/layout`）：立即重排 + 重打包 ZIP（`<style>_mains.zip/_details.zip/_all.zip`）+ 重建工作台；源图缺失的项自动剔除并重新连续编号。
- 上架清单/上架步骤/下载包全部按保存后的排序与编号；`/api/product` 的 `zips` 增加 `all`。

### 4. 原图手动编辑（scripts/imgedit.py，新）
- 弹窗 Canvas 编辑器：框选 / 涂抹（笔刷 6–120px）/ 移动，缩放（滚轮、按钮、适应、1:1），智能修补（cv2 Telea inpaint）/ 马赛克 / 模糊；首次改图前备份到 `assets/origin/_orig/<name>`，可「还原原图」（备份归档为 `_restored_<name>`）。
- 编辑中的复用原图会同步更新有序成品与 ZIP。
- 已知边界：出图模板仍不直接取原图（详情页走模板渲染），改原图影响的是原图资源本身与复用/下载包。

## 亮/暗主题 + 预览编辑/设置区改造（2026-12-30 凌晨）

### 1. 跟随浏览器/系统自动切夜间模式
- 工作台（`workbench_template.html`）与外层主界面（`app/app.css`）都用 CSS 变量 + `@media (prefers-color-scheme: light)`：暗色=原有配色不变；亮色=米色配色（`#f3ecdd` 底 / `#fbf6ec` 面板 / 深棕文字 / 深金 `#a8681a` 强调）。无需开关，改浏览器或系统主题即切换。
- 看图/修图类固定深色：图片预览底、灯箱、视频弹窗、原图编辑弹窗保持深底。笔记：`--stage` 在亮色下仍为深色。

### 2. 预览区
- 主图：单张左右切换（按钮 / 滚轮 / 在图上左右拖动），点图开灯箱。
- 详情图：去掉左右按钮与滑块，所有详情图按当前排序**上下连续拼成一张长图**（`.pvbx.pvdet`，亮/暗高 660px，≤1100px 760px），容器内滚轮/滚动条连续滚动；每张左上角有「序号 · 标题」小标，点单张开灯箱，试看热点仍可点播。
- 三栏等高：`.ed-layout` 拉伸对齐，排序区/设置区使用 `.edp.edp-side{height:0;min-height:100%}` + 内部 `.side-body` 滚动，三栏底边对齐；≤1100px 退回单列。

### 3. 设置区：先选图、再改字
- 选图：单击「排序区」缩略图选中（金色描边）；主图选中同步切到该张预览，详情图选中滚动定位并描边。未选中时提示点缩略图。
- 字段按图分组（11 组）：主图 01–05、详情 封面/版本清单/适用场景/常见问题/发货与售后/购买须知（含页脚）。白底图只显示当前生效的那条提示（`data.whitebg_mode`）；「试看预览」通用图无文字；**复用原图**只显示「✎ 编辑这张原图」按钮（打开原图编辑弹窗）。
- 改动先留在页面（行/dirty，缩略图角标「未保存」）；切图不丢。**保存修改**（`POST /api/texts/save`）只写 `texts.json` 并重建工作台数据，不重画，改动图标「待生成」；**重新生成**（`POST /api/texts`）要求先保存（有未保存改动会拦下），只重拍文字有变化的图，然后刷新。刷新/重启后「待生成」状态持久（`render.py` 结束时写 `data/render_texts.json` 快照，工作台比较已保存覆盖值 vs 快照）。
- 共享字段自动联动：`main01.*.hero_desc` 同时影响主图01+详情封面；`main01.*.subtitle` 在商务蓝下也影响详情封面；`dversions.*.items` 在教育风下也影响主图01 —— 改一处这些图都会标脏/待生成。

### 4. 增量重拍（render.py）
- 主图与专属详情图按「渲染代码 mtime + 完整 HTML 内容」哈希缓存到 `output/common/render_cache.json`，内容不变直接复用已有 PNG（日志 `[主图·复用]` / `[专属·复用]`），只有变化的图才重拍；白底图/试看图/通用图沿用原有 cman 缓存。实测只改主图 02 时整套流程约 3 秒、只重拍 main_02。
- 备注：`render_texts.json` 为新增快照文件；老商品已有 `texts.json` 的（1006547506202 两条人工改字）已用其内容初始化快照，视作已渲染。

## 项目目录：按日期归档采集资料 / 制作产物（2026-12-30）

- 设置入口：采集页右上「⚙ 设置」→「项目目录」。可手填路径、点「选择文件夹…」弹系统选择框（Tk 子进程，失败退回系统 FolderBrowserDialog）、「打开目录」用资源管理器打开、「立即同步已有商品」一键补齐历史商品。留空 = 不归档（默认）。
- 目录结构（日期 = 商品采集日期，与清理页分组一致）：
  ```
  <项目目录>/
    2026-12-29/
      采集资料/<商品id>/origin/  videos/  cap_*.json
      制作产物/<商品id>/output/  workbench.html
  ```
- 归档时机：采集成功（采集资料）、制作/换风格成功（制作产物）、文字重渲染或保存排序/复用、原图编辑/还原（outputs / collected+outputs）后自动增量复制；相同大小+mtime 的文件跳过；`output/_stale` 不归档；只增不删，清理页清理本地文件不会删除项目目录里的归档。
- 校验：项目目录不能是文件、不能放在 `products/` 里；保存时会创建目录并做可写测试。归档失败只打日志（`[项目目录] ...`），不影响任务结果。
- 实现：`scripts/projdir.py`（date_of / sync / sync_all / pick_folder / open_dir）；`config.py` 增加 `project_dir` 默认空；`serve.py` 新增 `POST /api/project_dir/pick|open|sync`，`/api/settings` 校验，`run_pipeline/run_build/原图编辑` 成功后同步；`jobs.py` 在采集/制作/换风格成功后同步；`app/index.html` 设置弹窗新增「项目目录」段，`app/app.js` 对应按钮与保存。

## 修复中文项目目录乱码 + 设置里新增 AI 模型接口（2026-12-30）

- 中文路径：本机 Python 没装 tkinter，选文件夹走的是 Windows FolderBrowserDialog 兜底，之前把系统对话框脚本的控制台输出（GBK）当 UTF-8 解 → 中文变 `?` 乱码，保存后目录不存在、打开目录也失效。现改为：选择的路径先写入临时文件（UTF-8），主进程读文件；同时 `/api/settings` 保存项目目录时拒绝含 `U+FFFD`/控制字符的路径。打开目录 `os.startfile` 对中文路径已验证返回 ok。
- AI 接口入口：设置弹窗新增「AI 模型接口」段（两栏）：千问 VL（识图）与 DeepSeek（文案/标题/模板文案）的 API Key、接口地址、模型。Key 回显为空、只显示「已配置，留空不改 / 未配置」；留空任意项 = 不修改原值。保存写项目根 `.env`（`DEEPSEEK_API_KEY/BASE/MODEL`、`QWEN_API_KEY/BASE`、`QWEN_VL_MODEL`）。
  - 用 AI 的地方（都在「制作」阶段，采集不调用）：`analyze.py` 千问 VL 逐图识别 → `gen_content.py` DeepSeek 文案/标题 → `gen_tpl.py` DeepSeek 模板文案。智能选风格只是关键词打分，不调 AI。
  - 接口：`GET /api/settings` 增 `ai`（`{qwen:{key:'',has_key,base,model}, deepseek:{...}}`）；`POST /api/ai/config` 写 `.env` 并返回最新配置与 health。

## 千牛草稿自动化（2026-12-30）

- 作用：在发布页点「存千牛草稿」，自动打开淘宝发布页（千牛网页版）→ 选类目 → 填标题 / 类目属性（案例展示）/ 一口价 / 总库存 → 上传 1:1 主图（按 `output/<风格>/ordered/main_01..N.png`，最多 5 张）→ 插入宝贝详情图（按 `detail_01..N.png` 顺序）→ 点「保存草稿」。**只保存草稿，绝不点「提交宝贝信息」**；上架仍由人工核对后手动提交。
- 登录：卖家中心与买家登录态分开，需扫码一次。发布页「登录千牛」按钮（或 `python scripts/seller_login.py`）打开可见 Chrome 到 `myseller.taobao.com` 扫码，登录成功自动关闭并保存会话到项目根 `.seller_state.json`（关窗后会话 Cookie 会失效，所以单独存 state；采集用的 `.profile` 不受影响）。
- 类目：固定 `商务/设计服务>>设计服务>>设计素材/源文件`（catId `201160807`）；发货时间（48小时内）、运费模板（包邮）、支付信息、上架时间（立刻上架，草稿不生效）沿用发布页默认。
- 发布页设置：千牛一口价 `qn_price`（默认 6.00）、总库存 `qn_stock`（默认 999），保存到 `products/settings.json`；登录状态实时显示。点「存千牛草稿」时弹窗可改标题（默认推荐候选，可拉候选或手改）、价格、库存。
- 结果回写：成功后写 `products/<pid>/data/qn_draft.json`（draft_id / title / price / stock / saved_at / edit_url），发布队列该商品显示「千牛草稿 <ID> · ¥x」标签，可再点「标记为已发布」记录上架时间。
- 实测：商品 1001566805101 → 草稿 1838593010（5 主图 + 9 详情图，¥6.00 / 999）；1039807967241 → 草稿 1838493028（5 主图 + 6 详情图，¥6.00 / 999）；发布页全程约 90–100 秒。
- 已知限制：草稿箱上限 10 条（超了保存时淘宝会拦，需先删旧草稿；本店历史草稿多，实测删掉 2 条空草稿后可继续存）；试看热点与主图视频已在后续版本支持自动写入（已过审立即写入，未过审交错补挂，见下节）；淘宝发布页改版可能需更新选择器；重复存同一商品或重复上架会新建草稿/新商品（生成新商品 ID），不会覆盖旧的。
- 实现：`scripts/qn_publish.py`（Playwright 无头自动化，输出 `QN_RESULT {json}`）、`scripts/seller_login.py`（扫码并存 `.seller_state.json`）；`serve.py` 新增 `GET /api/qn/status`、`POST /api/qn/login`、`POST /api/qn/draft {pid,title?,price?,stock?}`；`config.py` 增 `qn_price/qn_stock`；`app/index.html` 发布设置区与 `app/app.js`（`qnDraft / checkQnState / qnLoginStart`）对应 UI。

## 发布页改版：设置集中 + 上架到仓库 + 自动核对（2026-12-30 补）

- **顶部设置入口**：发布页顶部只留状态条（千牛登录 / 发布状态检测 / ⚙ 设置）；点「设置」直接定位到「发布设置」分类。采集页顶部也新增「千牛登录」状态（未登录可点「登录千牛」扫码）。
- **设置按分类**：左侧 7 类导航（采集参数 / 项目归档 / 默认模板 / AI 模型接口 / 淘宝登录 / 发布设置 / 千牛登录），右侧单面板编辑；底部「保存设置」统一保存。
- **发布设置**：千牛一口价、总库存（默认 10000）、已发布提醒清理天数、**上架位置**（草稿箱 / 仓库中，默认仓库中）、**商品类目预设**（默认 设计素材/源文件 catId 201160807，可自定义 ID+名称）、**品牌预设**（默认 `other` → 自动匹配下拉里的 other/其他）与**型号预设**（默认「通用」）、**店铺分类按月自动加入**开关。
- **必填项实测**：发布页标星必填 = 品牌 + 型号（型号是品牌选了之后出现的必填项）；只填品牌会报「必填项型号不能为空」。现在自动填 品牌=other/其他、型号=通用，通过校验。
- **上架到仓库（放入仓库）**：脚本在「上架时间」选「放入仓库」→ 点「提交宝贝信息」→ 到「仓库中的宝贝」按标题核对拿到商品 ID；成功后 serve 直接写 `publish.json`（`location=warehouse`, `source=qn_auto`, `item_id`）。草稿箱模式仍走「保存草稿」；店铺草稿箱上限 10 条，批量上架前会自动读取草稿数，超限弹窗提示并引导去改上架位置。
- **店铺分类按月**：脚本打开千牛「宝贝分类管理」（siteadmin.taobao.com/category/index.htm），读现有 `input.J_CatName`，按店里已有命名习惯生成当月分类（现有「25年10月」→ 2 位年，生成「26年12月」），没有则点「添加手工分类」新建并保存；发布页在「店铺中分类」勾选当月分类。已实测新建「26年12月」并挂到商品上。
- **发布状态自动检测**：新接口 `POST /api/qn/check_published` 跑 `qn_publish.py --check` 读取 出售中 / 仓库中 / 草稿 列表（`?pageSize=100`），按商品 ID 或标题匹配，匹配到出售中或仓库中就自动写 `publish.json` 标记已发布（仓库中也算已上架，记录 location / item_id）；进入发布页、千牛登录成功后、每次上架后自动执行，也可点「重新检测」。自 v0.16.3 起：优先按 item_id 精确匹配（多轮分配防同一宝贝绑给多个商品），标题只在完全相等时匹配（去掉旧的 12 字前缀模糊匹配，且不能抢已被其它商品绑定的 ID）；手动「改回未发布」会打 `manual_unpublished` 标记并清理 qn_draft 旧 ID 与待补挂任务，此后自动核对不再把它标回已发布，只有手动点「重新检测」才会重新核对。读到的 出售中/仓库中/草稿 数量缓存在 `products/qn_listings.json`。
- **批量上架**：发布队列每行前加勾选框；队列右上「全部上架」「上架已勾选（N）」。仓库模式自动跳过已上架商品；草稿模式超 10 条弹窗拦截。
- **实测**：1001566805101 → 仓库中商品 `1111334646354`（5 主图 9 详情，¥6 / 库存 10000，品牌 other、型号 通用、分类 26年12月）；1039807967241 → 仓库中 `1113604716423`（5 主图 6 详情）；自动检测结果 出售中 21 / 仓库中 3 / 草稿 21，两条均显示「已上架 · 仓库中」。
- **已实现（后续版本）：详情图试看热点自动化**。早期评估记录：难点：① 热点链接必须是淘宝视频空间的 `cloud.video.taobao.com/vod/*.mp4` 地址，本地试看视频（53–100MB/个）得先自动上传到淘宝视频空间并等转码拿到链接；② 新版编辑器里要右键单张详情图 →「添加链接」→ 拖动半透明热区框到固定坐标（模板固定居中 56%×56%），是画布拖拽交互，选择器脆弱；③ 详情图需逐张作为「单张图片模块」插入才能加热点。技术上可做，但要先做视频上传，工程量大，暂未纳入本轮。

## 试看视频上传 + 审核轮询（阶段 A，2026-12-30 补）
- 新增 `scripts/video_space.py`：把试看配置（`data/preview.json` 的 `groups[].items[].video`）用到的视频上传到淘宝视频空间（`https://myseller.taobao.com/home.htm/sucai-video/home`），轮询审核状态，通过后记录 mp4 链接到 `products/<pid>/data/video_links.json`。
  - `python scripts/video_space.py <pid> --check`：查一次审核状态；`--upload`：补传未上传 + 查一次；`--watch`：上传 + 退避轮询（10 分钟内 30s，之后 120s；上传后超 2 小时仍「审核中」按不通过处理，状态标 `timeout` 并停止自动轮询，允许更换视频后重传）。
  - 视频空间里已有同名且已通过的视频直接复用（记 id 拼 `http://cloud.video.taobao.com/play/u/null/p/1/e/6/t/1/<id>.mp4`）；同名在审核中不重复上传；上传弹窗出现「发布成功」且弹窗自动关闭才算完成。
  - 列表页卡片 `[class*="VideoList_videoItem"]`：`id` 为视频 ID（审核中为空），`[class*="itemTitleContent"]` 文件名，`[class*="invalidMask"]` 遮罩文案（审核中 / 审核不通过 / 空 = 通过）。
- `serve.py`：`GET /api/video/status?pid=` 返回该商品每个试看视频状态（`approved/pending/rejected/missing` + link + 时间 + 后台任务最后一行日志）；`POST /api/video/start {pid, mode: watch|check|upload}` 启后台任务。
- 发布页展开「上架清单」新增「试看视频上传（淘宝视频空间）」卡片：每行 文件名·试看分组 / 状态 / 复制 mp4 链接，右上「上传并检测审核」「刷新审核状态」，运行时每 2.5s 自动刷新。
- 上架策略：审核没通过前先不带热点上架（当前 `qn_publish.py` 仍是纯详情图，热点自动写入属阶段 B，未做）。
