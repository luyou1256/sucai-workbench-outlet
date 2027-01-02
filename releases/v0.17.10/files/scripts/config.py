# -*- coding: utf-8 -*-
"""全局设置 + 每商品模板风格选择（只生成选中的一套；可选「智能」按商品特征自选）。

文件：
  products/settings.json           全局设置（采集间隔 / 每批上限 / 默认风格 / 清理提醒天数）
  products/<id>/data/selection.json  该商品风格：{"mode": "warm|business|edu|tool|red|fresh|ink|smart", "resolved": "warm", ...}
"""
import os, re, json, time
import paths

SETTINGS_PATH = os.path.join(paths.PRODUCTS, 'settings.json')
DEFAULTS = {'collect_interval': 10, 'batch_limit': 20, 'default_style': 'warm', 'remind_days': 7, 'project_dir': '',
            'col_gap_min': 5, 'col_gap_max': 12,              # 采集：每个商品之间随机间隔（秒）
            'col_rest_min': 1, 'col_rest_max': 3,            # 采集：每满一批（batch_limit 个）后批次间随机休息（分钟）
            'qn_price': 6.0, 'qn_stock': 10000, 'qn_target': 'warehouse', 'qn_brand': 'other', 'qn_model': '通用',
            'qn_cat_id': '201160807', 'qn_cat_name': '商务/设计服务>>设计服务>>设计素材/源文件',
            'qn_month_cat': 1, 'qn_hotspot': 1,          # 上架时自动写入试看热点（阶段B）
            'qn_pub_gap_min': 5, 'qn_pub_gap_max': 12,          # 批量上架：每个商品之间随机间隔（秒）
            'qn_pub_rest_every': 10,                            # 批量上架：每发布 N 个商品
            'qn_pub_rest_min': 1, 'qn_pub_rest_max': 3,          # 批量上架：休息随机时长（分钟）
            'watermark': None}                                  # 图片水印全局配置（dict，由 watermark.clean 规范化）
QN_CAT_PRESETS = [
    {'id': '201160807', 'name': '商务/设计服务>>设计服务>>设计素材/源文件', 'label': '设计素材/源文件'},
]

STYLES = [
    {'id': 'warm', 'name': '暖色种草', 'desc': '暖红奶油 · 门店/短视频'},
    {'id': 'business', 'name': '商务蓝', 'desc': '深蓝烫金 · 年会/企业舞台'},
    {'id': 'edu', 'name': '知识教程', 'desc': '米白墨绿 · 素材清单感'},
    {'id': 'tool', 'name': '工具类', 'desc': '深色终端 · 参数化面板'},
    {'id': 'red', 'name': '中国红', 'desc': '朱红鎏金 · 国潮/婚庆/庆典'},
    {'id': 'fresh', 'name': '清新绿', 'desc': '薄荷奶绿 · 春日/森系/文旅'},
    {'id': 'ink', 'name': '古风水墨', 'desc': '宣纸墨韵 · 山水/书法/禅意'},
]
STYLE_IDS = [s['id'] for s in STYLES]
STYLE_NAMES = {s['id']: s['name'] for s in STYLES}
STYLE_DESC = {s['id']: s['desc'] for s in STYLES}
MODES = ['smart'] + STYLE_IDS          # 界面可选：智能 + 7 套风格


# --------------------------------------------------------------------------- #
#  全局设置
# --------------------------------------------------------------------------- #
def _clean_settings(d):
    out = dict(DEFAULTS)
    if isinstance(d, dict):
        for k in DEFAULTS:
            if k in d and d[k] is not None:
                out[k] = d[k]
    try:
        out['collect_interval'] = max(0, min(300, int(float(out['collect_interval']))))
    except Exception:
        out['collect_interval'] = DEFAULTS['collect_interval']
    try:
        out['batch_limit'] = max(1, min(500, int(float(out['batch_limit']))))
    except Exception:
        out['batch_limit'] = DEFAULTS['batch_limit']
    try:
        out['remind_days'] = max(1, min(365, int(float(out['remind_days']))))
    except Exception:
        out['remind_days'] = DEFAULTS['remind_days']
    if out['default_style'] not in MODES:   # 默认模板可选：智能 + 7 套风格
        out['default_style'] = DEFAULTS['default_style']
    pd = str(out.get('project_dir') or '').strip().strip('"')
    out['project_dir'] = os.path.abspath(os.path.expanduser(pd)) if pd else ''
    try:
        out['qn_price'] = round(max(0.01, min(99999.0, float(out['qn_price']))), 2)
    except Exception:
        out['qn_price'] = DEFAULTS['qn_price']
    try:
        out['qn_stock'] = max(1, min(9999999, int(float(out['qn_stock']))))
    except Exception:
        out['qn_stock'] = DEFAULTS['qn_stock']
    if out.get('qn_target') not in ('draft', 'warehouse'):
        out['qn_target'] = DEFAULTS['qn_target']
    brand = str(out.get('qn_brand') or '').strip()
    out['qn_brand'] = (brand[:30] if brand else DEFAULTS['qn_brand'])
    model = str(out.get('qn_model') or '').strip()
    out['qn_model'] = (model[:30] if model else DEFAULTS['qn_model'])
    cid = str(out.get('qn_cat_id') or '').strip()
    out['qn_cat_id'] = cid if re.fullmatch(r'\d{5,}', cid) else DEFAULTS['qn_cat_id']
    cname = str(out.get('qn_cat_name') or '').strip()
    out['qn_cat_name'] = cname[:120] if cname else DEFAULTS['qn_cat_name']
    try:
        out['qn_month_cat'] = 1 if int(float(out.get('qn_month_cat'))) else 0
    except Exception:
        out['qn_month_cat'] = DEFAULTS['qn_month_cat']
    try:
        out['qn_hotspot'] = 1 if int(float(out.get('qn_hotspot'))) else 0
    except Exception:
        out['qn_hotspot'] = DEFAULTS['qn_hotspot']
    # 发布间隔：秒数允许 0–600，休息分钟 0–120，max 不得小于 min
    for lo_k, hi_k, cap in (('qn_pub_gap_min', 'qn_pub_gap_max', 600), ('qn_pub_rest_min', 'qn_pub_rest_max', 120),
                            ('col_gap_min', 'col_gap_max', 600), ('col_rest_min', 'col_rest_max', 120)):
        try:
            lo = max(0.0, min(float(cap), float(out.get(lo_k))))
        except Exception:
            lo = float(DEFAULTS[lo_k])
        try:
            hi = max(0.0, min(float(cap), float(out.get(hi_k))))
        except Exception:
            hi = float(DEFAULTS[hi_k])
        if hi < lo:
            hi = lo
        out[lo_k] = round(lo, 1) if lo != int(lo) else int(lo)
        out[hi_k] = round(hi, 1) if hi != int(hi) else int(hi)
    try:
        out['qn_pub_rest_every'] = max(1, min(1000, int(float(out.get('qn_pub_rest_every')))))
    except Exception:
        out['qn_pub_rest_every'] = DEFAULTS['qn_pub_rest_every']
    try:
        import watermark
        out['watermark'] = watermark.clean(out.get('watermark'))
    except Exception:
        out['watermark'] = None
    return out


def load_settings():
    try:
        return _clean_settings(json.load(open(SETTINGS_PATH, encoding='utf-8')))
    except Exception:
        return dict(DEFAULTS)


def save_settings(patch):
    cur = load_settings()
    if isinstance(patch, dict):
        for k in DEFAULTS:
            if k in patch:
                cur[k] = patch[k]
    cur = _clean_settings(cur)
    os.makedirs(paths.PRODUCTS, exist_ok=True)
    json.dump(cur, open(SETTINGS_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return cur


def style_meta():
    """给前端用的风格清单（智能在最前，其余按 STYLES 顺序）。"""
    out = [{'id': 'smart', 'name': '智能', 'desc': '按商品特征自动选一套风格'}]
    out += [dict(s) for s in STYLES]
    return out


# --------------------------------------------------------------------------- #
#  每商品风格选择
# --------------------------------------------------------------------------- #
def selection_path(pid):
    return paths.get(pid).data_path('selection.json')


def load_selection(pid):
    # 没有 selection.json 的历史商品固定按暖色（默认风格只决定新商品首次用哪套，不追溯改老商品）
    default = 'warm'
    d = {'mode': default, 'resolved': default, 'reason': '', 'updated_at': '', 'source': 'user'}
    fp = selection_path(pid)
    if os.path.exists(fp):
        try:
            j = json.load(open(fp, encoding='utf-8'))
            if j.get('mode') in MODES:
                d['mode'] = j['mode']
            if j.get('resolved') in STYLE_IDS:
                d['resolved'] = j['resolved']
            d['reason'] = str(j.get('reason') or '')
            d['updated_at'] = str(j.get('updated_at') or '')
            if j.get('source') in ('default', 'user'):
                d['source'] = j['source']
        except Exception:
            pass
    if d['mode'] in STYLE_IDS:
        d['resolved'] = d['mode']
    return d


def save_selection(pid, mode=None, resolved=None, reason=None, source=None):
    cur = load_selection(pid)
    if mode is not None:
        if mode not in MODES:
            raise ValueError(f'未知风格：{mode!r}')
        cur['mode'] = mode
        if mode in STYLE_IDS:
            cur['resolved'] = mode
            cur['reason'] = ''
        else:
            cur['reason'] = ''
    if resolved in STYLE_IDS:
        cur['resolved'] = resolved
    if reason is not None:
        cur['reason'] = reason
    if source in ('default', 'user'):
        cur['source'] = source
    cur['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    os.makedirs(os.path.dirname(selection_path(pid)), exist_ok=True)
    json.dump(cur, open(selection_path(pid), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return cur


def init_selection(pid, mode=None):
    """商品首次采集完成时写一份默认选择（已有 selection.json 不动）。source=default 表示「只是跟随默认模板」。"""
    if not os.path.exists(selection_path(pid)):
        st = load_settings()
        save_selection(pid, mode=mode or st['default_style'], source='default')
    return load_selection(pid)


def effective_style(pid, resolve_smart=False):
    """实际要渲染的风格 id（smart 时用已解析结果；resolve_smart=True 会重新计算并落盘）。"""
    sel = load_selection(pid)
    if sel['mode'] == 'smart' and resolve_smart:
        sel = resolve_style(pid)
    if sel['resolved'] in STYLE_IDS:
        return sel['resolved']
    st = load_settings()['default_style']
    return st if st in STYLE_IDS else 'warm'


# --------------------------------------------------------------------------- #
#  智能选风格（零成本关键词打分；不命中时回落默认风格）
# --------------------------------------------------------------------------- #
_SMART_KW = {
    'tool': {
        'psd': 6, '模板': 5, '源文件': 6, '插件': 6, '脚本': 5, '软件': 5, '工具': 5, '素材包': 3,
        '字体': 4, '排版': 4, '表格': 5, 'excel': 5, 'ppt': 5, 'word': 5, '简历': 4, '海报': 4,
        '相框': 4, '设计': 3, '安装': 3, '程序': 4, '代码': 4, '可编辑': 4, '分层': 4, '工程文件': 5,
        'pr': 3, 'ae': 3, '剪映': 4, '插件包': 5, '预设': 4, '批处理': 4, '自动化': 3,
    },
    'edu': {
        '教程': 7, '课程': 7, '教学': 6, '培训': 6, '学习': 5, '讲解': 5, '资料': 4, '笔记': 5,
        '考试': 6, '题库': 6, '知识点': 5, '入门': 5, '从零': 5, '干货': 4, '指南': 4, '攻略': 5,
        '技巧': 4, '课件': 6, '实战': 5, '方法论': 5, '案例': 3, '自学': 5, '精讲': 6, '讲义': 6,
    },
    'business': {
        '企业': 6, '公司': 3, '年会': 5, '商务': 7, '正式': 4, '发布会': 5, '大屏': 4, '晚会': 4,
        '党建': 6, '政务': 6, '招商': 4, '签约': 5, '会议': 5, '汇报': 5, '提案': 4, '峰会': 5,
        '论坛': 4, '开场': 3, '启动仪式': 5, '表彰': 4, '颁奖': 4, '答谢': 4, '领导': 4, '汇报片': 5,
    },
    'warm': {
        '宝宝': 6, '儿童': 6, '母婴': 6, '周岁': 6, '百天': 6, '亲子': 5, '节日': 4, '喜庆': 4,
        '新年': 4, '春节': 4, '美食': 5, '探店': 5, '门店': 4, '生活': 4, '日常': 4, '种草': 5,
        '可爱': 5, '卡通': 5, '手账': 5, '插画': 4, '婚礼': 5, '生日': 5, '纪念': 4, '复古': 4,
        '老照片': 4, '照片': 3, '合影': 4, '全家福': 5, '小红书': 4, '朋友圈': 4, '日常vlog': 4,
        '水果': 3, '烘焙': 4, '花店': 4, '宠物': 4, '萌': 3, '暖': 3,
    },
    'red': {
        '中国红': 9, '朱红': 6, '国潮': 7, '国风红': 6, '大红灯笼': 6, '灯笼': 4, '囍': 7, '喜字': 6,
        '中式婚礼': 8, '婚礼红': 6, '婚庆': 5, '拜堂': 7, '秀禾': 6, '龙凤': 4, '舞狮': 7, '醒狮': 6,
        '开门红': 7, '开工大吉': 6, '开业': 3, '年会红': 5, '红金': 5, '喜庆红': 6,
        '元宵': 5, '庙会': 6, '春联': 5, '福字': 5,
    },
    'fresh': {
        '清新': 5, '小清新': 6, '森系': 7, '春天': 6, '春日': 6, '春季': 5, '春游': 5, '踏青': 6,
        '夏天': 4, '夏日': 4, '清爽': 5, '薄荷': 6, '抹茶': 5, '牛油果': 5, '绿植': 5, '植物': 3,
        '自然': 3, '文旅': 5, '露营': 5, '野餐': 5, '茶园': 5, '茶叶': 4, '绿茶': 5, '环保': 4,
        '健康': 3, '轻食': 5, '田园': 4, 'ins风': 4, '治愈系': 5,
    },
    'ink': {
        '水墨': 10, '古风水墨': 10, '墨韵': 8, '笔墨': 6, '书法': 7, '毛笔': 6, '山水画': 7, '山水': 5,
        '国画': 7, '写意': 5, '宣纸': 5, '墨竹': 6, '墨梅': 5, '荷花水墨': 6, '古风': 5, '诗词': 5,
        '唐诗': 6, '宋词': 6, '国学': 6, '禅意': 6, '禅茶': 6, '茶道': 4, '茶文化': 4, '中式古典': 5,
        '汉服': 3, '亭台楼阁': 4, '江南水乡': 5, '徽派': 4, '非遗': 3,
    },
}


def _collect_text(pid):
    P = paths.get(pid)
    chunks = ['', '', '']
    try:
        pr = json.load(open(P.data_path('product.json'), encoding='utf-8'))
        chunks[0] = str(pr.get('title') or '')
    except Exception:
        pass
    try:
        c = json.load(open(P.data_path('content.json'), encoding='utf-8'))
        chunks[1] = json.dumps({k: c.get(k) for k in ('title_candidates', 'subtitle', 'hero_title', 'hero_desc',
                                                       'selling_points', 'versions', 'scenes')}, ensure_ascii=False)
    except Exception:
        pass
    try:
        vl = json.load(open(P.data_path('vl.json'), encoding='utf-8'))
        chunks[2] = ' '.join(' '.join(str(x) for x in (e.get('all_text') or [])[:12])
                             for e in list(vl.values())[:20])
    except Exception:
        pass
    return ' '.join(chunks).lower()


def smart_style(pid):
    """按商品标题/文案/图片识别文字给 4 套风格打分，返回 (style_id, reason)。"""
    blob = _collect_text(pid)
    st = load_settings()
    fallback = st['default_style']
    if fallback not in STYLE_IDS:      # 默认模板是「智能」时，用暖色种草作为倾向 / 兜底
        fallback = 'warm'
    if not blob.strip():
        return fallback, '商品信息不足，按默认风格'
    scores, hits = {}, {}
    for sid, kws in _SMART_KW.items():
        sc, hit = 0, []
        for w, wt in kws.items():
            n = blob.count(w)
            if n:
                sc += wt * min(n, 4)
                hit.append((w, wt * min(n, 4)))
        scores[sid] = sc
        hits[sid] = [w for w, _ in sorted(hit, key=lambda x: -x[1])[:4]]
    best = max(scores, key=lambda k: scores[k])
    if scores[best] <= 0:
        return fallback, '未命中明显品类特征，按默认风格'
    # 得分接近（差距 < 最高分的 15%）时听默认风格，避免模糊归类
    if scores[best] < scores[fallback] or (best != fallback and scores[fallback] >= scores[best] * 0.85):
        top = fallback if scores[fallback] > 0 else best
        return top, f"关键词：{'、'.join(hits[top]) or '无'} → {STYLE_NAMES[top]}（默认风格优先）"
    return best, f"关键词：{'、'.join(hits[best])} → {STYLE_NAMES[best]}"


def resolve_style(pid):
    """把 smart 解析成具体风格并写回 selection.json；固定风格直接返回。"""
    sel = load_selection(pid)
    if sel['mode'] == 'smart':
        sid, reason = smart_style(pid)
        sel = save_selection(pid, resolved=sid, reason=reason)
    elif sel['resolved'] != sel['mode']:
        sel = save_selection(pid, resolved=sel['mode'], reason='')
    return sel
