# -*- coding: utf-8 -*-
"""一键流水线：商品链接 → 采集 → 识别 → 文案 → 模板文案 → 试看 → 出图 → 打包 → 工作台 → 报告。

用法：
  python scripts/build.py <淘宝商品链接或id>            # 新商品：全流程
  python scripts/build.py <链接/id> --caps-only         # 已有 cap 时：跳过浏览器抓包，其余照跑
  python scripts/build.py --from analyze                # 当前商品从某阶段开始重跑
  python scripts/build.py <id> --only render,workbench  # 只跑指定阶段
  python scripts/build.py --status                      # 看已有商品与产物状态

阶段名（按顺序）：
  collect    抓包 + 解析 product.json + 下载原图/主图视频/试看视频（--caps-only 时复用已有 cap_*.json）
  analyze    千问 VL 逐图识别文字/规格/水印 → vl.json
  content    DeepSeek 写文案与 3 个标题候选 → content.json
  tpl        DeepSeek 按商品生成 84 个模板固定位文案 → tpl.json
  preview    试看默认配置（最多 4 个 hot1；已有 preview.json 时不覆盖，除非 --reset-preview）
  render     按选定风格（或智能选择）生成主图 1440×1440 + 详情 1440 宽 → output/ + output/zips/*.zip
  workbench  生成 products/<id>/workbench.html
  report     写 data/pipeline_report.json 并打印交付摘要
"""
import os, sys, json, time, subprocess, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
import config

STAGES = ['collect', 'analyze', 'content', 'tpl', 'preview', 'render', 'workbench', 'report']
SCRIPTS = os.path.dirname(os.path.abspath(__file__))


def _run_script(name, pid):
    env = os.environ.copy()
    env['VDEMO_PRODUCT'] = pid
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, name)], cwd=paths.ROOT, env=env,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    tail = ((r.stdout or '') + '\n' + (r.stderr or '')).strip()
    return r.returncode == 0, tail


def stage_collect(pid, link, caps_only):
    import collect
    product = collect.run(link or pid, skip_capture=caps_only)
    if product is None:
        return False, '采集失败（见上方提示：登录态/风控/页面无数据）'
    return True, f"{len(product['main_images'])} 主图 / {len(product['details'])} 详情图"


def stage_analyze(pid):
    import analyze
    vl = analyze.main(pid)
    wm = sum(1 for v in vl.values() if (v.get('watermark') or {}).get('has'))
    return True, f'{len(vl)} 张图识别，疑似水印 {wm} 张'


def stage_content(pid):
    import gen_content
    data = gen_content.main()
    titles = data.get('title_candidates') or []
    bad = [t for t in titles if not t.get('valid')]
    return True, f"标题候选 {len(titles)} 条" + (f"，{len(bad)} 条超 60 字节" if bad else '，均 ≤60 字节')


def stage_tpl(pid):
    import gen_tpl
    out = gen_tpl.generate()
    return bool(out), f'tpl.json {len(out)} 个字段'


def stage_preview(pid, reset=False):
    import preview_cfg
    P = paths.get(pid)
    cp = P.data_path('preview.json')
    if os.path.exists(cp) and not reset:
        gs = preview_cfg.load_groups(pid)
        return True, f'已有 preview.json，保留人工配置（{len(gs)} 张试看图）；要重置加 --reset-preview'
    cfg = preview_cfg.auto_setup(pid)
    n = len(cfg['groups'])
    return True, f'{n} 张试看图（≤{preview_cfg.MAX_TRYVIEW} 个试看）' if n else '无试看视频 → 不生成试看图，白底图切「更多介绍请看详情页」'


def stage_render(pid):
    sel = config.resolve_style(pid)                 # smart → 具体风格；固定风格原样返回
    os.environ['VDEMO_STYLES'] = sel['resolved']    # 只渲染这一套
    ok, tail = _run_script('render.py', pid)
    if not ok:
        return False, tail[-800:]
    last = [l for l in tail.splitlines() if '[打包]' in l]
    sname = config.STYLE_NAMES.get(sel['resolved'], sel['resolved'])
    note = ' | '.join(l.strip() for l in last) or '主图 + 详情 ordered 成品已生成（不打 ZIP）'
    # 自动主图视频：采集到主图视频且有 ffmpeg 时，默认红金模板 + AI 识字生成一次；已有成品不覆盖
    try:
        import video_edit
        vr = video_edit.ensure_showcase(pid, tpl='red', use_ai=True, force=False)
        if vr.get('ok') and not vr.get('skipped'):
            note += ' | 主图视频：已自动套红色模板生成（含截图识字）'
        elif vr.get('ok') and vr.get('skipped') and vr.get('exists'):
            note += ' | 主图视频：沿用已有成品'
        elif not vr.get('ok'):
            note += f" | 主图视频自动生成未完成（不影响图片）：{str(vr.get('error') or '')[:60]}"
    except Exception as e:
        note += f' | 主图视频自动生成异常（不影响图片）：{str(e)[:60]}'
    if sel['mode'] == 'smart':
        note = f'智能选择：{sname}（{sel.get("reason", "")}）| ' + note
    else:
        note = f'风格：{sname} | ' + note
    return True, note


def stage_workbench(pid):
    ok, tail = _run_script('build_workbench.py', pid)
    return ok, (tail.splitlines()[-1] if tail else '')


def _report(pid, results):
    P = paths.get(pid, must_exist=True)
    def _load(name, default):
        fp = P.data_path(name)
        try:
            return json.load(open(fp, encoding='utf-8'))
        except Exception:
            return default
    product = _load('product.json', {})
    content = _load('content.json', {})
    hv = _load('hot_videos.json', {}).get('videos', [])
    manifest = json.load(open(P.out_path('manifest.json'), encoding='utf-8')) if os.path.exists(P.out_path('manifest.json')) else {}
    pd = _load('preview.json', {})
    zips = {}
    zdir = P.out_path('zips')
    if os.path.isdir(zdir):
        for f in sorted(os.listdir(zdir)):
            if f.endswith('.zip'):
                zips[f] = os.path.join(zdir, f)
    styles = []
    for st in manifest.get('styles', []):
        styles.append({'id': st['id'], 'name': st['name'], 'mains': len(st.get('mains', [])),
                       'details': len(st.get('details', [])),
                       'detail_width': st.get('detail_width') or (st.get('details') or [{}])[0].get('width'),
                       'preview_slides': sum(1 for d in st.get('details', []) if d.get('hotspots')),
                       'hotspots': sum(len(d.get('hotspots') or []) for d in st.get('details', []))})
    titles = [{'title': t.get('title', ''), 'bytes': t.get('bytes'), 'valid': t.get('valid'),
               'recommended': (i == content.get('title_recommended', 0))}
              for i, t in enumerate(content.get('title_candidates') or [])]
    rep = {
        'pid': pid, 'item_url': product.get('item_url', ''),
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'stages': results,
        'product': {'title': product.get('title', ''), 'price': product.get('price', ''),
                    'shop': product.get('shop', ''), 'sales': product.get('sales', ''),
                    'main_images': len(product.get('main_images') or []),
                    'detail_images': len(product.get('details') or []),
                    'hot_videos': sum(1 for d in product.get('details') or [] for h in d.get('hot_areas') or [] if h.get('type') == 'video'),
                    'videos_downloaded': len([v for v in hv if v.get('detail_index', 0) > 0]),
                    'videos_files_exist': len([v for v in hv if v.get('detail_index', 0) > 0 and os.path.exists(os.path.join(P.root, v['file'].replace('/', os.sep)))]),
                    },
        'preview': {'slides': len(pd.get('groups') or []),
                    'hotspots': sum(len(g.get('items') or []) for g in pd.get('groups') or [])},
        'style': config.load_selection(pid),
        'titles': titles,
        'styles': styles,
        'zips': zips,
        'workbench': P.workbench if os.path.exists(P.workbench) else '',
        'workbench_url': f'http://127.0.0.1:8765/p/{pid}/workbench.html',
    }
    json.dump(rep, open(P.data_path('pipeline_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return rep


def stage_report(pid, results):
    rep = _report(pid, results)
    pr = rep['product']
    print('\n========== 交付摘要 ==========')
    print(f"商品 {rep['pid']}：{pr['title'][:40]}")
    print(f"原图 {pr['main_images']} 主图 / {pr['detail_images']} 详情图；试看视频已下载 {pr['videos_downloaded']} 个（文件在 {pr['videos_files_exist']} 个）")
    st = rep.get('style') or {}
    print(f"试看配置：{rep['preview']['slides']} 张试看图 / {rep['preview']['hotspots']} 个热点；风格：{config.STYLE_NAMES.get(st.get('resolved'), st.get('resolved'))}（模式 {st.get('mode')}）")
    for t in rep['titles']:
        flag = '' if t['valid'] else ' ⚠超长'
        print(f"  标题{'★' if t['recommended'] else ' '} [{t['bytes']}字节]{flag} {t['title']}")
    for s in rep['styles']:
        print(f"  {s['name']}: 主图 {s['mains']} 张 / 详情 {s['details']} 张（宽 {s['detail_width']}；试看图 {s['preview_slides']} 张 / 热点 {s['hotspots']}）")
    for k, v in rep['zips'].items():
        print(f'  ZIP {k}: {v}  ({os.path.getsize(v)//1024} KB)')
    print(f"工作台：{rep['workbench']}")
    print(f"         {rep['workbench_url']}（需先 python scripts/serve.py）")
    print('==============================\n')
    return True, f"report -> {paths.get(pid).data_path('pipeline_report.json')}"


def _status():
    ps = paths.list_products()
    print('当前商品:', paths.active_id() or '（无）', '| 已建商品:', ps or '（无）')
    for pid in ps:
        P = paths.get(pid)
        have = []
        for k, f in (('product', 'product.json'), ('vl', 'vl.json'), ('content', 'content.json'),
                     ('tpl', 'tpl.json'), ('texts', 'texts.json'), ('preview', 'preview.json')):
            if os.path.exists(P.data_path(f)):
                have.append(k)
        zips = len([f for f in os.listdir(P.out_path('zips')) if f.endswith('.zip')]) if os.path.isdir(P.out_path('zips')) else 0
        wb = 'workbench' if os.path.exists(P.workbench) else '无工作台'
        sel = config.load_selection(pid)
        try:
            title = json.load(open(P.data_path('product.json'), encoding='utf-8')).get('title', '')[:24]
        except Exception:
            title = ''
        print(f'  {pid} {("★ " if pid == paths.active_id() else "  ")}{title} | {" ".join(have)} | style={sel["mode"]}/{sel["resolved"]} | zip {zips} | {wb}')


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument('target', nargs='?', default='', help='商品链接或 id（缺省=当前商品）')
    ap.add_argument('--from', dest='from_stage', default='', help='从某阶段开始：' + '/'.join(STAGES))
    ap.add_argument('--only', default='', help='只跑这些阶段（逗号分隔）')
    ap.add_argument('--caps-only', action='store_true', help='collect 阶段跳过浏览器抓包，复用已有 cap_*.json')
    ap.add_argument('--reset-preview', action='store_true', help='preview 阶段覆盖已有 preview.json（重取默认试看）')
    ap.add_argument('--status', action='store_true', help='列出商品与产物状态')
    a = ap.parse_args()

    if a.status:
        return _status()

    pid = paths.clean_id(a.target) if a.target else paths.active_id()
    if a.target and not pid:
        raise SystemExit(f'解析不出商品 id：{a.target!r}')
    if not pid:
        print('还没有商品。用法：python scripts/build.py <淘宝商品链接>')
        return _status()

    if a.only:
        names = [x.strip() for x in a.only.split(',') if x.strip()]
        bad = [x for x in names if x not in STAGES]
        if bad:
            raise SystemExit(f'未知阶段：{bad}；可选：{STAGES}')
    elif a.from_stage:
        if a.from_stage not in STAGES:
            raise SystemExit(f'未知阶段：{a.from_stage}；可选：{STAGES}')
        names = STAGES[STAGES.index(a.from_stage):]
    elif a.target:
        names = list(STAGES)
    else:
        print('当前商品重跑要指定阶段：--from <stage> 或 --only a,b；或给一个新链接跑全流程。')
        return _status()

    # 新商品建目录；已有商品沿用（不清人工配置）
    if os.path.isdir(paths.get(pid).root):
        paths.set_active(pid)
    else:
        paths.ensure_product(pid, url=a.target if a.target.startswith('http') else '')
        paths.set_active(pid)
    config.init_selection(pid)                      # 新商品写默认风格（已有不动）
    os.environ['VDEMO_PRODUCT'] = pid

    print(f'>>> 商品 {pid} | 阶段：{" → ".join(names)}')
    results = []
    failed = None
    for name in names:
        t0 = time.time()
        print(f'\n[{name}] 开始…', flush=True)
        try:
            if name == 'collect':
                ok, note = stage_collect(pid, a.target if a.target.startswith('http') else '', a.caps_only)
            elif name == 'analyze':
                ok, note = stage_analyze(pid)
            elif name == 'content':
                ok, note = stage_content(pid)
            elif name == 'tpl':
                ok, note = stage_tpl(pid)
            elif name == 'preview':
                ok, note = stage_preview(pid, a.reset_preview)
            elif name == 'render':
                ok, note = stage_render(pid)
            elif name == 'workbench':
                ok, note = stage_workbench(pid)
            else:
                ok, note = stage_report(pid, results)
        except SystemExit:
            raise
        except Exception as e:
            import traceback
            traceback.print_exc()
            ok, note = False, f'{type(e).__name__}: {e}'
        sec = round(time.time() - t0, 1)
        results.append({'name': name, 'ok': bool(ok), 'sec': sec, 'note': note})
        print(f'[{name}] {"✓" if ok else "✗"} {sec}s  {note}', flush=True)
        if not ok:
            failed = name
            break
    # 有阶段失败也把已完成的记录进报告（report 阶段本身失败/未跑时）
    if failed and 'report' not in names:
        try:
            _report(pid, results)
        except Exception:
            pass
    if failed:
        print(f'\n✗ 流水线停在 [{failed}]。修好后从该阶段继续：python scripts/build.py {pid} --from {failed}')
        sys.exit(1)
    print('\n✓ 全部完成')


if __name__ == '__main__':
    main()
