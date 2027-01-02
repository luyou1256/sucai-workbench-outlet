# -*- coding: utf-8 -*-
"""视频轻量编辑器（ffmpeg + HTML 模板帧）：
- 主图模式：4 套 1:1 模板（红色/暖橙/清新绿/深蓝），模板帧用 Chrome 无头截透明 PNG，
  视频按窗口裁切铺满后与模板帧叠加，输出 1080x1080 MP4，保留原音频
- 普通模式：打码区域（模糊/马赛克）+ 文字水印（四角/居中）+ 可选起止裁剪
输出统一在 products/<pid>/assets/videos/edited/ 下。
"""
import os, re, sys, json, time, hashlib, shutil, subprocess, html
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

CANVAS = 1080
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


# --------------------------------------------------------------------------- #
#  ffmpeg 定位
# --------------------------------------------------------------------------- #
def ffmpeg_exe():
    cands = []
    if os.environ.get('FFMPEG_PATH'):
        cands.append(os.environ['FFMPEG_PATH'])
    cands += [r'D:\workbuddy\taobao-vdemo\runtime\ffmpeg\ffmpeg.exe',
              os.path.join(ROOT, 'runtime', 'ffmpeg', 'ffmpeg.exe'),
              os.path.join(ROOT, 'ffmpeg', 'ffmpeg.exe'),
              os.path.join(ROOT, 'tools', 'bin', 'ffmpeg.exe')]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.isfile(p):
            return p
    except Exception:
        pass
    w = shutil.which('ffmpeg')
    return w or ''


def _font_file():
    wdir = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
    for fn in ('msyhbd.ttc', 'msyh.ttc', 'simhei.ttf', 'simsun.ttc', 'arialbd.ttf'):
        p = os.path.join(wdir, fn)
        if os.path.exists(p):
            return p
    return ''


def _run(cmd, timeout=1800):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)


def probe(path):
    """用 ffmpeg -i 解析视频规格（无 ffprobe）。"""
    exe = ffmpeg_exe()
    if not exe:
        return {'ok': False, 'error': '本机没有 ffmpeg'}
    if not os.path.isfile(path):
        return {'ok': False, 'error': '视频文件不存在'}
    r = _run([exe, '-hide_banner', '-i', path], timeout=60)
    s = r.stderr.decode('utf-8', errors='replace')
    dur = 0.0
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', s)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    vw = vh = 0
    m = re.search(r'Stream #0:\d+[^\n]*Video:[^\n]*?(\d{2,5})x(\d{2,5})', s)
    if m:
        vw, vh = int(m.group(1)), int(m.group(2))
    has_audio = bool(re.search(r'Stream #0:\d+[^\n]*Audio:', s))
    fps = 0.0
    m = re.search(r'(\d+(?:\.\d+)?)\s*fps', s)
    if m:
        try:
            fps = float(m.group(1))
        except Exception:
            fps = 0.0
    return {'ok': bool(vw and vh), 'width': vw, 'height': vh, 'duration': round(dur, 2),
            'fps': round(fps, 2), 'has_audio': has_audio,
            'error': '' if vw else '无法解析视频规格'}


# --------------------------------------------------------------------------- #
#  主图模板背景（1080x1080 整张背景图：上文字 + 中间原比例视频 + 下两行文字）
# --------------------------------------------------------------------------- #
def _esc(s):
    return html.escape(str(s if s is not None else ''))


def _fmt(tpl_str, d):
    """安全替换 %(key)s 占位符：不解析其它字面 %，并把 %% 还原为 %。"""
    s = re.sub(r'%\((\w+)\)s', lambda m: str(d[m.group(1)]), tpl_str)
    return s.replace('%%', '%')


def _fit_fs(text, base, maxw, minfs=28, ls=2):
    """按中英文混排估算宽度缩字号，保证不超出 maxw。ls 为字间距(px)。"""
    t = str(text or '')
    u = sum(1.0 if ord(c) > 127 else 0.56 for c in t) or 1.0
    budget = max(100, maxw - ls * max(0, len(t) - 1))
    strict = int(min(base, budget / u))
    return max(min(minfs, strict), strict)


# 中间视频可用带（顶部文字下方、底部文字上方，左右各留 48px 边距）；
# 视频按原比例完整放入其中，不拉伸不裁内容、不贴左右边框
BAND = {'x': 48, 'y': 236, 'w': 984, 'h': 608}

# 主图视频成品（默认命名 主图视频_<核心词>_<pid>.mp4，唯一且手动上架易辨认；旧 main_showcase.mp4 自动改名迁移）
# 文件名带核心词 + 商品 ID：上传到淘宝视频空间不会与其它宝贝同名冲突，手动上架/找视频也一眼能认出
LEGACY_SHOWCASE_REL = 'assets/videos/main_showcase.mp4'
# 打包文件名与实际成品文件名一致：见 showcase_name() / showcase_info(pid)['name']
TPL_FIELDS = [
    {'key': 'top', 'label': '顶部提醒文字', 'max': 20},
    {'key': 'line1', 'label': '底部第 1 行 · 提供内容', 'max': 26},
    {'key': 'line2', 'label': '底部第 2 行 · 时长/数量+分辨率', 'max': 26},
]

TEMPLATES = [
    {'id': 'red', 'name': '红金盛典', 'bg': '#9e100b', 'band': dict(BAND), 'swatch': ['#a8130d', '#f6c453', '#ffe295'],
     'fields': [dict(f) for f in TPL_FIELDS]},
    {'id': 'warm', 'name': '暖阳琥珀', 'bg': '#ffe7c4', 'band': dict(BAND), 'swatch': ['#ffecd2', '#e65c1f', '#3d2416'],
     'fields': [dict(f) for f in TPL_FIELDS]},
    {'id': 'green', 'name': '森氧清新', 'bg': '#d9f5e5', 'band': dict(BAND), 'swatch': ['#d9f5e5', '#1f8f5c', '#0f4d32'],
     'fields': [dict(f) for f in TPL_FIELDS]},
    {'id': 'navy', 'name': '深海鎏金', 'bg': '#102c4d', 'band': dict(BAND), 'swatch': ['#102c4d', '#f6d47c', '#ffd970'],
     'fields': [dict(f) for f in TPL_FIELDS]},
]
TPL_MAP = {t['id']: t for t in TEMPLATES}


def place_video(cw, ch, tid='red'):
    """给定内嵌视频裁剪宽高，返回在 1080x1080 画布上的放置矩形（保持原比例，居中于视频带）。"""
    b = (TPL_MAP.get(tid) or TPL_MAP['red'])['band']
    cw = max(1, int(cw or 1)); ch = max(1, int(ch or 1))
    s = min(b['w'] / cw, b['h'] / ch)
    dw, dh = _even(cw * s), _even(ch * s)
    dx = int(round((b['x'] + (b['w'] - dw) / 2.0) / 2.0)) * 2
    dy = int(round((b['y'] + (b['h'] - dh) / 2.0) / 2.0)) * 2
    return {'x': dx, 'y': dy, 'w': dw, 'h': dh, 'band': b}


def _ratio_str(w, h):
    if not w or not h:
        return ''
    for rw, rh in ((16, 9), (4, 3), (1, 1), (3, 4), (9, 16), (3, 2), (2, 3), (21, 9)):
        if abs((w / float(h)) - (rw / float(rh))) < 0.025:
            return f'{rw}:{rh}'
    import math
    g = math.gcd(int(w), int(h))
    return f'{int(w) // g}:{int(h) // g}'


def _clean_ocr_line(v, maxlen=26):
    t = re.sub(r'\s+', ' ', str(v or '')).strip().strip('"“”\'')
    t = t.strip('，,。;；')
    if len(t) <= 1:
        return ''
    return t[:maxlen]


_CN_DIGITS = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_NUM_RE = r'(?:[0-9]{1,4}|[一二两三四五六七八九十百]{1,4})'

# 常见版本词（长词在前，避免「无字幕版」被「字幕版」截胡）；不含「完整版」，因为单条试看也常标完整版
_VER_WORD_LIST = (
    '消音伴奏版', '无字幕版', '有字幕版', '原唱版', '伴奏版', '无声版', '字幕版',
    '纯享版', '纯净版', '消音版', '领唱版', '合唱版', '独唱版', '朗诵版',
    '配乐版', '示范版', '原声版', '跟练版', '有声版', '纯音乐版',
)
_VER_HINT_BAD = ('多版本', '各版本', '所有版本', '不同版本', '其他版本', '其它版本', '哪个版', '什么版')


def _cn_num_to_int(s):
    s = str(s or '').strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    if s in _CN_DIGITS:
        return _CN_DIGITS[s]
    if s == '十':
        return 10
    if '十' in s:
        left, right = s.split('十', 1)
        tens = 1 if not left else _CN_DIGITS.get(left, 0)
        ones = 0 if not right else _CN_DIGITS.get(right, -1)
        if tens > 0 and ones >= 0:
            return tens * 10 + ones
    if s == '百':
        return 100
    return 0


def _fmt_dur_cn(sec):
    try:
        sec = int(round(float(sec)))
    except Exception:
        return ''
    if sec <= 0:
        return ''
    m, r = divmod(sec, 60)
    return f'{m}分{r:02d}秒' if m else f'{r}秒'


def _parse_dur_text(text):
    """从「时长3分24秒」「5:03」「6:08」等文本里解析秒数（纯 m:ss 整串或带时长语境的写法）。"""
    s = str(text or '').strip()
    m = re.search(r'(\d{1,3})\s*分(?:钟)?\s*(\d{1,2})?\s*秒?', s)
    if m:
        sec = int(m.group(1)) * 60 + int(m.group(2) or 0)
        if 5 <= sec <= 36000:
            return sec
    m2 = (re.fullmatch(r'(\d{1,3}):(\d{2})', s)
           or re.search(r'(?:时长|片长|时间|全长)\s*[:：约为]?\s*(\d{1,3}):(\d{2})', s))
    if m2:
        sec = int(m2.group(1)) * 60 + int(m2.group(2))
        if 5 <= sec <= 36000:
            return sec
    return 0


def _extract_group_ver_word(texts):
    """从一组试看相关的 OCR 文字里提取版本词（如「原唱版」「伴奏版」），没有则空串。"""
    joined = ' '.join(str(t or '') for t in (texts or []))
    for tok in re.split(r'[\s，。、/·：:！!【】\[\]\(\)（）|]+', joined):
        if not tok or len(tok) > 30 or any(b in tok for b in _VER_HINT_BAD):
            continue
        for w in _VER_WORD_LIST:
            if w in tok:
                return w
    return ''


def detect_line2_spec(pid, crop=None):
    """识别主图视频底部第 2 行应标注的时长/数量短语（badge）。

    返回 (badge 或 '', 说明字典)。
      - 单视频：'完整版5分03秒'
      - 多版本：'共3个版本'
      - 多视频合集：'共10个视频' 或 '多视频合集'
      - 拿不准：''（调用方退回原分辨率文字）
    """
    info_dbg = {}
    if not pid:
        return '', info_dbg
    P = paths.get(pid)

    def _rj(name):
        try:
            fp = P.data_path(name)
            if os.path.exists(fp):
                with open(fp, encoding='utf-8') as f:
                    return json.load(f) or {}
        except Exception:
            pass
        return {}

    product = _rj('product.json') or {}
    vl = _rj('vl.json') or {}
    hv = (_rj('hot_videos.json') or {}).get('videos') or []
    title = str(product.get('title') or '')
    details = product.get('details') or []

    # 1) 详情页视频热点按海报分组（detail_index -> 去重后的视频 url 集合）
    di_urls = {}
    for d in details:
        try:
            di = int(d.get('index') or 0)
        except Exception:
            continue
        if di <= 0:
            continue
        urls = di_urls.setdefault(di, [])
        for h in (d.get('hot_areas') or []):
            ju = str(h.get('jumpUrl') or '')
            if not ju:
                continue
            if h.get('type') == 'video' or '.mp4' in ju or 'cloud.video' in ju:
                if ju not in urls:
                    urls.append(ju)
    # hot_videos.json 里已下载的详情试看文件兜底补充（product.json 缺失时）
    hv_by_di = {}
    for v in hv:
        try:
            di = int(v.get('detail_index') or 0)
        except Exception:
            continue
        if di <= 0:
            continue
        hv_by_di.setdefault(di, []).append(v)
        if v.get('url') and v['url'] not in di_urls.setdefault(di, []):
            di_urls[di].append(v['url'])
    di_sorted = sorted(k for k, u in di_urls.items() if u)
    n_di = len(di_sorted)
    group_sizes = [len(di_urls[k]) for k in di_sorted]

    # 2) 收集文字来源：info.count、标题、详情 all_text、info.duration
    def _vl_text(di):
        for ext in ('.jpg', '.png', '.jpeg'):
            e = vl.get(f'detail_{di:02d}{ext}')
            if isinstance(e, dict):
                return list(e.get('all_text') or [])
        return []

    def _vl_info(di):
        for ext in ('.jpg', '.png', '.jpeg'):
            e = vl.get(f'detail_{di:02d}{ext}')
            if isinstance(e, dict):
                return e.get('info') or {}
        return {}

    count_txts, dur_txts, body_txts = [], [], []
    for k, e in vl.items():
        if not isinstance(e, dict):
            continue
        inf = e.get('info') or {}
        if inf.get('count'):
            count_txts.append(str(inf['count']))
        if inf.get('duration'):
            dur_txts.append(str(inf['duration']))
        role = str(e.get('role') or '')
        at = list(e.get('all_text') or [])
        body_txts.extend(at)
        if role in ('规格说明', '版本清单'):
            count_txts.extend(at)
            dur_txts.extend(at)
    all_scan = [title] + count_txts + body_txts

    def _find_ver_cnt(texts):
        for t in texts:
            s = str(t or '')
            if any(b in s for b in _VER_HINT_BAD) and '个版本' not in s:
                continue
            for m in re.finditer(rf'({_CN_NUM_RE})\s*(?:个|套)\s*版本', s):
                v = _cn_num_to_int(m.group(1))
                if 2 <= v <= 200:
                    return v
            for m in re.finditer(rf'({_CN_NUM_RE})\s*个版本', s):
                v = _cn_num_to_int(m.group(1))
                if 2 <= v <= 200:
                    return v
        return 0

    def _find_vid_cnt(texts):
        for t in texts:
            s = str(t or '')
            for m in re.finditer(rf'({_CN_NUM_RE})\s*(?:个|条|支|段|首)\s*(?:高清|超清|精选)?\s*(?:视频|节目|舞曲|歌曲|曲目|作品)', s):
                v = _cn_num_to_int(m.group(1))
                if 2 <= v <= 500:
                    return v
            m2 = re.search(rf'(\d{{1,3}})\s*(?:首|个)\s*合集', s)
            if m2 and int(m2.group(1)) >= 2:
                return int(m2.group(1))
        return 0

    explicit_ver = _find_ver_cnt(count_txts) or _find_ver_cnt([title]) or _find_ver_cnt(body_txts)
    explicit_vid = _find_vid_cnt(count_txts) or _find_vid_cnt([title]) or _find_vid_cnt(body_txts)

    # 每组版本词（本张海报 + 前一张本身不带视频热点的纯引导图文字）
    group_ver = {}
    for di in di_sorted:
        txts = list(_vl_text(di))
        prev = di - 1
        if prev >= 1 and not di_urls.get(prev) and not hv_by_di.get(prev):
            txts.extend(_vl_text(prev))
        w = _extract_group_ver_word(txts)
        if w:
            group_ver[di] = w

    info_dbg.update({'n_di': n_di, 'group_sizes': group_sizes, 'group_ver': group_ver,
                     'explicit_ver': explicit_ver, 'explicit_vid': explicit_vid})

    # A) 标题/详情明确写了「N 个视频 / N 首歌曲」（合集数量）
    if explicit_vid >= 2:
        # 若同时也明确写了「N 个版本」且热点只有 1 组（单内容多版本，N_ver 是版本数），优先看版本
        if n_di <= 1 and explicit_ver >= 2 and group_sizes and group_sizes[0] >= 2 and explicit_ver == group_sizes[0] and explicit_ver < explicit_vid:
            # 极少见的混合写法，保守按视频数处理（explicit_vid 在前）
            pass
        return f'共{explicit_vid}个视频', info_dbg

    # B) 明确写了「N 个版本」
    if explicit_ver >= 2 and (explicit_vid < 2):
        return f'共{explicit_ver}个版本', info_dbg

    # C) 按详情试看热点真实结构判断
    if n_di == 0:
        return '', info_dbg

    if n_di == 1:
        if group_sizes[0] >= 2:
            # 一张海报挂多个播放按钮（如 原唱 / 伴奏）→ 多版本
            return f'共{group_sizes[0]}个版本', info_dbg
        # 只有 1 组且只有 1 个按钮 → 单视频，测完整版时长
        sec = 0
        cands = sorted(hv_by_di.get(di_sorted[0], []),
                       key=lambda v: (0 if int(v.get('hot_index') or 1) == 1 else 1))
        for v in cands:
            rel = str(v.get('file') or '').replace('/', os.sep)
            if not rel:
                continue
            absp = os.path.join(P.root, rel)
            if os.path.isfile(absp):
                try:
                    pr = probe(absp)
                    if pr.get('ok') and float(pr.get('duration') or 0) > 0:
                        sec = int(round(float(pr['duration'])))
                        break
                except Exception:
                    pass
        if not sec:
            for t in dur_txts:
                sec = _parse_dur_text(t)
                if sec:
                    break
        dur_s = _fmt_dur_cn(sec)
        info_dbg['duration_sec'] = sec
        return (f'完整版{dur_s}' if dur_s else ''), info_dbg

    # n_di >= 2：区分「同节目多版本分开展示」与「多视频合集」
    distinct_vers = set(group_ver.values())
    if len(distinct_vers) >= 2 and len(distinct_vers) >= max(2, int(round(n_di * 0.7))):
        return f'共{len(distinct_vers)}个版本', info_dbg

    if n_di >= 5:
        return f'共{n_di}个视频', info_dbg
    return '多视频合集', info_dbg


def default_texts(pid=None, info=None, crop=None, ocr=None):
    """3 处文字的默认/最终预填值：优先用截图识别结果，识别不到的用商品信息与真实裁剪尺寸补齐。
    底部第 2 行自动识别商品规格：单视频标完整版时长、多版本标版本数、合集标视频数（识别不到退回分辨率）。"""
    ocr = ocr or {}
    info = info or {}
    crop = crop or {'x': 0, 'y': 0, 'w': info.get('width') or 1080, 'h': info.get('height') or 1080}
    core = ''
    if pid:
        try:
            c = json.load(open(paths.get(pid).data_path('content.json'), encoding='utf-8'))
            core = str(c.get('core_keyword') or '').strip()
        except Exception:
            pass
    top = _clean_ocr_line(ocr.get('top'), 20) or '详情页有完整视频预览'
    line1 = _clean_ocr_line(ocr.get('line1'), 26) or (f'{core} · 高清完整版' if core else '高清完整版 · 配套素材')
    l2_ocr = _clean_ocr_line(ocr.get('line2'), 26)
    res_txt = f"{crop['w']}x{crop['h']}" if crop.get('w') and crop.get('h') else ''
    badge = ''
    if pid:
        try:
            badge, _dbg = detect_line2_spec(pid, crop)
        except Exception:
            badge = ''
    if badge:
        line2 = f'{badge} · {res_txt}' if res_txt else badge
        line2 = _clean_ocr_line(line2, 26)
    else:
        line2 = l2_ocr or f"分辨率{crop['w']}x{crop['h']} {_ratio_str(crop['w'], crop['h'])}"
    return {'top': top, 'line1': line1, 'line2': line2}


def template_meta(pid=None, defaults=None):
    defaults = defaults or default_texts(pid)
    out = []
    for t in TEMPLATES:
        out.append({'id': t['id'], 'name': t['name'], 'bg': t['bg'], 'band': t['band'], 'swatch': t['swatch'],
                    'fields': [{'key': f['key'], 'label': f['label'], 'max': f['max'],
                                'value': defaults.get(f['key'], '')} for f in t['fields']]})
    return out


# --------------------------------------------------------------------------- #
#  自动检测内嵌画面（去掉原主图视频自带的上下白边/文字边）与 AI 截图识字
# --------------------------------------------------------------------------- #
_CROP_CACHE = {}


def _even_crop(x, y, w, h, W, H):
    x = int(max(0, min(max(0, W - 16), round(x))))
    y = int(max(0, min(max(0, H - 16), round(y))))
    w = int(max(16, min(W - x, round(w))))
    h = int(max(16, min(H - y, round(h))))
    x -= x % 2; y -= y % 2; w -= w % 2; h -= h % 2
    x = max(0, x); y = max(0, y)
    if x + w > W:
        w = W - x
    if y + h > H:
        h = H - y
    return {'x': x, 'y': y, 'w': max(16, w), 'h': max(16, h)}


def detect_inner_crop(src_path, info=None):
    """用多帧运动差异检测非静止边带（白边/黑边+固定文字），自动框出中间纯视频画面；无边带时返回全幅。"""
    info = info or probe(src_path)
    W, H = int(info.get('width') or 0), int(info.get('height') or 0)
    dur = float(info.get('duration') or 0) or 10.0
    if not W or not H:
        return {'x': 0, 'y': 0, 'w': 720, 'h': 720}
    key = (src_path, W, H)
    try:
        st0 = os.stat(src_path)
        key = (src_path, st0.st_size, int(st0.st_mtime))
    except Exception:
        pass
    if key in _CROP_CACHE:
        return dict(_CROP_CACHE[key])
    full = _even_crop(0, 0, W, H, W, H)
    exe = ffmpeg_exe()
    if not exe:
        return full
    Ws = 240
    Hs = max(16, int(round(H * Ws / float(W))) // 2 * 2)
    import numpy as np
    arrs = []
    for frac in (0.08, 0.3, 0.55, 0.8):
        t = max(0.05, min(max(0.06, dur - 0.2), dur * frac))
        r = _run([exe, '-hide_banner', '-loglevel', 'error', '-ss', f'{t:.2f}', '-i', src_path,
                  '-frames:v', '1', '-vf', f'scale={Ws}:{Hs}:flags=area', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], timeout=60)
        if r.returncode == 0 and len(r.stdout) == Ws * Hs * 3:
            arrs.append(np.frombuffer(r.stdout, np.uint8).reshape(Hs, Ws, 3).astype(np.float32))
    if len(arrs) < 2:
        return full
    st = np.stack(arrs)
    motion = np.abs(np.diff(st, axis=0)).mean(axis=(0, 3))
    row_m = motion.mean(axis=1)
    thr = max(1.8, float(np.median(row_m)) * 0.08)

    def longest_span(mask, min_len, gap_tol=2):
        n = len(mask)
        runs = []
        in_r = False
        s0 = 0
        last_true = -1
        for idx in range(n):
            if mask[idx]:
                if not in_r:
                    s0 = idx
                    in_r = True
                last_true = idx
            else:
                if in_r and idx - last_true > gap_tol + 1:
                    runs.append((s0, last_true + 1))
                    in_r = False
        if in_r:
            runs.append((s0, last_true + 1))
        runs = [r for r in runs if r[1] - r[0] >= min_len]
        return max(runs, key=lambda r: r[1] - r[0]) if runs else (0, n)

    y0, y1 = longest_span(row_m > thr, max(8, Hs // 10), gap_tol=2)
    py0 = int(y0 * H / float(Hs))
    py1 = int(round(y1 * H / float(Hs)))
    if py1 - py0 >= H * 0.94:
        cy, ch = 0, H
    elif py1 - py0 >= H * 0.22:
        cy = py0 + 2
        ch = (py1 - py0) - 4
    else:
        return full
    sy0 = max(0, int(cy * Hs / float(H)))
    sy1 = min(Hs, int((cy + ch) * Hs / float(H)))
    col_m = motion[sy0:max(sy0 + 1, sy1)].mean(axis=0)
    cthr = max(1.5, float(np.median(col_m)) * 0.08)
    x0, x1 = longest_span(col_m > cthr, max(8, Ws // 12), gap_tol=2)
    px0 = int(x0 * W / float(Ws)); px1 = int(round(x1 * W / float(Ws)))
    if px1 - px0 >= W * 0.94:
        cx, cw = 0, W
    elif px1 - px0 >= W * 0.22:
        cx = px0 + 2
        cw = (px1 - px0) - 4
    else:
        cx, cw = 0, W
    crop = _even_crop(cx, cy, cw, ch, W, H)
    _CROP_CACHE[key] = crop
    return dict(crop)


def ocr_video_texts(src_path, info=None, crop=None, at=None):
    """抽一帧送给千问 VL 识别顶部/底部文字，返回 {'top','line1','line2'}（未识别到的项为空字符串）。"""
    info = info or probe(src_path)
    dur = float(info.get('duration') or 0)
    t = max(0.05, min(dur - 0.05, float(at))) if (at is not None and dur > 0.1) else (max(0.5, min(dur - 0.5, 1.5)) if dur > 1.5 else 0.2)
    import tempfile
    fd, fp = tempfile.mkstemp(prefix='ve_ocr_', suffix='.jpg')
    os.close(fd)
    try:
        r = _run([ffmpeg_exe(), '-y', '-hide_banner', '-loglevel', 'error', '-ss', f'{t:.2f}',
                  '-i', src_path, '-frames:v', '1', '-q:v', '2', fp], timeout=60)
        if r.returncode != 0 or not os.path.exists(fp):
            raise RuntimeError('视频抽帧失败')
        import ai
        prompt = ('这是一张主图视频的截图。请识别画面顶部区域和底部区域的文字（中间画面上的艺术字、书法标题、山水画面内容不要）。'
                  '只输出 JSON：{"top":"顶部提示文字，没有则空字符串",'
                  '"line1":"底部第一行文字（通常是商品提供内容，如 原唱+伴奏+无声+MP3），没有则空字符串",'
                  '"line2":"底部第二行文字（通常是分辨率规格，如 分辨率1920x1080 16:9），没有则空字符串"}。'
                  '准确抄录文字、数字和符号（如 +、x、: 等），不要解释，不要编造看不到的文字。')
        d = ai.vl_json(fp, prompt)
        if not isinstance(d, dict):
            d = {}
        return {'top': _clean_ocr_line(d.get('top'), 20),
                'line1': _clean_ocr_line(d.get('line1'), 26),
                'line2': _clean_ocr_line(d.get('line2'), 26)}
    finally:
        try:
            os.remove(fp)
        except Exception:
            pass


def template_prefill(pid, rel_file, use_ai=True, at=None):
    """主图模板预填：内嵌画面自动裁剪 + 截图 OCR 预填 3 处文字（可人工修改）。"""
    src, rel = _safe_video_path(pid, rel_file)
    info = probe(src)
    if not info.get('ok'):
        return {'ok': False, 'error': info.get('error') or '视频读取失败'}
    crop = detect_inner_crop(src, info)
    ocr, ai_err = {}, ''
    if use_ai:
        try:
            import ai
            if (ai.env().get('QWEN_API_KEY') or '').strip():
                ocr = ocr_video_texts(src, info, crop, at=at)
            else:
                ai_err = '未配置千问 VL Key（设置 → AI 模型接口）'
        except Exception as e:
            ai_err = str(e)[:120]
    texts = default_texts(pid, info, crop, ocr)
    return {'ok': True, 'crop': crop, 'texts': texts, 'ocr': ocr, 'ai_error': ai_err, 'probe': info}


# --------------------------------------------------------------------------- #
#  模板帧 HTML（整张不透明背景图，中间留出视频带；ffmpeg 直接把视频叠上去）
# --------------------------------------------------------------------------- #
def _frame_html(tid, tx):
    t = TPL_MAP.get(tid) or TPL_MAP['red']
    tx = tx or {}
    top = str(tx.get('top') or '')
    l1 = str(tx.get('line1') or '')
    l2 = str(tx.get('line2') or '')
    fs_t = _fit_fs(top, 64, 880, minfs=32, ls=4)
    fs_1 = _fit_fs(l1, 58, 900, minfs=28, ls=2)
    fs_2 = _fit_fs(l2, 40, 900, minfs=24, ls=2)
    E = _esc
    base_css = ('html,body{margin:0;width:1080px;height:1080px;overflow:hidden;'
                'font-family:"Microsoft YaHei","PingFang SC",sans-serif}'
                '.vt-bg{position:relative;width:1080px;height:1080px;overflow:hidden}')

    if tid == 'red':
        css = base_css + _fmt("""
.vt-bg{background:radial-gradient(circle at 50%% 6%%,#e33224 0%%,#b3130d 45%%,#790705 100%%)}
.vt-b1{position:absolute;left:16px;top:16px;width:1048px;height:1048px;border:3px solid rgba(246,196,83,.78);border-radius:26px;box-sizing:border-box}
.vt-b2{position:absolute;left:26px;top:26px;width:1028px;height:1028px;border:1px solid rgba(246,196,83,.38);border-radius:20px;box-sizing:border-box}
.vt-ring1{position:absolute;left:44px;top:44px;width:34px;height:34px;border:3px solid rgba(246,196,83,.7);border-radius:50%%;box-sizing:border-box}
.vt-ring2{position:absolute;right:44px;top:44px;width:34px;height:34px;border:3px solid rgba(246,196,83,.7);border-radius:50%%;box-sizing:border-box}
.vt-topw{position:absolute;left:0;top:62px;width:1080px;text-align:center}
.vt-top{display:inline-block;color:#ffe295;font-weight:900;font-size:%(fst)spx;letter-spacing:4px;line-height:1.25;padding:10px 38px;border-radius:999px;background:linear-gradient(180deg,#8d0b07,#6d0604);border:3px solid #f3c354;box-shadow:0 10px 22px rgba(0,0,0,.3);text-shadow:0 2px 3px rgba(0,0,0,.4);white-space:nowrap}
.vt-glow{position:absolute;left:0;top:218px;width:1080px;height:644px;background:linear-gradient(90deg,rgba(255,210,110,.08),rgba(255,210,110,.22),rgba(255,210,110,.08))}
.vt-div{position:absolute;left:110px;top:862px;width:860px;height:3px;background:linear-gradient(90deg,transparent,#f3c354,transparent)}
.vt-l1{position:absolute;left:0;top:880px;width:1080px;text-align:center;color:#ffd978;font-weight:900;font-size:%(fs1)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap;text-shadow:0 3px 0 rgba(80,5,3,.5)}
.vt-l2w{position:absolute;left:0;top:982px;width:1080px;text-align:center}
.vt-l2{display:inline-block;color:#fff5df;font-weight:700;font-size:%(fs2)spx;letter-spacing:2px;line-height:1.3;padding:4px 28px;border-radius:999px;background:rgba(80,5,3,.48);border:1px solid rgba(246,196,83,.5);white-space:nowrap}
""", {'fst': fs_t, 'fs1': fs_1, 'fs2': fs_2})
        body = """
<div class="vt-bg"><div class="vt-glow"></div><div class="vt-b1"></div><div class="vt-b2"></div>
<div class="vt-ring1"></div><div class="vt-ring2"></div>
<div class="vt-topw"><span class="vt-top">%(top)s</span></div>
<div class="vt-div"></div>
<div class="vt-l1">%(l1)s</div><div class="vt-l2w"><span class="vt-l2">%(l2)s</span></div></div>
"""
    elif tid == 'warm':
        css = base_css + _fmt("""
.vt-bg{background:linear-gradient(165deg,#fff8ec 0%%,#ffecd2 52%%,#ffd7a3 100%%)}
.vt-c1{position:absolute;left:-130px;top:-130px;width:420px;height:420px;border-radius:50%%;background:radial-gradient(circle,rgba(255,164,72,.38),rgba(255,164,72,0) 70%%)}
.vt-c2{position:absolute;right:-110px;top:30px;width:340px;height:340px;border-radius:50%%;background:radial-gradient(circle,rgba(235,92,60,.26),rgba(235,92,60,0) 70%%)}
.vt-c3{position:absolute;left:-90px;bottom:-80px;width:340px;height:340px;border-radius:50%%;background:radial-gradient(circle,rgba(255,158,64,.32),rgba(255,158,64,0) 70%%)}
.vt-topw{position:absolute;left:0;top:64px;width:1080px;text-align:center}
.vt-top{display:inline-block;color:#ffffff;font-weight:900;font-size:%(fst)spx;letter-spacing:4px;line-height:1.25;padding:10px 40px;border-radius:22px;background:linear-gradient(90deg,#e4591c,#f3912b);box-shadow:0 12px 24px rgba(228,89,28,.28);white-space:nowrap}
.vt-card{position:absolute;left:56px;top:862px;width:968px;height:198px;border-radius:30px;background:rgba(255,255,255,.78);border:3px solid #ffffff;box-shadow:0 12px 28px rgba(180,100,30,.14);box-sizing:border-box}
.vt-bar{position:absolute;left:500px;top:872px;width:80px;height:8px;border-radius:4px;background:linear-gradient(90deg,#e4591c,#f3b23c)}
.vt-l1{position:absolute;left:0;top:888px;width:1080px;text-align:center;color:#2f1d12;font-weight:900;font-size:%(fs1)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
.vt-l2{position:absolute;left:0;top:990px;width:1080px;text-align:center;color:#c24e16;font-weight:800;font-size:%(fs2)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
""", {'fst': fs_t, 'fs1': fs_1, 'fs2': fs_2})
        body = """
<div class="vt-bg"><div class="vt-c1"></div><div class="vt-c2"></div><div class="vt-c3"></div>
<div class="vt-topw"><span class="vt-top">%(top)s</span></div>
<div class="vt-card"></div><div class="vt-bar"></div>
<div class="vt-l1">%(l1)s</div><div class="vt-l2">%(l2)s</div></div>
"""
    elif tid == 'green':
        css = base_css + _fmt("""
.vt-bg{background:linear-gradient(170deg,#f0fcf5 0%%,#d9f5e5 52%%,#b8e9ce 100%%)}
.vt-leaf1{position:absolute;right:-30px;top:-30px;width:210px;height:210px;border-radius:110px 20px 110px 20px;background:linear-gradient(135deg,#8be3b1,#38b57b);transform:rotate(-14deg);opacity:.65}
.vt-leaf2{position:absolute;left:-40px;top:110px;width:140px;height:140px;border-radius:70px 16px 70px 16px;background:#a8ebc5;transform:rotate(24deg);opacity:.65}
.vt-leaf3{position:absolute;right:-30px;bottom:10px;width:180px;height:180px;border-radius:90px 18px 90px 18px;background:#9fe6c0;transform:rotate(18deg);opacity:.55}
.vt-topband{position:absolute;left:60px;top:58px;width:960px;height:118px;border-radius:28px;background:linear-gradient(90deg,#1c8655,#36b87a);box-shadow:0 12px 26px rgba(26,120,76,.24);display:flex;align-items:center;justify-content:center;box-sizing:border-box;padding:0 30px}
.vt-top{color:#ffffff;font-weight:900;font-size:%(fst)spx;letter-spacing:4px;line-height:1.2;text-align:center;white-space:nowrap}
.vt-card{position:absolute;left:60px;top:862px;width:960px;height:198px;border-radius:30px;background:rgba(255,255,255,.8);border:3px solid #ffffff;box-shadow:0 12px 28px rgba(22,110,70,.14);box-sizing:border-box}
.vt-dot1{position:absolute;left:488px;top:876px;width:12px;height:12px;border-radius:50%%;background:#1f8f5c}
.vt-dot2{position:absolute;left:510px;top:876px;width:12px;height:12px;border-radius:50%%;background:#f5b82e}
.vt-dot3{position:absolute;left:532px;top:876px;width:12px;height:12px;border-radius:50%%;background:#5ec98e}
.vt-l1{position:absolute;left:0;top:896px;width:1080px;text-align:center;color:#0f4d32;font-weight:900;font-size:%(fs1)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
.vt-l2{position:absolute;left:0;top:994px;width:1080px;text-align:center;color:#1c8655;font-weight:800;font-size:%(fs2)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
""", {'fst': fs_t, 'fs1': fs_1, 'fs2': fs_2})
        body = """
<div class="vt-bg"><div class="vt-leaf1"></div><div class="vt-leaf2"></div><div class="vt-leaf3"></div>
<div class="vt-topband"><span class="vt-top">%(top)s</span></div>
<div class="vt-card"></div><div class="vt-dot1"></div><div class="vt-dot2"></div><div class="vt-dot3"></div>
<div class="vt-l1">%(l1)s</div><div class="vt-l2">%(l2)s</div></div>
"""
    else:  # navy
        css = base_css + _fmt("""
.vt-bg{background:radial-gradient(circle at 50%% 0%%,#215184 0%%,#102c4d 44%%,#081a30 100%%)}
.vt-grid{position:absolute;inset:0;background-image:linear-gradient(rgba(120,185,255,.06) 1px,transparent 1px),linear-gradient(90deg,rgba(120,185,255,.06) 1px,transparent 1px);background-size:44px 44px}
.vt-bl{position:absolute;left:54px;top:112px;width:110px;height:4px;background:linear-gradient(90deg,transparent,#f6d47c)}
.vt-br{position:absolute;right:54px;top:112px;width:110px;height:4px;background:linear-gradient(90deg,#f6d47c,transparent)}
.vt-top{position:absolute;left:0;top:64px;width:1080px;text-align:center;color:#f6d47c;font-weight:900;font-size:%(fst)spx;letter-spacing:5px;line-height:1.25;white-space:nowrap;text-shadow:0 4px 16px rgba(0,0,0,.5)}
.vt-line{position:absolute;left:40px;top:216px;width:1000px;height:3px;background:linear-gradient(90deg,transparent,rgba(246,212,124,.85),transparent)}
.vt-card{position:absolute;left:54px;top:862px;width:972px;height:198px;border-radius:22px;background:rgba(14,38,68,.82);border:2px solid rgba(246,212,124,.6);box-shadow:0 16px 32px rgba(0,0,0,.35);box-sizing:border-box}
.vt-l1{position:absolute;left:0;top:880px;width:1080px;text-align:center;color:#ffd970;font-weight:900;font-size:%(fs1)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
.vt-l2{position:absolute;left:0;top:986px;width:1080px;text-align:center;color:#d7e7ff;font-weight:700;font-size:%(fs2)spx;letter-spacing:2px;line-height:1.25;white-space:nowrap}
""", {'fst': fs_t, 'fs1': fs_1, 'fs2': fs_2})
        body = """
<div class="vt-bg"><div class="vt-grid"></div><div class="vt-line"></div>
<div class="vt-bl"></div><div class="vt-br"></div><div class="vt-top">%(top)s</div>
<div class="vt-card"></div>
<div class="vt-l1">%(l1)s</div><div class="vt-l2">%(l2)s</div></div>
"""
    body = _fmt(body, {'top': E(top), 'l1': E(l1), 'l2': E(l2)})
    return '<!DOCTYPE html><html><head><meta charset="utf-8"><style>%s</style></head><body>%s</body></html>' % (css, body)


def frame_png_path(pid, tid, tx):
    """把模板背景渲染成 1080x1080 不透明 PNG（带缓存），返回 (绝对路径, 相对工作台的 URL)。"""
    P = paths.get(pid)
    tid = tid if tid in TPL_MAP else 'red'
    tx = {k: str(v or '') for k, v in (tx or {}).items() if k in ('top', 'line1', 'line2')}
    doc = _frame_html(tid, tx)
    h = hashlib.sha1(doc.encode('utf-8')).hexdigest()[:16]
    cdir = P.data_path('video_tpl_cache')
    os.makedirs(cdir, exist_ok=True)
    fp = os.path.join(cdir, f'v2_{tid}_{h}.png')
    if not (os.path.exists(fp) and os.path.getsize(fp) > 1000):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True)
            pg = b.new_page(viewport={'width': CANVAS, 'height': CANVAS}, device_scale_factor=1)
            pg.set_content(doc, wait_until='load')
            pg.evaluate('document.fonts.ready')
            time.sleep(0.15)
            pg.screenshot(path=fp, omit_background=False, clip={'x': 0, 'y': 0, 'width': CANVAS, 'height': CANVAS})
            b.close()
    return fp, f'data/video_tpl_cache/{os.path.basename(fp)}'


# --------------------------------------------------------------------------- #
#  ffmpeg 合成
# --------------------------------------------------------------------------- #
def _safe_video_path(pid, rel):
    P = paths.get(pid)
    rel = str(rel or '').replace('\\', '/').strip()
    if not rel or '..' in rel.split('/') or not rel.startswith('assets/'):
        raise ValueError('视频路径不合法')
    fp = os.path.join(P.root, rel.replace('/', os.sep))
    if not os.path.isfile(fp):
        raise FileNotFoundError('视频文件不存在：' + rel)
    return fp, rel


def _ffp(p):
    """filtergraph 里的文件路径转义。"""
    return "'" + str(p).replace('\\', '/').replace(':', '\\:').replace("'", "\\'") + "'"


def _even(v, lo=2):
    v = int(round(v))
    return max(lo, v - (v % 2))


def render_video(pid, rel_file, mode='generic', tpl='red', texts=None, ops=None, trim=None, max_sec=None, crop=None, out_abs=None):
    """合成视频。mode: 'template'（主图模板）/ 'generic'（打码 + 文字水印 + 裁剪）。
    返回 {'ok': True, 'file': 相对路径, 'abs': 绝对路径, 'size': 字节, ...}"""
    exe = ffmpeg_exe()
    if not exe:
        return {'ok': False, 'error': '本机未找到 ffmpeg（runtime/ffmpeg/ffmpeg.exe 或系统 PATH）'}
    P = paths.get(pid)
    src, rel = _safe_video_path(pid, rel_file)
    info = probe(src)
    if not info.get('ok'):
        return {'ok': False, 'error': info.get('error') or '视频读取失败'}
    outdir = os.path.join(P.root, 'assets', 'videos', 'edited')
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(src))[0]
    trim = trim if isinstance(trim, dict) else {}
    try:
        t0 = max(0.0, float(trim.get('start') or 0))
    except Exception:
        t0 = 0.0
    try:
        t1 = float(trim.get('end') or 0)
    except Exception:
        t1 = 0.0
    dur_total = float(info.get('duration') or 0)
    seg = (t1 - t0) if (t1 > t0) else (dur_total - t0 if dur_total > t0 else 0)
    if max_sec and float(max_sec) > 0:
        seg = min(seg, float(max_sec)) if seg > 0 else float(max_sec)
    seg = max(0.5, seg)
    # 输入参数：裁剪用 -ss 放在 -i 前（快速定位）
    inp = []
    if t0 > 0.01:
        inp += ['-ss', f'{t0:.2f}']
    if t0 + seg < dur_total - 0.05 or (t1 > t0):
        inp += ['-t', f'{seg:.2f}']
    inp += ['-i', src]

    if mode == 'template':
        tid = tpl if tpl in TPL_MAP else 'red'
        W0, H0 = int(info['width']), int(info['height'])
        crop = crop if isinstance(crop, dict) else detect_inner_crop(src, info)
        try:
            cx = max(0, min(W0 - 16, int(round(float(crop.get('x') or 0)))))
            cy = max(0, min(H0 - 16, int(round(float(crop.get('y') or 0)))))
            cw = max(16, min(W0 - cx, int(round(float(crop.get('w') or W0)))))
            ch = max(16, min(H0 - cy, int(round(float(crop.get('h') or H0)))))
        except Exception:
            cx, cy, cw, ch = 0, 0, W0, H0
        cx -= cx % 2; cy -= cy % 2; cw -= cw % 2; ch -= ch % 2
        pl = place_video(cw, ch, tid)
        dw, dh, dx, dy = pl['w'], pl['h'], pl['x'], pl['y']
        fp, _url = frame_png_path(pid, tid, texts or {})
        fc = (
            f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale={dw}:{dh}:flags=lanczos,setsar=1[vid];"
            f"[1:v][vid]overlay={dx}:{dy}:format=auto:shortest=1,format=yuv420p[out]"
        )
        out_rel = f'assets/videos/edited/{stem}__tpl_{tid}{"__preview" if max_sec else ""}.mp4'
        if not out_abs:
            out_abs = os.path.join(P.root, out_rel.replace('/', os.sep))
        else:
            out_abs = os.path.abspath(out_abs)
            out_rel = os.path.relpath(out_abs, P.root).replace('\\', '/')
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)
        cmd = [exe, '-y', '-hide_banner', '-loglevel', 'error'] + inp + ['-loop', '1', '-i', fp,
               '-filter_complex', fc, '-map', '[out]', '-map', '0:a:0?',
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
               '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', out_abs]
    else:
        ops = ops if isinstance(ops, dict) else {}
        W0, H0 = info['width'], info['height']
        regions = []
        for rg in (ops.get('regions') or [])[:6]:
            try:
                rx = max(0.0, min(1.0, float(rg.get('x', 0))))
                ry = max(0.0, min(1.0, float(rg.get('y', 0))))
                rw = max(0.01, min(1.0 - rx, float(rg.get('w', 0.1))))
                rh = max(0.01, min(1.0 - ry, float(rg.get('h', 0.1))))
            except Exception:
                continue
            regions.append({'x': rx, 'y': ry, 'w': rw, 'h': rh, 'type': 'mosaic' if rg.get('type') == 'mosaic' else 'blur'})
        text = str(ops.get('text') or '').strip()[:40]
        tpos = str(ops.get('text_pos') or 'br')
        try:
            tsize = max(0.015, min(0.16, float(ops.get('text_size') or 0.045)))
        except Exception:
            tsize = 0.045
        try:
            topa = max(0.1, min(1.0, float(ops.get('text_opacity') or 0.75)))
        except Exception:
            topa = 0.75
        tmp_dir = os.path.join(P.data_path('video_tmp'), '')
        os.makedirs(tmp_dir, exist_ok=True)
        tfile = os.path.join(tmp_dir, 'wm_text.txt')
        if text:
            open(tfile, 'w', encoding='utf-8').write(text)
        chain = []
        cur = '[0:v]'
        for idx, rg in enumerate(regions):
            rw = _even(rg['w'] * W0, 16); rh = _even(rg['h'] * H0, 16)
            rx = _even(rg['x'] * W0, 0); ry = _even(rg['y'] * H0, 0)
            if rx + rw > W0:
                rx = max(0, _even(W0 - rw, 0))
            if ry + rh > H0:
                ry = max(0, _even(H0 - rh, 0))
            base = f'[rb{idx}]'
            chain.append(f'{cur}split=2[rb{idx}][rc{idx}]')
            if rg['type'] == 'mosaic':
                blk = 20
                chain.append(f"[rc{idx}]crop={rw}:{rh}:{rx}:{ry},scale={max(2, rw // blk)}:{max(2, rh // blk)}:flags=area,"
                             f"scale={rw}:{rh}:flags=neighbor[rm{idx}]")
            else:
                rr = max(6, min(rw, rh) // 9)
                chain.append(f"[rc{idx}]crop={rw}:{rh}:{rx}:{ry},boxblur={rr}:2[rm{idx}]")
            nxt = f'[ro{idx}]'
            chain.append(f'{base}[rm{idx}]overlay={rx}:{ry}{nxt}')
            cur = nxt
        final_pre = cur
        vf_text = ''
        if text:
            font = _font_file()
            fs_px = int(max(14, round(H0 * tsize)))
            bw = max(1, fs_px // 14)
            marg = max(16, int(W0 * 0.035))
            pos_map = {
                'tl': (f'{marg}', f'{marg}'),
                'tr': (f'w-tw-{marg}', f'{marg}'),
                'bl': (f'{marg}', f'h-th-{marg}'),
                'br': (f'w-tw-{marg}', f'h-th-{marg}'),
                'center': ('(w-tw)/2', '(h-th)/2'),
            }
            px, py = pos_map.get(tpos, pos_map['br'])
            dt = f"drawtext=textfile={_ffp(tfile)}:fontfile={_ffp(font)}:fontsize={fs_px}:fontcolor=white@{topa:.2f}:borderw={bw}:bordercolor=black@{min(0.9, topa):.2f}:x={px}:y={py}"
            if cur == '[0:v]':
                chain.append(f'[0:v]{dt}[outv]')
            else:
                chain.append(f'{cur}{dt}[outv]')
            final_pre = '[outv]'
        if final_pre == '[0:v]':
            chain.append('[0:v]null[outv]')
            final_pre = '[outv]'
        chain.append(f'{final_pre}format=yuv420p[out]')
        fc = ';'.join(chain)
        tag = '__preview' if max_sec else ''
        out_rel = f'assets/videos/edited/{stem}__edit{tag}.mp4'
        out_abs = os.path.join(P.root, out_rel.replace('/', os.sep))
        cmd = [exe, '-y', '-hide_banner', '-loglevel', 'error'] + inp + ['-filter_complex', fc,
               '-map', '[out]', '-map', '0:a:0?',
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
               '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', out_abs]
    t = time.time()
    r = _run(cmd)
    if r.returncode != 0 or not os.path.exists(out_abs) or os.path.getsize(out_abs) < 1000:
        err = r.stderr.decode('utf-8', errors='replace')[-400:] if r.stderr else ''
        return {'ok': False, 'error': 'ffmpeg 合成失败：' + (err.strip() or f'exit {r.returncode}')}
    oi = probe(out_abs)
    return {'ok': True, 'file': out_rel, 'abs': out_abs, 'size': os.path.getsize(out_abs),
            'duration': oi.get('duration', 0), 'width': oi.get('width', 0), 'height': oi.get('height', 0),
            'elapsed': round(time.time() - t, 1), 'preview': bool(max_sec),
            'url': f'{out_rel}?v={int(time.time())}'}


def list_edited(pid):
    P = paths.get(pid)
    d = os.path.join(P.root, 'assets', 'videos', 'edited')
    out = []
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            fp = os.path.join(d, fn)
            if fn.lower().endswith('.mp4') and os.path.isfile(fp):
                out.append({'file': f'assets/videos/edited/{fn}', 'name': fn,
                            'size': os.path.getsize(fp), 'mtime': int(os.path.getmtime(fp) * 1000)})
    return out


# --------------------------------------------------------------------------- #
#  主图视频成品（唯一文件 assets/videos/主图视频_<核心词>_<pid>.mp4）
#  - 制作流水线自动检测主图原视频 → 去白边 + AI 截图识字 → 默认红金模板生成一次
#  - 之后换风格/重出图不覆盖；在编辑器对主图视频套模板生成「完整成品」自动替换它
# --------------------------------------------------------------------------- #
def find_main_video(pid):
    """返回商品主图原视频相对路径（如 assets/origin/main_video.mp4），无则返回 ''。"""
    P = paths.get(pid)
    cands = ['assets/origin/main_video.mp4']
    try:
        hv = json.load(open(P.data_path('hot_videos.json'), encoding='utf-8')) or {}
        for v in (hv.get('videos') or []):
            if v.get('kind') == 'main' or int(v.get('detail_index') or 0) == 0:
                if v.get('file'):
                    cands.append(str(v['file']))
    except Exception:
        pass
    try:
        prod = json.load(open(P.data_path('product.json'), encoding='utf-8')) or {}
        mv = prod.get('main_video') or {}
        if isinstance(mv, dict) and mv.get('file'):
            cands.append(str(mv['file']))
    except Exception:
        pass
    for rel in cands:
        rel = str(rel).replace('\\', '/').lstrip('/')
        if '..' in rel.split('/'):
            continue
        if os.path.isfile(os.path.join(P.root, rel.replace('/', os.sep))):
            return rel
    return ''


def is_main_video(pid, rel_file):
    mrel = find_main_video(pid)
    return bool(mrel) and str(rel_file or '').replace('\\', '/') == mrel


_MIGRATED = set()


def _read_showcase_meta(pid):
    try:
        m = json.load(open(_showcase_meta_path(pid), encoding='utf-8')) or {}
        return m if isinstance(m, dict) else {}
    except Exception:
        return {}


def _clean_fn_part(s, maxlen=12):
    s = re.sub(r'[\\/:*?"<>|\r\n\t\s]+', '', str(s or ''))
    return s[:maxlen]


def _default_showcase_name(pid):
    core = ''
    try:
        c = json.load(open(paths.get(pid).data_path('content.json'), encoding='utf-8'))
        core = _clean_fn_part(c.get('core_keyword'), 12)
    except Exception:
        pass
    return f'主图视频_{core}_{pid}.mp4' if core else f'主图视频_{pid}.mp4'


def showcase_name(pid):
    """成品文件名：优先沿用 meta 已记录的新式文件名；否则按「主图视频_<核心词>_<pid>.mp4」生成。"""
    meta = _read_showcase_meta(pid)
    fn = str(meta.get('name') or os.path.basename(str(meta.get('file') or '')) or '').strip()
    if fn and fn != 'main_showcase.mp4' and re.fullmatch(r'[^\\/:*?"<>|\r\n]+\.mp4', fn, re.I):
        return fn
    return _default_showcase_name(pid)


def showcase_rel(pid):
    return 'assets/videos/' + showcase_name(pid)


def showcase_abs(pid):
    P = paths.get(pid)
    rel = showcase_rel(pid)
    dst = os.path.join(P.root, rel.replace('/', os.sep))
    if pid not in _MIGRATED:
        _MIGRATED.add(pid)
        legacy = os.path.join(P.root, 'assets', 'videos', 'main_showcase.mp4')
        # 旧固定名成品迁移到新中文唯一名（重命名而非重编码，秒完成）
        if os.path.isfile(legacy) and not os.path.exists(dst):
            try:
                os.replace(legacy, dst)
                m = _read_showcase_meta(pid)
                m['file'], m['name'] = rel, showcase_name(pid)
                _write_showcase_meta(pid, m)
            except Exception:
                pass
        elif os.path.isfile(legacy) and os.path.exists(dst):
            # 新旧都已存在：旧的挪到 _stale 避免混淆
            try:
                st_dir = os.path.join(P.root, 'assets', 'videos', '_stale')
                os.makedirs(st_dir, exist_ok=True)
                os.replace(legacy, os.path.join(st_dir, 'main_showcase_old.mp4'))
            except Exception:
                pass
    return dst


def _showcase_meta_path(pid):
    return paths.get(pid).data_path('main_showcase.json')


def _write_showcase_meta(pid, meta):
    meta['file'] = showcase_rel(pid)
    meta['name'] = showcase_name(pid)
    fp = _showcase_meta_path(pid)
    tmp = fp + '.tmp'
    json.dump(meta, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)


def showcase_info(pid):
    """供工作台展示：是否存在、带时间戳的播放 URL、大小、模板/是否人工替换。"""
    ap = showcase_abs(pid)
    meta = _read_showcase_meta(pid)
    rel = showcase_rel(pid)
    nm = showcase_name(pid)
    if not os.path.isfile(ap) or os.path.getsize(ap) < 1000:
        return {'file': rel, 'name': nm, 'url': '', 'exists': False, 'size': 0, 'mtime': 0,
                'tpl': meta.get('tpl') or '', 'manual': bool(meta.get('manual'))}
    mt = int(os.path.getmtime(ap) * 1000)
    return {'file': rel, 'name': nm, 'url': f'{rel}?v={mt}', 'exists': True,
            'size': os.path.getsize(ap), 'mtime': mt,
            'tpl': meta.get('tpl') or 'red', 'manual': bool(meta.get('manual')),
            'generated_at': meta.get('generated_at') or ''}


def promote_showcase(pid, rendered_abs, meta=None):
    """把已渲染好的成品复制为固定主图视频成品（原子替换，不留下半截文件）。"""
    dst = showcase_abs(pid)   # 内部已触发旧文件迁移，拿到正式新文件名路径
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.promote.mp4'
    shutil.copyfile(rendered_abs, tmp)
    os.replace(tmp, dst)
    m = dict(meta or {})
    m['generated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    try:
        _write_showcase_meta(pid, m)
    except Exception:
        pass
    return showcase_info(pid)


def ensure_showcase(pid, tpl='red', use_ai=True, force=False):
    """制作流水线自动出主图视频：有主图视频且尚无成品（或 force=True）时生成一次。失败不影响出图主流程。"""
    mrel = find_main_video(pid)
    if not mrel:
        return {'ok': True, 'skipped': True, 'exists': False, 'reason': '该商品无主图视频'}
    dst = showcase_abs(pid)
    rel = showcase_rel(pid)
    if os.path.isfile(dst) and os.path.getsize(dst) >= 1000 and not force:
        return {'ok': True, 'skipped': True, 'exists': True, 'file': rel,
                'reason': '已有主图视频成品，保留不覆盖'}
    if not ffmpeg_exe():
        return {'ok': False, 'skipped': True, 'error': '未找到 ffmpeg，跳过主图视频自动生成'}
    try:
        pf = template_prefill(pid, mrel, use_ai=use_ai)
        if not pf.get('ok'):
            return {'ok': False, 'skipped': True, 'error': pf.get('error') or '预填识别失败'}
        texts = pf.get('texts') or {}
        crop = pf.get('crop')
        t0 = time.time()
        tmp_out = os.path.join(os.path.dirname(dst), '.showcase_building.mp4')
        r = render_video(pid, mrel, mode='template', tpl=tpl, texts=texts, crop=crop, out_abs=tmp_out)
        if not r.get('ok'):
            try:
                if os.path.isfile(tmp_out):
                    os.remove(tmp_out)
            except Exception:
                pass
            return {'ok': False, 'skipped': True, 'error': r.get('error') or '合成失败'}
        os.replace(tmp_out, dst)
        _write_showcase_meta(pid, {'tpl': tpl, 'texts': texts, 'crop': crop, 'source': mrel,
                                  'manual': False, 'ocr': pf.get('ocr') or {},
                                  'ai_error': pf.get('ai_error') or '',
                                  'generated_at': time.strftime('%Y-%m-%d %H:%M:%S')})
        return {'ok': True, 'skipped': False, 'file': rel, 'name': showcase_name(pid), 'texts': texts, 'crop': crop,
                'ai_error': pf.get('ai_error') or '', 'elapsed': round(time.time() - t0, 1)}
    except Exception as e:
        return {'ok': False, 'skipped': True, 'error': f'{type(e).__name__}: {e}'[:200]}


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['probe', 'frame', 'list'])
    ap.add_argument('--pid', default=None)
    ap.add_argument('--file', default='')
    ap.add_argument('--tpl', default='red')
    ap.add_argument('--texts', default='{}')
    a = ap.parse_args()
    if a.cmd == 'probe':
        print(json.dumps(probe(a.file), ensure_ascii=False))
    elif a.cmd == 'frame':
        fp, url = frame_png_path(a.pid or paths.active_id(), a.tpl, json.loads(a.texts))
        print(fp, url)
    else:
        print(json.dumps(list_edited(a.pid or paths.active_id()), ensure_ascii=False, indent=1))
