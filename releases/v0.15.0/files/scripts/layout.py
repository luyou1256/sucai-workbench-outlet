# -*- coding: utf-8 -*-
"""原图复用 + 最终排序：决定出图产物（生成图 + 复用原图）的顺序、编号与打包。

数据：products/<pid>/data/layout.json
  {"reuse": {"main": ["main_2.jpg"], "detail": []},
   "order": {"main": ["g:cover", "g:preview", ..., "o:main_2.jpg"],
             "detail": ["g:hero", ..., "o:detail_05.jpg"]}}
  - g:<key>  = 模板生成图（mains[].key / details[].key）
  - o:<name> = 复用的原图文件名
排序键按全局保存，对所有风格共用；manifest 里每项带 layout_key。
有序成品文件放 output/<style>/ordered/main_XX.png / detail_XX.png，ZIP / 上架清单 / 预览都读它。
"""
import os, json, time, zipfile, shutil, glob

import paths

GROUPS = ('main', 'detail')


def _norm_list(v):
    return [str(x) for x in v] if isinstance(v, list) else []


def load(pid):
    P = paths.get(pid)
    fp = P.data_path('layout.json')
    obj = {}
    try:
        obj = json.load(open(fp, encoding='utf-8')) or {}
    except Exception:
        obj = {}
    reuse = obj.get('reuse') if isinstance(obj.get('reuse'), dict) else {}
    order = obj.get('order') if isinstance(obj.get('order'), dict) else {}
    return {
        'reuse': {g: _norm_list(reuse.get(g)) for g in GROUPS},
        'order': {g: _norm_list(order.get(g)) for g in GROUPS},
        'updated_at': str(obj.get('updated_at') or ''),
    }


def _write(pid, obj):
    P = paths.get(pid)
    obj = dict(obj)
    obj['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    fp = P.data_path('layout.json')
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + '.tmp'
    json.dump(obj, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    return obj


def originals_by_group(pid):
    """{main:[原图文件名...], detail:[...]}，按采集顺序。"""
    P = paths.get(pid)
    prod = {}
    try:
        prod = json.load(open(P.data_path('product.json'), encoding='utf-8')) or {}
    except Exception:
        prod = {}
    out = {'main': [], 'detail': []}

    def _add(group, rel):
        if not rel:
            return
        fp = os.path.join(P.root, rel.replace('/', os.sep))
        if os.path.exists(fp):
            n = os.path.basename(rel)
            if n not in out[group]:
                out[group].append(n)

    for i, m in enumerate(prod.get('main_images') or [], 1):
        _add('main', m.get('file') if isinstance(m, dict) else '')
    if not out['main']:
        for i in range(1, 30):
            for ext in ('.jpg', '.png', '.jpeg', '.webp'):
                if os.path.exists(P.origin_path(f'main_{i}{ext}')):
                    _add('main', f'assets/origin/main_{i}{ext}')
    for d in prod.get('details') or []:
        _add('detail', d.get('file') or f"assets/origin/detail_{int(d.get('index') or 0):02d}.jpg")
    return out


def set_reuse(pid, group, name, on):
    if group not in GROUPS:
        return {'ok': False, 'error': '分组只能是 main / detail'}
    name = os.path.basename(str(name or '').strip())
    grp = originals_by_group(pid)
    if name not in grp[group]:
        return {'ok': False, 'error': f'原图不存在或不属于该分组：{name}'}
    lyt = load(pid)
    cur = lyt['reuse'][group]
    if on:
        if name not in cur:
            cur.append(name)
        key = 'o:' + name
        if key not in lyt['order'][group]:
            lyt['order'][group].append(key)      # 默认放到最下面
    else:
        if name in cur:
            cur.remove(name)
        lyt['order'][group] = [k for k in lyt['order'][group] if k != 'o:' + name]
    _write(pid, lyt)
    return {'ok': True, 'layout': load(pid)}


def save_order(pid, order):
    """order: {'main': [layout_key...], 'detail': [...]}（前端拖动后的完整顺序）"""
    if not isinstance(order, dict):
        return {'ok': False, 'error': '缺少排序数据'}
    lyt = load(pid)
    grp = originals_by_group(pid)
    for g in GROUPS:
        if g not in order:
            continue
        keys = [str(k) for k in _norm_list(order.get(g))]
        # 只保留合法键，去重
        seen = set()
        clean = []
        for k in keys:
            if k in seen:
                continue
            if k.startswith('o:'):
                nm = k[2:]
                if nm not in lyt['reuse'][g]:
                    continue
            elif not k.startswith('g:'):
                continue
            seen.add(k)
            clean.append(k)
        # 没提交到的复用键补到最后（避免丢失）
        for nm in lyt['reuse'][g]:
            k = 'o:' + nm
            if k not in seen:
                seen.add(k)
                clean.append(k)
        lyt['order'][g] = clean
    _write(pid, lyt)
    return {'ok': True, 'layout': load(pid)}


def _reuse_item(group, name):
    title = f"复用原图 {os.path.splitext(name)[0]}"
    return {
        'no': 0, 'key': 'orig_' + os.path.splitext(name)[0],
        'title': title, 'layout_key': 'o:' + name, 'reused': True, 'name': name,
        'src': f'assets/origin/{name}', 'common': False,
        'width': 1440 if group == 'detail' else 1440, 'height': None,
        'hotspot': [], 'hotspots': [],
    }


def _order_group(group, items, saved_keys, reuse_names, style_id):
    """items: 生成图原顺序列表；返回按布局排好并重新编号的 items。"""
    # 已落盘的 manifest 里可能已含上一轮的复用项（reused=True / key=orig_*），一律跳过，由 reuse 列表重新生成
    gen_items = [it for it in items if not it.get('reused') and not str(it.get('key') or '').startswith('orig_')]
    by_key = {'g:' + str(it.get('key')): it for it in gen_items}
    reuse_keys = []
    for nm in reuse_names:
        k = 'o:' + nm
        if k not in by_key:
            by_key[k] = _reuse_item(group, nm)
        reuse_keys.append(k)
    gen_keys = ['g:' + str(it.get('key')) for it in gen_items]
    seq, seen = [], set()
    for k in saved_keys:
        if k in by_key and k not in seen:
            seq.append(k)
            seen.add(k)
    # 未在排序里出现的新生成图（模板升级/新切片）→ 排在生成图之后、复用图之前
    for k in gen_keys:
        if k not in seen:
            seq.append(k)
            seen.add(k)
    for k in reuse_keys:
        if k not in seen:
            seq.append(k)
            seen.add(k)
    out = []
    for i, k in enumerate(seq, 1):
        it = dict(by_key[k])
        prev_file = it.get('file') or ''
        if not it.get('reused'):
            it['src_file'] = it.get('src_file') or prev_file
        it['no'] = i
        it['layout_key'] = k
        prefix = 'main' if group == 'main' else 'detail'
        it['file'] = f'output/{style_id}/ordered/{prefix}_{i:02d}.png'
        out.append(it)
    return out


def ordered_lists(pid, style_id, mains, details, lyt=None):
    lyt = lyt or load(pid)
    m = _order_group('main', mains, lyt['order']['main'], lyt['reuse']['main'], style_id)
    d = _order_group('detail', details, lyt['order']['detail'], lyt['reuse']['detail'], style_id)
    return m, d


def _to_png(src, dest, keep_png_copy):
    """把 src 写为 PNG 成品 dest：PNG 直接复制，其它格式（复用 JPG）转 PNG。"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if src.lower().endswith('.png') and keep_png_copy:
        if os.path.abspath(src) != os.path.abspath(dest):
            shutil.copyfile(src, dest)
        return
    from PIL import Image
    im = Image.open(src)
    if im.mode not in ('RGB', 'RGBA'):
        im = im.convert('RGBA' if 'A' in im.getbands() or im.mode == 'P' else 'RGB')
    im.save(dest, 'PNG', optimize=False)


def apply_to_manifest(pid, manifest):
    """按 layout 重排 manifest 并生成 ordered 成品图（同时按水印配置烧录水印）；返回修改后的 manifest。"""
    import watermark
    P = paths.get(pid)
    lyt = load(pid)
    # 原图被清理后：复用项自动剔除（保留 layout 配置，之后重新采集/放回原图可恢复）
    for g in GROUPS:
        lyt['reuse'][g] = [n for n in lyt['reuse'][g] if os.path.exists(P.origin_path(n))]
    wm_cfg, _wm_ovr = watermark.effective(pid)
    wm_on = bool(wm_cfg.get('enabled'))
    wm_sig = watermark.signature(wm_cfg, pid) if wm_on else 'off'
    state_fp = os.path.join(P.out, '_wm_state.json')
    try:
        wstate = json.load(open(state_fp, encoding='utf-8')) or {}
    except Exception:
        wstate = {}
    for st in manifest.get('styles') or []:
        sid = st['id']
        mains, details = ordered_lists(pid, sid, st.get('mains') or [], st.get('details') or [], lyt)
        odir = P.out_path(sid, 'ordered')
        final = {}
        for grp, arr in (('main', mains), ('detail', details)):
            prefix = 'main' if grp == 'main' else 'detail'
            rows = []
            for it in arr:
                src_rel = it.get('src_file') if not it.get('reused') else it.get('src')
                src = os.path.join(P.root, str(src_rel or '').replace('/', os.sep))
                if not os.path.exists(src):
                    continue                      # 源文件缺失（如已清理）→ 跳过，不阻塞其余成品
                rows.append((it, src_rel, src))
            kept = []
            for i, (it, src_rel, src) in enumerate(rows, 1):
                rel = f'output/{sid}/ordered/{prefix}_{i:02d}.png'
                dest = os.path.join(P.root, rel.replace('/', os.sep))
                it['no'] = i
                it['file'] = rel
                try:
                    skey = '%s|%d|%d|%s' % (src_rel, int(os.path.getmtime(src)), os.path.getsize(src), wm_sig)
                except Exception:
                    skey = str(src_rel) + '|' + wm_sig
                if wstate.get(rel) == skey and os.path.exists(dest):
                    it['exists'] = True
                else:
                    _to_png(src, dest, keep_png_copy=not it.get('reused'))
                    ok_wm = True
                    if wm_on:
                        try:
                            ok_wm = bool(watermark.apply_file(dest, grp, sid, wm_cfg, pid))
                        except Exception as e:
                            ok_wm = False
                            print('  [水印] 烧录失败', rel, e)
                    it['exists'] = os.path.exists(dest)
                    if ok_wm:
                        wstate[rel] = skey
                kept.append(it)
            final[grp] = kept
        kept_m, kept_d = final['main'], final['detail']
        produced = set(os.path.abspath(os.path.join(P.root, it['file'].replace('/', os.sep))) for it in kept_m + kept_d)
        if os.path.isdir(odir):
            stale = P.out_path('_stale', sid + '_ordered')
            for fp in glob.glob(os.path.join(odir, '*.png')):
                if os.path.abspath(fp) not in produced:
                    try:
                        os.makedirs(stale, exist_ok=True)
                        os.replace(fp, os.path.join(stale, os.path.basename(fp)))
                    except Exception:
                        pass
        st['mains'] = kept_m
        st['details'] = kept_d
        if kept_m:
            st['main'] = kept_m[0]['file']
    # 清理已不存在的状态记录并落盘
    for k in list(wstate.keys()):
        if not os.path.exists(os.path.join(P.root, str(k).replace('/', os.sep))):
            del wstate[k]
    try:
        os.makedirs(P.out, exist_ok=True)
        json.dump(wstate, open(state_fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception:
        pass
    return manifest


def materialize(pid, rebuild_zips=False):
    """重新应用 layout 到现有 manifest（排序/复用/改原图后调用）。默认不再重建 ZIP，打包走文件夹。"""
    P = paths.get(pid)
    mp = P.out_path('manifest.json')
    if not os.path.exists(mp):
        return {'ok': False, 'error': '还没有出图产物（manifest.json 不存在）'}
    try:
        manifest = json.load(open(mp, encoding='utf-8'))
        apply_to_manifest(pid, manifest)
        tmp = mp + '.tmp'
        json.dump(manifest, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        os.replace(tmp, mp)
        if rebuild_zips:
            build_zips(manifest, P)
        return {'ok': True, 'manifest': manifest}
    except Exception as e:
        return {'ok': False, 'error': str(e)}


def _arcname(i, title):
    safe = str(title or '未命名').replace(' ', '') or '未命名'
    for ch in '\\/:*?"<>|':
        safe = safe.replace(ch, '')
    return f'{i:02d}_{safe}.png'


def build_zips(manifest, P=None):
    """每套风格：主图 ZIP、详情 ZIP、全套 ZIP（01_主图/ + 02_详情图/ + hotspots.json）。"""
    zdir = os.path.join(P.out, 'zips') if P is not None else os.path.join(paths.get().out, 'zips')
    root = P.root if P is not None else paths.get().root
    os.makedirs(zdir, exist_ok=True)
    # 直接以 'w' 覆盖写入 ZIP，不再先 os.remove 删除全部旧包（减少删除开销，也避免触发外部删除保护）
    expected_zips = set()
    for st in (manifest.get('styles') or []):
        _sid = st.get('id')
        if _sid:
            expected_zips.update(f'{_sid}_{k}.zip' for k in ('mains', 'details', 'all'))

    def _abs(rel):
        return os.path.join(root, rel.replace('/', os.sep))

    for st in manifest.get('styles') or []:
        sid = st['id']
        # 主图 ZIP
        mp = os.path.join(zdir, f'{sid}_mains.zip')
        with zipfile.ZipFile(mp, 'w', zipfile.ZIP_STORED) as z:
            for i, m in enumerate(st.get('mains') or [], 1):
                fp = _abs(m['file'])
                if os.path.exists(fp):
                    z.write(fp, '01_主图/' + _arcname(i, m.get('title')))
        # 详情 ZIP
        dp = os.path.join(zdir, f'{sid}_details.zip')
        hot = []
        with zipfile.ZipFile(dp, 'w', zipfile.ZIP_STORED) as z:
            for i, d in enumerate(st.get('details') or [], 1):
                fp = _abs(d['file'])
                name = _arcname(i, d.get('title'))
                if os.path.exists(fp):
                    z.write(fp, '02_详情图/' + name)
                hs = d.get('hotspots') or []
                if hs:
                    hot.append({'file': name, 'title': d.get('title', ''), 'no': d.get('no'), 'hotspots': hs})
            z.writestr('hotspots.json', json.dumps(hot, ensure_ascii=False, indent=2))
        # 全套 ZIP（主图 + 详情图）
        ap = os.path.join(zdir, f'{sid}_all.zip')
        with zipfile.ZipFile(ap, 'w', zipfile.ZIP_STORED) as z:
            for i, m in enumerate(st.get('mains') or [], 1):
                fp = _abs(m['file'])
                if os.path.exists(fp):
                    z.write(fp, '01_主图/' + _arcname(i, m.get('title')))
            for i, d in enumerate(st.get('details') or [], 1):
                fp = _abs(d['file'])
                if os.path.exists(fp):
                    z.write(fp, '02_详情图/' + _arcname(i, d.get('title')))
            z.writestr('hotspots.json', json.dumps(hot, ensure_ascii=False, indent=2))
        print('  [打包]', os.path.basename(mp), os.path.getsize(mp) // 1024, 'KB |',
              os.path.basename(dp), os.path.getsize(dp) // 1024, 'KB |',
              os.path.basename(ap), os.path.getsize(ap) // 1024, 'KB')
    for old in glob.glob(os.path.join(zdir, '*.zip')):
        if os.path.basename(old) not in expected_zips:
            try:
                os.remove(old)
            except Exception:
                pass


def package_dir(pid):
    """本商品打包输出统一文件夹（output/package）。"""
    return paths.get(pid).out_path('package')


def build_package_folder(pid, style_id=None):
    """不打 ZIP：按当前排序/水印后的 ordered 成品，把主图、详情图、主图视频整理到一个统一文件夹。

    目录结构（沿用原全套 ZIP 的分目录与命名规则）：
      output/package/01_主图/01_xxx.png ...
      output/package/02_详情图/01_xxx.png ...
      output/package/03_主图视频/主图视频_<核心词>_<pid>.mp4   （有主图视频成品时，与本地成品同名）
      output/package/hotspots.json
    多余旧文件不直接删除，移到 output/_stale/ 下，保证文件夹里只有本次该上架的文件。
    """
    import config
    P = paths.get(pid)
    mp = P.out_path('manifest.json')
    if not os.path.exists(mp):
        return {'ok': False, 'error': '还没有出图产物，请先点「开始制作」出图'}
    mr = materialize(pid, rebuild_zips=False)       # 先确保 ordered 成品与排序/水印一致
    if not mr.get('ok'):
        return {'ok': False, 'error': mr.get('error') or '重排成品失败'}
    manifest = mr.get('manifest') or {}
    styles = manifest.get('styles') or []
    if not styles:
        return {'ok': False, 'error': 'manifest 中没有风格产物，请先出图'}
    sid = None
    if style_id:
        for st in styles:
            if st.get('id') == style_id:
                sid = style_id
                break
    if not sid:
        eff = ''
        try:
            eff = config.effective_style(pid, resolve_smart=True)
        except Exception:
            eff = ''
        sid = eff if any(st.get('id') == eff for st in styles) else styles[0]['id']
    st = next(s for s in styles if s.get('id') == sid)

    pkgdir = package_dir(pid)
    os.makedirs(pkgdir, exist_ok=True)
    expected = set()          # 相对 pkgdir 的 posix 路径
    hot = []

    def _cp(src_rel, dst_rel):
        src = os.path.join(P.root, str(src_rel).replace('/', os.sep))
        if not os.path.exists(src):
            return False
        dst = os.path.join(pkgdir, dst_rel.replace('/', os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.copytmp'
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        expected.add(dst_rel)
        return True

    nm = 0
    for i, m in enumerate(st.get('mains') or [], 1):
        name = _arcname(i, m.get('title'))
        if _cp(m.get('file'), f'01_主图/{name}'):
            nm += 1
    nd = 0
    for i, d in enumerate(st.get('details') or [], 1):
        name = _arcname(i, d.get('title'))
        if _cp(d.get('file'), f'02_详情图/{name}'):
            nd += 1
        hs = d.get('hotspots') or []
        if hs:
            hot.append({'file': name, 'title': d.get('title', ''), 'no': d.get('no'), 'hotspots': hs})

    has_vid = False
    video_name = ''
    try:
        import video_edit as ve
        vs_info = ve.showcase_info(P.pid)
        if vs_info.get('exists') and vs_info.get('file'):
            vname = vs_info.get('name') or os.path.basename(vs_info['file'])
            has_vid = _cp(vs_info['file'], f'03_主图视频/{vname}')
            if has_vid:
                video_name = vname
    except Exception:
        has_vid = False

    hp = os.path.join(pkgdir, 'hotspots.json')
    with open(hp, 'w', encoding='utf-8') as f:
        json.dump(hot, f, ensure_ascii=False, indent=2)
    expected.add('hotspots.json')

    # 把不再属于本次清单的旧文件移到 output/_stale/（不删除，规避误删与外部钩子）
    stale_root = None
    for dp, dns, fns in os.walk(pkgdir, topdown=False):
        for fn in fns:
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, pkgdir).replace('\\', '/')
            if rel not in expected:
                try:
                    if stale_root is None:
                        stale_root = P.out_path('_stale', 'package_' + time.strftime('%Y%m%d-%H%M%S'))
                    dest = os.path.join(stale_root, rel.replace('/', os.sep))
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    os.replace(fp, dest)
                except Exception:
                    pass
        for dn in dns:
            try:
                os.rmdir(os.path.join(dp, dn))
            except Exception:
                pass

    return {'ok': True, 'dir': pkgdir, 'style': sid, 'mains': nm, 'details': nd,
            'video': bool(has_vid), 'video_name': video_name, 'count': len(expected)}
