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
    cands += [os.path.join(ROOT, 'runtime', 'ffmpeg', 'ffmpeg.exe'),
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
#  主图模板帧（1080x1080 透明窗口 PNG）
# --------------------------------------------------------------------------- #
def _esc(s):
    return html.escape(str(s if s is not None else ''))


def _fmt(tpl_str, d):
    """安全替换 %(key)s 占位符：不解析其它字面 %，并把 %% 还原为 %。"""
    s = re.sub(r'%\((\w+)\)s', lambda m: str(d[m.group(1)]), tpl_str)
    return s.replace('%%', '%')


def _fit_fs(text, base, maxw, minfs=44):
    """按字数粗略缩字号，避免大字超宽。"""
    n = max(1, len(str(text or '')))
    fs = int(min(base, maxw / (n * 1.02)))
    return max(minfs, fs)


TEMPLATES = [
    {'id': 'red', 'name': '红金舞台', 'bg': '#8f0d08', 'win': {'x': 250, 'y': 318, 'w': 580, 'h': 580},
     'fields': [{'key': 'title', 'label': '主标题（大字）', 'max': 8, 'def': 'core'},
                {'key': 'subtitle', 'label': '副标题', 'max': 16, 'def': 'subtitle'},
                {'key': 'tag', 'label': '左上角标', 'max': 10, 'def': 'ver'},
                {'key': 'foot', 'label': '底部横条', 'max': 22, 'def': 'foot'}]},
    {'id': 'warm', 'name': '暖橙种草', 'bg': '#fff3e2', 'win': {'x': 200, 'y': 176, 'w': 680, 'h': 664},
     'fields': [{'key': 'title', 'label': '主标题（大字）', 'max': 8, 'def': 'core'},
                {'key': 'subtitle', 'label': '副标题', 'max': 16, 'def': 'subtitle'},
                {'key': 'tag', 'label': '左上角标', 'max': 10, 'def': 'ver'},
                {'key': 'foot', 'label': '底部横条', 'max': 22, 'def': 'foot'}]},
    {'id': 'green', 'name': '清新绿', 'bg': '#eaf9f0', 'win': {'x': 230, 'y': 268, 'w': 620, 'h': 620},
     'fields': [{'key': 'title', 'label': '主标题（大字）', 'max': 8, 'def': 'core'},
                {'key': 'subtitle', 'label': '副标题', 'max': 16, 'def': 'subtitle'},
                {'key': 'tag', 'label': '左上角标', 'max': 10, 'def': 'ver'},
                {'key': 'foot', 'label': '底部横条', 'max': 22, 'def': 'foot'}]},
    {'id': 'navy', 'name': '深蓝商务', 'bg': '#0f2440', 'win': {'x': 260, 'y': 330, 'w': 560, 'h': 560},
     'fields': [{'key': 'title', 'label': '主标题（大字）', 'max': 8, 'def': 'core'},
                {'key': 'subtitle', 'label': '副标题', 'max': 16, 'def': 'subtitle'},
                {'key': 'tag', 'label': '左上角标', 'max': 10, 'def': 'ver'},
                {'key': 'foot', 'label': '底部横条', 'max': 22, 'def': 'foot'}]},
]
TPL_MAP = {t['id']: t for t in TEMPLATES}


def template_meta(pid=None):
    """模板 + 字段默认值（按商品 content.json 填充，供编辑器预填；AI 已填充，人工可改）。"""
    P = paths.get(pid)
    try:
        c = json.load(open(P.data_path('content.json'), encoding='utf-8'))
    except Exception:
        c = {}
    import tpl as tpl_mod
    d = tpl_mod.dyn(c)
    defaults = {
        'core': d.get('core') or '',
        'subtitle': d.get('sub') or (c.get('subtitle') or ''),
        'ver': f"{d.get('ver') or ''}版本 · 高清素材" if d.get('ver') else '高清素材',
        'foot': '拍下自动发网盘 · 24小时发货',
    }
    out = []
    for t in TEMPLATES:
        out.append({'id': t['id'], 'name': t['name'], 'bg': t['bg'], 'win': t['win'],
                    'fields': [{'key': f['key'], 'label': f['label'], 'max': f['max'],
                                'value': defaults.get(f['def'], '')} for f in t['fields']]})
    return out


def _frame_html(tid, tx):
    """生成模板帧 HTML：1080x1080，窗口区域挖空为透明（背景用上下左右四块拼出）。"""
    t = TPL_MAP.get(tid) or TPL_MAP['red']
    w = t['win']
    x, y, ww, wh = w['x'], w['y'], w['w'], w['h']
    title = tx.get('title') or ''
    sub = tx.get('subtitle') or ''
    tag = tx.get('tag') or ''
    foot = tx.get('foot') or ''
    E = _esc
    if tid == 'red':
        fs = _fit_fs(title, 98, 900)
        css = """
html,body{margin:0;width:1080px;height:1080px;background:transparent;font-family:"Microsoft YaHei","PingFang SC",sans-serif;overflow:hidden}
.vt-bg{position:absolute;background:#a3130d}
.vt-bg.t{left:0;top:0;width:1080px;height:%(y)spx}.vt-bg.b{left:0;top:%(yb)spx;width:1080px;height:%(bh)spx}
.vt-bg.l{left:0;top:%(y)spx;width:%(x)spx;height:%(wh)spx}.vt-bg.r{left:%(xr)spx;top:%(y)spx;width:%(rw)spx;height:%(wh)spx}
.vt-glow{position:absolute;left:0;top:0;width:1080px;height:310px;background:radial-gradient(ellipse at 50%% 20%%,rgba(255,214,120,.35),transparent 70%%)}
.vt-frame{position:absolute;left:%(fx)spx;top:%(fy)spx;width:%(fw)spx;height:%(fh)spx;box-sizing:border-box;border:7px solid #f6c453;border-radius:26px;box-shadow:0 0 0 3px #8f0d08,0 0 0 5px rgba(246,196,83,.55),0 18px 44px rgba(0,0,0,.35)}
.vt-tag{position:absolute;left:64px;top:74px;background:#f6c453;color:#7c0a07;font-weight:900;font-size:36px;padding:10px 26px;border-radius:999px;letter-spacing:3px}
.vt-year{position:absolute;right:64px;top:86px;color:rgba(255,236,190,.9);font-weight:800;font-size:40px;letter-spacing:6px}
.vt-title{position:absolute;left:0;top:128px;width:1080px;text-align:center;color:#ffe08a;font-weight:900;font-size:%(fs)spx;letter-spacing:8px;text-shadow:0 5px 0 rgba(90,7,4,.55)}
.vt-sub{position:absolute;left:0;top:250px;width:1080px;text-align:center;color:#fff3d6;font-weight:700;font-size:40px;letter-spacing:5px}
.vt-footbar{position:absolute;left:0;top:934px;width:1080px;height:146px;background:linear-gradient(180deg,#ffd978,#f2b33d);display:flex;align-items:center;justify-content:center;color:#6f0b06;font-weight:900;font-size:44px;letter-spacing:4px}
.vt-dot{display:inline-block;width:16px;height:16px;border-radius:50%%;background:#8f0d08;margin:0 26px}
"""
        css = _fmt(css, {'y': y, 'yb': y + wh, 'bh': CANVAS - y - wh, 'x': x, 'xr': x + ww, 'rw': CANVAS - x - ww, 'wh': wh,
                         'fx': x - 10, 'fy': y - 10, 'fw': ww + 20, 'fh': wh + 20, 'fs': fs})
        body = """
<div class="vt-bg t"></div><div class="vt-bg b"></div><div class="vt-bg l"></div><div class="vt-bg r"></div>
<div class="vt-glow"></div>
<div class="vt-tag">%(tag)s</div><div class="vt-year">2026</div>
<div class="vt-title">%(title)s</div><div class="vt-sub">%(sub)s</div>
<div class="vt-frame"></div>
<div class="vt-footbar"><span class="vt-dot"></span>%(foot)s<span class="vt-dot"></span></div>
"""
        body = _fmt(body, {'tag': E(tag), 'title': E(title), 'sub': E(sub), 'foot': E(foot)})
    elif tid == 'warm':
        fs = _fit_fs(title, 104, 920)
        css = """
html,body{margin:0;width:1080px;height:1080px;background:transparent;font-family:"Microsoft YaHei","PingFang SC",sans-serif;overflow:hidden}
.vt-bgc{position:absolute;background:#fff3e2}
.vt-bgc.t{left:0;top:0;width:1080px;height:%(y)spx;background:linear-gradient(180deg,#ffb24a 0%%,#ff9838 60%%,#ffe2bd 100%%)}
.vt-bgc.b{left:0;top:%(yb)spx;width:1080px;height:%(bh)spx;background:#fff3e2}
.vt-bgc.l{left:0;top:%(y)spx;width:%(x)spx;height:%(wh)spx;background:#fff3e2}.vt-bgc.r{left:%(xr)spx;top:%(y)spx;width:%(rw)spx;height:%(wh)spx;background:#fff3e2}
.vt-winring{position:absolute;left:%(fx)spx;top:%(fy)spx;width:%(fw)spx;height:%(fh)spx;box-sizing:border-box;border:14px solid #fff;border-radius:40px;box-shadow:0 22px 50px rgba(150,82,20,.34)}
.vt-tag{position:absolute;left:70px;top:66px;background:#7a2e0c;color:#ffe2a8;font-weight:900;font-size:38px;padding:12px 30px;border-radius:999px;letter-spacing:2px}
.vt-year{position:absolute;right:70px;top:70px;color:#fff;font-weight:900;font-size:52px;letter-spacing:6px;text-shadow:0 3px 0 rgba(150,60,10,.35)}
.vt-titlewrap{position:absolute;left:0;top:864px;width:1080px;text-align:center}
.vt-title{display:inline-block;color:#2b1c14;font-weight:900;font-size:%(fs)spx;letter-spacing:4px;line-height:1.1;background:linear-gradient(transparent 66%%,#ffd23f 66%%)}
.vt-sub{position:absolute;left:0;top:992px;width:1080px;text-align:center;color:#7a4a2a;font-weight:700;font-size:36px;letter-spacing:3px;line-height:1.2}
.vt-foot{position:absolute;left:0;top:1044px;width:1080px;text-align:center;color:#b08260;font-weight:700;font-size:24px;letter-spacing:2px;line-height:1.2}
"""
        css = _fmt(css, {'y': y, 'yb': y + wh, 'bh': CANVAS - y - wh, 'x': x, 'xr': x + ww, 'rw': CANVAS - x - ww, 'wh': wh,
                         'fx': x - 14, 'fy': y - 14, 'fw': ww + 28, 'fh': wh + 28, 'fs': fs})
        body = """
<div class="vt-bgc t"></div><div class="vt-bgc b"></div><div class="vt-bgc l"></div><div class="vt-bgc r"></div>
<div class="vt-tag">%(tag)s</div><div class="vt-year">2026</div>
<div class="vt-winring"></div>
<div class="vt-titlewrap"><div class="vt-title">%(title)s</div></div>
<div class="vt-sub">%(sub)s</div><div class="vt-foot">%(foot)s</div>
"""
        body = _fmt(body, {'tag': E(tag), 'title': E(title), 'sub': E(sub), 'foot': E(foot)})
    elif tid == 'green':
        fs = _fit_fs(title, 104, 900)
        css = """
html,body{margin:0;width:1080px;height:1080px;background:transparent;font-family:"Microsoft YaHei","PingFang SC",sans-serif;overflow:hidden}
.vt-bgc{position:absolute;background:#eaf9f0}
.vt-bgc.t{left:0;top:0;width:1080px;height:%(y)spx;background:linear-gradient(180deg,#d9f6e6 0%%,#eaf9f0 100%%)}
.vt-bgc.b{left:0;top:%(yb)spx;width:1080px;height:%(bh)spx;background:#eaf9f0}
.vt-bgc.l{left:0;top:%(y)spx;width:%(x)spx;height:%(wh)spx;background:#eaf9f0}.vt-bgc.r{left:%(xr)spx;top:%(y)spx;width:%(rw)spx;height:%(wh)spx;background:#eaf9f0}
.vt-leaf1{position:absolute;right:60px;top:42px;width:120px;height:120px;border-radius:60px 60px 60px 8px;background:linear-gradient(135deg,#7fe0a8,#2fa86b);transform:rotate(-18deg);opacity:.9}
.vt-leaf2{position:absolute;right:170px;top:120px;width:66px;height:66px;border-radius:33px 33px 33px 6px;background:#b8f0cf;transform:rotate(24deg)}
.vt-winring{position:absolute;left:%(fx)spx;top:%(fy)spx;width:%(fw)spx;height:%(fh)spx;box-sizing:border-box;border:10px solid #2fa86b;border-radius:44px;box-shadow:0 18px 40px rgba(22,120,78,.22)}
.vt-tag{position:absolute;left:70px;top:74px;display:inline-block;background:#1f8f5c;color:#fff;font-weight:900;font-size:36px;padding:10px 26px;border-radius:16px;letter-spacing:2px}
.vt-title{position:absolute;left:70px;top:140px;color:#145c3b;font-weight:900;font-size:%(fs)spx;letter-spacing:4px}
.vt-subline{position:absolute;left:70px;top:248px;height:12px;width:140px;border-radius:6px;background:#ffc53d}
.vt-sub{position:absolute;left:0;top:928px;width:1080px;text-align:center;color:#1c6a47;font-weight:800;font-size:42px;letter-spacing:2px;line-height:1.2}
.vt-foot{position:absolute;left:0;top:1008px;width:1080px;text-align:center;color:#fff;font-weight:800;font-size:34px;letter-spacing:2px;line-height:1.2}
.vt-footbar{position:absolute;left:150px;top:1002px;width:780px;height:62px;border-radius:999px;background:linear-gradient(90deg,#2fa86b,#56c98d)}
"""
        css = _fmt(css, {'y': y, 'yb': y + wh, 'bh': CANVAS - y - wh, 'x': x, 'xr': x + ww, 'rw': CANVAS - x - ww, 'wh': wh,
                         'fx': x - 10, 'fy': y - 10, 'fw': ww + 20, 'fh': wh + 20, 'fs': fs})
        body = """
<div class="vt-bgc t"></div><div class="vt-bgc b"></div><div class="vt-bgc l"></div><div class="vt-bgc r"></div>
<div class="vt-leaf1"></div><div class="vt-leaf2"></div>
<div class="vt-tag">%(tag)s</div>
<div class="vt-title">%(title)s</div><div class="vt-subline"></div>
<div class="vt-winring"></div>
<div class="vt-footbar"></div>
<div class="vt-sub">%(sub)s</div><div class="vt-foot">%(foot)s</div>
"""
        body = _fmt(body, {'tag': E(tag), 'title': E(title), 'sub': E(sub), 'foot': E(foot)})
    else:  # navy
        fs = _fit_fs(title, 96, 880)
        css = """
html,body{margin:0;width:1080px;height:1080px;background:transparent;font-family:"Microsoft YaHei","PingFang SC",sans-serif;overflow:hidden}
.vt-bgc{position:absolute;background:#0f2440}
.vt-bgc.t{left:0;top:0;width:1080px;height:%(y)spx;background:linear-gradient(160deg,#17365c 0%%,#0f2440 60%%,#0f2440 100%%)}
.vt-bgc.b{left:0;top:%(yb)spx;width:1080px;height:%(bh)spx;background:#0f2440}
.vt-bgc.l{left:0;top:%(y)spx;width:%(x)spx;height:%(wh)spx;background:#0f2440}.vt-bgc.r{left:%(xr)spx;top:%(y)spx;width:%(rw)spx;height:%(wh)spx;background:#0f2440}
.vt-frame{position:absolute;left:%(fx)spx;top:%(fy)spx;width:%(fw)spx;height:%(fh)spx;box-sizing:border-box;border:5px solid #e7b44c;border-radius:10px;box-shadow:0 0 0 1px rgba(231,180,76,.4),0 0 40px rgba(231,180,76,.18)}
.vt-tag{position:absolute;left:70px;top:70px;border:2px solid #e7b44c;color:#f3cd76;font-weight:800;font-size:34px;padding:8px 24px;border-radius:8px;letter-spacing:3px}
.vt-year{position:absolute;right:70px;top:76px;color:#9fb6d6;font-weight:800;font-size:38px;letter-spacing:6px}
.vt-title{position:absolute;left:0;top:128px;width:1080px;text-align:center;color:#f3cd76;font-weight:900;font-size:%(fs)spx;letter-spacing:10px;text-shadow:0 4px 16px rgba(0,0,0,.45)}
.vt-sub{position:absolute;left:0;top:252px;width:1080px;text-align:center;color:#dbe7f7;font-weight:700;font-size:38px;letter-spacing:4px}
.vt-footbar{position:absolute;left:0;top:940px;width:1080px;height:140px;background:linear-gradient(180deg,#e7b44c,#c9963a);display:flex;align-items:center;justify-content:center;color:#0f2440;font-weight:900;font-size:42px;letter-spacing:4px}
"""
        css = _fmt(css, {'y': y, 'yb': y + wh, 'bh': CANVAS - y - wh, 'x': x, 'xr': x + ww, 'rw': CANVAS - x - ww, 'wh': wh,
                         'fx': x - 10, 'fy': y - 10, 'fw': ww + 20, 'fh': wh + 20, 'fs': fs})
        body = """
<div class="vt-bgc t"></div><div class="vt-bgc b"></div><div class="vt-bgc l"></div><div class="vt-bgc r"></div>
<div class="vt-tag">%(tag)s</div><div class="vt-year">2026</div>
<div class="vt-title">%(title)s</div><div class="vt-sub">%(sub)s</div>
<div class="vt-frame"></div>
<div class="vt-footbar">%(foot)s</div>
"""
        body = _fmt(body, {'tag': E(tag), 'title': E(title), 'sub': E(sub), 'foot': E(foot)})
    return '<!DOCTYPE html><html><head><meta charset="utf-8"><style>%s</style></head><body>%s</body></html>' % (css, body)


def frame_png_path(pid, tid, tx):
    """把模板帧渲染成透明背景 PNG（带缓存），返回 (绝对路径, 相对工作台的 URL)。"""
    P = paths.get(pid)
    tid = tid if tid in TPL_MAP else 'red'
    tx = {k: str(v or '') for k, v in (tx or {}).items() if k in ('title', 'subtitle', 'tag', 'foot')}
    doc = _frame_html(tid, tx)
    h = hashlib.sha1(doc.encode('utf-8')).hexdigest()[:16]
    cdir = P.data_path('video_tpl_cache')
    os.makedirs(cdir, exist_ok=True)
    fp = os.path.join(cdir, f'{tid}_{h}.png')
    if not (os.path.exists(fp) and os.path.getsize(fp) > 1000):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome', headless=True)
            pg = b.new_page(viewport={'width': CANVAS, 'height': CANVAS}, device_scale_factor=1)
            pg.set_content(doc, wait_until='load')
            pg.evaluate('document.fonts.ready')
            time.sleep(0.2)
            pg.screenshot(path=fp, omit_background=True, clip={'x': 0, 'y': 0, 'width': CANVAS, 'height': CANVAS})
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


def render_video(pid, rel_file, mode='generic', tpl='red', texts=None, ops=None, trim=None, max_sec=None):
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
        tp = TPL_MAP[tid]
        fp, _url = frame_png_path(pid, tid, texts or {})
        w = tp['win']
        W, H, X, Y = w['w'], w['h'], w['x'], w['y']
        fc = (
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"pad={CANVAS}:{CANVAS}:{X}:{Y}:color={tp['bg']},setsar=1[vid];"
            f"[vid][1:v]overlay=0:0:format=auto:eof_action=repeat,format=yuv420p[out]"
        )
        out_rel = f'assets/videos/edited/{stem}__tpl_{tid}{"__preview" if max_sec else ""}.mp4'
        out_abs = os.path.join(P.root, out_rel.replace('/', os.sep))
        cmd = [exe, '-y', '-hide_banner', '-loglevel', 'error'] + inp + ['-i', fp,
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
