# -*- coding: utf-8 -*-
"""生成单页本地工作台 workbench.html（内嵌数据，图片/视频走相对路径）。"""
import os, sys, json, glob, time, copy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preview_cfg
import texts, tpl, paths, config, layout, watermark, cat_map, video_edit

P = paths.get()                                   # 当前商品 products/<id>/
ROOT = P.root
manifest = json.load(open(P.out_path('manifest.json'), encoding='utf-8'))
# 当前选定风格（它不在本次 manifest 里时退回第一套）；把选中风格排到最前，供模板/详情/文字编辑默认展示
_selection = config.load_selection(P.pid)
_rendered_ids = [st['id'] for st in manifest.get('styles', [])]
_active_style = _selection['resolved'] if _selection['resolved'] in _rendered_ids else (_rendered_ids[0] if _rendered_ids else _selection['resolved'])
if _active_style in _rendered_ids:
    manifest['styles'] = sorted(manifest['styles'], key=lambda st: 0 if st['id'] == _active_style else 1)
    _rendered_ids = [st['id'] for st in manifest['styles']]
# 水印预览：详情图预览用「未烧录水印的底图 raw」+ 工作台 CSS 叠加层（所见即所得、可拖动）；主图预览直接用烧录后的成品
for _st in manifest.get('styles') or []:
    for _grp in ('mains', 'details'):
        for _it in _st.get(_grp) or []:
            _it['raw'] = _it.get('src_file') or _it.get('src') or _it.get('file')
_wm_cfg, _wm_ovr = watermark.effective(P.pid)
_wm_img = ''
if _wm_cfg.get('use_image'):
    _wpf = watermark.image_file(P.pid)
    if _wpf:
        _wm_img = ('data/' + os.path.basename(_wpf) if os.path.dirname(_wpf) == os.path.dirname(P.data_path('x')) else '../watermark_img.png') + '?v=' + str(int(os.path.getmtime(_wpf) * 1000))
content = json.load(open(P.data_path('content.json'), encoding='utf-8'))
product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
common = json.load(open(P.data_path('common.json'), encoding='utf-8'))
_vlp = P.data_path('vl.json')
vl = json.load(open(_vlp, encoding='utf-8')) if os.path.exists(_vlp) else {}
preview_cfg_data = {'groups': preview_cfg.load_groups()}
_WHITEBG = 'output/common/whitebg_tryview.png' if preview_cfg_data.get('groups') else 'output/common/whitebg_normal.png'
_hv = P.data_path('hot_videos.json')
hot_videos = json.load(open(_hv, encoding='utf-8'))['videos'] if os.path.exists(_hv) else []
# 主图视频兜底登记（老商品 hot_videos.json 可能没写入主图视频，视频页签也要能编辑）
_mv_abs = P.origin_path('main_video.mp4')
if os.path.exists(_mv_abs) and not any(v.get('file') == 'assets/origin/main_video.mp4' for v in hot_videos):
    hot_videos = [{'detail_index': 0, 'detail_id': 'main_video', 'detail_file': 'assets/origin/main_video.mp4',
                   'hot_index': 0, 'file': 'assets/origin/main_video.mp4', 'size': os.path.getsize(_mv_abs),
                   'kind': 'main', 'duration_sec': (product.get('main_video') or {}).get('duration_sec')}] + list(hot_videos)


def _orig_entry(kind, idx, rel):
    e = vl.get(os.path.basename(rel)) or {}
    wm = e.get('watermark') or {}
    _abs = os.path.join(P.root, rel.replace('/', os.sep))
    _ver = str(int(os.path.getmtime(_abs) * 1000)) if os.path.exists(_abs) else '0'
    _edited = os.path.exists(P.origin_path('_orig', os.path.basename(rel)))
    return {'id': (f'detail_{idx:02d}' if kind == 'detail' else f'main_{idx}'),
            'group': '主图' if kind == 'main' else '详情图',
            'name': os.path.basename(rel), 'src': rel + '?v=' + _ver,
            'role': str(e.get('role') or ''),
            'edited': _edited,
            'watermark': bool(wm.get('has')), 'decision': 'remake' if kind == 'main' else 'reuse'}


originals = []
for _i, _m in enumerate(product.get('main_images') or [], 1):
    _rel = _m.get('file') if isinstance(_m, dict) else None
    if not _rel:
        for _ext in ('.jpg', '.png'):
            if os.path.exists(P.origin_path(f'main_{_i}{_ext}')):
                _rel = f'assets/origin/main_{_i}{_ext}'
                break
    if _rel:
        originals.append(_orig_entry('main', _i, _rel))
for _d in product.get('details') or []:
    _rel = _d.get('file') or f"assets/origin/detail_{_d['index']:02d}.jpg"
    originals.append(_orig_entry('detail', _d['index'], _rel))

_lyt = layout.load(P.pid)
for _o in originals:
    _o['reused'] = _o['name'] in _lyt['reuse']['main' if _o['group'] == '主图' else 'detail']
# 是否带试看通用图（决定白底图用哪条提示文字）
_active_st = next((s for s in manifest.get('styles', []) if s.get('id') == _active_style), {})
TRYVIEW_FLAG = any(d.get('hotspots') for d in (_active_st.get('details') or []))

hot_samples = []
for d in product['details']:
    for h in d.get('hot_areas', []):
        if h['type'] == 'video':
            hot_samples.append({'detail': d['index'], 'url': h['jumpUrl']})

# 标题编辑覆盖：data/titles.json 存在且条数对得上时覆盖 content.json 的候选标题
title_originals = copy.deepcopy(content.get('title_candidates') or [])
_tp = P.data_path('titles.json')
if os.path.exists(_tp):
    try:
        _tv = (json.load(open(_tp, encoding='utf-8')) or {}).get('titles') or []
        _cc = content.get('title_candidates') or []
        if len(_tv) == len(_cc):
            for _o, _n in zip(_cc, _tv):
                _t = str(_n.get('title', _o['title'])).strip()
                _o['title'] = _t
                _b = len(_t.encode('gbk', errors='replace'))  # 淘宝口径：汉字 2 字节，ASCII 1 字节
                _o['bytes'] = _b
                _o['valid'] = _b <= 60
    except Exception:
        pass

_products = []
for _pid in paths.list_products():
    try:
        _pr = json.load(open(paths.get(_pid).data_path('product.json'), encoding='utf-8'))
        _products.append({'id': _pid, 'title': _pr.get('title', ''), 'shop': _pr.get('shop', '')})
    except Exception:
        _products.append({'id': _pid, 'title': '', 'shop': ''})

data = {
    'pid': P.pid,
    'products': _products,
    'product': {
        'item_id': P.pid,
        'title': product['title'], 'price': product['price'], 'sales': product['sales'], 'shop': product.get('shop', ''),
        'item_url': product['item_url'], 'main_count': len(product['main_images']),
        'cat_id': str(product.get('cat_id') or ''),
        'cat_label': cat_map.short_label(product.get('cat_id'), product.get('cat_name')),
        'detail_count': len(product['details']), 'hot_videos': len(hot_samples),
        'video_duration': (product.get('main_video') or {}).get('duration_sec', 0), 'collected_at': product.get('collected_at', ''),
    },
    'manifest': manifest,
    'content': content,
    'common': common,
    'originals': originals,
    'hot_samples': hot_samples[:4],
    'hot_videos': hot_videos,
    'preview': preview_cfg_data,
    'style': {'mode': _selection['mode'], 'resolved': _active_style, 'reason': _selection.get('reason', ''),
              'rendered': _rendered_ids, 'names': config.STYLE_NAMES},
    'title_originals': title_originals,
    'video': 'assets/origin/main_video.mp4' if os.path.exists(P.origin_path('main_video.mp4')) else '',
    'layout': _lyt,
    'watermark': {'cfg': _wm_cfg, 'is_override': bool(_wm_ovr), 'presets': watermark.MAIN_PRESETS, 'image': _wm_img},
    'main_showcase': video_edit.showcase_info(P.pid),
}

# --------------------------------------------------------------------------- #
#  文字编辑（界面预览）：字段与当前模板里的真实文字一一对应，7 套风格共用 / 按风格分组
# --------------------------------------------------------------------------- #
def _tf(key, label, value, style='*', typ=None, maxlen=40, cols=None, hint=''):
    if typ is None:
        typ = 'area' if isinstance(value, str) and len(value) > 24 else 'text'
    f = {'key': key, 'label': label, 'value': value, 'style': style, 'type': typ, 'max': maxlen, 'hint': hint}
    if cols:
        f['cols'] = cols
    return f


_c, _cm = content, common
_d = tpl.dyn(content)
_yr, _ver, _vids, _dur, _res, _resfull, _core, _sub = (_d['year'], _d['ver'], _d['vids'], _d['dur'],
                                                       _d['res'], _d['res_full'], _d['core'], _d['sub'])
_vers = [v for v in (_c.get('versions') or []) if isinstance(v, dict)]
_ver_names = ' · '.join(str(v.get('name', '')) for v in _vers) or _sub
_stat_rows = []
for _s in (_c.get('stats') or [])[:3]:
    if isinstance(_s, dict) and _s.get('value'):
        _stat_rows.append([str(_s['value']) + (str(_s.get('unit') or '')), str(_s.get('label') or '')])
_stat_rows = _stat_rows or [[_ver, '版本合集'], [_vids, '视频文件'], [_dur or _res, '规格']]
_meta_rows = []
for _s in (_c.get('stats') or [])[:4]:
    if isinstance(_s, dict) and _s.get('value'):
        _u = str(_s.get('unit') or '')
        _meta_rows.append([(str(_s['value']) + (' ' + _u if _u else '')).strip(), str(_s.get('label') or '')])
_meta_rows = _meta_rows or _stat_rows
_tiles = [[str(v.get('name', '')), _dur or ''] for v in _vers[:6]] or [[f'版本 {i+1:02d}', _dur or ''] for i in range(4)]
TEXT_EDITOR = {
    'styles': ([{'id': 'business', 'name': '商务蓝'}, {'id': 'warm', 'name': '暖色种草'},
                {'id': 'edu', 'name': '知识教程'}, {'id': 'tool', 'name': '工具类'}]
               if False else
               [{'id': i, 'name': config.STYLE_NAMES[i]} for i in _rendered_ids if i in config.STYLE_NAMES]
               or [{'id': 'warm', 'name': '暖色种草'}]),
    'groups': [
        {'id': 'main01', 'title': '主图 01 · 封面', 'sub': '各套风格各有专属标签/卖点；副标题与描述共用', 'badge': '商品专属',
         'img': 'output/{style}/main_01.png', 'fields': [
            _tf('core_keyword', '核心关键词（7 套主图共用大字）', _core, maxlen=8,
                hint='2–6 字最佳，取自标题连续片段；改了在「重新生成」时生效'),
            _tf('main01.*.subtitle', '副标题', _c['subtitle'], maxlen=24),
            _tf('main01.*.hero_desc', '描述', _c['hero_desc'], maxlen=28),
            _tf('main01.business.pill', '右上胶囊标签', f"{_ver}版本 · 高清素材", 'business', maxlen=20),
            _tf('main01.business.year', '右上角年份行', f"{_yr} · 高清数字素材", 'business', maxlen=24),
            _tf('main01.business.eyebrow', '英文眉标', f"{_yr} HD DIGITAL PACK", 'business', maxlen=36),
            _tf('main01.business.watermark', '背景水印年份', _yr, 'business', maxlen=8),
            _tf('main01.business.yline', '年份行（[ ] 内为金色强调）', f"{_yr} [高清] · 多版本合集", 'business', maxlen=24),
            _tf('main01.business.feats', '卖点 4 格（大字 / 小字）',
                [[_res, '画质清晰'], [_dur or '完整版', '内容完整'], [_ver, '版本合集'], ['多格式', '按需选用']],
                'business', typ='pairs', cols=['大字', '小字']),
            _tf('main01.business.foot', '底部横条', '拍下自动发网盘链接 · 24 小时自动发货', 'business', maxlen=32),
            _tf('main01.warm.year', '顶部大年份', _yr, 'warm', maxlen=8),
            _tf('main01.warm.year_sub', '年份副行', _sub, 'warm', maxlen=20),
            _tf('main01.warm.tag', '标题上方胶囊标签', _sub, 'warm', maxlen=20),
            _tf('main01.warm.badge', '圆章（大字 / 小字）', [[_ver, '版本任选']], 'warm', typ='pairs', cols=['大字', '小字']),
            _tf('main01.warm.points', '卖点标签', [f"{_ver}版本合集", f"{_vids}视频文件", '高清画质', '拍下自动发网盘'], 'warm', typ='list', maxlen=20),
            _tf('main01.warm.foot', '底部横条', '拍下自动发百度网盘 · 24 小时自动发货', 'warm', maxlen=32),
            _tf('main01.edu.badge', '顶栏标签', '素材档案', 'edu', maxlen=10),
            _tf('main01.edu.topmid', '顶栏中间', f"{_yr} · 多版本合集", 'edu', maxlen=20),
            _tf('main01.edu.lesson', '顶栏右侧', 'LESSON 01 / 清单', 'edu', maxlen=20),
            _tf('main01.edu.kicker', '眉标', f"— {_sub}", 'edu', maxlen=20),
            _tf('main01.edu.h1s', '主标题副行', f"{_yr} · {_sub}", 'edu', maxlen=20),
            _tf('main01.edu.card_title', '左卡标题（版本清单）', '本套包含', 'edu', maxlen=12),
            _tf('main01.edu.param_title', '右卡标题（规格参数）', '规格参数', 'edu', maxlen=12),
            _tf('main01.edu.stats', '右侧参数卡（数字 / 说明）', _stat_rows, 'edu', typ='pairs', cols=['数字', '说明']),
            _tf('main01.edu.stamp', '圆形印章（大字 / 小字）', [['自动', '发货']], 'edu', typ='pairs', cols=['大字', '小字']),
            _tf('main01.edu.footer', '底栏', f"{_resfull} · 拍下自动发网盘链接", 'edu', maxlen=32),
            _tf('main01.tool.wint', '窗口标题', f"asset_pack_{_yr}.exe", 'tool', maxlen=24),
            _tf('main01.tool.winr', '窗口右侧状态', 'STATUS: READY', 'tool', maxlen=20),
            _tf('main01.tool.kick', '命令行', f"pack_{_yr} --detail", 'tool', maxlen=36),
            _tf('main01.tool.sub', '副标题行', f"// {_sub}", 'tool', maxlen=40),
            _tf('main01.tool.chips', '参数标签', [f"{_res} {_resfull}", f"{_dur} 时长" if _dur else '完整内容', f"{_ver}版本", f"{_vids}文件", '自动发货'], 'tool', typ='list', maxlen=22),
            _tf('main01.tool.lh', '左面板标题（完整度）', '[ COMPLETE CHECK ]', 'tool', maxlen=20),
            _tf('main01.tool.ph', '右侧面板标题', '[ PACKAGE_INFO ]', 'tool', maxlen=20),
            _tf('main01.tool.stats', '右侧参数（名称 / 值）',
                [['视频文件', f"{_vids}"], ['分辨率', _resfull], ['单首时长', _dur or _res]], 'tool', typ='pairs', cols=['名称', '值']),
            _tf('main01.tool.bars', '进度条（名称 / 百分比）',
                [['高清画质', '100%'], ['版本完整度', '96%'], ['内容覆盖', '88%']], 'tool', typ='pairs', cols=['名称', '值']),
            _tf('main01.tool.status', '底部状态条', 'AUTO_DELIVERY = ON · 百度网盘', 'tool', maxlen=36),
            _tf('main01.red.pill', '右上胶囊标签', f"{_ver}版本 · 臻藏合集", 'red', maxlen=20),
            _tf('main01.red.year', '右上角年份', _yr, 'red', maxlen=8),
            _tf('main01.red.eyebrow', '顶部眉标', f"— {_sub} · 高清臻选 —", 'red', maxlen=26),
            _tf('main01.red.feats', '卖点 4 格（大字 / 小字）',
                [[_res, '高清画质'], [_ver, '版本齐全'], [_vids, '文件合集'], [_dur or '24H', '单条时长' if _dur else '自动发货']],
                'red', typ='pairs', cols=['大字', '小字']),
            _tf('main01.red.foot', '底部横条', '拍下自动发百度网盘 · 24 小时自动发货', 'red', maxlen=32),
            _tf('main01.fresh.pill', '右上胶囊标签', '清新精选 · 高清素材', 'fresh', maxlen=20),
            _tf('main01.fresh.year', '右上角年份', _yr, 'fresh', maxlen=8),
            _tf('main01.fresh.kicker', '眉标', f"— {_sub} · 自然清新 —", 'fresh', maxlen=26),
            _tf('main01.fresh.feats', '卖点 4 卡（数值 / 说明）',
                [[_res, '高清画质'], [_ver, '多版本可选'], [_vids, '文件齐全'], [_dur or '自动', '时长完整' if _dur else '网盘发货']],
                'fresh', typ='pairs', cols=['数值', '说明']),
            _tf('main01.fresh.foot', '底部横条', '拍下自动发百度网盘 · 24 小时自动发货', 'fresh', maxlen=32),
            _tf('main01.ink.kicker', '顶部眉框文字', f"{_sub} · 卷轴臻选", 'ink', maxlen=24),
            _tf('main01.ink.sub', '主标题下方副行', _c['subtitle'], 'ink', maxlen=20),
            _tf('main01.ink.side', '右侧竖排小字', '山水墨韵 · 臻选素材', 'ink', maxlen=16),
            _tf('main01.ink.card_title', '左卡标题', '卷内清单', 'ink', maxlen=10),
            _tf('main01.ink.param_title', '右卡标题', '规格一览', 'ink', maxlen=10),
            _tf('main01.ink.stats', '右卡参数（数值 / 说明）', [[_ver, '版本合集'], [_vids, '文件数量'], [_res, '画质规格']], 'ink', typ='pairs', cols=['数值', '说明']),
            _tf('main01.ink.stamp', '朱砂方印（上行 / 下行）', [['精选', '素材']], 'ink', typ='pairs', cols=['上行', '下行']),
            _tf('main01.ink.footer', '底栏文字', f"{_resfull} · 拍下自动发网盘链接", 'ink', maxlen=32),
         ]},
        {'id': 'main02', 'title': '主图 02 · 效果预览', 'sub': '各套风格共用同一套文字，只有顶部眉标不同', 'badge': '商品专属',
         'img': 'output/{style}/main_02_preview.png', 'fields': [
            _tf('main02.*.title', '主标题（可换行）', f"{_ver}版本\n内容预览", typ='area', maxlen=20),
            _tf('main02.*.sub', '副标题', _ver_names, maxlen=32),
            _tf('main02.*.tiles', '6 个预览格子（名称 / 时长）', _tiles, typ='pairs', cols=['名称', '时长']),
            _tf('main02.*.note', '底部小字', '* 画面为版式示意，实际内容以网盘内文件为准', maxlen=36),
            _tf('main02.*.foot', '底部横条', _d['spec'], maxlen=36),
            _tf('main02.business.kicker', '顶部眉标', 'MULTI-VERSION COLLECTION', 'business', maxlen=32),
            _tf('main02.warm.kicker', '顶部眉标', '多版本合集 · 内容示意', 'warm', maxlen=24),
            _tf('main02.edu.kicker', '顶部眉标', '素材档案 / 内容预览', 'edu', maxlen=24),
            _tf('main02.tool.kicker', '顶部眉标', f"$ preview_grid --versions={len(_vers)}", 'tool', maxlen=32),
            _tf('main02.red.kicker', '顶部眉标（中国红）', '多版本合集 · 画面预览', 'red', maxlen=26),
            _tf('main02.fresh.kicker', '顶部眉标（清新绿）', '清新合集 · 画面预览', 'fresh', maxlen=26),
            _tf('main02.ink.kicker', '顶部眉标（古风水墨）', '卷轴预览 · 多版本合集', 'ink', maxlen=26),
         ]},
        {'id': 'main03', 'title': '主图 03 · 服务模式', 'sub': '自动发货 4 步流程，各套风格共用', 'badge': '商品专属',
         'img': 'output/{style}/main_03_service.png', 'fields': [
            _tf('main03.*.title', '主标题（可换行）', '自动发货\n24H 值守', typ='area', maxlen=20),
            _tf('main03.*.sub', '副标题', '拍下即发百度网盘链接 · 无需等人工', maxlen=32),
            _tf('main03.*.steps', '4 个步骤（标题 / 说明）',
                [['拍下付款', '选好版本 直接下单'], ['系统自动发链接', '百度网盘链接自动发送'],
                 ['保存 / 下载', '打开链接 转存到自己的网盘'], ['随时使用', '素材留在网盘 随时下载']],
                typ='pairs', cols=['标题', '说明']),
            _tf('main03.*.tip', '提示行', '拍下后不用找我 · 系统自动发货 · 半夜下单也能收到', maxlen=40),
            _tf('main03.*.foot', '底部横条', '虚拟商品 自动发货 · 拍前请确认版本与用途', maxlen=36),
            _tf('main03.business.kicker', '顶部眉标', 'AUTO DELIVERY · 24H', 'business', maxlen=32),
            _tf('main03.warm.kicker', '顶部眉标', '自动发货 · 不用等人工', 'warm', maxlen=24),
            _tf('main03.edu.kicker', '顶部眉标', '发货说明 / 服务模式', 'edu', maxlen=24),
            _tf('main03.tool.kicker', '顶部眉标', '$ deliver_service --mode=auto', 'tool', maxlen=32),
            _tf('main03.red.kicker', '顶部眉标（中国红）', '自动发货 · 拍下即发', 'red', maxlen=26),
            _tf('main03.fresh.kicker', '顶部眉标（清新绿）', '自动发货 · 不用等人工', 'fresh', maxlen=26),
            _tf('main03.ink.kicker', '顶部眉标（古风水墨）', '自动发货 · 即拍即得', 'ink', maxlen=26),
         ]},
        {'id': 'main04', 'title': '主图 04 · 发货与售后', 'sub': '3 条保障，各套风格共用', 'badge': '商品专属',
         'img': 'output/{style}/main_04_after.png', 'fields': [
            _tf('main04.*.title', '主标题（可换行）', '售后无忧\n失效补发', typ='area', maxlen=20),
            _tf('main04.*.sub', '副标题', '链接失效 / 素材丢失 · 凭订单联系补发', maxlen=32),
            _tf('main04.*.rows', '3 条保障（标题 / 说明）',
                [['链接失效 免费补发', '购买起 3 个月内有效 · 凭订单联系'], ['素材丢失 联系即补', '提供订单信息 · 核实后补发'],
                 ['拍前请确认', '虚拟数字素材 · 不支持退换']], typ='pairs', cols=['标题', '说明']),
            _tf('main04.*.foot', '底部横条', '补发自购买起 3 个月内有效 · 虚拟商品不支持退换', maxlen=40),
            _tf('main04.business.kicker', '顶部眉标', 'AFTER-SALES GUARANTEE', 'business', maxlen=32),
            _tf('main04.warm.kicker', '顶部眉标', '售后保障 · 失效补发', 'warm', maxlen=24),
            _tf('main04.edu.kicker', '顶部眉标', '售后条款 / 补发说明', 'edu', maxlen=24),
            _tf('main04.tool.kicker', '顶部眉标', '$ after_sales --policy=3m', 'tool', maxlen=32),
            _tf('main04.red.kicker', '顶部眉标（中国红）', '售后保障 · 安心选购', 'red', maxlen=26),
            _tf('main04.fresh.kicker', '顶部眉标（清新绿）', '售后无忧 · 失效补发', 'fresh', maxlen=26),
            _tf('main04.ink.kicker', '顶部眉标（古风水墨）', '售后无忧 · 失效补发', 'ink', maxlen=26),
         ]},
        {'id': 'main05', 'title': '主图 05 · 白底图', 'sub': '提示语按商品有没有试看自动二选一', 'badge': '通用 · 复用',
         'img': _WHITEBG, 'fields': [
            _tf('whitebg.tryview', '有试看视频时的提示', '详情页可点击试看', maxlen=16),
            _tf('whitebg.normal', '普通商品的提示', '更多介绍请看详情页', maxlen=16),
         ]},
        {'id': 'd_hero', 'title': '详情 · 封面', 'sub': '首屏标题按风格不同，描述与参数条共用', 'badge': '商品专属',
         'img': 'detail:hero', 'fields': [
            _tf('dhero.*.hero_desc', '描述', _c['hero_desc'], maxlen=28),
            _tf('dhero.business.chips', '参数标签', [f"{_res} 高清", f"{_ver}版本", '自动发货'], 'business', typ='list', maxlen=16),
            _tf('dhero.edu.meta', '参数条（大字 / 说明）', _meta_rows, 'edu', typ='pairs', cols=['大字', '说明']),
            _tf('dhero.tool.chips', '参数标签', [f"{_res} {_resfull}", f"{_dur} 时长" if _dur else '完整内容', f"{_ver}版本", f"{_vids}文件", '自动发货'], 'tool', typ='list', maxlen=22),
            _tf('dhero.business.h1', '主标题（可换行）', f"{_yr}\n{_core}", 'business', typ='area', maxlen=20),
            _tf('dhero.business.kicker', '顶部小标签', f"{_yr} · {_sub}", 'business', maxlen=28),
            _tf('dhero.warm.yr', '顶部大年份', _yr, 'warm', maxlen=8),
            _tf('dhero.warm.pill', '顶部小标签', f"{_core} · 多版本合集", 'warm', maxlen=20),
            _tf('dhero.warm.h1', '主标题（可换行）', f"{_sub}\n{_core}", 'warm', typ='area', maxlen=24),
            _tf('dhero.edu.h1', '主标题（可换行）', f"{_yr}\n{_sub} {_core}", 'edu', typ='area', maxlen=24),
            _tf('dhero.edu.sub', '副标题行', f"{_core} · 多版本合集", 'edu', maxlen=20),
            _tf('dhero.tool.kick', '命令行标签', f"pack_{_yr} --detail", 'tool', maxlen=36),
            _tf('dhero.tool.h1', '主标题（可换行）', f"{_sub}\n{_core}", 'tool', typ='area', maxlen=24),
            _tf('dhero.tool.sub', '副标题行', f"// {_core} · {_sub}", 'tool', maxlen=40),
            _tf('dhero.red.h1', '主标题（中国红，可换行）', f"{_yr}\n{_core}", 'red', typ='area', maxlen=20),
            _tf('dhero.red.h2', '副标题行（中国红）', _c['subtitle'], 'red', maxlen=24),
            _tf('dhero.red.kicker', '顶部小标签（中国红）', f"{_yr} · 国潮臻选", 'red', maxlen=24),
            _tf('dhero.red.chips', '参数标签（中国红）', [f"{_res} 高清", f"{_ver}版本", '自动发货'], 'red', typ='list', maxlen=16),
            _tf('dhero.fresh.yr', '顶部年份（清新绿）', _yr, 'fresh', maxlen=8),
            _tf('dhero.fresh.pill', '胶囊标签（清新绿）', f"{_ver} · 多版本合集", 'fresh', maxlen=20),
            _tf('dhero.fresh.h1', '主标题（清新绿，可换行）', f"{_core}\n{_sub}", 'fresh', typ='area', maxlen=24),
            _tf('dhero.fresh.kicker', '顶部小标签（清新绿）', f"{_sub} · 清新合集", 'fresh', maxlen=24),
            _tf('dhero.ink.h1', '主标题（行楷大字，水墨）', _core, 'ink', maxlen=8),
            _tf('dhero.ink.sub', '副标题行（水墨）', _sub, 'ink', maxlen=20),
            _tf('dhero.ink.kicker', '顶部标签（水墨）', f"卷轴臻选 · {_sub}", 'ink', maxlen=24),
         ]},
        {'id': 'd_versions', 'title': '详情 · 版本清单', 'sub': '分区标题 + 版本卡片', 'badge': '商品专属',
         'img': 'detail:versions', 'fields': [
            _tf('dversions.*.title', '分区标题', '版本清单', maxlen=12),
            _tf('dversions.*.items', '版本卡片（名称 / 说明）', [[v['name'], v['desc']] for v in _c['versions']], typ='pairs', cols=['名称', '说明']),
         ]},
        {'id': 'd_scenes', 'title': '详情 · 适用场景', 'sub': '分区标题 + 场景标签', 'badge': '商品专属',
         'img': 'detail:scenes', 'fields': [
            _tf('dscenes.*.title', '分区标题', '适用场景', maxlen=12),
            _tf('dscenes.*.items', '场景标签', _c['scenes'], typ='list', maxlen=16),
         ]},
        {'id': 'd_faq', 'title': '详情 · 常见问题', 'sub': '分区标题 + 问答', 'badge': '商品专属',
         'img': 'detail:faq', 'fields': [
            _tf('dfaq.*.title', '分区标题', '常见问题', maxlen=12),
            _tf('dfaq.*.items', '问答（问题 / 回答）', [[x['q'], x['a']] for x in _c['faq']], typ='pairs', cols=['问题', '回答']),
         ]},
        {'id': 'd_delivery', 'title': '通用 · 发货与售后', 'sub': '来自通用库 data/common.json，所有商品共用', 'badge': '通用 · 复用',
         'img': 'output/common/{style}/delivery.png', 'fields': [
            _tf('delivery.*.title', '分区标题', '发货与售后', maxlen=12),
            _tf('delivery.*.items', '条目', _cm['delivery'], typ='list', maxlen=40),
         ]},
        {'id': 'd_notices', 'title': '通用 · 购买须知 + 页脚', 'sub': '来自通用库 data/common.json，所有商品共用', 'badge': '通用 · 复用',
         'img': 'output/common/{style}/notices.png', 'fields': [
            _tf('notices.*.title', '分区标题', '购买须知', maxlen=12),
            _tf('notices.*.items', '条目', _cm['notices'], typ='list', maxlen=40),
            _tf('footer.*.line1', '页脚大字', _cm['footer']['line1'], maxlen=36),
            _tf('footer.*.line2', '页脚小字', _cm['footer']['line2'], maxlen=40),
         ]},
    ],
}
# 默认值 = 模板内置 ← data/tpl.json（按商品生成）覆盖，再叠加 data/texts.json（人工改）
_tp = tpl.load()
for _g in TEXT_EDITOR['groups']:
    for _f in _g['fields']:
        if _f['key'] in _tp and _tp[_f['key']] is not None:
            _f['value'] = copy.deepcopy(_tp[_f['key']])
TEXT_DEFAULTS = {}
for _g in TEXT_EDITOR['groups']:
    for _f in _g['fields']:
        TEXT_DEFAULTS[_f['key']] = copy.deepcopy(_f['value'])
_ovs = texts.load()
for _g in TEXT_EDITOR['groups']:
    for _f in _g['fields']:
        if _f['key'] in _ovs and _ovs[_f['key']] is not None:
            _f['value'] = copy.deepcopy(_ovs[_f['key']])
data['text_editor'] = TEXT_EDITOR
data['text_defaults'] = TEXT_DEFAULTS
data['texts_saved'] = {k: v for k, v in _ovs.items() if k in TEXT_DEFAULTS}
# 上次出图实际采用的覆盖值（render.py 写入）；没有快照时按「未用过任何文字覆盖」算，
# 这样「保存修改」后还没点「重新生成」的图会正确显示为待生成
_rp_path = P.data_path('render_texts.json')
if os.path.exists(_rp_path):
    try:
        _rp = json.load(open(_rp_path, encoding='utf-8')) or {}
    except Exception:
        _rp = {}
else:
    _rp = {}
data['text_rendered'] = {k: v for k, v in _rp.items() if k in TEXT_DEFAULTS}

# 当前生效的白底图模式（tryview / normal），工作台只显示对应那条提示文字
data['whitebg_mode'] = 'tryview' if TRYVIEW_FLAG else 'normal'

_tpl_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'workbench_template.html')
HTML = open(_tpl_path, encoding='utf-8').read()

html = (HTML.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
            .replace('__VIDEOSRC__', (' src="' + data['video'] + '"') if data.get('video') else ''))
out = P.workbench
open(out, 'w', encoding='utf-8').write(html)
print('written', out, len(html))
