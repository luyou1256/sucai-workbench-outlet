# -*- coding: utf-8 -*-
"""图片水印：全局一套（settings.json 的 watermark 字段）+ 单商品覆盖（products/<pid>/data/watermark.json）。

- 主图：按风格预设位置/角度/配色（MAIN_PRESETS），自动烧录到 output/<style>/ordered/main_XX.png
- 详情图：单个(single) / 平铺(tile) / 九宫格(grid9)，位置(x,y 归一化) / 旋转(顺时针度数) / 大小 / 透明度 / 间距
- 文字水印或图片水印（products/watermark_img.png 或 products/<pid>/data/watermark.png）
- 实际烧录由 layout.apply_to_manifest 在生成 ordered 成品时调用 apply_file()
"""
import os, json, hashlib, math
import paths

IMG_NAME = 'watermark_img.png'          # 全局图片水印（products/ 下）
BASE_NAME = 'watermark_base.json'       # 商品级初始水印快照（首次出图时锁定全局设置，之后不随全局变动）
BASE_IMG_NAME = 'watermark_base.png'    # 商品级初始图片水印快照

DEFAULTS = {
    'enabled': 1,
    'use_image': 0,
    'text': '原创素材 · 盗图必究',
    'main_enabled': 1, 'main_size': 1.0, 'main_alpha': 0.55,
    'detail_enabled': 1, 'detail_mode': 'tile',
    'detail_x': 0.5, 'detail_y': 0.5, 'detail_rot': -28,
    'detail_size': 1.0, 'detail_opacity': 0.10, 'detail_gap': 2.2,
}

# 主图水印统一左上角（横排、离边框留安全距离，各模板左上角已预留干净区域避让）；
# tone=light 白字（深底模板）/ dark 深字（浅底模板）；size 为该套默认大小倍率，仍受 main_size 缩放
MAIN_PRESETS = {
    'business': {'pos': 'tl', 'rot': 0, 'tone': 'light', 'size': 0.95},
    'warm':     {'pos': 'tl', 'rot': 0, 'tone': 'dark',  'size': 0.95},
    'edu':      {'pos': 'tl', 'rot': 0, 'tone': 'dark',  'size': 0.95},
    'tool':     {'pos': 'tl', 'rot': 0, 'tone': 'light', 'size': 0.95},
    'red':      {'pos': 'tl', 'rot': 0, 'tone': 'light', 'size': 0.95},
    'fresh':    {'pos': 'tl', 'rot': 0, 'tone': 'dark',  'size': 0.95},
    'ink':      {'pos': 'tl', 'rot': 0, 'tone': 'dark',  'size': 0.95},
}
WATERMARK_VER = 'wm3-main-tl-20261231'   # 主图/详情摆放逻辑变更时递增，使旧烧录缓存失效自动重烧

_FONT_CACHE = {}


def _num(v, lo, hi, dflt):
    try:
        x = float(v)
        if x != x:  # NaN
            x = float(dflt)
    except Exception:
        x = float(dflt)
    return round(max(lo, min(hi, x)), 3)


def clean(d):
    out = dict(DEFAULTS)
    if isinstance(d, dict):
        for k in DEFAULTS:
            if k in d and d[k] is not None:
                out[k] = d[k]
    for k in ('enabled', 'use_image', 'main_enabled', 'detail_enabled'):
        try:
            out[k] = 1 if int(float(out[k])) else 0
        except Exception:
            out[k] = DEFAULTS[k]
    txt = str(out.get('text') or '').strip()[:24]
    out['text'] = txt or DEFAULTS['text']
    if out.get('detail_mode') not in ('single', 'tile', 'grid9'):
        out['detail_mode'] = DEFAULTS['detail_mode']
    out['main_size'] = _num(out.get('main_size'), 0.5, 2.5, DEFAULTS['main_size'])
    out['main_alpha'] = _num(out.get('main_alpha'), 0.05, 0.95, DEFAULTS['main_alpha'])
    out['detail_x'] = _num(out.get('detail_x'), 0.0, 1.0, DEFAULTS['detail_x'])
    out['detail_y'] = _num(out.get('detail_y'), 0.0, 1.0, DEFAULTS['detail_y'])
    out['detail_rot'] = _num(out.get('detail_rot'), -180.0, 180.0, DEFAULTS['detail_rot'])
    out['detail_size'] = _num(out.get('detail_size'), 0.4, 3.0, DEFAULTS['detail_size'])
    out['detail_opacity'] = _num(out.get('detail_opacity'), 0.03, 0.9, DEFAULTS['detail_opacity'])
    out['detail_gap'] = _num(out.get('detail_gap'), 1.0, 8.0, DEFAULTS['detail_gap'])
    return out


# --------------------------------------------------------------------------- #
#  配置读写：全局 / 单商品覆盖
# --------------------------------------------------------------------------- #
def override_path(pid):
    return paths.get(pid).data_path('watermark.json')


def has_override(pid):
    try:
        return os.path.exists(override_path(pid))
    except Exception:
        return False


def global_cfg():
    import config
    try:
        return clean((config.load_settings() or {}).get('watermark'))
    except Exception:
        return clean(None)


def base_path(pid):
    return paths.get(pid).data_path(BASE_NAME)


def base_img_path(pid):
    return paths.get(pid).data_path(BASE_IMG_NAME)


def has_base(pid):
    try:
        return os.path.exists(base_path(pid))
    except Exception:
        return False


def snapshot_base(pid, cfg=None):
    """锁定本商品的初始水印快照：取当前全局设置（含图片水印文件副本），之后全局改动不再影响本商品。"""
    import shutil
    gimg = os.path.join(paths.PRODUCTS, IMG_NAME)
    bimg = base_img_path(pid)
    if os.path.exists(gimg):
        os.makedirs(os.path.dirname(bimg), exist_ok=True)
        shutil.copyfile(gimg, bimg)
    c = clean(cfg if cfg is not None else global_cfg())
    fp = base_path(pid)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + '.tmp'
    json.dump(c, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    return c


def base_cfg(pid):
    """本商品锁定的初始水印（未锁定过的商品在首次取用时锁定当前全局设置）。"""
    if pid and has_base(pid):
        try:
            obj = json.load(open(base_path(pid), encoding='utf-8'))
            if isinstance(obj, dict):
                return clean(obj)
        except Exception:
            pass
    return snapshot_base(pid) if pid else global_cfg()


def effective(pid=None):
    """返回 (生效配置, 是否本商品覆盖)。优先级：本商品覆盖 > 本商品初始快照（全局设置只作新商品默认）。"""
    base = base_cfg(pid)
    if pid and has_override(pid):
        try:
            ov = json.load(open(override_path(pid), encoding='utf-8'))
            if isinstance(ov, dict):
                merged = dict(base)
                merged.update({k: v for k, v in ov.items() if k in DEFAULTS})
                return clean(merged), True
        except Exception:
            pass
    return base, False


def save_override(pid, cfg):
    base = base_cfg(pid)
    cur, _ = effective(pid)
    if cfg is None:
        cfg = cur
    merged = dict(base)
    if isinstance(cfg, dict):
        merged.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    merged = clean(merged)
    fp = override_path(pid)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + '.tmp'
    json.dump(merged, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    return merged


def reset_override(pid):
    fp = override_path(pid)
    try:
        if os.path.exists(fp):
            os.remove(fp)
    except Exception:
        pass
    return base_cfg(pid)


# --------------------------------------------------------------------------- #
#  图片水印文件
# --------------------------------------------------------------------------- #
def image_file(pid=None):
    """当前生效的图片水印文件路径：本商品自定义 > 本商品初始快照 > 全局（仅限未锁定的商品）。"""
    if pid:
        fp = paths.get(pid).data_path('watermark.png')
        if os.path.exists(fp):
            return fp
        bf = base_img_path(pid)
        if os.path.exists(bf):
            return bf
        if has_base(pid):
            return ''
    gp = os.path.join(paths.PRODUCTS, IMG_NAME)
    return gp if os.path.exists(gp) else ''


def save_image(pid, raw_bytes):
    """保存图片水印（png/jpg 任意 → 规范化为 PNG）。pid=None 写全局。"""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(raw_bytes))
    if im.mode != 'RGBA':
        im = im.convert('RGBA')
    if max(im.size) > 1200:
        im.thumbnail((1200, 1200), Image.LANCZOS)
    if pid:
        fp = paths.get(pid).data_path('watermark.png')
    else:
        os.makedirs(paths.PRODUCTS, exist_ok=True)
        fp = os.path.join(paths.PRODUCTS, IMG_NAME)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    im.save(fp, 'PNG')
    return fp


def signature(cfg, pid=None):
    """水印渲染签名：配置 + 图片水印文件变化都会变。"""
    blob = json.dumps(clean(cfg), ensure_ascii=False, sort_keys=True)
    im = image_file(pid) if cfg.get('use_image') else ''
    st = ''
    if im:
        try:
            st = '%s|%d|%d' % (os.path.basename(im), int(os.path.getmtime(im)), os.path.getsize(im))
        except Exception:
            st = im
    return hashlib.sha1((WATERMARK_VER + '|' + blob + '|' + st).encode('utf-8')).hexdigest()[:16]


# --------------------------------------------------------------------------- #
#  绘制
# --------------------------------------------------------------------------- #
def _font(px):
    px = int(max(8, round(px)))
    if px in _FONT_CACHE:
        return _FONT_CACHE[px]
    from PIL import ImageFont
    wdir = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
    fp = ''
    for fn in ('msyhbd.ttc', 'msyh.ttc', 'simhei.ttf', 'simsun.ttc', 'arialbd.ttf'):
        p = os.path.join(wdir, fn)
        if os.path.exists(p):
            fp = p
            break
    try:
        f = ImageFont.truetype(fp, px) if fp else ImageFont.load_default()
    except Exception:
        f = ImageFont.load_default()
    _FONT_CACHE[px] = f
    return f


def _text_stamp(text, fs, tone):
    from PIL import Image, ImageDraw
    fs = int(max(10, round(fs)))
    font = _font(fs)
    sw = max(1, int(round(fs * (0.05 if tone == 'dark' else 0.05))))
    fill = (28, 31, 36, 255) if tone == 'dark' else (255, 255, 255, 255)
    stroke = (255, 255, 255, 255) if tone == 'dark' else (0, 0, 0, 255)
    pad = sw + max(2, int(fs * 0.08))
    tmp = Image.new('RGBA', (10, 10))
    d = ImageDraw.Draw(tmp)
    bb = d.textbbox((0, 0), text, font=font, stroke_width=sw)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    img = Image.new('RGBA', (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((pad - bb[0], pad - bb[1]), text, font=font, fill=fill, stroke_width=sw, stroke_fill=stroke)
    return img


def _image_stamp(fp, target_w):
    from PIL import Image
    im = Image.open(fp).convert('RGBA')
    target_w = int(max(20, round(target_w)))
    h = max(1, int(round(im.height * target_w / max(1, im.width))))
    return im.resize((target_w, h), Image.LANCZOS)


def _scale_alpha(img, opacity):
    from PIL import Image
    r, g, b, a = img.split()
    a = a.point(lambda v: int(v * opacity))
    return Image.merge('RGBA', (r, g, b, a))


def _comp(base, stamp, x, y):
    x = int(round(x)); y = int(round(y))
    sx = max(0, -x); sy = max(0, -y)
    dx = max(0, x); dy = max(0, y)
    w = min(stamp.width - sx, base.width - dx)
    h = min(stamp.height - sy, base.height - dy)
    if w <= 0 or h <= 0:
        return
    if sx or sy or w < stamp.width or h < stamp.height:
        stamp = stamp.crop((sx, sy, sx + w, sy + h))
    base.alpha_composite(stamp, (dx, dy))


def _rot(stamp, deg):
    """deg 为顺时针度数（与 CSS 一致）；PIL rotate 是逆时针，所以取负。"""
    if abs(deg) < 0.01:
        return stamp
    from PIL import Image
    return stamp.rotate(-deg, resample=Image.BICUBIC, expand=True)


def _overlay_main(base, sid, cfg, pid):
    W, H = base.size
    pre = MAIN_PRESETS.get(sid) or MAIN_PRESETS['warm']
    tone = pre.get('tone', 'light')
    size = cfg['main_size'] * pre.get('size', 1.0)
    fp = image_file(pid) if cfg.get('use_image') else ''
    if fp:
        stamp = _image_stamp(fp, W * 0.15 * size)
    else:
        stamp = _text_stamp(cfg['text'], W * 0.030 * size, tone)
    stamp = _scale_alpha(stamp, cfg['main_alpha'])
    rot = pre.get('rot', 0)
    if rot:
        stamp = _rot(stamp, rot)
    # 统一左上角：stamp 左上角距边约 4.0%/4.2%（business 内框线在 3%，水印落在框内不压线，视觉边距约 4.5%）
    _comp(base, stamp, W * 0.040, H * 0.042)


def detail_centers(W, H, bw, bh, cfg):
    """计算水印中心点列表 (cx, cy)：bw/bh 为旋转后的包围盒宽高。
    三种摆放都保证整个水印完整落在画布内（带安全边距），靠近边框的不再被裁掉一部分。
    前端实时预览使用同一套公式，所见即所得。
    """
    mode = cfg.get('detail_mode', 'tile')
    m = max(8.0, min(W, H) * 0.01)
    if mode == 'single':
        cx, cy = float(cfg.get('detail_x', 0.5)) * W, float(cfg.get('detail_y', 0.5)) * H
        x0, x1 = bw / 2 + m, W - bw / 2 - m
        y0, y1 = bh / 2 + m, H - bh / 2 - m
        cx = (x0 + x1) / 2 if x0 > x1 else min(max(cx, x0), x1)
        cy = (y0 + y1) / 2 if y0 > y1 else min(max(cy, y0), y1)
        return [(cx, cy)]
    if mode == 'grid9':
        mx = min(0.5, max(0.14, (bw / 2 + m) / W))
        my = min(0.5, max(0.11, (bh / 2 + m) / H))
        return [(fx * W, fy * H) for fy in (my, 0.5, 1 - my) for fx in (mx, 0.5, 1 - mx)]
    # tile 平铺：错位排列，只绘制能完整放进画布的位置，间距由 detail_gap 控制
    gap = float(cfg.get('detail_gap', 2.2))
    gx = max(bw + 30.0, bw * gap)
    gy = max(bh + 20.0, bh * gap)
    out = []
    row = 0
    y = m
    guard = 0
    while y + bh <= H - m + 0.5 and guard < 2000:
        off = (gx / 2.0) if (row % 2) else 0.0
        x = m + off
        while x + bw <= W - m + 0.5:
            out.append((x + bw / 2, y + bh / 2))
            x += gx
        y += gy
        row += 1
        guard += 1
    return out


def _overlay_detail(base, cfg, pid):
    W, H = base.size
    size = cfg['detail_size']
    fp = image_file(pid) if cfg.get('use_image') else ''
    if fp:
        stamp = _image_stamp(fp, W * 0.16 * size)
    else:
        stamp = _text_stamp(cfg['text'], W * 0.034 * size, 'light')
    stamp = _scale_alpha(stamp, cfg['detail_opacity'])
    stamp = _rot(stamp, cfg['detail_rot'])
    sw, sh = stamp.size
    for cx, cy in detail_centers(W, H, sw, sh, cfg):
        _comp(base, stamp, cx - sw / 2, cy - sh / 2)


def apply_file(dest, group, sid, cfg, pid=None):
    """对单张 ordered 成品 PNG 烧录水印（原地覆盖）。cfg 为生效配置。"""
    cfg = clean(cfg)
    if not cfg.get('enabled'):
        return False
    if group == 'main' and not cfg.get('main_enabled'):
        return False
    if group != 'main' and not cfg.get('detail_enabled'):
        return False
    if cfg.get('use_image') and not image_file(pid):
        return False
    from PIL import Image
    im = Image.open(dest)
    if im.mode != 'RGBA':
        im = im.convert('RGBA')
    if group == 'main':
        _overlay_main(im, sid, cfg, pid)
    else:
        _overlay_detail(im, cfg, pid)
    out = im.convert('RGB')
    tmp = dest + '.wmtmp'
    out.save(tmp, 'PNG', compress_level=6)
    os.replace(tmp, dest)
    return True
