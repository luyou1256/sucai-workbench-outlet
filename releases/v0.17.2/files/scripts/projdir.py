# -*- coding: utf-8 -*-
"""项目目录归档（可选）：在设置里指定一个「总文件夹」后，采集/制作等执行完成时
自动把资料按采集日期归档进去：

  <项目目录>/
    2026-12-30/
      采集资料/<商品id>/origin/...  videos/...  cap_*.json
      制作产物/<商品id>/output/...  workbench.html
    2026-12-31/
      ...

- 日期与「清理」页分组一致：product.json 的 collected_at，缺省 meta.created_at，再缺省目录创建时间。
- 只增不删（清理页清理本地文件不会删除这里的归档副本）；同大小同 mtime 的文件跳过，增量复制。
- output/_stale 不归档；workbench.html 一并归档（页面里的图片都走相对 output/）。
"""
import os
import sys
import json
import time
import shutil
import subprocess

import paths

SKIP_DIRS = {'_stale', '__pycache__'}


def _norm(p):
    s = str(p or '').strip().strip('"').strip("'")
    return os.path.abspath(os.path.expanduser(s)) if s else ''


def project_dir():
    """当前设置的项目目录（绝对路径）；未设置返回 ''。"""
    try:
        import config
        return _norm(config.load_settings().get('project_dir') or '')
    except Exception:
        return ''


def date_of(pid):
    """商品所属日期（采集日期），与清理页分组规则一致。"""
    P = paths.get(pid)
    for fp, key in ((P.data_path('product.json'), 'collected_at'),
                    (os.path.join(P.root, 'meta.json'), 'created_at')):
        try:
            v = (json.load(open(fp, encoding='utf-8')) or {}).get(key)
            if v and str(v)[:10].count('-') == 2:
                return str(v)[:10]
        except Exception:
            pass
    try:
        return time.strftime('%Y-%m-%d', time.localtime(os.path.getctime(P.root)))
    except Exception:
        return time.strftime('%Y-%m-%d')


def _copy_file(src, dst):
    """增量复制单个文件；返回 (是否复制, 字节数)。"""
    try:
        ss = os.stat(src)
    except OSError:
        return 0, 0
    try:
        if os.path.exists(dst):
            ds = os.stat(dst)
            if ds.st_size == ss.st_size and abs(ds.st_mtime - ss.st_mtime) < 1.5:
                return 0, 0
    except OSError:
        pass
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.part'
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        return 1, ss.st_size
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        raise


def _mirror_dir(src_dir, dst_dir):
    copied = total = 0
    if not os.path.isdir(src_dir):
        return 0, 0
    for r, dirs, fs in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel = os.path.relpath(r, src_dir)
        for f in fs:
            s = os.path.join(r, f)
            d = os.path.join(dst_dir, f) if rel == '.' else os.path.join(dst_dir, rel, f)
            c, b = _copy_file(s, d)
            copied += c
            total += b
    return copied, total


def sync(pid, kinds=('collected', 'outputs')):
    """把某商品的采集资料 / 制作产物增量归档到项目目录。
    返回 {ok, skipped?, dir, date, copied, bytes, collected_dir, outputs_dir}。"""
    root = project_dir()
    if not root:
        return {'ok': True, 'skipped': True, 'reason': '未设置项目目录'}
    P = paths.get(pid)
    if not os.path.isdir(P.root):
        return {'ok': False, 'error': f'商品 {pid} 不存在'}
    day = date_of(pid)
    base = os.path.join(root, day)
    out = {'ok': True, 'dir': base, 'date': day, 'copied': 0, 'bytes': 0}
    try:
        os.makedirs(base, exist_ok=True)
        if 'collected' in kinds:
            dst = os.path.join(base, '采集资料', pid)
            touched = False
            for sub in ('origin', 'videos'):
                s = os.path.join(P.assets, sub)
                if os.path.isdir(s):
                    c, b = _mirror_dir(s, os.path.join(dst, sub))
                    out['copied'] += c
                    out['bytes'] += b
                    touched = True
            if os.path.isdir(P.data):
                for f in os.listdir(P.data):
                    if f.startswith('cap_') and f.endswith('.json'):
                        c, b = _copy_file(os.path.join(P.data, f), os.path.join(dst, f))
                        out['copied'] += c
                        out['bytes'] += b
                        touched = True
            if touched:
                os.makedirs(dst, exist_ok=True)
                out['collected_dir'] = dst
        if 'outputs' in kinds:
            dst = os.path.join(base, '制作产物', pid)
            touched = False
            if os.path.isdir(P.out):
                c, b = _mirror_dir(P.out, os.path.join(dst, 'output'))
                out['copied'] += c
                out['bytes'] += b
                touched = True
            if os.path.exists(P.workbench):
                c, b = _copy_file(P.workbench, os.path.join(dst, 'workbench.html'))
                out['copied'] += c
                out['bytes'] += b
                touched = True
            if touched:
                os.makedirs(dst, exist_ok=True)
                out['outputs_dir'] = dst
    except Exception as e:
        out['ok'] = False
        out['error'] = f'归档到项目目录失败：{type(e).__name__}: {str(e)[:160]}'
        return out
    return out


def sync_all(kinds=('collected', 'outputs')):
    """同步所有商品（设置项目目录后手动点「立即同步已有商品」用）。"""
    root = project_dir()
    if not root:
        return {'ok': False, 'error': '尚未设置项目目录'}
    items, copied, total_bytes, errs = [], 0, 0, []
    for pid in paths.list_products():
        r = sync(pid, kinds)
        if r.get('ok'):
            items.append({'pid': pid, 'date': r.get('date'), 'copied': r.get('copied', 0), 'bytes': r.get('bytes', 0)})
            copied += r.get('copied', 0)
            total_bytes += r.get('bytes', 0)
        else:
            errs.append({'pid': pid, 'error': r.get('error')})
    return {'ok': not errs, 'dir': root, 'items': items, 'copied': copied, 'bytes': total_bytes, 'errors': errs}


def open_dir(path=''):
    """用系统资源管理器打开目录（默认项目目录）。"""
    fp = _norm(path) or project_dir()
    if not fp:
        return {'ok': False, 'error': '尚未设置项目目录'}
    if not os.path.isdir(fp):
        return {'ok': False, 'error': '目录不存在：' + fp}
    try:
        if os.name == 'nt':
            os.startfile(fp)  # noqa: S606
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', fp])
        return {'ok': True, 'path': fp}
    except Exception as e:
        return {'ok': False, 'error': '无法打开文件夹：' + str(e)[:120], 'path': fp}


def _pick_folder_native(init=''):
    """在当前进程内直接调 Windows 原生「浏览文件夹」对话框（SHBrowseForFolderW）。
    不启动任何子进程 / PowerShell / tkinter，因此绝不会弹出蓝色控制台窗口或黑框，
    且中文路径直接走 Unicode 返回，不受控制台代码页影响。"""
    import ctypes
    import ctypes.wintypes as wt

    shell32 = ctypes.windll.shell32
    user32 = ctypes.windll.user32
    ole32 = ctypes.windll.ole32

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ('hwndOwner', wt.HWND),
            ('pidlRoot', ctypes.c_void_p),
            ('pszDisplayName', wt.LPWSTR),
            ('lpszTitle', wt.LPCWSTR),
            ('ulFlags', wt.UINT),
            ('lpfn', ctypes.c_void_p),
            ('lParam', wt.LPARAM),
            ('iImage', ctypes.c_int),
        ]

    cb_type = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HWND, wt.UINT, wt.LPARAM, wt.LPARAM)
    BIF_RETURNONLYFSDIRS = 0x0001
    BIF_NEWDIALOGSTYLE = 0x0040
    BIF_UAHINT = 0x0100
    BFFM_INITIALIZED = 1
    BFFM_SETSELECTIONW = 0x0400 + 103

    @cb_type
    def _cb(hwnd, msg, lparam, data):
        if msg == BFFM_INITIALIZED and init:
            try:
                user32.SendMessageW(hwnd, BFFM_SETSELECTIONW, True, str(init))
            except Exception:
                pass
        return 0

    bi = BROWSEINFOW()
    bi.hwndOwner = user32.GetForegroundWindow()
    bi.pidlRoot = None
    bi.pszDisplayName = None
    bi.lpszTitle = '选择项目目录（归档保存位置）'
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_UAHINT
    bi.lpfn = ctypes.cast(_cb, ctypes.c_void_p)
    bi.lParam = 0
    bi.iImage = 0

    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wt.LPWSTR]
    shell32.SHGetPathFromIDListW.restype = wt.BOOL
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return {'ok': True, 'path': '', 'canceled': True}
    try:
        buf = ctypes.create_unicode_buffer(1024)
        ok = shell32.SHGetPathFromIDListW(pidl, buf)
        path = buf.value if ok else ''
    finally:
        ole32.CoTaskMemFree(pidl)
    path = _norm(path)
    if not path:
        return {'ok': True, 'path': '', 'canceled': True}
    if not os.path.isdir(path):
        return {'ok': False, 'error': '所选文件夹不存在：' + path}
    return {'ok': True, 'path': path, 'canceled': False}


def pick_folder(initial=''):
    """弹出系统文件夹选择框。优先在当前进程内直接调 Windows 原生对话框（无子进程、无蓝窗）；
    仅在极端异常时退回隐藏窗口的 PowerShell 兜底。"""
    init = _norm(initial) or project_dir()
    if init and not os.path.isdir(init):
        init = os.path.dirname(init) if os.path.isdir(os.path.dirname(init)) else ''
    if not init:
        init = os.path.expanduser('~')

    if os.name == 'nt':
        try:
            return _pick_folder_native(init)
        except Exception:
            pass

    # 非 Windows 兜底：子进程 tkinter（加 CREATE_NO_WINDOW 防黑框）
    import tempfile
    out_file = os.path.join(tempfile.gettempdir(), f'vdemo_pick_{os.getpid()}_{int(time.time() * 1000)}.txt')
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    env['VDEMO_PICK_OUT'] = out_file
    env['VDEMO_PICK_INIT'] = init
    code = (
        "import os, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r = tk.Tk()\n"
        "r.withdraw()\n"
        "r.attributes('-topmost', True)\n"
        "r.update()\n"
        "d = filedialog.askdirectory(initialdir=os.environ.get('VDEMO_PICK_INIT') or '', title='选择项目目录')\n"
        "r.destroy()\n"
        "open(os.environ['VDEMO_PICK_OUT'], 'w', encoding='utf-8').write(d or '')\n"
    )
    no_win = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW
    try:
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, env=env,
                           timeout=600, creationflags=no_win)
        if r.returncode == 0 and os.path.exists(out_file):
            d = _norm(open(out_file, encoding='utf-8').read().strip())
            _rm_quiet(out_file)
            if not d:
                return {'ok': True, 'path': '', 'canceled': True}
            if '\ufffd' in d or not os.path.isdir(d):
                return {'ok': False, 'error': '读取到的文件夹路径无效，请直接粘贴路径'}
            return {'ok': True, 'path': d, 'canceled': False}
    except Exception:
        pass
    _rm_quiet(out_file)
    # 兜底：Windows 自带 FolderBrowserDialog（强制隐藏 PowerShell 窗口 + 置顶父窗口）
    if os.name == 'nt':
        ps = ("Add-Type -AssemblyName System.Windows.Forms;"
              "$o = New-Object System.Windows.Forms.Form; $o.TopMost = $true; $o.WindowState = 'Minimized';"
              "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
              "$d.Description = '选择项目目录';"
              "$d.SelectedPath = $env:VDEMO_PICK_INIT;"
              "$d.ShowNewFolderButton = $true;"
              "if ($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK) {"
              "  [System.IO.File]::WriteAllText($env:VDEMO_PICK_OUT, $d.SelectedPath, "
              "    (New-Object System.Text.UTF8Encoding($false))) }; $o.Dispose()")
        try:
            r = subprocess.run(['powershell', '-NoProfile', '-STA', '-WindowStyle', 'Hidden', '-Command', ps],
                               capture_output=True, env=env, timeout=600, creationflags=no_win)
            if os.path.exists(out_file):
                d = _norm(open(out_file, encoding='utf-8-sig').read().strip())
                _rm_quiet(out_file)
                if not d:
                    return {'ok': True, 'path': '', 'canceled': True}
                if '\ufffd' in d or not os.path.isdir(d):
                    return {'ok': False, 'error': '读取到的文件夹路径无效，请直接粘贴路径'}
                return {'ok': True, 'path': d, 'canceled': False}
            return {'ok': True, 'path': '', 'canceled': True}
        except Exception as e:
            return {'ok': False, 'error': '无法打开文件夹选择框，请直接粘贴路径：' + str(e)[:120]}
    return {'ok': False, 'error': '无法打开文件夹选择框，请直接粘贴路径'}


def _rm_quiet(fp):
    try:
        if os.path.exists(fp):
            os.remove(fp)
    except Exception:
        pass
