# -*- coding: utf-8 -*-
"""按商品生成模板固定位文案 data/tpl.json（换商品时用）。

用法：
  python scripts/gen_tpl.py            # 用 DeepSeek 按 content.json 重新生成整套 tpl.json
  python scripts/gen_tpl.py --init     # 把当前模板默认值固化成 tpl.json（不调 AI）
  python scripts/gen_tpl.py --show     # 看一下当前 tpl.json

优先级：data/texts.json（工作台人工改） > data/tpl.json > 模板内置默认。
deepseek 返回缺的字段不写进 tpl.json，渲染时自动退回动态默认值（年份/数量/时长等由 content.json 推导）。
SPEC 里的示例是中性版式样例（不含任何具体商品的词），只用来告诉模型类型与字数规模。
"""
import os, sys, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tpl
import paths

P = paths.get()
# 属于「通用库」的字段不进 tpl.json（所有商品共用，来自 data/common.json）
COMMON_PREFIX = ('delivery.', 'notices.', 'footer.', 'whitebg.')
# 直接取 content.json 的字段也不进 tpl.json（文案生成时已经写好）
CONTENT_KEYS = ('main01.*.subtitle', 'main01.*.hero_desc', 'dhero.*.hero_desc')

# key → (说明, 类型, 示例值)
#   typ: str / area / list / pairs ；示例只用中性词，模型按 content.json 换成当前商品的真实信息
SPEC = [
    ('main01.business.pill', '商务蓝·左上角胶囊标签', 'str', '高清素材 · 多版本合集'),
    ('main01.business.year', '商务蓝·右上角年份行', 'str', '2026 · 高清数字素材'),
    ('main01.business.eyebrow', '商务蓝·英文眉标（全大写英文）', 'str', '2026 HD DIGITAL PACK'),
    ('main01.business.watermark', '商务蓝·背景水印大数字（年份）', 'str', '2026'),
    ('main01.business.yline', '商务蓝·金色标题上方一行，想标金色的词放方括号内', 'str', '2026 [高清] · 精选素材'),
    ('main01.business.feats', '商务蓝·四个卖点格 [大字, 小字]', 'pairs', [['高清', '画质清晰'], ['完整', '内容齐全'], ['多套', '版本合集'], ['多格式', '按需选用']]),
    ('main01.business.foot', '商务蓝·底部金色横条', 'str', '拍下自动发网盘链接 · 24 小时自动发货'),
    ('main01.warm.year', '暖色·顶部大年份', 'str', '2026'),
    ('main01.warm.year_sub', '暖色·大年份下方小字', 'str', '高 清 素 材 · 多 版 本 合 集'),
    ('main01.warm.tag', '暖色·左侧倾斜标签', 'str', '多版本合集 · 高清素材'),
    ('main01.warm.badge', '暖色·圆形徽章 [[大字, 小字]]', 'pairs', [['多套', '版本任选']]),
    ('main01.warm.points', '暖色·卖点胶囊标签（3–4 个）', 'list', ['多套版本合集', '高清画质文件', '多种规格可选', '拍下自动发网盘']),
    ('main01.warm.foot', '暖色·底部深色横条', 'str', '拍下自动发网盘 · 24 小时自动发货'),
    ('main01.edu.badge', '知识教程·顶栏黑底标签', 'str', '素材档案'),
    ('main01.edu.topmid', '知识教程·顶栏中间', 'str', '2026 · 精选数字素材'),
    ('main01.edu.lesson', '知识教程·顶栏右侧（英文编号 + 中文）', 'str', 'LESSON 01 / 清单'),
    ('main01.edu.kicker', '知识教程·米色眉标（以 — 开头）', 'str', '— 精选高清数字素材'),
    ('main01.edu.h1s', '知识教程·主标题下方副行（只写规格/版本卖点，不重复核心关键词）', 'str', '高清素材 · 多版本合集'),
    ('main01.edu.card_title', '知识教程·右侧卡片标题', 'str', '本套包含'),
    ('main01.edu.stats', '知识教程·底部三组统计 [[数字, 说明]]', 'pairs', [['6', '套版本合集'], ['8', '个高清文件'], ['3:00', '单条时长']]),
    ('main01.edu.stamp', '知识教程·红色圆章 [大字, 小字]', 'pairs', [['自动', '发货']]),
    ('main01.edu.footer', '知识教程·底栏文字', 'str', '高清画质 · 拍下自动发网盘链接'),
    ('main01.tool.wint', '工具类·窗口标题（英文文件名）', 'str', 'asset_pack_2026.exe'),
    ('main01.tool.winr', '工具类·窗口右侧状态（英文大写）', 'str', 'STATUS: READY'),
    ('main01.tool.kick', '工具类·命令行第一行', 'str', 'pack_2026 --detail'),
    ('main01.tool.sub', '工具类·副标题（以 // 开头，不重复核心关键词）', 'str', '// 高清素材 · 多版本合集'),
    ('main01.tool.chips', '工具类·5 个参数胶囊（每个「粗体词 + 空格 + 说明」）', 'list', ['高清 画质清晰', '完整 内容齐全', '多套 版本可选', '多文件 打包交付', '自动 网盘发货']),
    ('main01.tool.ph', '工具类·右侧面板标题（英文方括号）', 'str', '[ PACKAGE_INFO ]'),
    ('main01.tool.stats', '工具类·右侧三行参数 [名称, 值]', 'pairs', [['文件数量', '8×文件'], ['清晰度', '高清'], ['单条时长', '3:00']]),
    ('main01.tool.bars', '工具类·进度条三行 [名称, 百分比]', 'pairs', [['高清画质', '100%'], ['版本完整度', '96%'], ['内容覆盖', '88%']]),
    ('main01.tool.status', '工具类·底部状态条', 'str', 'AUTO_DELIVERY = ON · 百度网盘'),
    ('main01.red.pill', '中国红·右上胶囊标签', 'str', '多套版本 · 臻藏合集'),
    ('main01.red.year', '中国红·右上角年份', 'str', '2026'),
    ('main01.red.eyebrow', '中国红·标题上方眉标（— 开头结尾）', 'str', '— 精选素材 · 高清臻选 —'),
    ('main01.red.feats', '中国红·四个竖匾卖点 [大字, 小字]', 'pairs', [['高清', '画质清晰'], ['多套', '版本齐全'], ['完整', '内容齐全'], ['24H', '自动发货']]),
    ('main01.red.foot', '中国红·底部金色横条', 'str', '拍下自动发百度网盘 · 24 小时自动发货'),
    ('main01.fresh.pill', '清新绿·右上胶囊标签', 'str', '清新精选 · 高清素材'),
    ('main01.fresh.year', '清新绿·右上角年份', 'str', '2026'),
    ('main01.fresh.kicker', '清新绿·标题上方眉标（— 开头结尾）', 'str', '— 精选素材 · 自然清新 —'),
    ('main01.fresh.feats', '清新绿·四宫格卖点卡 [数值, 说明]', 'pairs', [['高清', '画质清晰'], ['多套', '多版本可选'], ['齐全', '文件齐全'], ['24H', '自动发货']]),
    ('main01.fresh.foot', '清新绿·底部深绿横条', 'str', '拍下自动发百度网盘 · 24 小时自动发货'),
    ('main01.ink.kicker', '古风水墨·顶部方框眉标', 'str', '精选素材 · 卷轴臻选'),
    ('main01.ink.sub', '古风水墨·大字下方副行（不重复核心词）', 'str', '多套高清素材合集'),
    ('main01.ink.side', '古风水墨·右侧竖排点缀小字', 'str', '山水墨韵 · 臻选素材'),
    ('main01.ink.card_title', '古风水墨·左卡标题', 'str', '卷内清单'),
    ('main01.ink.param_title', '古风水墨·右卡标题', 'str', '规格一览'),
    ('main01.ink.stats', '古风水墨·右卡三行参数 [数值, 说明]', 'pairs', [['多套', '版本合集'], ['齐全', '文件数量'], ['高清', '画质规格']]),
    ('main01.ink.stamp', '古风水墨·朱砂方印 [[上行两字, 下行两字]]', 'pairs', [['精选', '素材']]),
    ('main01.ink.footer', '古风水墨·底部墨色横条', 'str', '高清画质 · 拍下自动发网盘链接'),
    ('main02.*.title', '主图02·主标题，\\n 换行（第二行变主题色）', 'area', '多套版本\n内容预览'),
    ('main02.*.sub', '主图02·副标题（版本清单一句话）', 'str', '版本一 · 版本二 · 版本三 · 加量款'),
    ('main02.*.tiles', '主图02·预览格子 [名称, 时长]（4–6 个）', 'pairs', [['版本一', '3:00'], ['版本二', '3:00'], ['版本三', '3:00'], ['加量款 A', '3:00'], ['加量款 B', '3:00'], ['加量款 C', '3:00']]),
    ('main02.*.note', '主图02·底部小字（* 开头）', 'str', '* 画面为版式示意，实际内容以网盘内文件为准'),
    ('main02.*.foot', '主图02·底部横条', 'str', '高清 · MP4 · 单条约 3:00'),
    ('main02.business.kicker', '主图02·商务蓝眉标（英文大写）', 'str', 'MULTI-VERSION COLLECTION'),
    ('main02.warm.kicker', '主图02·暖色眉标', 'str', '多版本合集 · 内容示意'),
    ('main02.edu.kicker', '主图02·知识教程眉标', 'str', '素材档案 / 内容预览'),
    ('main02.tool.kicker', '主图02·工具类眉标（$ 开头）', 'str', '$ preview_grid --versions=6'),
    ('main02.red.kicker', '主图02·中国红眉标', 'str', '国潮臻选 · 画面预览'),
    ('main02.fresh.kicker', '主图02·清新绿眉标', 'str', '清新合集 · 画面预览'),
    ('main02.ink.kicker', '主图02·古风水墨眉标', 'str', '卷轴预览 · 画面示意'),
    ('main03.*.title', '主图03·主标题，\\n 换行（第二行变主题色）', 'area', '自动发货\n24H 值守'),
    ('main03.*.sub', '主图03·副标题', 'str', '拍下即发百度网盘链接 · 无需等人工'),
    ('main03.*.steps', '主图03·四步流程 [标题, 说明]', 'pairs', [['拍下付款', '选好版本 直接下单'], ['系统自动发链接', '百度网盘链接自动发送'], ['保存 / 下载', '打开链接 转存到自己的网盘'], ['随时使用', '素材留在网盘 随时下载']]),
    ('main03.*.tip', '主图03·提示行', 'str', '拍下后不用找我 · 系统自动发货 · 半夜下单也能收到'),
    ('main03.*.foot', '主图03·底部横条', 'str', '虚拟商品 自动发货 · 拍前请确认版本与用途'),
    ('main03.business.kicker', '主图03·商务蓝眉标（英文大写）', 'str', 'AUTO DELIVERY · 24H'),
    ('main03.warm.kicker', '主图03·暖色眉标', 'str', '自动发货 · 不用等人工'),
    ('main03.edu.kicker', '主图03·知识教程眉标', 'str', '发货说明 / 服务模式'),
    ('main03.tool.kicker', '主图03·工具类眉标（$ 开头）', 'str', '$ deliver_service --mode=auto'),
    ('main03.red.kicker', '主图03·中国红眉标', 'str', '自动发货 · 拍下即发'),
    ('main03.fresh.kicker', '主图03·清新绿眉标', 'str', '自动发货 · 无需等人工'),
    ('main03.ink.kicker', '主图03·古风水墨眉标', 'str', '自动发货 · 即拍即得'),
    ('main04.*.title', '主图04·主标题，\\n 换行（第二行变主题色）', 'area', '售后无忧\n失效补发'),
    ('main04.*.sub', '主图04·副标题', 'str', '链接失效 / 素材丢失 · 凭订单联系补发'),
    ('main04.*.rows', '主图04·三条保障 [标题, 说明]', 'pairs', [['链接失效 免费补发', '购买起 3 个月内有效 · 凭订单联系'], ['素材丢失 联系即补', '提供订单信息 · 核实后补发'], ['拍前请确认', '虚拟数字素材 · 不支持退换']]),
    ('main04.*.foot', '主图04·底部横条', 'str', '补发自购买起 3 个月内有效 · 虚拟商品不支持退换'),
    ('main04.business.kicker', '主图04·商务蓝眉标（英文大写）', 'str', 'AFTER-SALES GUARANTEE'),
    ('main04.warm.kicker', '主图04·暖色眉标', 'str', '售后保障 · 失效补发'),
    ('main04.edu.kicker', '主图04·知识教程眉标', 'str', '售后条款 / 补发说明'),
    ('main04.tool.kicker', '主图04·工具类眉标（$ 开头）', 'str', '$ after_sales --policy=3m'),
    ('main04.red.kicker', '主图04·中国红眉标', 'str', '售后保障 · 安心选购'),
    ('main04.fresh.kicker', '主图04·清新绿眉标', 'str', '售后无忧 · 失效补发'),
    ('main04.ink.kicker', '主图04·古风水墨眉标', 'str', '售后无忧 · 失效补发'),
    ('dhero.business.chips', '详情封面·商务蓝参数标签', 'list', ['高清画质', '多套版本', '自动发货']),
    ('dhero.business.h1', '详情封面·商务蓝主标题，\\n 换行', 'area', '2026\n精选数字素材'),
    ('dhero.business.kicker', '详情封面·商务蓝顶部小标签', 'str', '2026 · 多版本高清数字素材'),
    ('dhero.warm.yr', '详情封面·暖色大年份', 'str', '2026'),
    ('dhero.warm.pill', '详情封面·暖色顶部小标签', 'str', '多版本合集 · 高清素材'),
    ('dhero.warm.h1', '详情封面·暖色主标题，\\n 换行（第二行高亮）', 'area', '精选数字素材\n多版本合集'),
    ('dhero.edu.h1', '详情封面·知识教程主标题，\\n 换行（第二行首词加下划线）', 'area', '2026\n精选数字素材 多版本合集'),
    ('dhero.edu.sub', '详情封面·知识教程副标题行', 'str', '高清素材 · 多版本合集'),
    ('dhero.edu.meta', '详情封面·知识教程参数条 [[大字, 说明]]', 'pairs', [['6 套', '版本合集'], ['8 个', '高清文件'], ['3:00', '单条时长'], ['高清', '画质清晰']]),
    ('dhero.tool.kick', '详情封面·工具类命令行', 'str', 'pack_2026 --detail'),
    ('dhero.tool.h1', '详情封面·工具类主标题，\\n 换行', 'area', '精选数字素材\n多版本合集'),
    ('dhero.tool.sub', '详情封面·工具类副标题（// 开头）', 'str', '// 高清素材 · 多版本合集'),
    ('dhero.tool.chips', '详情封面·工具类参数标签', 'list', ['高清 画质清晰', '3:00 时长', '6 套版本', '8 个文件', '多格式']),
    ('dhero.red.h1', '详情封面·中国红主标题，\n 换行', 'area', '2026\n精选素材合集'),
    ('dhero.red.h2', '详情封面·中国红副标题', 'str', '多套版本高清合集'),
    ('dhero.red.kicker', '详情封面·中国红顶部小标签', 'str', '2026 · 国潮臻选'),
    ('dhero.red.chips', '详情封面·中国红参数标签', 'list', ['高清画质', '多套版本', '自动发货']),
    ('dhero.fresh.yr', '详情封面·清新绿顶部年份', 'str', '2026'),
    ('dhero.fresh.pill', '详情封面·清新绿胶囊标签', 'str', '多套版本 · 高清素材'),
    ('dhero.fresh.h1', '详情封面·清新绿主标题，\n 换行（第二行高亮）', 'area', '精选素材\n多套版本合集'),
    ('dhero.fresh.kicker', '详情封面·清新绿顶部小标签', 'str', '精选素材 · 清新合集'),
    ('dhero.ink.h1', '详情封面·水墨主标题（行楷，只写核心词，≤6字）', 'str', '精选素材'),
    ('dhero.ink.sub', '详情封面·水墨副标题行', 'str', '多套高清版本合集'),
    ('dhero.ink.kicker', '详情封面·水墨顶部标签', 'str', '卷轴臻选 · 精选素材'),
    ('dversions.*.title', '详情·版本清单分区标题', 'str', '版本清单'),
    ('dpreview.*.title', '详情·试看预览分区标题', 'str', '试看预览'),
    ('dpreview.*.progress', '详情·试看进度号前缀（英文短词）', 'str', 'TRYVIEW'),
    ('dpreview.*.spec', '详情·试看卡片规格小字', 'str', '高清 · MP4'),
    ('dpreview.*.tip', '详情·试看画面上的提示语', 'str', '点击画面 播放试看'),
    ('dscenes.*.title', '详情·适用场景分区标题', 'str', '适用场景'),
    ('dfaq.*.title', '详情·常见问题分区标题', 'str', '常见问题'),
]


# 版式容量上限：以 SPEC 中性示例的字数规模为基准（示例本身按当前模板能承载的字数写的）。
# str/area 每行 +2 字容差；list/pairs 单元格 +2 字容差；个别会压到装饰元素的字段单独收紧：
#   main01.warm.title 首行必须 ≤6 字（第 7 字起会撞右上角圆形徽章）
#   main01.edu.h1 每行 ≤7 字（左栏宽 600px，再长会压右侧卡片）
TOL = 2
LINE_CAP = {'main01.warm.title': [6, 9], 'main01.edu.h1': [7, 7, 7]}
# 按「视觉宽度」限额的大字标题（汉字算 1，英文/数字/符号算 0.55；每项 = (最多行数, 每行最大视觉宽度)）：
#   main01.tool.h1 左栏只有 560px、字号 120px → 每行约 4.6 个汉字宽，最多 3 行，再多会盖住底部状态条
#   dhero.business.h1 字号 94px+字距 10px → 每行约 6.2 个汉字宽
#   dhero.tool.h1 字号 92px → 每行约 7.2 个汉字宽
VIS_CAP = {'main01.tool.h1': (3, 4.6), 'dhero.business.h1': (2, 6.2), 'dhero.tool.h1': (2, 7.2),
           'dhero.ink.h1': (1, 6.5), 'dhero.red.h1': (2, 6.0), 'dhero.fresh.h1': (2, 7.2)}


def _vis(s):
    return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in str(s))


def _limits():
    lim = {}
    for key, desc, typ, ex in SPEC:
        if typ in ('str', 'area'):
            lines = [str(x) for x in str(ex).split('\n')]
            lens = [len(x) + TOL for x in lines]
            if key in LINE_CAP:
                lens = [min(a, b) for a, b in zip(lens, LINE_CAP[key])]
            lim[key] = {'typ': typ, 'lens': lens, 'lines': len(lines) if typ == 'area' else 1}
        elif typ == 'list':
            lim[key] = {'typ': typ, 'n': len(ex), 'item': max(len(str(x)) for x in ex) + TOL}
        elif typ == 'pairs':
            cols = max(len(r) for r in ex)
            lim[key] = {'typ': typ, 'n': len(ex),
                        'cols': [max(len(str(r[c])) for r in ex if len(r) > c) + TOL for c in range(cols)]}
    return lim


LIMITS = _limits()


def _limit_hint(key, typ):
    """把字段字数上限写成一句提示，附在 SPEC 行尾给模型看。"""
    if key in VIS_CAP:
        ml, w = VIS_CAP[key]
        per = int(w)
        return f"（最多{ml}行，每行≤{per}个汉字（英文/数字/符号按半个汉字算），用\\n换行，断在词边界不要拆词）"
    lim = LIMITS.get(key) or {}
    if typ == 'str':
        return f"（≤{lim['lens'][0]}字，单行）"
    if typ == 'area':
        return f"（{lim['lines']}行以内，每行≤{'/'.join(str(x) for x in lim['lens'])}字，用\\n换行，断在词边界不要拆词）"
    if typ == 'list':
        return f"（{lim['n']}项以内，每项≤{lim['item']}字）"
    if typ == 'pairs':
        return f"（{lim['n']}行以内，每列≤{'/'.join(str(x) for x in lim['cols'])}字）"
    return ''


STYLES = ('business', 'warm', 'edu', 'tool', 'red', 'fresh', 'ink')


def _alias_keys(data, spec):
    """模型常把共用字段写歪，这里都映射回带 * 的标准 key：
    main02.*.title ← main02.title / main02.business.title（按 STYLES 顺序取第一个）"""
    if not isinstance(data, dict):
        return {}
    out, per_style = {}, {}
    for k, v in data.items():
        if k in spec:
            out[k] = v
            continue
        hit = None
        for sk in spec:
            if '.*.' not in sk:
                continue
            pre, suf = sk.split('.*.', 1)
            if k in (f'{pre}.{suf}', f'{pre}*.{suf}'):
                hit = sk
                break
            for s in STYLES:
                if k == f'{pre}.{s}.{suf}':
                    per_style.setdefault(sk, {}).setdefault(s, v)
                    hit = sk
                    break
            if hit:
                break
    for sk, by_style in per_style.items():
        for s in STYLES:
            if s in by_style:
                out.setdefault(sk, by_style[s])
                break
    return out


def _special_ok(k, v, typ):
    """个别字段的额外格式约束（例如进度条第二列必须是百分比）。"""
    if k == 'main01.tool.bars' and typ == 'pairs':
        for row in v or []:
            b = str(row[1]).strip() if len(row) > 1 else ''
            m = re.fullmatch(r'(\d{1,3})\s*%?', b)
            if not m or int(m.group(1)) > 100:
                return False
    return True


def _norm(key, v, typ):
    if typ in ('str', 'area'):
        if v is None:
            return None
        s = str(v).strip().strip('"').strip()
        if not s:
            return None
        lim = LIMITS.get(key) or {}
        lines = [x.strip() for x in s.replace('\\n', '\n').split('\n')]
        if typ == 'str' and len(lines) > 1:
            return None
        if key in VIS_CAP:
            ml, mw = VIS_CAP[key]
            if len(lines) > ml or any(_vis(x) > mw for x in lines):
                return None
            return '\n'.join(lines).strip()
        if len(lines) > lim.get('lines', 9):
            return None
        lens = lim.get('lens') or []
        for i, line in enumerate(lines):
            mx = lens[i] if i < len(lens) else (lens[-1] if lens else 99)
            if len(line) > mx:
                return None
        return '\n'.join(lines).strip()
    if typ == 'list':
        if not isinstance(v, list):
            return None
        lim = LIMITS.get(key) or {}
        out = [str(x).strip() for x in v if str(x).strip()]
        if not out or len(out) > lim.get('n', 99):
            return None
        if any(len(x) > lim.get('item', 99) for x in out):
            return None
        return out
    if typ == 'pairs':
        if not isinstance(v, list):
            return None
        lim = LIMITS.get(key) or {}
        out = []
        for row in v:
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                a, b = str(row[0]).strip(), str(row[1]).strip()
                if a or b:
                    out.append([a, b])
        if not out or len(out) > lim.get('n', 99):
            return None
        cols = lim.get('cols') or []
        for r in out:
            for ci, cell in enumerate(r):
                if ci < len(cols) and len(cell) > cols[ci]:
                    return None
        if not _special_ok(key, out, typ):
            return None
        return out
    return None


def current_defaults():
    """当前模板默认值（不含 texts.json 人工覆盖）。"""
    import build_workbench
    return json.loads(json.dumps(build_workbench.TEXT_DEFAULTS, ensure_ascii=False))


def init_from_defaults():
    d = {k: v for k, v in current_defaults().items()
         if not k.startswith(COMMON_PREFIX) and k not in CONTENT_KEYS}
    tpl.save(d)
    print('tpl.json <-', len(d), '个字段（当前模板默认值固化）')
    return d


def generate():
    from ai import deepseek_json
    P = paths.get()
    content = json.load(open(P.data_path('content.json'), encoding='utf-8'))
    facts = {
        '商品标题': (content.get('title_candidates') or [{}])[0].get('title', ''),
        '副标题': content.get('subtitle'), '核心关键词（7 套主图共用的大字，渲染时自动取）': content.get('core_keyword') or content.get('hero_title'), '描述': content.get('hero_desc'),
        '卖点': content.get('selling_points'), '统计': content.get('stats'),
        '版本': content.get('versions'), '场景': content.get('scenes'), 'FAQ': content.get('faq'),
    }
    lines = []
    for key, desc, typ, ex in SPEC:
        lines.append(f'- {key}｜{desc}{_limit_hint(key, typ)}｜示例：{json.dumps(ex, ensure_ascii=False)}')
    user = f"""
【商品内容 content.json】
{json.dumps(facts, ensure_ascii=False, indent=1)}

【要生成文案的模板固定位】每行：字段key｜说明+字数上限｜示例（示例只是版式样例，里面的词不要照抄）
{chr(10).join(lines)}

要求：
1. 只输出一个 JSON 对象：key 就是上面列出的字段 key，value 按示例的类型给（字符串 / 字符串数组 / 二维数组）。
2. 必须严格遵守每行标注的字数上限（括号里的「≤N字」「N行以内」），超字数的字段会被整条丢弃、退回通用默认值；宁短勿长。
3. 全部文案必须按这个商品的真实信息来写：版本数、视频/文件数、时长、分辨率、版本/画面名等，与 content.json 一致；content.json 没提到的数字/规格不要编造，宁可写宽泛表述（如「多套版本」「高清画质」）。不要残留示例里的词（如「精选素材」「多版本合集」「高清」「3:00」「6 套」等，除非本商品确实如此）。只有商品本身是跨年/新年/生肖主题时才写年份，否则不要自己加「2026」。
4. 同一张图上相邻字段不要重复同一句话：例如商务蓝主图 pill 写短标签、右上角写年份、英文眉标写英文规格、金色 yline 写一句带卖点的副标题；主图01 七套风格的大字标题统一由「核心关键词」自动渲染，不在字段里生成，其它字段也不要重复核心关键词。暖色详情封面的 pill 写「N款 · 多版本合集」这类概括、h1 才是主题词。
   带 \n 的大标题必须断在词边界，不要把词拆开（例如「龙鳞舞台配乐」不能断成「龙鳞舞台 / 配乐字幕」）；大字标题宁短勿长，超宽会自动换行压到其他元素。
5. 不要出现明星姓名、品牌名、「同款」「正版授权」「最」「第一」「绝对」「100%」「永久」等极限词。
6. 7 套风格各自贴合：business=商务蓝（企业/正式，克制大气）、warm=暖色种草（门店/短视频，热闹）、edu=知识教程（清单/档案感）、tool=工具类（终端/参数感，英文与符号风格）、red=中国红（国潮/婚庆/喜庆，朱红鎏金，大气喜庆）、fresh=清新绿（春日/森系/清爽自然，干净通透）、ink=古风水墨（山水/书法/国学/禅意，文雅含蓄，带书卷气）。英文眉标/命令行必须是合理英文，不夹中文。
7. key 里带 * 的字段（如 main02.*.title、dpreview.*.tip）是 7 套风格共用的同一份文案：请原样用带 * 的 key 只输出一份，不要拆成 business/warm/edu/tool/red/fresh/ink 七份；只有像 main02.business.kicker 这样显式带风格名的才分风格写。
8. 收到多少字段就尽量全给，给不全的可以不写（渲染时会退回自动推导的默认值）。
"""
    spec = {k: t for k, _, t, _ in SPEC}
    raw = deepseek_json('你是淘宝虚拟商品视觉模板文案编辑，只输出 JSON 对象。', user, temperature=0.6)
    if os.environ.get('VDEMO_TPL_DEBUG'):
        json.dump(raw, open(P.data_path('_tpl_raw.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('  [tpl] raw keys:', len(raw), [k for k in raw if '*' in k or 'main02' in k or 'main03' in k][:8])
    data = _alias_keys(raw, spec)
    out, dropped = {}, []
    for k, typ in spec.items():
        if k in data:
            nv = _norm(k, data[k], typ)
            if nv is not None:
                out[k] = nv
            else:
                dropped.append(k)
    # 第二轮：把超字数/格式不符的字段单独发回模型，让它按上限压缩重给（最多 2 轮）
    for _round in range(2):
        if not dropped:
            break
        dlines = []
        for k in dropped:
            desc = next((d for kk, d, _, _ in SPEC if kk == k), '')
            typ = spec[k]
            dlines.append(f'- {k}｜{desc}{_limit_hint(k, typ)}｜上次给的值：{json.dumps(data.get(k), ensure_ascii=False)}')
        fix_user = f"""
【商品内容 content.json】
{json.dumps(facts, ensure_ascii=False, indent=1)}

下面这些模板字段上一次因为超出字数上限或格式不符没有被采用。请保留原意，严格按标注的上限压缩后重新给出（只输出这些 key 的 JSON 对象，不要输出其他字段）：
{chr(10).join(dlines)}
"""
        try:
            fix = _alias_keys(deepseek_json('你是淘宝虚拟商品视觉模板文案编辑，只输出 JSON 对象。', fix_user, temperature=0.4), spec)
        except Exception as e:
            print(f'  [tpl] 压缩重试失败：{e}')
            break
        still = []
        for k in dropped:
            nv = _norm(k, fix.get(k), spec[k]) if k in fix else None
            if nv is not None:
                out[k] = nv
            else:
                still.append(k)
        dropped = still
    # 按 SPEC 顺序写回，便于人工查看
    out = {k: out[k] for k in spec if k in out}
    tpl.save(out)
    print(f"[{P.pid}] tpl.json <- {len(out)} 个字段；仍未采用 {len(dropped)} 个（渲染走动态默认）", dropped[:8])
    return out


if __name__ == '__main__':
    a = sys.argv[1:] or ['gen']
    if a[0] == '--init':
        init_from_defaults()
    elif a[0] == '--show':
        print(json.dumps(tpl.load(), ensure_ascii=False, indent=1))
    else:
        generate()
