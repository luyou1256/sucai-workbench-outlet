# -*- coding: utf-8 -*-
"""用 HTML/CSS 模板生成选定风格的主图与详情页，Playwright/Chrome 截图。
默认只渲染环境变量 VDEMO_STYLES 指定的风格（逗号分隔；不设时渲染全部 4 套，兼容旧调用）。
模板按逻辑尺寸排版（主图 1000×1000、详情 790 宽），输出像素放大到官方要求的 1440（主图 1440×1440、详情宽 1440）。
"""
import os, sys, json, time, html, hashlib, glob, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from main_extra import main_extra_html, whitebg_html
from texts import tx, html_lines
from tpl import dyn
import texts

import paths
import layout
P = paths.get()
ROOT = P.root                                    # products/<id>/
CONTENT = json.load(open(P.data_path('content.json'), encoding='utf-8'))
COMMON = json.load(open(P.data_path('common.json'), encoding='utf-8'))
_hv_path = P.data_path('hot_videos.json')
HOT_DETAIL_VIDEOS = [v for v in json.load(open(_hv_path, encoding='utf-8'))['videos'] if v.get('detail_index', 0) > 0] if os.path.exists(_hv_path) else []
D = dyn(CONTENT)
OUT = P.out
os.makedirs(OUT, exist_ok=True)

ALL_STYLES = [
    {'id': 'business', 'name': '商务蓝', 'desc': '深蓝烫金 · 年会/企业舞台', 'accent': '#F2C14E'},
    {'id': 'warm', 'name': '暖色种草', 'desc': '暖红奶油 · 门店/短视频', 'accent': '#D93A1F'},
    {'id': 'edu', 'name': '知识教程', 'desc': '米白墨绿 · 素材清单感', 'accent': '#1D3A33'},
    {'id': 'tool', 'name': '工具类', 'desc': '深色终端 · 参数化面板', 'accent': '#7CF5D0'},
]


def _pick_styles():
    raw = os.environ.get('VDEMO_STYLES', '').strip()
    if not raw:
        return list(ALL_STYLES)
    ids = [x.strip() for x in raw.split(',') if x.strip()]
    out = [s for s in ALL_STYLES if s['id'] in ids]
    return out or list(ALL_STYLES)


STYLES = _pick_styles()

E = html.escape


def _hl(s):
    """把 [xxx] 渲染成 <b>xxx</b>（主图金色强调词）。"""
    return re.sub(r'\[([^\]]+)\]', r'<b>\1</b>', E(str(s)))


def esc_list(lst):
    return [E(str(x)) for x in lst]


# --------------------------------------------------------------------------- #
#  主图（1000 x 1000）
# --------------------------------------------------------------------------- #
def main_html(style):
    c = CONTENT
    sp = esc_list(c['selling_points'])
    hero_title = E(c['hero_title'])
    # 核心关键词是所有主图模板最醒目的大字（2–6 字按字数自适应字号），年份只作小字辅助
    cw = str(D['core'] or '').strip()
    nc = max(2, min(6, len(cw) or 4))
    FS_BIZ = {2: 254, 3: 224, 4: 196, 5: 160, 6: 132}
    FS_WARM = {2: 262, 3: 230, 4: 194, 5: 158, 6: 130}
    FS_EDU = {2: 254, 3: 222, 4: 188, 5: 152, 6: 126}
    FS_TOOL = {2: 256, 3: 224, 4: 190, 5: 156, 6: 128}
    hero_desc = E(tx('main01.*.hero_desc', c['hero_desc']))
    versions = c['versions']
    scenes = esc_list(c['scenes'])

    if style == 'business':
        subtitle = E(tx('main01.*.subtitle', c['subtitle']))
        feats = tx('main01.business.feats', [[D['res'], '高清画质'], [D['dur'] or D['vids'], '单条时长' if D['dur'] else '多款合集'], [D['ver'], '版本可选'], [D['vids'], '文件齐全']])
        feats = [(E(str(a)), E(str(b))) for a, b in feats]
        feat_html = ''.join(f'<div class="feat"><div class="fv">{a}</div><div class="fl">{b}</div></div>' for a, b in feats)
        return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;
 background:radial-gradient(ellipse 110% 70% at 50% -8%,#1c4f8c 0%,#0d2a4d 48%,#061427 100%);color:#fff}}
.grid{{position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.045) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.045) 1px,transparent 1px);background-size:50px 50px;
 -webkit-mask-image:radial-gradient(ellipse at 50% 35%,#000 25%,transparent 78%)}}
.beam{{position:absolute;top:-140px;width:300px;height:1200px;background:linear-gradient(180deg,rgba(242,193,78,.30),rgba(242,193,78,.04) 55%,transparent 78%);filter:blur(10px);transform-origin:top center}}
.beam.l{{left:20px;transform:rotate(20deg)}} .beam.r{{right:20px;transform:rotate(-20deg)}}
.watermark{{position:absolute;right:-28px;top:300px;font-size:300px;font-weight:900;letter-spacing:-8px;color:transparent;-webkit-text-stroke:1.5px rgba(242,193,78,.16);line-height:1}}
.frame{{position:absolute;inset:30px;border:1px solid rgba(242,193,78,.42);pointer-events:none}}
.corner{{position:absolute;width:34px;height:34px;border:3px solid #F2C14E}}
.c1{{left:28px;top:28px;border-right:0;border-bottom:0}} .c2{{right:28px;top:28px;border-left:0;border-bottom:0}}
.c3{{left:28px;bottom:28px;border-right:0;border-top:0}} .c4{{right:28px;bottom:28px;border-left:0;border-top:0}}
.top{{position:absolute;left:350px;right:64px;top:62px;display:flex;justify-content:flex-end;align-items:center;gap:16px;font-size:22px;letter-spacing:4px;color:#CBD9EC}}
.pill{{border:1px solid rgba(242,193,78,.75);color:#F2C14E;padding:10px 22px;border-radius:30px;letter-spacing:3px;font-size:21px;background:rgba(242,193,78,.08)}}
.year{{font-weight:600;color:#F2C14E;letter-spacing:2px}}
.center{{position:absolute;left:0;right:0;top:186px;text-align:center}}
.eyebrow{{font-size:22px;letter-spacing:9px;color:#F2C14E;opacity:.9;margin-bottom:14px}}
.yline{{font-size:56px;font-weight:700;letter-spacing:16px;color:#E8EEF6;line-height:1.1}}
.yline b{{color:#F2C14E;font-weight:800}}
.h1{{font-size:204px;line-height:1.04;font-weight:900;letter-spacing:14px;background:linear-gradient(180deg,#FFF2C6 0%,#F7D374 38%,#D9A031 75%,#B77E1A 100%);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 8px 24px rgba(0,0,0,.35));padding-left:14px}}
.sub{{font-size:42px;letter-spacing:8px;font-weight:500;margin-top:12px;color:#F4F7FC}}
.desc{{font-size:25px;letter-spacing:5px;color:#A9BDD8;margin-top:18px}}
.line{{width:300px;height:1px;background:linear-gradient(90deg,transparent,#F2C14E,transparent);margin:34px auto 0}}
.features{{position:absolute;left:70px;right:70px;top:700px;display:flex;gap:16px}}
.feat{{flex:1;background:linear-gradient(180deg,rgba(255,255,255,.075),rgba(255,255,255,.025));border:1px solid rgba(242,193,78,.28);border-radius:12px;padding:20px 10px 18px;text-align:center;backdrop-filter:blur(4px)}}
.fv{{font-size:38px;font-weight:800;color:#F2C14E;letter-spacing:1px}}
.fl{{font-size:19px;color:#C2D2E6;margin-top:6px;letter-spacing:1px}}
.bottom{{position:absolute;left:0;right:0;bottom:0;height:96px;background:linear-gradient(90deg,#E7B23F,#F6D078 50%,#E7B23F);color:#0A1E38;display:flex;align-items:center;justify-content:center;font-size:31px;font-weight:800;letter-spacing:3px;gap:16px}}
.dot{{width:10px;height:10px;border-radius:50%;background:#0A1E38;display:inline-block}}
</style></head><body><div class="stage">
<div class="grid"></div><div class="beam l"></div><div class="beam r"></div><div class="watermark">{E(tx('main01.business.watermark', D['year']))}</div>
<div class="frame"></div><div class="corner c2"></div><div class="corner c3"></div><div class="corner c4"></div>
<div class="top"><div class="pill">{E(tx('main01.business.pill', f"{D['ver']}版本 · 高清"))}</div><div class="year">{E(tx('main01.business.year', D['year']))}</div></div>
<div class="center"><div class="eyebrow">{E(tx('main01.business.eyebrow', f"{D['res']} HD" + (f" · {D['dur']}" if D['dur'] else ''))) }</div><div class="yline">{_hl(tx('main01.business.yline', D['year']))}</div><div class="h1" style="font-size:{FS_BIZ[nc]}px;letter-spacing:{6 if nc >= 5 else 14}px;padding-left:{6 if nc >= 5 else 14}px">{E(cw)}</div>
<div class="sub">{subtitle}</div><div class="desc">{hero_desc}</div><div class="line"></div></div>
<div class="features">{feat_html}</div>
<div class="bottom"><span class="dot"></span>{E(tx('main01.business.foot', '拍下自动发网盘链接 · 24 小时自动发货'))}<span class="dot"></span></div>
</div></body></html>'''

    if style == 'warm':
        # 新布局：左上留水印安全区（浅奶油底+深字水印）；核心关键词超大居中；上下信息紧凑填满
        points = list(tx('main01.warm.points', [f"{D['ver']}版本合集", f"{D['vids']} {D['res']} 文件", '高清画质', '拍下自动发网盘']) or [])
        np = max(1, len(points))
        # 卡片尺寸按条数自适应：1-4 条两行大卡，5-6 条三行紧凑卡，都控制在 628..874 区间内
        card_h, card_fs, pts_gap = (108, 26, 16) if np <= 4 else (72, 22, 12)
        pts_html = ''
        for i, p in enumerate(points, 1):
            pts_html += (f'<div class="pt" style="height:{card_h}px;font-size:{card_fs}px">'
                         f'<i class="pt-no">{i:02d}</i><span>{E(str(p))}</span></div>')
        w_badge = (list(tx('main01.warm.badge', [[D['ver'], '版本任选']])) + [['', '']])[0]
        w_badge = (list(w_badge) + ['', ''])[:2]
        sub_txt = tx('main01.*.subtitle', c['subtitle'])
        n_sub = len(str(sub_txt or ''))
        sub_fs = 46 if n_sub <= 16 else (38 if n_sub <= 20 else 31)
        return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:linear-gradient(180deg,#FFF5E6 0%,#FFEAD0 60%,#FFE3C2 100%)}}
.dots{{position:absolute;inset:0;background-image:radial-gradient(#E6C29B 1.5px,transparent 1.5px);background-size:32px 32px;opacity:.42}}
.halo{{position:absolute;right:-180px;top:-160px;width:680px;height:680px;border-radius:50%;background:radial-gradient(circle,rgba(240,86,47,.16),transparent 68%)}}
.halo2{{position:absolute;left:-220px;bottom:40px;width:620px;height:620px;border-radius:50%;background:radial-gradient(circle,rgba(255,190,60,.20),transparent 68%)}}
.top-r{{position:absolute;right:52px;top:44px;display:flex;align-items:center;gap:14px;z-index:3}}
.year{{background:#D8351D;color:#FFF4E2;font-size:28px;font-weight:900;letter-spacing:4px;padding:9px 18px;border-radius:30px;line-height:1;box-shadow:0 4px 0 #A91912}}
.tag-r{{width:98px;height:98px;background:#FFD34D;border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;transform:rotate(7deg);box-shadow:0 5px 0 #C99A15;color:#5A2B00}}
.tag-r b{{font-size:24px;line-height:1.1}} .tag-r span{{font-size:14px;margin-top:3px;letter-spacing:1px;font-weight:600}}
.year-sub{{position:absolute;left:0;right:0;top:118px;text-align:center;font-size:27px;letter-spacing:8px;color:#A8552F;font-weight:700;z-index:2}}
.tag{{position:absolute;left:50%;top:170px;transform:translateX(-50%);background:#2B1608;color:#FFE2B8;font-size:24px;font-weight:700;letter-spacing:3px;padding:8px 26px;border-radius:40px;white-space:nowrap;z-index:2;box-shadow:0 4px 0 rgba(43,22,8,.18)}}
.title{{position:absolute;left:0;right:0;top:238px;text-align:center;font-weight:900;color:#2B1608;letter-spacing:5px;line-height:1.12;white-space:nowrap;text-shadow:0 4px 0 rgba(255,211,77,.5);z-index:2}}
.under{{background:linear-gradient(180deg,transparent 70%,#FFD34D 70%,#FFD34D 95%,transparent 95%);padding:0 8px}}
.sub{{position:absolute;left:36px;right:36px;top:484px;text-align:center;font-weight:900;color:#C92B18;letter-spacing:3px;white-space:nowrap;z-index:2}}
.subline{{position:absolute;left:36px;right:36px;top:554px;text-align:center;font-size:26px;color:#6B4A2E;letter-spacing:2px;font-weight:600;white-space:nowrap;overflow:hidden;z-index:2}}
.pts{{position:absolute;left:52px;right:52px;top:628px;display:grid;grid-template-columns:1fr 1fr;gap:{pts_gap}px;z-index:2}}
.pt{{background:#FFFDF9;border:2px solid #2B1608;border-radius:18px;padding:0 18px;font-weight:800;color:#2B1608;display:flex;align-items:center;gap:14px;box-shadow:5px 5px 0 #2B1608;line-height:1.2}}
.pt span{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.pt-no{{flex:none;width:36px;height:36px;border-radius:9px;background:#D8351D;color:#fff;font-style:normal;font-size:20px;font-weight:800;display:flex;align-items:center;justify-content:center}}
.foot{{position:absolute;left:0;right:0;bottom:0;height:88px;background:#2B1608;color:#FFE2B8;display:flex;align-items:center;justify-content:center;font-size:29px;letter-spacing:4px;font-weight:700;z-index:2}}
</style></head><body><div class="stage"><div class="dots"></div><div class="halo"></div><div class="halo2"></div>
<div class="top-r"><div class="year">{E(tx('main01.warm.year', D['year']))}</div><div class="tag-r"><b>{E(str(w_badge[0]))}</b><span>{E(str(w_badge[1]))}</span></div></div>
<div class="year-sub">{E(tx('main01.warm.year_sub', D['sub']))}</div>
<div class="tag">{E(tx('main01.warm.tag', D['sub']))}</div>
<div class="title" style="font-size:{FS_WARM[nc]}px"><span class="under">{E(cw)}</span></div>
<div class="sub" style="font-size:{sub_fs}px">{E(str(sub_txt or ''))}</div>
<div class="subline">{hero_desc}</div>
<div class="pts">{pts_html}</div>
<div class="foot">{E(tx('main01.warm.foot', '拍下自动发百度网盘 · 24 小时自动发货'))}</div>
</div></body></html>'''

    if style == 'edu':
        # 新布局：左上留水印安全区；核心词居中放大；下方「本套包含」左卡 + 「规格参数」右卡并排填满中部
        _vsrc = [r for r in list(tx('dversions.*.items', [[v["name"], v["desc"]] for v in versions]) or []) if len(r) >= 2][:4]
        ver_rows = ''.join(
            f'<div class="vrow"><div class="vn">{i+1:02d}</div><div class="vt"><b>{E(str(row[0]))}</b><span>{E(str(row[1]))}</span></div></div>'
            for i, row in enumerate(_vsrc))
        stats = [(E(str(a)), E(str(b))) for a, b in tx('main01.edu.stats', [[D['ver'].split(' ')[0], '套版本'], [D['vids'].split(' ')[0], f"个 {D['res']} 视频"], [D['dur'], '单首时长']])][:3]
        stat_html = ''.join(f'<div class="pstat"><b>{a}</b><span>{b}</span></div>' for a, b in stats)
        e_stamp = (list(tx('main01.edu.stamp', [['自动', '发货']])) + [['', '']])[0]
        e_stamp = (list(e_stamp) + ['', ''])[:2]
        return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:#F6F1E4;color:#1D3A33}}
.stage:before{{content:"";position:absolute;inset:0;background-image:radial-gradient(#D9D0B8 1.3px,transparent 1.3px);background-size:28px 28px;opacity:.5}}
.top{{position:absolute;left:356px;right:58px;top:46px;display:flex;justify-content:space-between;align-items:center;gap:12px;border-bottom:2px solid #1D3A33;padding-bottom:14px;font-size:20px;letter-spacing:2px;font-weight:700;white-space:nowrap}}
.top .l{{display:flex;align-items:center;gap:10px;min-width:0;overflow:hidden}} .top>div:last-child{{white-space:nowrap;flex:none;font-size:18px}} .badge{{background:#1D3A33;color:#F6F1E4;padding:6px 12px;font-size:18px;letter-spacing:2px;flex:none}}
.kicker{{position:absolute;left:40px;right:40px;top:124px;text-align:center;font-size:26px;letter-spacing:8px;color:#B07A1E;font-weight:700;z-index:2}}
.h1{{position:absolute;left:0;right:0;top:168px;line-height:1.1;font-weight:900;color:#1D3A33;letter-spacing:5px;text-align:center;white-space:nowrap;z-index:2}}
.h1 .hl{{box-shadow:inset 0 -0.22em 0 #F5C24B}}
.h1s{{position:absolute;left:40px;right:40px;top:398px;text-align:center;font-size:38px;font-weight:800;letter-spacing:3px;color:#1D3A33;z-index:2}}
.h1s small{{font-size:25px;font-weight:500;color:#5E6F69;display:block;margin-top:10px;letter-spacing:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.rule{{position:absolute;left:440px;top:492px;width:120px;height:6px;background:#F5C24B}}
.card{{position:absolute;left:52px;top:532px;width:548px;height:360px;background:#FFFDF7;border:2px solid #1D3A33;box-shadow:8px 8px 0 #1D3A33;padding:18px 24px 10px;z-index:2}}
.card h3{{font-size:25px;letter-spacing:3px;border-bottom:2px dashed #C9BFA4;padding-bottom:9px;margin-bottom:4px}}
.vrow{{display:flex;gap:14px;align-items:center;padding:9px 0;border-bottom:1px solid #EFE7D2}}
.vrow:last-child{{border-bottom:0}}
.vn{{font-size:20px;font-weight:900;color:#B07A1E;font-family:Georgia,serif;line-height:1.2;flex:none;width:28px}}
.vt{{min-width:0}} .vt b{{display:block;font-size:23px;font-weight:800;line-height:1.2;color:#1D3A33}} .vt span{{display:block;font-size:16px;color:#606F69;line-height:1.3;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.pcard{{position:absolute;right:52px;top:532px;width:296px;height:360px;background:#1D3A33;color:#F6F1E4;border-radius:14px;padding:18px 22px;box-shadow:8px 8px 0 rgba(29,58,51,.2);z-index:2}}
.ptitle{{font-size:23px;font-weight:800;letter-spacing:3px;border-bottom:1px solid rgba(246,241,228,.24);padding-bottom:11px;color:#F6F1E4}}
.pstat{{display:flex;flex-direction:column;padding:11px 0;border-bottom:1px dashed rgba(246,241,228,.16)}}
.pstat:last-child{{border-bottom:0}}
.pstat b{{font-size:38px;font-weight:900;color:#F5C24B;line-height:1.05;letter-spacing:1px}} .pstat span{{font-size:20px;color:#D4E0DA;margin-top:5px;letter-spacing:2px}}
.stamp{{position:absolute;left:516px;top:514px;width:102px;height:102px;background:#F6F1E4;border:3px solid #C0392B;border-radius:50%;color:#C0392B;display:flex;flex-direction:column;align-items:center;justify-content:center;transform:rotate(-12deg);font-weight:800;z-index:5;box-shadow:0 2px 0 rgba(192,57,43,.2)}}
.stamp b{{font-size:27px;letter-spacing:2px;line-height:1.1}} .stamp span{{font-size:14px;letter-spacing:3px;margin-top:3px;border-top:1px solid #C0392B;padding-top:3px}}
.footer{{position:absolute;left:0;right:0;bottom:0;height:72px;background:#1D3A33;color:#F6F1E4;display:flex;align-items:center;justify-content:center;font-size:25px;letter-spacing:4px;font-weight:600}}
</style></head><body><div class="stage">
<div class="top"><div class="l"><span class="badge">{E(tx('main01.edu.badge', '素材档案'))}</span><span>{E(tx('main01.edu.topmid', f"{D['year']} · {D['sub']}"))}</span></div><div>{E(tx('main01.edu.lesson', 'LESSON 01 / 清单'))}</div></div>
<div class="kicker">{E(tx('main01.edu.kicker', f"— {D['sub']}"))}</div>
<div class="h1" style="font-size:{FS_EDU[nc]}px"><span class="hl">{E(cw)}</span></div>
<div class="h1s">{E(tx('main01.edu.h1s', f"{D['year']} · {D['sub']}"))}<small>{hero_desc}</small></div>
<div class="card"><h3>{E(tx('main01.edu.card_title', '本套包含'))}</h3>{ver_rows}</div>
<div class="pcard"><div class="ptitle">{E(tx('main01.edu.param_title', '规格参数'))}</div>{stat_html}</div>
<div class="stamp"><b>{E(str(e_stamp[0]))}</b><span>{E(str(e_stamp[1]))}</span></div>
<div class="footer">{E(tx('main01.edu.footer', f"{D['res']} · 拍下自动发网盘链接"))}</div>
</div></body></html>'''

    # tool 新布局：左上留水印安全区（顶栏右移避让）；核心词超大实心居中；下方进度条面板 + 参数面板对称撑满
    bars_html = ''
    for n, v in list(tx('main01.tool.bars', [['素材完整度', '100%'], ['版本齐全度', '96%'], ['文件完整度', '92%']]) or [])[:4]:
        vs = str(v).strip()
        pct = ''.join(ch for ch in vs if ch.isdigit())[:3] or '0'
        pct = str(min(100, max(4, int(pct))))
        bars_html += (f'<div class="bar"><div class="bl"><span>{E(str(n))}</span><em>{E(vs)}</em></div>'
                      f'<div class="track"><i style="width:{pct}%"></i></div></div>')
    chips_list = list(tx('main01.tool.chips', [f"{D['res']} {D['res_full']}", f"{D['dur']} 完整时长" if D['dur'] else f"{D['vids']} 文件", f"{D['ver']}版本", f"{D['vids']}文件", '自动 发网盘']) or [])
    chips_html = ''
    for ch in chips_list[:10]:
        parts = str(ch).split(' ', 1)
        chips_html += f'<span class="chip"><b>{E(parts[0])}</b>{(" " + E(parts[1])) if len(parts) > 1 else ""}</span>'
    t_stat2 = ''.join(f'<div class="stat2"><span>{E(str(a))}</span><b>{E(str(b))}</b></div>'
                      for a, b in list(tx('main01.tool.stats', [['文件数量', f"{D['vids']} 个文件"], ['清晰度', D['res']], ['单条时长', D['dur']]]) or [])[:4])
    t_h1 = (f'<span class="out">{E(cw[:-2])}</span><span class="ac">{E(cw[-2:])}</span>' if len(cw) > 2
            else f'<span class="ac">{E(cw)}</span>')
    two_rows = len(chips_list[:10]) >= 5
    panel_top = 618 if two_rows else 556
    panel_h = 268 if two_rows else 330
    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:#0B0E13;color:#E6EDF3}}
.bg{{position:absolute;inset:0;background-image:linear-gradient(rgba(124,245,208,.055) 1px,transparent 1px),linear-gradient(90deg,rgba(124,245,208,.055) 1px,transparent 1px);background-size:40px 40px}}
.glow{{position:absolute;width:640px;height:640px;left:120px;top:-220px;background:radial-gradient(circle,rgba(124,245,208,.15),transparent 66%);filter:blur(8px)}}
.glow2{{position:absolute;width:620px;height:620px;right:-220px;bottom:-240px;background:radial-gradient(circle,rgba(200,245,96,.14),transparent 66%);filter:blur(8px)}}
.winbar{{position:absolute;left:366px;right:44px;top:44px;height:58px;background:#121821;border:1px solid #223040;border-radius:12px;display:flex;align-items:center;padding:0 18px;gap:9px;z-index:2}}
.wd{{width:11px;height:11px;border-radius:50%;background:#2E3B4B;flex:none}} .wd.g{{background:#7CF5D0}}
.wint{{margin-left:8px;font-family:Consolas,monospace;font-size:18px;color:#8FA1B8;letter-spacing:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.winr{{margin-left:auto;font-family:Consolas,monospace;font-size:17px;color:#7CF5D0;white-space:nowrap}}
.kick{{position:absolute;left:40px;right:40px;top:132px;text-align:center;font-family:Consolas,monospace;color:#7CF5D0;font-size:25px;letter-spacing:3px;z-index:2}}
.kick:before{{content:"$ ";color:#5E7288}}
.h1{{position:absolute;left:20px;right:20px;top:180px;text-align:center;font-weight:900;line-height:1.08;letter-spacing:5px;white-space:nowrap;z-index:2}}
.h1 .out{{color:#ECFFF8;text-shadow:0 0 28px rgba(124,245,208,.34)}}
.h1 .ac{{color:#C8F560;text-shadow:0 0 30px rgba(200,245,96,.3)}}
.sub{{position:absolute;left:40px;right:40px;top:418px;text-align:center;font-family:Consolas,"Noto Sans SC",monospace;font-size:28px;color:#A5B7CC;letter-spacing:2px;white-space:nowrap;overflow:hidden;z-index:2}}
.chips{{position:absolute;left:44px;right:44px;top:468px;display:flex;flex-wrap:wrap;gap:12px;justify-content:center;z-index:2}}
.chip{{border:1px solid #2E3F52;background:rgba(18,24,33,.95);color:#D6E2F0;border-radius:10px;padding:10px 20px;font-size:22px;font-family:Consolas,"Noto Sans SC",monospace;line-height:1.2;white-space:nowrap}}
.chip b{{color:#7CF5D0;font-weight:700}}
.lpanel{{position:absolute;left:44px;top:{panel_top}px;width:448px;height:{panel_h}px;background:rgba(18,24,33,.95);border:1px solid #223040;border-radius:16px;padding:20px 24px;display:flex;flex-direction:column;z-index:2}}
.panel{{position:absolute;right:44px;top:{panel_top}px;width:432px;height:{panel_h}px;background:rgba(18,24,33,.95);border:1px solid #223040;border-radius:16px;padding:20px 24px;display:flex;flex-direction:column;z-index:2}}
.ph{{font-family:Consolas,monospace;font-size:19px;color:#7C8DA3;letter-spacing:2px;font-weight:700;border-bottom:1px solid #223040;padding-bottom:12px}}
.pbody{{flex:1;display:flex;flex-direction:column;justify-content:space-evenly}}
.stat2{{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px dashed #223040}}
.stat2:last-child{{border-bottom:0}}
.stat2 span{{font-size:21px;color:#C9D6E6}} .stat2 b{{font-size:30px;color:#C8F560;font-family:Consolas,monospace;font-weight:700}}
.bar .bl{{display:flex;justify-content:space-between;font-size:21px;color:#D6E2F0;margin-bottom:10px;font-family:Consolas,"Noto Sans SC",monospace;font-weight:600}}
.bar .bl em{{font-style:normal;color:#7CF5D0;font-family:Consolas,monospace}}
.track{{height:12px;background:#1B2532;border-radius:6px;overflow:hidden}} .track i{{display:block;height:100%;background:linear-gradient(90deg,#3D8F7E,#7CF5D0);border-radius:6px}}
.bottom{{position:absolute;left:44px;right:44px;bottom:28px;display:flex;justify-content:space-between;align-items:center;z-index:2}}
.status{{display:flex;align-items:center;gap:12px;font-family:Consolas,"Noto Sans SC",monospace;font-size:23px;color:#7CF5D0;border:1px solid rgba(124,245,208,.4);background:rgba(124,245,208,.08);padding:14px 24px;border-radius:10px;font-weight:700}}
.led{{width:10px;height:10px;border-radius:50%;background:#7CF5D0;box-shadow:0 0 12px #7CF5D0}}
.barcode{{height:46px;width:250px;background:repeating-linear-gradient(90deg,#C9D6E6 0 3px,transparent 3px 6px,#C9D6E6 6px 7px,transparent 7px 11px);opacity:.65}}
</style></head><body><div class="stage"><div class="bg"></div><div class="glow"></div><div class="glow2"></div>
<div class="winbar"><span class="wd g"></span><span class="wd"></span><span class="wd"></span><span class="wint">{E(tx('main01.tool.wint', f"asset_pack_{D['year']}.exe"))}</span><span class="winr">{E(tx('main01.tool.winr', 'STATUS: READY'))}</span></div>
<div class="kick">{E(tx('main01.tool.kick', f"pack_{D['year']} --detail"))}</div>
<div class="h1" style="font-size:{FS_TOOL[nc]}px">{t_h1}</div>
<div class="sub">{E(tx('main01.tool.sub', f"// {D['sub']}"))}</div>
<div class="chips">{chips_html}</div>
<div class="lpanel"><div class="ph">{E(tx('main01.tool.lh', '[ COMPLETE CHECK ]'))}</div><div class="pbody">{bars_html}</div></div>
<div class="panel"><div class="ph">{E(tx('main01.tool.ph', '[ PACKAGE_INFO ]'))}</div><div class="pbody">{t_stat2}</div></div>
<div class="bottom"><div class="status"><span class="led"></span>{E(tx('main01.tool.status', 'AUTO_DELIVERY = ON · 百度网盘'))}</div><div class="barcode"></div></div>
</div></body></html>'''


# --------------------------------------------------------------------------- #
#  详情页（790 宽）—— 按主题拆成多张独立图：一个主题 = 一张 PNG
#  商品专属：封面 / 版本清单 / 试看预览 / 适用场景 / 常见问题
#  通用复用：发货与售后 / 购买须知(=含页脚)  ← 来自 data/common.json，渲染一次缓存
# --------------------------------------------------------------------------- #
DETAIL_CSS = {}

# --------------------------------------------------------------------------- #
#  试看预览：数量/分组/选哪个视频，全部来自 data/preview.json（可由工作台编辑）
#  每组 = 1 张详情图，组内 1~2 个画面，每个画面 = 1 个图片热点
# --------------------------------------------------------------------------- #
from preview_cfg import load_groups as load_preview_groups
PV_VARS = {
    'business': '--pv-card:linear-gradient(180deg,rgba(255,255,255,.07),rgba(255,255,255,.025));--pv-bd:rgba(242,193,78,.32);--pv-fg:#EAF1FA;--pv-sub:#A9BDD8;--pv-scr:radial-gradient(ellipse at 50% 42%,#8f1d14 0%,#4a0d0a 55%,#1d0605 100%);--pv-acc:#F2C14E;--pv-tri:#4a0d0a;--pv-note:#8FA3BD;--pv-rad:14px;--pv-tt:#FFE9B8',
    'warm': '--pv-card:#ffffff;--pv-bd:#2B1608;--pv-fg:#2B1608;--pv-sub:#6B4A2E;--pv-scr:radial-gradient(circle at 50% 45%,#F27B3D 0%,#C21F17 52%,#7A100C 100%);--pv-acc:#FFF0CF;--pv-tri:#C21F17;--pv-note:#8A6A4A;--pv-rad:20px;--pv-tt:#FFF0CF',
    'edu': '--pv-card:#FFFDF7;--pv-bd:#1D3A33;--pv-fg:#1D3A33;--pv-sub:#5E6F69;--pv-scr:radial-gradient(circle at 50% 45%,#28564B 0%,#16362F 55%,#0C211C 100%);--pv-acc:#F5C24B;--pv-tri:#16362F;--pv-note:#6B7A6E;--pv-rad:6px;--pv-tt:#F5C24B',
    'tool': '--pv-card:#111720;--pv-bd:#223040;--pv-fg:#E6EDF3;--pv-sub:#93A6BC;--pv-scr:radial-gradient(circle at 50% 48%,#12373A 0%,#0A1A22 60%,#05080C 100%);--pv-acc:#7CF5D0;--pv-tri:#0A1A22;--pv-note:#6E8899;--pv-rad:12px;--pv-tt:#C8F560',
}
PV_CSS = '''
.pvsec{@@vars@@;padding-top:36px;padding-bottom:32px}
.pvsec .h2{margin-bottom:16px}
.pvbadge{display:inline-block;font-size:15px;font-weight:500;color:var(--pv-sub);letter-spacing:1px;margin-left:6px}
.pvpair{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.pvpair.single{grid-template-columns:1fr}
.pvpair.single .pvscreen{height:300px}
.pvcard{background:var(--pv-card);border:2px solid var(--pv-bd);border-radius:var(--pv-rad);padding:12px}
.pvmeta{margin:0 2px 10px}
.pvname{font-size:23px;font-weight:800;color:var(--pv-fg);line-height:1.25;letter-spacing:.5px;white-space:nowrap}
.pvspec{font-size:13px;color:var(--pv-sub);margin-top:3px;font-family:Consolas,monospace;letter-spacing:1px}
.pvscreen{position:relative;height:258px;border-radius:10px;overflow:hidden;background:var(--pv-scr);cursor:pointer}
.pvscreen .grid{position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.06) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.06) 1px,transparent 1px);background-size:28px 28px}
.pvscreen .glow{position:absolute;left:50%;top:54%;width:240px;height:150px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(255,215,140,.34),transparent 70%)}
.pvscreen .ptop{position:absolute;left:12px;right:12px;top:10px;display:flex;justify-content:space-between;font-size:13px;letter-spacing:1.5px;color:var(--pv-acc);font-family:Consolas,monospace}
.pvscreen .ptit{position:absolute;left:0;right:0;top:42px;text-align:center;font-size:40px;font-weight:900;letter-spacing:4px;color:var(--pv-tt);text-shadow:0 4px 14px rgba(0,0,0,.4);line-height:1.1}
.pvscreen .pplay{position:absolute;left:50%;top:56%;transform:translate(-50%,-50%);width:66px;height:66px;border-radius:50%;background:var(--pv-acc);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 10px rgba(255,255,255,.13)}
.pvscreen .pplay i{width:0;height:0;border-left:22px solid var(--pv-tri);border-top:13px solid transparent;border-bottom:13px solid transparent;margin-left:6px}
.pvscreen .ptip{position:absolute;left:0;right:0;bottom:13px;text-align:center;font-size:17px;font-weight:700;letter-spacing:2px;color:#fff;text-shadow:0 2px 8px rgba(0,0,0,.55)}
.pvfoot{font-size:14px;color:var(--pv-note);text-align:center;margin-top:12px;letter-spacing:1px}
'''

# 通用试看图：4 套风格各 1 张（播放图标 + 「点我试看」），所有商品共用，不再按商品渲染试看页。
# 透明热点框固定在图片正中间：宽高各占 56%，左上角 (22%, 22%) —— 自动上传直接按这组坐标加热点即可。
TRIAL_W, TRIAL_H = 790, 440                                   # CSS 逻辑尺寸（输出宽 1440）
TRIAL_HOTSPOT = {'x': 0.22, 'y': 0.22, 'w': 0.56, 'h': 0.56}
TRIAL_TIP = '点我试看'

TRIAL_CSS = '''
.pvsec.pvgen{position:relative;width:790px;height:440px;padding:0;overflow:hidden;background:var(--pv-scr)}
.pvgen .grid{position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.07) 1px,transparent 1px);background-size:34px 34px}
.pvgen .glow{position:absolute;left:50%;top:50%;width:440px;height:250px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(255,215,140,.40),transparent 70%)}
.pvgen .btn{position:absolute;left:50%;top:42%;transform:translate(-50%,-50%);width:118px;height:118px;border-radius:50%;background:var(--pv-acc);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 18px rgba(255,255,255,.15),0 16px 44px rgba(0,0,0,.35)}
.pvgen .btn i{width:0;height:0;border-left:40px solid var(--pv-tri);border-top:23px solid transparent;border-bottom:23px solid transparent;margin-left:10px}
.pvgen .trial-tip{position:absolute;left:0;right:0;top:64%;text-align:center;font-size:42px;font-weight:900;letter-spacing:10px;color:var(--pv-tt);text-shadow:0 4px 16px rgba(0,0,0,.45);line-height:1.2}
'''


def trial_body():
    """通用试看图（不含任何商品专属文字）：播放图标 + 「点我试看」。"""
    return ('<div class="pvsec pvgen"><div class="grid"></div><div class="glow"></div>'
            f'<div class="btn"><i></i></div><div class="trial-tip">{E(TRIAL_TIP)}</div></div>')


def detail_parts(style):
    c = CONTENT
    versions = c['versions']
    # ---- 可编辑文字（data/texts.json 覆盖，工作台「文字编辑」）----
    vpairs = tx('dversions.*.items', [[v['name'], v['desc']] for v in versions])
    ver_cards = ''
    for i, row in enumerate(vpairs):
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        tag = versions[i]['tag'] if i < len(versions) and versions[i].get('tag') else ''
        ver_cards += f'<div class="ver"><div class="vh"><span class="vtag">{E(tag)}</span><b>{E(str(row[0]))}</b></div><p>{E(str(row[1]))}</p></div>'
    scene_tags = ''.join(f'<span class="scene">{E(str(s))}</span>' for s in tx('dscenes.*.items', c['scenes']))
    delivery_items = ''.join(f'<li><i>{i+1:02d}</i><span>{E(str(d))}</span></li>' for i, d in enumerate(tx('delivery.*.items', COMMON['delivery'])))
    notice_items = ''.join(f'<li>{E(str(n))}</li>' for n in tx('notices.*.items', COMMON['notices']))
    faq_items = ''.join(f'<div class="qa"><div class="q">Q · {E(str(x[0]))}</div><div class="a">{E(str(x[1]))}</div></div>'
                        for x in tx('dfaq.*.items', [[x['q'], x['a']] for x in c['faq']]) if len(x) >= 2)
    versions_anchor = f'''<div class="vers">{ver_cards}</div>'''
    T_VERS = E(str(tx('dversions.*.title', '版本清单')))
    T_SCENES = E(str(tx('dscenes.*.title', '适用场景')))
    T_FAQ = E(str(tx('dfaq.*.title', '常见问题')))
    T_DELIV = E(str(tx('delivery.*.title', '发货与售后')))
    T_NOTICE = E(str(tx('notices.*.title', '购买须知')))
    F_LINE1 = E(str(tx('footer.*.line1', COMMON['footer']['line1'])))
    F_LINE2 = E(str(tx('footer.*.line2', COMMON['footer']['line2'])))

    if style == 'business':
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#061427;color:#EAF1FA;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;height:560px;overflow:hidden;background:radial-gradient(ellipse 120% 90% at 50% 0%,#1d4f8c 0%,#0c2545 55%,#061427 100%);text-align:center}
.hero .beam{position:absolute;top:-120px;width:260px;height:760px;background:linear-gradient(180deg,rgba(242,193,78,.28),transparent 70%);filter:blur(8px)}
.hero .bl{left:-30px;transform:rotate(18deg)} .hero .br{right:-30px;transform:rotate(-18deg)}
.hero .frame{position:absolute;inset:22px;border:1px solid rgba(242,193,78,.4)}
.hero .in{position:relative;padding:58px 40px 0}
.kick{display:inline-block;border:1px solid rgba(242,193,78,.7);color:#F2C14E;border-radius:24px;padding:6px 20px;font-size:19px;letter-spacing:4px}
.hero h1{font-size:94px;line-height:1.12;font-weight:900;letter-spacing:10px;margin-top:20px;background:linear-gradient(180deg,#FFF2C6,#F7D374 40%,#D9A031 78%,#B77E1A);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero h2{font-size:36px;letter-spacing:7px;font-weight:500;margin-top:8px}
.hero p{font-size:22px;color:#A9BDD8;letter-spacing:3px;margin-top:16px}
.wave{position:absolute;left:0;right:0;bottom:-2px;height:70px;background:#061427;clip-path:polygon(0 60%,100% 0,100% 100%,0 100%)}
.sec{padding:44px 48px 8px}
.h2{display:flex;align-items:center;gap:14px;font-size:32px;font-weight:800;letter-spacing:2px;margin-bottom:24px}
.h2 i{font-style:normal;font-family:Georgia,serif;color:#F2C14E;font-size:26px;border-bottom:2px solid #F2C14E;padding-bottom:2px}
.h2:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(242,193,78,.5),transparent)}
.vers{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.ver{background:linear-gradient(180deg,rgba(255,255,255,.07),rgba(255,255,255,.025));border:1px solid rgba(242,193,78,.25);border-radius:12px;padding:22px 22px 20px}
.vh{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.vtag{font-size:16px;color:#061427;background:#F2C14E;padding:2px 10px;border-radius:4px;font-weight:700}
.vh b{font-size:27px;font-weight:700}
.ver p{font-size:19px;color:#A9BDD8;line-height:1.6;margin-top:10px}
.poster{position:relative;display:block;height:388px;border-radius:14px;overflow:hidden;text-decoration:none;color:#fff;background:radial-gradient(ellipse at 50% 40%,#8f1d14 0%,#4a0d0a 55%,#1d0605 100%);border:1px solid rgba(242,193,78,.35)}
.p-grid{position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.05) 1px,transparent 1px);background-size:34px 34px}
.p-glow{position:absolute;left:50%;top:52%;width:380px;height:220px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(255,190,80,.32),transparent 70%);filter:blur(4px)}
.p-top{position:absolute;left:24px;right:24px;top:20px;display:flex;justify-content:space-between;font-size:17px;letter-spacing:3px;color:#F2C14E}
.p-time{font-family:Consolas,monospace}
.p-year{position:absolute;left:0;right:0;top:38px;text-align:center;font-size:160px;font-weight:900;color:rgba(255,225,170,.16);letter-spacing:8px;line-height:1}
.p-title{position:absolute;left:0;right:0;top:104px;text-align:center;font-size:64px;font-weight:900;letter-spacing:8px;color:#FFE9B8;text-shadow:0 4px 18px rgba(0,0,0,.5)}
.p-play{position:absolute;left:50%;top:206px;transform:translateX(-50%);width:86px;height:86px;border-radius:50%;background:rgba(255,255,255,.92);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 12px rgba(255,255,255,.14)}
.tri{width:0;height:0;border-left:26px solid #8f1d14;border-top:16px solid transparent;border-bottom:16px solid transparent;margin-left:7px}
.p-tip{position:absolute;left:0;right:0;bottom:44px;text-align:center;font-size:27px;font-weight:700;letter-spacing:3px;text-shadow:0 2px 10px rgba(0,0,0,.6)}
.p-note{position:absolute;left:0;right:0;bottom:16px;text-align:center;font-size:15px;color:#D9B98C;letter-spacing:1px}
.after-tip{font-size:17px;color:#8FA3BD;text-align:center;margin-top:12px}
.scenes{display:flex;flex-wrap:wrap;gap:12px}
.scene{border:1px solid rgba(242,193,78,.4);background:rgba(242,193,78,.07);color:#F0D89A;padding:11px 20px;border-radius:30px;font-size:21px}
.deliv{list-style:none;display:flex;flex-direction:column;gap:12px}
.deliv li{display:flex;align-items:center;gap:14px;background:rgba(255,255,255,.045);border-left:3px solid #F2C14E;padding:16px 18px;border-radius:0 10px 10px 0;font-size:22px}
.deliv i{font-style:normal;font-family:Consolas,monospace;color:#F2C14E;font-size:18px}
.notice{background:rgba(255,255,255,.04);border:1px dashed rgba(242,193,78,.35);border-radius:12px;padding:22px 26px}
.notice li{font-size:20px;color:#C2D2E6;line-height:1.7;margin-left:20px}
.qa{border-bottom:1px solid rgba(255,255,255,.08);padding:18px 0}
.qa:last-child{border:0}
.q{font-size:23px;font-weight:700;color:#F2C14E}.a{font-size:20px;color:#B9C9DE;line-height:1.7;margin-top:8px}
.foot{margin-top:46px;background:linear-gradient(90deg,#E7B23F,#F6D078 50%,#E7B23F);color:#0A1E38;text-align:center;padding:30px 20px 34px}
.foot b{font-size:30px;letter-spacing:3px;display:block}
.foot span{font-size:19px;display:block;margin-top:8px;letter-spacing:2px}
'''
    elif style == 'warm':
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#FFF4E4;color:#2B1608;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;height:520px;background:radial-gradient(circle at 50% 28%,#F0562F 0%,#D8351D 48%,#A91912 100%);color:#fff;text-align:center;overflow:hidden;border-radius:0 0 46px 46px}
.hero:before{content:"";position:absolute;inset:18px;border:1px dashed rgba(255,236,200,.4);border-radius:0 0 34px 34px}
.hero .in{position:relative;padding:56px 40px 0}
.hero .yr{font-size:130px;font-weight:900;line-height:1;color:#FFF0CF;letter-spacing:10px;text-shadow:0 6px 0 rgba(120,10,8,.25)}
.pill{display:inline-block;margin-top:14px;background:#2B1608;color:#FFE2B8;border-radius:30px;padding:8px 24px;font-size:21px;letter-spacing:3px}
.hero h1{font-size:66px;font-weight:900;line-height:1.22;margin-top:18px;letter-spacing:1px}
.hero h1 .mark{background:linear-gradient(180deg,transparent 55%,#FFD34D 55%,#FFD34D 92%,transparent 92%);color:#2B1608;padding:0 10px}
.hero p{font-size:23px;color:#FFE2B8;margin-top:16px;letter-spacing:3px}
.sec{padding:44px 44px 6px}
.h2{font-size:32px;font-weight:900;letter-spacing:1px;margin-bottom:22px;display:flex;align-items:center;gap:12px}
.h2:before{content:"";width:14px;height:32px;border-radius:6px;background:#D8351D;display:inline-block}
.vers{display:flex;flex-direction:column;gap:14px}
.ver{background:#fff;border:2px solid #2B1608;border-radius:18px;padding:20px 22px;box-shadow:4px 4px 0 #2B1608}
.vh{display:flex;align-items:center;gap:10px}
.vtag{font-size:16px;background:#FFD34D;border:1.5px solid #2B1608;border-radius:20px;padding:2px 12px;font-weight:700}
.vh b{font-size:27px}
.ver p{font-size:19px;color:#6B4A2E;margin-top:8px;line-height:1.6}
.poster{position:relative;display:block;height:380px;border-radius:24px;overflow:hidden;text-decoration:none;color:#fff;background:radial-gradient(circle at 50% 45%,#F27B3D 0%,#C21F17 52%,#7A100C 100%);border:3px solid #2B1608;box-shadow:6px 6px 0 #2B1608}
.p-grid{display:none}
.p-glow{position:absolute;left:50%;top:50%;width:340px;height:240px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(255,236,170,.45),transparent 70%)}
.p-top{position:absolute;left:22px;right:22px;top:18px;display:flex;justify-content:space-between;font-size:17px;letter-spacing:2px;color:#FFEBC2}
.p-time{font-family:Consolas,monospace}
.p-year{position:absolute;left:0;right:0;top:38px;text-align:center;font-size:150px;font-weight:900;color:rgba(255,240,207,.2);letter-spacing:8px;line-height:1}
.p-title{position:absolute;left:0;right:0;top:96px;text-align:center;font-size:62px;font-weight:900;letter-spacing:6px;color:#FFF0CF;text-shadow:0 4px 0 rgba(80,8,5,.35)}
.p-play{position:absolute;left:50%;top:196px;transform:translateX(-50%);width:88px;height:88px;border-radius:50%;background:#FFF0CF;border:3px solid #2B1608;display:flex;align-items:center;justify-content:center;box-shadow:4px 4px 0 #2B1608}
.tri{width:0;height:0;border-left:26px solid #C21F17;border-top:16px solid transparent;border-bottom:16px solid transparent;margin-left:7px}
.p-tip{position:absolute;left:0;right:0;bottom:40px;text-align:center;font-size:27px;font-weight:800;letter-spacing:2px;color:#FFF0CF;text-shadow:0 2px 6px rgba(0,0,0,.4)}
.p-note{position:absolute;left:0;right:0;bottom:14px;text-align:center;font-size:14px;color:#FFD9A8}
.after-tip{font-size:17px;color:#8A6A4A;text-align:center;margin-top:12px}
.scenes{display:flex;flex-wrap:wrap;gap:12px}
.scene{background:#fff;border:2px solid #2B1608;border-radius:30px;padding:9px 22px;font-size:21px;font-weight:600;box-shadow:3px 3px 0 #2B1608}
.deliv{list-style:none;display:flex;flex-direction:column;gap:12px}
.deliv li{display:flex;align-items:center;gap:14px;background:#fff;border-radius:16px;padding:16px 20px;font-size:22px;border:2px solid #F0D9BC}
.deliv i{font-style:normal;width:38px;height:38px;border-radius:50%;background:#FFD34D;color:#2B1608;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:17px}
.notice{background:#FFE9CE;border-radius:18px;padding:20px 26px}
.notice li{font-size:20px;color:#6B4A2E;line-height:1.75;margin-left:20px}
.qa{background:#fff;border:2px solid #F0D9BC;border-radius:16px;padding:18px 22px;margin-bottom:12px}
.q{font-size:23px;font-weight:800;color:#B8251A}.a{font-size:20px;color:#5E4630;line-height:1.7;margin-top:8px}
.foot{margin-top:46px;background:#2B1608;color:#FFE2B8;text-align:center;padding:28px 20px 34px;border-radius:36px 36px 0 0}
.foot b{font-size:30px;letter-spacing:2px;display:block}
.foot span{font-size:19px;display:block;margin-top:8px;opacity:.85}
'''
    elif style == 'edu':
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#F6F1E4;color:#1D3A33;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;padding:46px 46px 36px;border-bottom:3px solid #1D3A33;overflow:hidden}
.hero:before{content:"01";position:absolute;right:26px;top:36px;font-size:220px;font-weight:900;color:#E9E0C9;line-height:1;letter-spacing:-10px}
.hero .in{position:relative}
.kick{display:inline-block;background:#1D3A33;color:#F6F1E4;font-size:18px;letter-spacing:4px;padding:5px 14px}
.hero h1{font-size:62px;font-weight:900;line-height:1.28;margin-top:20px;letter-spacing:1px}
.hero h1 .hl{box-shadow:inset 0 -24px 0 #F5C24B}
.hero .sub{font-size:28px;font-weight:700;margin-top:16px}
.hero p{font-size:20px;color:#5E6F69;margin-top:10px;letter-spacing:2px}
.hero .meta{display:flex;gap:28px;margin-top:26px}
.meta div{border-top:2px solid #1D3A33;padding-top:8px;font-size:18px;color:#42564F}
.meta b{display:block;font-size:34px;color:#1D3A33;font-family:Georgia,serif}
.sec{padding:40px 46px 6px}
.h2{font-size:30px;font-weight:900;letter-spacing:1px;display:flex;align-items:center;gap:12px;margin-bottom:22px}
.h2 i{font-style:normal;font-family:Georgia,serif;color:#B07A1E;font-size:23px;border-bottom:2px solid #B07A1E}
.h2:after{content:"";flex:1;height:2px;background:#DED3B8}
.vers{display:flex;flex-direction:column;gap:0;background:#FFFDF7;border:2px solid #1D3A33;box-shadow:8px 8px 0 #1D3A33}
.ver{display:flex;gap:18px;padding:20px 24px;border-bottom:2px dashed #D9CFB5;align-items:flex-start}
.ver:last-child{border-bottom:0}
.vtag{flex:none;font-size:16px;background:#F5C24B;border:1.5px solid #1D3A33;padding:2px 10px;border-radius:4px;font-weight:800;margin-top:3px}
.vh b{font-size:26px}
.ver p{font-size:19px;color:#53665F;line-height:1.6;margin-top:6px}
.poster{position:relative;display:block;height:380px;border-radius:6px;overflow:hidden;text-decoration:none;color:#F6F1E4;background:radial-gradient(circle at 50% 45%,#28564B 0%,#16362F 55%,#0C211C 100%);border:3px solid #1D3A33;box-shadow:8px 8px 0 #1D3A33}
.p-grid{position:absolute;inset:0;background-image:linear-gradient(rgba(246,241,228,.06) 2px,transparent 2px),linear-gradient(90deg,rgba(246,241,228,.06) 2px,transparent 2px);background-size:38px 38px}
.p-glow{position:absolute;left:50%;top:52%;width:360px;height:220px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(245,194,75,.28),transparent 70%)}
.p-top{position:absolute;left:22px;right:22px;top:18px;display:flex;justify-content:space-between;font-size:17px;letter-spacing:3px;color:#F5C24B}
.p-time{font-family:Consolas,monospace}
.p-year{position:absolute;left:0;right:0;top:42px;text-align:center;font-size:150px;font-weight:900;color:rgba(245,194,75,.16);letter-spacing:6px;line-height:1}
.p-title{position:absolute;left:0;right:0;top:104px;text-align:center;font-size:60px;font-weight:900;letter-spacing:8px;color:#F5C24B}
.p-play{position:absolute;left:50%;top:202px;transform:translateX(-50%);width:86px;height:86px;border-radius:50%;background:#F5C24B;display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 10px rgba(245,194,75,.2)}
.tri{width:0;height:0;border-left:26px solid #16362F;border-top:16px solid transparent;border-bottom:16px solid transparent;margin-left:7px}
.p-tip{position:absolute;left:0;right:0;bottom:42px;text-align:center;font-size:26px;font-weight:800;letter-spacing:3px}
.p-note{position:absolute;left:0;right:0;bottom:15px;text-align:center;font-size:14px;color:#B9C9B4}
.after-tip{font-size:17px;color:#6B7A6E;text-align:center;margin-top:14px}
.scenes{display:flex;flex-wrap:wrap;gap:10px}
.scene{border:2px solid #1D3A33;background:#FFFDF7;padding:9px 18px;font-size:20px;font-weight:600}
.deliv{list-style:none;background:#FFFDF7;border:2px solid #1D3A33;padding:8px 24px}
.deliv li{display:flex;gap:14px;align-items:baseline;padding:14px 0;border-bottom:1px dashed #D9CFB5;font-size:21px}
.deliv li:last-child{border:0}
.deliv i{font-style:normal;font-family:Georgia,serif;color:#B07A1E;font-weight:800}
.notice{background:#FBF0DA;border-left:8px solid #F5C24B;padding:20px 26px}
.notice li{font-size:19px;color:#4F5F59;line-height:1.8;margin-left:20px}
.qa{border-bottom:2px dashed #D9CFB5;padding:16px 0}
.q{font-size:22px;font-weight:800}.q:before{content:"Q ";color:#B07A1E;font-family:Georgia,serif}
.a{font-size:19px;color:#53665F;line-height:1.7;margin-top:6px}.a:before{content:"A ";color:#B07A1E;font-family:Georgia,serif;font-weight:800}
.foot{margin-top:44px;background:#1D3A33;color:#F6F1E4;text-align:center;padding:26px 20px 32px}
.foot b{font-size:28px;letter-spacing:3px;display:block}
.foot span{font-size:18px;display:block;margin-top:8px;opacity:.85;letter-spacing:1px}
'''
    else:  # tool
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#0B0E13;color:#E6EDF3;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;height:500px;overflow:hidden;background:radial-gradient(circle at 20% 0%,rgba(124,245,208,.16),transparent 55%),#0B0E13;border-bottom:1px solid #1E2A38}
.hero:before{content:"";position:absolute;inset:0;background-image:linear-gradient(rgba(124,245,208,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(124,245,208,.05) 1px,transparent 1px);background-size:38px 38px}
.hero .in{position:relative;padding:48px 46px 0}
.kick{font-family:Consolas,monospace;color:#7CF5D0;font-size:18px;letter-spacing:2px}
.kick:before{content:"$ ";color:#5E7288}
.hero h1{font-size:92px;font-weight:900;line-height:1.12;margin-top:22px;letter-spacing:1px}
.hero h1 .out{color:transparent;-webkit-text-stroke:2px #7CF5D0}
.hero h1 .ac{color:#C8F560}
.hero p{font-family:Consolas,"Noto Sans SC",monospace;font-size:21px;color:#93A6BC;margin-top:20px}
.hero .chips{display:flex;gap:10px;flex-wrap:wrap;margin-top:24px}
.chip{border:1px solid #2E3F52;background:#121821;border-radius:8px;padding:8px 14px;font-size:18px;color:#C9D6E6;font-family:Consolas,"Noto Sans SC",monospace}
.chip b{color:#7CF5D0}
.sec{padding:42px 46px 6px}
.h2{font-family:Consolas,"Noto Sans SC",monospace;font-size:25px;letter-spacing:1px;color:#7CF5D0;margin-bottom:20px}
.h2:before{content:"## ";color:#3D5A6E}
.vers{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.ver{background:#111720;border:1px solid #223040;border-radius:12px;padding:18px 20px}
.vh{display:flex;align-items:center;gap:10px}
.vtag{font-family:Consolas,monospace;font-size:14px;color:#0B0E13;background:#7CF5D0;padding:2px 8px;border-radius:4px;font-weight:800}
.vh b{font-size:23px}
.ver p{font-size:18px;color:#8FA3BA;line-height:1.6;margin-top:8px}
.poster{position:relative;display:block;height:380px;border-radius:12px;overflow:hidden;text-decoration:none;color:#E6EDF3;background:radial-gradient(circle at 50% 48%,#12373A 0%,#0A1A22 60%,#05080C 100%);border:1px solid #2A4A55}
.p-grid{position:absolute;inset:0;background-image:linear-gradient(rgba(124,245,208,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(124,245,208,.07) 1px,transparent 1px);background-size:30px 30px}
.p-glow{position:absolute;left:50%;top:50%;width:360px;height:220px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(124,245,208,.24),transparent 70%)}
.p-top{position:absolute;left:20px;right:20px;top:16px;display:flex;justify-content:space-between;font-family:Consolas,monospace;font-size:16px;letter-spacing:1px;color:#7CF5D0}
.p-year{position:absolute;left:0;right:0;top:40px;text-align:center;font-family:Consolas,monospace;font-size:150px;font-weight:900;color:rgba(124,245,208,.12);line-height:1}
.p-title{position:absolute;left:0;right:0;top:104px;text-align:center;font-size:58px;font-weight:900;letter-spacing:8px;color:#C8F560}
.p-play{position:absolute;left:50%;top:200px;transform:translateX(-50%);width:84px;height:84px;border-radius:50%;border:2px solid #7CF5D0;background:rgba(11,14,19,.7);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 10px rgba(124,245,208,.1)}
.tri{width:0;height:0;border-left:24px solid #7CF5D0;border-top:15px solid transparent;border-bottom:15px solid transparent;margin-left:6px}
.p-tip{position:absolute;left:0;right:0;bottom:42px;text-align:center;font-size:25px;font-weight:700;letter-spacing:2px;color:#E6EDF3}
.p-note{position:absolute;left:0;right:0;bottom:14px;text-align:center;font-family:Consolas,"Noto Sans SC",monospace;font-size:14px;color:#6E8899}
.after-tip{font-size:16px;color:#6E8899;text-align:center;margin-top:12px;font-family:Consolas,"Noto Sans SC",monospace}
.scenes{display:flex;flex-wrap:wrap;gap:10px}
.scene{border:1px solid #2E3F52;background:#111720;border-radius:8px;padding:9px 18px;font-size:20px;color:#C9D6E6}
.deliv{list-style:none;border:1px solid #223040;border-radius:12px;overflow:hidden}
.deliv li{display:flex;gap:14px;align-items:center;padding:16px 20px;border-bottom:1px solid #1B2532;font-size:21px;background:#111720}
.deliv li:last-child{border:0}
.deliv i{font-style:normal;font-family:Consolas,monospace;color:#7CF5D0;font-size:17px}
.notice{background:#111720;border:1px dashed #2E3F52;border-radius:12px;padding:20px 26px}
.notice li{font-size:19px;color:#9DB1C6;line-height:1.8;margin-left:20px}
.qa{border-bottom:1px solid #1B2532;padding:16px 0}
.q{font-family:Consolas,"Noto Sans SC",monospace;font-size:22px;font-weight:700;color:#7CF5D0}
.a{font-size:19px;color:#9DB1C6;line-height:1.7;margin-top:6px}
.foot{margin-top:44px;background:#0F1A1F;border-top:1px solid #2A4A55;color:#E6EDF3;text-align:center;padding:28px 20px 34px}
.foot b{font-family:Consolas,"Noto Sans SC",monospace;font-size:26px;letter-spacing:2px;display:block;color:#7CF5D0}
.foot span{font-size:18px;display:block;margin-top:8px;color:#8FA3BA;font-family:Consolas,"Noto Sans SC",monospace}
'''

    d_desc = E(tx('dhero.*.hero_desc', CONTENT['hero_desc']))
    d_kicks = {'business': f"{D['year']} · {D['sub']}", 'warm': f"{D['year']} · {D['res']}",
               'edu': f"素材档案 · {D['sub']}", 'tool': f"pack_{D['year']} --detail"}
    if style == 'tool':
        kicker = E(tx('dhero.tool.kick', f"pack_{D['year']} --detail"))   # 工具类命令行只渲染一次
    else:
        kicker = E(tx(f'dhero.{style}.kicker', d_kicks[style]))
    if style == 'business':
        hero_tail = (f'<h1>{html_lines(tx("dhero.business.h1", f"{D['year']}\n{D['core']}"))}</h1>'
                     f'<h2>{E(tx("main01.*.subtitle", CONTENT["subtitle"]))}</h2><p>{d_desc}</p>')
    elif style == 'warm':
        hero_tail = (f'<div class="yr">{E(tx("dhero.warm.yr", D['year']))}</div>'
                     f'<div class="pill">{E(tx("dhero.warm.pill", f"{D['ver']} · 多版本合集"))}</div>'
                     f'<h1>{html_lines(tx("dhero.warm.h1", f"{D['core']}\n{D['sub']}"), "mark")}</h1><p>{d_desc}</p>')
    elif style == 'edu':
        _e = str(tx('dhero.edu.h1', f"{D['year']}\n{D['core']} {D['sub']}")).split('\n')
        _e2 = (_e[1] if len(_e) > 1 else '').split(' ', 1)
        _e1_html = f'{E(_e[0])}<br><span class="hl">{E(_e2[0])}</span>{(" " + E(_e2[1])) if len(_e2) > 1 else ""}'
        hero_tail = (f'<h1>{_e1_html}</h1><div class="sub">{E(tx("dhero.edu.sub", D['core']))}</div><p>{d_desc}</p>')
    else:
        _t = str(tx('dhero.tool.h1', D['core'])).split('\n')
        _t1 = E(_t[0]) if _t else ''
        _t2 = _t[1] if len(_t) > 1 else ''
        _t_html = (_t1 + '<br>' + (f'<span class="out">{E(_t2[:-2])}</span><span class="ac">{E(_t2[-2:])}</span>' if len(_t2) > 2 else f'<span class="ac">{E(_t2)}</span>'))
        hero_tail = (f'<h1>{_t_html}</h1><p>{E(tx("dhero.tool.sub", f"// {D['core']} · {D['sub']}"))}</p>')

    def _chips_html(items):
        out = ''
        for ch in items:
            parts = str(ch).split(' ', 1)
            out += f'<span class="chip"><b>{E(parts[0])}</b>{(" " + E(parts[1])) if len(parts) > 1 else ""}</span>'
        return out

    extra = ''
    if style == 'edu':
        rows = tx('dhero.edu.meta', [[D['ver'], '版本合集'], [D['vids'], f"{D['res']} 视频"], [D['dur'], '单首时长'], [D['res'], '全高清画质']])
        extra = '<div class="meta">' + ''.join(f'<div><b>{E(str(row[0]))}</b>{E(str(row[1]))}</div>' for row in rows if isinstance(row, (list, tuple)) and len(row) >= 2) + '</div>'
    if style == 'tool':
        extra = f'<div class="chips">{_chips_html(tx("dhero.tool.chips", [f"{D['res']} {D['res_full']}", f"{D['dur']} 时长" if D['dur'] else '完整素材', f"{D['ver']}版本", f"{D['vids']}文件", '自动 发货']))}</div>'
    if style == 'business':
        chips = tx('dhero.business.chips', [f"{D['res']} 高清", f"{D['ver']}版本", '自动发货'])
        extra = '<div class="meta" style="display:flex;gap:18px;justify-content:center;margin-top:26px">' + ''.join(
            f'<span class="chip" style="border:1px solid rgba(242,193,78,.45);border-radius:8px;padding:8px 18px;font-size:20px;color:#F2C14E">{E(str(c))}</span>' for c in chips) + '</div>'

    css += PV_CSS.replace('@@vars@@', PV_VARS[style]) + TRIAL_CSS
    DETAIL_CSS[style] = css
    num = (lambda i: f'<i>{i:02d}</i> ') if style in ('business', 'edu') else (lambda i: '')

    hero_body = f'<header class="hero"><div class="in"><div class="kick">{kicker}</div>{hero_tail}{extra}</div></header>'

    pgroups = load_preview_groups()
    vid_map = {v['file']: v for v in HOT_DETAIL_VIDEOS}
    parts = [
        dict(key='hero', title='封面', common=False, hotspot=False, body=hero_body),
        dict(key='versions', title='版本清单', common=False, hotspot=False,
             body=f'<section class="sec"><div class="h2">{num(2)}{T_VERS}</div><div class="versions">{versions_anchor}</div></section>'),
    ]
    gno = 0
    for g in pgroups:
        for it in g['items']:
            gno += 1
            entry = {'label': f"{g['name']} · {it['label']}", 'no': gno, 'video': it['video']}
            src = vid_map.get(it['video'])
            if src:
                entry['source_detail'] = src.get('detail_index')
            # 通用试看图：同一风格所有商品共用 1 张（播放图标 + 点我试看），热点框固定在图片正中
            parts.append(dict(key=f'preview_{gno:02d}', title=f'试看预览 {gno:02d}', common=True,
                              generic_preview=True, hotspot=True, hot_videos=[entry], body=''))
    parts += [
        dict(key='scenes', title='适用场景', common=False, hotspot=False,
             body=f'<section class="sec"><div class="h2">{num(4)}{T_SCENES}</div><div class="scenes">{scene_tags}</div></section>'),
        dict(key='faq', title='常见问题', common=False, hotspot=False,
             body=f'<section class="sec"><div class="h2">{num(5)}{T_FAQ}</div>{faq_items}</section>'),
        dict(key='delivery', title='发货与售后', common=True, hotspot=False,
             body=f'<section class="sec"><div class="h2">{num(6)}{T_DELIV}</div><ul class="deliv">{delivery_items}</ul></section>'),
        dict(key='notices', title='购买须知', common=True, hotspot=False,
             body=f'<section class="sec" style="padding-bottom:8px"><div class="h2">{num(7)}{T_NOTICE}</div><ul class="notice">{notice_items}</ul></section>'
                  f'<footer class="foot"><b>{F_LINE1}</b><span>{F_LINE2}</span></footer>'),
    ]
    return parts


def _detail_page(style, body):
    """单主题独立成页：790 宽、背景铺满、上下留白统一。"""
    css = DETAIL_CSS[style] + '\nbody{margin:0}\n.sec{padding-top:42px;padding-bottom:48px}\n'
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css}</style></head><body>{body}</body></html>'


RENDER_VER = 'v6-1440'
try:
    # 模板/渲染代码变了就视为缓存失效（避免改了模板还复用旧图）
    _SRC_STAMP = '|'.join(str(int(os.path.getmtime(os.path.join(os.path.dirname(os.path.abspath(__file__)), f))))
                          for f in ('render.py', 'main_extra.py', 'tpl.py'))
except Exception:
    _SRC_STAMP = ''
# 输出尺寸：官方要求主图与详情宽度不小于 1440px。
# 模板仍按 CSS 逻辑宽度排版（主图 1000、详情 790），截图时用 device_scale_factor 放大到目标像素，文字矢量放大不发虚。
MAIN_OUT = 1440            # 主图 1440×1440
DETAIL_OUT = 1440          # 详情宽 1440（高度按内容等比）
DSF_MAIN = MAIN_OUT / 1000
DSF_DETAIL = DETAIL_OUT / 790
TRYVIEW = any(part.get('hotspot') for part in detail_parts(STYLES[0]['id']))
WHITE_MODE = 'tryview' if TRYVIEW else 'normal'
WHITE_TIP = str(tx('whitebg.tryview', '详情页可点击试看')) if TRYVIEW else str(tx('whitebg.normal', '更多介绍请看详情页'))
def _sha(s):
    return hashlib.sha1((RENDER_VER + s).encode('utf-8')).hexdigest()


def _shoot(browser, doc, png_path, part):
    pg = browser.new_page(viewport={'width': 790, 'height': 1200}, device_scale_factor=DSF_DETAIL)
    pg.set_content(doc, wait_until='load')
    pg.evaluate('document.fonts.ready')
    time.sleep(0.35)
    total_h = int(pg.evaluate('Math.ceil(document.body.getBoundingClientRect().height)'))
    hp = None
    if part.get('hotspot'):
        boxes = pg.eval_on_selector_all('.pvscreen', "els=>els.map(el=>{const r=el.getBoundingClientRect();return {x:r.x+window.scrollX,y:r.y+window.scrollY,w:r.width,h:r.height}})")
        vids = part.get('hot_videos') or []
        hp = []
        for j, bx in enumerate(boxes):
            item = {'no': j + 1, 'x': round(bx['x'] / 790, 5), 'y': round(min(bx['y'], total_h) / total_h, 5),
                    'w': round(bx['w'] / 790, 5), 'h': round(bx['h'] / total_h, 5)}
            if j < len(vids):
                item.update(vids[j])
            hp.append(item)
    pg.screenshot(path=png_path, clip={'x': 0, 'y': 0, 'width': 790, 'height': total_h})
    pg.close()
    out_h = int(round(total_h * DSF_DETAIL))
    return out_h, hp


def render():
    from playwright.sync_api import sync_playwright
    cdir_root = os.path.join(OUT, 'common')
    os.makedirs(cdir_root, exist_ok=True)
    cman_path = os.path.join(cdir_root, 'manifest.json')
    cman = json.load(open(cman_path, encoding='utf-8')) if os.path.exists(cman_path) else {}
    # 增量缓存：主图 / 专属详情图按「渲染代码版本 + 完整 HTML 内容」哈希比对，内容没变就复用已有 PNG
    rcache_path = os.path.join(cdir_root, 'render_cache.json')
    try:
        rcache = json.load(open(rcache_path, encoding='utf-8')) or {}
    except Exception:
        rcache = {}

    def _cache_hit(ck, h, rel):
        e = rcache.get(ck)
        if e and e.get('hash') == h and os.path.exists(os.path.join(ROOT, str(rel).replace('/', os.sep))):
            return e
        return None

    manifest = {'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'styles': [],
                'titles': CONTENT['title_candidates'], 'main_width': MAIN_OUT, 'detail_width': DETAIL_OUT}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        for st in STYLES:
            sid = st['id']
            outdir = os.path.join(OUT, sid)
            os.makedirs(outdir, exist_ok=True)
            # ---- 主图 5 张：01 封面 / 02 画面预览 / 03 服务模式 / 04 发货售后 / 05 白底图 ----
            mains = []
            def shoot_main(doc, png_path):
                pg = browser.new_page(viewport={'width': 1000, 'height': 1000}, device_scale_factor=DSF_MAIN)
                pg.set_content(doc, wait_until='load')
                pg.evaluate('document.fonts.ready')
                time.sleep(0.3)
                pg.screenshot(path=png_path, clip={'x': 0, 'y': 0, 'width': 1000, 'height': 1000})
                pg.close()
            def main_cached(no, key, title, doc, fn):
                rel = f'output/{sid}/{fn}'
                ck = f'{sid}|main|{key}'
                h = _sha(_SRC_STAMP + doc)
                if _cache_hit(ck, h, rel):
                    print('  [主图·复用]', sid, key)
                else:
                    shoot_main(doc, os.path.join(outdir, fn))
                    rcache[ck] = {'hash': h, 'file': rel}
                    print('  [主图·重拍]', sid, key)
                mains.append({'no': no, 'key': key, 'title': title, 'file': rel, 'common': False})
            main_cached(1, 'cover', '封面主图', main_html(sid), 'main_01.png')
            for no, kind, title in ((2, 'preview', '效果 / 多版本预览'), (3, 'service', '服务模式 · 自动发货'), (4, 'after', '发货与售后')):
                main_cached(no, kind, title, main_extra_html(sid, kind, CONTENT), f'main_{no:02d}_{kind}.png')
            # 白底图：按商品是否有试看视频选提示文案，4 套风格共用，按模式+哈希缓存
            wdoc = whitebg_html(WHITE_MODE); wh = _sha(wdoc)
            wkey = 'whitebg_' + WHITE_MODE
            wrel = f'output/common/{wkey}.png'
            wpng = os.path.join(cdir_root, f'{wkey}.png')
            wcached = cman.get('_shared', {}).get(wkey)
            if not (wcached and wcached.get('hash') == wh and os.path.exists(wpng)):
                shoot_main(wdoc, wpng)
                cman.setdefault('_shared', {})[wkey] = {'hash': wh, 'file': wrel, 'tip': WHITE_TIP, 'mode': WHITE_MODE}
                print('  [白底图·生成]', wkey, '| 提示:', WHITE_TIP)
            else:
                print('  [白底图·复用]', wkey, '| 提示:', WHITE_TIP)
            mains.append({'no': 5, 'key': 'whitebg', 'title': f'白底图（{WHITE_TIP}）', 'file': wrel, 'common': True})
            # detail sections
            secs = []
            for i, part in enumerate(detail_parts(sid), 1):
                if part.get('generic_preview'):
                    # 通用试看图：每套风格只生成 1 张，所有商品复用；热点框固定居中
                    cdir = os.path.join(cdir_root, sid)
                    os.makedirs(cdir, exist_ok=True)
                    gkey = 'preview_try'
                    gdoc = _detail_page(sid, trial_body())
                    gh = _sha(gdoc)
                    gpng = os.path.join(cdir, f'{gkey}.png')
                    gheight = int(round(TRIAL_H * DSF_DETAIL))
                    gcache = (cman.get(sid) or {}).get(gkey)
                    if not (gcache and gcache.get('hash') == gh and os.path.exists(gpng)):
                        pg = browser.new_page(viewport={'width': TRIAL_W, 'height': TRIAL_H}, device_scale_factor=DSF_DETAIL)
                        pg.set_content(gdoc, wait_until='load')
                        pg.evaluate('document.fonts.ready')
                        time.sleep(0.3)
                        pg.screenshot(path=gpng, clip={'x': 0, 'y': 0, 'width': TRIAL_W, 'height': TRIAL_H})
                        pg.close()
                        cman.setdefault(sid, {})[gkey] = {'hash': gh, 'height': gheight,
                                                          'file': f'output/common/{sid}/{gkey}.png', 'title': '通用试看图'}
                        print('  [试看通用图·生成]', sid, 'h=', gheight)
                    else:
                        print('  [试看通用图·复用]', sid)
                    hp = []
                    for j, v in enumerate(part.get('hot_videos') or []):
                        item = {'no': j + 1, **TRIAL_HOTSPOT}
                        item.update(v)
                        hp.append(item)
                    secs.append({'no': i, 'key': part['key'], 'title': part['title'],
                                 'file': f'output/common/{sid}/{gkey}.png', 'width': DETAIL_OUT, 'height': gheight,
                                 'common': True, 'generic_preview': True, 'hotspot': hp, 'hotspots': hp})
                    continue
                doc = _detail_page(sid, part['body'])
                h = _sha(doc)
                if part['common']:
                    cdir = os.path.join(cdir_root, sid)
                    os.makedirs(cdir, exist_ok=True)
                    fname = f"{part['key']}.png"
                    png_path = os.path.join(cdir, fname)
                    rel = f'output/common/{sid}/{fname}'
                    cached = cman.get(sid, {}).get(part['key'])
                    if cached and cached.get('hash') == h and os.path.exists(png_path):
                        height, hp = cached['height'], cached.get('hotspot')
                        print('  [通用·复用]', sid, part['key'], 'h=', height)
                    else:
                        height, hp = _shoot(browser, doc, png_path, part)
                        cman.setdefault(sid, {})[part['key']] = {
                            'hash': h, 'height': height, 'file': rel, 'title': part['title']}
                        print('  [通用·生成]', sid, part['key'], 'h=', height)
                else:
                    fname = f"detail_{i:02d}_{part['key']}.png"
                    png_path = os.path.join(outdir, fname)
                    rel = f'output/{sid}/{fname}'
                    ck = f'{sid}|detail|{part["key"]}'
                    hx = _sha(_SRC_STAMP + doc)
                    ce = _cache_hit(ck, hx, rel)
                    if ce:
                        height, hp = ce.get('height'), None
                        print('  [专属·复用]', sid, part['key'], 'h=', height)
                    else:
                        height, hp = _shoot(browser, doc, png_path, part)
                        rcache[ck] = {'hash': hx, 'file': rel, 'height': height}
                        print('  [专属·重拍]', sid, part['key'], 'h=', height)
                    open(png_path.replace('.png', '.html'), 'w', encoding='utf-8').write(doc)
                secs.append({'no': i, 'key': part['key'], 'title': part['title'], 'file': rel,
                             'width': DETAIL_OUT, 'height': height, 'common': part['common'],
                             'hotspot': hp, 'hotspots': hp if isinstance(hp, list) else ([{**hp}] if hp else [])})
            # 旧产物（如试看张数变少后残留的切片）不直接删，挪到 output/_stale/<风格>/，避免混淆
            produced = {os.path.basename(m['file']) for m in mains} | {os.path.basename(s['file']) for s in secs}
            produced |= {p[:-4] + '.html' for p in list(produced) if p.endswith('.png')}
            stale_dir = os.path.join(OUT, '_stale', sid)
            legacy = [os.path.join(outdir, x) for x in ('detail.png', 'detail.html', 'main.html', 'main.png')]
            for fp in glob.glob(os.path.join(outdir, 'detail_*')) + legacy:
                bn = os.path.basename(fp)
                if os.path.exists(fp) and bn not in produced:
                    os.makedirs(stale_dir, exist_ok=True)
                    os.replace(fp, os.path.join(stale_dir, bn))
            manifest['styles'].append({**st, 'main': mains[0]['file'], 'mains': mains, 'details': secs})
        browser.close()
    json.dump(cman, open(cman_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    try:
        json.dump(rcache, open(rcache_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception:
        pass
    # 按排版配置（复用原图 + 拖动排序）重排、编号并生成 ordered 成品图
    layout.apply_to_manifest(P.pid, manifest)
    json.dump(manifest, open(os.path.join(OUT, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    # 不再自动打 ZIP：用户点「打包下载」时直接整理到 output/package 文件夹并打开
    # 记录本次出图实际采用的文字覆盖值：工作台据此判断哪些图「已保存但还没重新生成」
    try:
        _snap = texts.load(force=True, pid=P.pid) or {}
        _sp = P.data_path('render_texts.json')
        json.dump(_snap, open(_sp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception as e:
        print('  [警告] 写入 render_texts.json 失败:', e)
    return manifest


def build_zips(manifest):
    """打包：每套风格 主图 ZIP / 详情 ZIP / 全套 ZIP（01_主图/ + 02_详情图/），见 layout.build_zips。"""
    layout.build_zips(manifest, P)


if __name__ == '__main__':
    render()
