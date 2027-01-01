# -*- coding: utf-8 -*-
"""原图手动编辑：去水印（智能修补 / 马赛克 / 模糊）+ 还原。

只改 products/<pid>/assets/origin/<name> 原图本身；首次修改前把原图备份到
assets/origin/_orig/<name>，之后可随时还原。不做自动去水印（用谁涂谁修）。
"""
import os, re, shutil, time

import numpy as np
import cv2

import paths

EXTS = ('.jpg', '.jpeg', '.png', '.webp')
MODES = ('inpaint', 'mosaic', 'blur')


def _clean_name(name):
    n = os.path.basename(str(name or '').strip())
    if not re.fullmatch(r'[A-Za-z0-9_.\-]+', n) or os.path.splitext(n)[1].lower() not in EXTS:
        raise ValueError('文件名不合法')
    return n


def _locate(pid, name):
    n = _clean_name(name)
    P = paths.get(pid)
    src = os.path.join(P.origin, n)
    if not os.path.exists(src):
        raise FileNotFoundError(f'原图不存在：{n}')
    bak_dir = os.path.join(P.origin, '_orig')
    bak = os.path.join(bak_dir, n)
    return P, n, src, bak_dir, bak


def _read_img(fp):
    buf = np.fromfile(fp, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError('图片读取失败')
    return img


def _write_img(fp, img, ext):
    ext = ext.lower()
    if ext in ('.jpg', '.jpeg'):
        ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    elif ext == '.png':
        ok, enc = cv2.imencode('.png', img, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    else:
        ok, enc = cv2.imencode('.webp', img, [cv2.IMWRITE_WEBP_QUALITY, 95])
    if not ok:
        raise RuntimeError('图片编码失败')
    enc.tofile(fp)


def edited_map(pid):
    """{原图文件名: 是否被手动改过}"""
    P = paths.get(pid)
    out = {}
    bak_dir = os.path.join(P.origin, '_orig')
    if not os.path.isdir(P.origin):
        return out
    for f in os.listdir(P.origin):
        fp = os.path.join(P.origin, f)
        if os.path.isfile(fp) and os.path.splitext(f)[1].lower() in EXTS:
            out[f] = os.path.exists(os.path.join(bak_dir, f))
    return out


def _num(v, lo, hi):
    try:
        x = int(round(float(v)))
    except Exception:
        return lo
    return max(lo, min(hi, x))


def _build_mask(shape, ops):
    h, w = shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    for op in (ops or [])[:200]:
        if not isinstance(op, dict):
            continue
        t = op.get('t')
        if t == 'rect':
            x = _num(op.get('x', 0), 0, w - 1)
            y = _num(op.get('y', 0), 0, h - 1)
            ww = _num(op.get('w', 0), 0, w - x)
            hh = _num(op.get('h', 0), 0, h - y)
            if ww < 1 or hh < 1:
                continue
            cv2.rectangle(mask, (x, y), (x + ww - 1, y + hh - 1), 255, -1)
        elif t == 'brush':
            r = _num(op.get('r', 10), 1, 500)
            for pt in (op.get('pts') or [])[:8000]:
                try:
                    px = _num(pt[0], 0, w - 1)
                    py = _num(pt[1], 0, h - 1)
                except Exception:
                    continue
                cv2.circle(mask, (px, py), r, 255, -1)
    return mask


def apply_edit(pid, name, mode, ops):
    mode = str(mode or 'inpaint')
    if mode not in MODES:
        return {'ok': False, 'error': f'未知处理模式：{mode}'}
    try:
        P, n, src, bak_dir, bak = _locate(pid, name)
    except (ValueError, FileNotFoundError) as e:
        return {'ok': False, 'error': str(e)}
    try:
        img = _read_img(src)
    except Exception as e:
        return {'ok': False, 'error': str(e)}
    h, w = img.shape[:2]
    mask = _build_mask(img.shape, ops)
    if cv2.countNonZero(mask) == 0:
        return {'ok': False, 'error': '请先框选或涂抹要去掉的水印区域'}
    if mode == 'inpaint':
        rad = 3 if max(h, w) <= 2000 else 5
        out = cv2.inpaint(img, mask, rad, cv2.INPAINT_TELEA)
    elif mode == 'blur':
        k = _num(max(h, w) * 0.012, 9, 101) | 1
        blur = cv2.GaussianBlur(img, (k, k), 0)
        out = np.where(mask[..., None] > 0, blur, img)
    else:  # mosaic
        block = max(8, int(min(h, w) / 46))
        sw, sh = max(1, w // block), max(1, h // block)
        small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
        pix = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
        out = np.where(mask[..., None] > 0, pix, img)
    # 首次改图前备份原图
    if not os.path.exists(bak):
        os.makedirs(bak_dir, exist_ok=True)
        shutil.copy2(src, bak)
    ext = os.path.splitext(n)[1]
    tmp = os.path.join(P.origin, f'.tmp_edit_{os.getpid()}_{int(time.time() * 1000)}{ext}')
    try:
        _write_img(tmp, out, ext)
        os.replace(tmp, src)
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return {'ok': False, 'error': f'写入失败：{e}'}
    return {'ok': True, 'name': n, 'mode': mode, 'width': w, 'height': h,
            'mask_px': int(cv2.countNonZero(mask)), 'version': int(os.path.getmtime(src) * 1000)}


def restore(pid, name):
    try:
        P, n, src, bak_dir, bak = _locate(pid, name)
    except (ValueError, FileNotFoundError) as e:
        return {'ok': False, 'error': str(e)}
    if not os.path.exists(bak):
        return {'ok': False, 'error': '这张图还没有修改过，无需还原'}
    try:
        shutil.copy2(bak, src)
        # 备份挪到 _orig/_restored_ 前缀，避免下次改图误判可还原
        hist = os.path.join(bak_dir, '_restored_' + n)
        try:
            os.replace(bak, hist)
        except Exception:
            pass
    except Exception as e:
        return {'ok': False, 'error': f'还原失败：{e}'}
    return {'ok': True, 'name': n, 'version': int(os.path.getmtime(src) * 1000)}
