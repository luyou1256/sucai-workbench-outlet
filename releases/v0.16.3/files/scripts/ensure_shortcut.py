# -*- coding: utf-8 -*-
# 确保 Windows 桌面存在「淘宝虚拟工作台」快捷方式（指向本项目的 后台启动工作台.vbs，带品牌图标）。
# 纯标准库写入标准 Shell Link 二进制格式（不依赖 PowerShell / COM 策略）。
# 已存在指向本 VBS 的快捷方式（即使用户改过名，如「淘宝虚拟.lnk」）时不重复创建。
import base64
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VBS_NAME = '后台启动工作台.vbs'
SHORTCUT_NAME = '淘宝虚拟工作台.lnk'
TARGET_EXE = r'C:\Windows\System32\wscript.exe'

# C:\Windows\System32\wscript.exe 的标准 IDList 块（含 IDListSize 与末尾 TerminalID，与本机已验证可用的快捷方式一致）
_WSCRIPT_IDLIST = base64.b64decode(
    'QQEUAB9Q4E/QIOo6aRCi2AgAKzAwnRkAL0M6XAAAAAAAAAAAAAAAAAAAAAAAAABWADEAAAAAAJ9d6gAQAFdpbmRvd3MAQAAJAAQA776HT3dIn13qAC4AAAAkAAAAAAABAAAAAAAAAAAAAAAAAAAAMA2kAFcAaQBuAGQAbwB3AHMAAAAWAFoAMQAAAAAAnV2LvTAAU3lzdGVtMzIAAEIACQAEAO++h093SJ1di70uAAAAOA4AAAAAAQAAAAAAAAAAAAAAAAAAAKPjUABTAHkAcwB0AGUAbQAzADIAAAAYAGIAMgAAxgIAtFqOhCAAd3NjcmlwdC5leGUASAAJAAQA7760Wo6EnV2wvC4AAABcQQYAAAACAAAAAAAAAQAAAAAAAAAAzwQlAXcAcwBjAHIAaQBwAHQALgBlAHgAZQAAABoAAAA='
)


def get_desktop_dir():
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    try:
        # CSIDL_DESKTOPDIRECTORY = 0x0010（兼容 OneDrive 桌面目录重定向）
        r = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        if r == 0 and buf.value:
            return buf.value
    except Exception:
        pass
    up = os.environ.get('USERPROFILE') or os.path.expanduser('~')
    return os.path.join(up, 'Desktop')


def find_existing(desktop, vbs_path):
    vbs_name_u16 = os.path.basename(vbs_path).encode('utf-16-le')
    vbs_full_u16 = os.path.abspath(vbs_path).encode('utf-16-le')
    try:
        names = os.listdir(desktop)
    except Exception:
        return ''
    cands = [n for n in names if n.lower().endswith('.lnk')]
    cands.sort(key=lambda n: (n not in (SHORTCUT_NAME, '淘宝虚拟.lnk'), n))
    for n in cands:
        fp = os.path.join(desktop, n)
        try:
            data = open(fp, 'rb').read()
        except Exception:
            continue
        if vbs_full_u16 in data or vbs_name_u16 in data:
            return fp
    return ''


def _strdata(text):
    text = str(text)
    return struct.pack('<H', len(text)) + text.encode('utf-16-le')


def make_lnk(lnk_path, target=TARGET_EXE, arguments='', workdir='', icon_path=''):
    """写标准 .lnk：Header(76) + IDList + LinkInfo(0x1C, VolumeID+LocalBasePath ANSI) + StringData(WorkingDir/Arguments/Icon) + TerminalID。"""
    target = os.path.abspath(target)
    if os.path.normcase(target) != os.path.normcase(TARGET_EXE):
        raise ValueError('二进制生成器仅内置 wscript.exe 目标路径')
    target_ansi = target.encode('ascii') + b'\x00'

    header = (
        struct.pack('<I', 76)
        + bytes.fromhex('0114020000000000c000000000000046')
        + struct.pack('<I', 0xF3)      # HasIDList | HasLinkInfo | HasWorkingDir | HasArguments | HasIconLocation | IsUnicode
        + struct.pack('<I', 0)          # FileAttributes
        + b'\x00' * 24                  # Creation/Access/Write time
        + struct.pack('<I', 0)          # FileSize
        + struct.pack('<I', 0)          # IconIndex
        + struct.pack('<I', 1)          # ShowCommand = SW_SHOWNORMAL
        + struct.pack('<H', 0)          # HotKey
        + b'\x00' * 10                  # Reserved1/2/3
    )

    volume_id = struct.pack('<IIII', 20, 3, 0, 16) + b'\x00\x00\x00\x00'  # 20 字节，DRIVE_FIXED，空卷标
    local_ansi_off = 28 + len(volume_id)
    cso = local_ansi_off + len(target_ansi)
    common_suffix = b'\x00'
    link_info_size = cso + len(common_suffix)
    link_info = (
        struct.pack('<7I', link_info_size, 28, 1, 28, local_ansi_off, 0, cso)
        + volume_id
        + target_ansi
        + common_suffix
    )
    data = (header + _WSCRIPT_IDLIST + link_info
            + _strdata(workdir) + _strdata(arguments) + _strdata(icon_path) + b'\x00\x00')
    tmp = os.path.abspath(lnk_path) + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, os.path.abspath(lnk_path))


def ensure(force=False):
    if os.name != 'nt':
        return {'ok': True, 'created': False, 'skipped': 'non-windows'}
    desktop = get_desktop_dir()
    if not os.path.isdir(desktop):
        return {'ok': False, 'error': '桌面目录不存在：' + desktop}
    vbs_path = os.path.join(ROOT, VBS_NAME)
    icon_path = os.path.join(ROOT, 'app', 'icon.ico')
    if not os.path.isfile(vbs_path):
        return {'ok': False, 'error': '找不到启动器：' + vbs_path}
    if not force:
        ex = find_existing(desktop, vbs_path)
        if ex:
            return {'ok': True, 'created': False, 'path': ex}
    lnk_path = os.path.join(desktop, SHORTCUT_NAME)
    make_lnk(lnk_path, TARGET_EXE, f'"{vbs_path}"', ROOT, icon_path)
    return {'ok': True, 'created': True, 'path': lnk_path}


if __name__ == '__main__':
    force = '--force' in sys.argv
    print(json.dumps(ensure(force=force), ensure_ascii=False))
