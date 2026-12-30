# -*- coding: utf-8 -*-
"""用 HTML/CSS 模板生成选定风格的主图与详情页，Playwright/Chrome 截图。
默认只渲染环境变量 VDEMO_STYLES 指定的风格（逗号分隔；不设时渲染全部 7 套，兼容旧调用）。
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
    {'id': 'red', 'name': '中国红', 'desc': '朱红鎏金 · 国潮/婚庆/庆典', 'accent': '#F5C451'},
    {'id': 'fresh', 'name': '清新绿', 'desc': '薄荷奶绿 · 春日/森系/文旅', 'accent': '#2E8B62'},
    {'id': 'ink', 'name': '古风水墨', 'desc': '宣纸墨韵 · 山水/书法/禅意', 'accent': '#B33226'},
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

    if style == 'tool':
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

    # 中国红：朱红鎏金国潮封面（左上留水印安全区，大字 STZHONGS 衬线金渐变）
    if style == 'red':
        FS_RED = {2: 268, 3: 232, 4: 196, 5: 160, 6: 130}
        _rfe = list(tx('main01.red.feats', [[D['res'], '高清画质'], [D['ver'], '版本齐全'], [D['vids'], '文件合集'], [D['dur'] or '24H', '单条时长' if D['dur'] else '自动发货']]) or [])[:4]
        _rf_html = ''
        for a, b in _rfe:
            _rf_html += f'<div class="feat"><div class="fv">{E(str(a))}</div><div class="fl">{E(str(b))}</div></div>'
        _rsub = str(tx('main01.*.subtitle', c['subtitle']) or '')
        _rsfs = 42 if len(_rsub) <= 14 else (36 if len(_rsub) <= 19 else 30)
        return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:radial-gradient(ellipse 115% 75% at 50% 12%,#E02A2A 0%,#B51018 48%,#6B070B 100%);color:#FFE9B8}}
.pat{{position:absolute;inset:0;background-image:linear-gradient(45deg,rgba(245,196,81,.06) 1px,transparent 1px),linear-gradient(-45deg,rgba(245,196,81,.06) 1px,transparent 1px);background-size:56px 56px}}
.halo{{position:absolute;left:170px;top:150px;width:660px;height:520px;border-radius:50%;background:radial-gradient(ellipse,rgba(255,205,92,.20),transparent 68%)}}
.frame1{{position:absolute;inset:28px;border:2px solid rgba(245,196,81,.62);pointer-events:none}}
.frame2{{position:absolute;inset:38px;border:1px solid rgba(245,196,81,.28);pointer-events:none}}
.cnr{{position:absolute;width:38px;height:38px;border:5px solid #F5C451}}
.k1{{left:22px;top:22px;border-right:0;border-bottom:0}}.k2{{right:22px;top:22px;border-left:0;border-bottom:0}}
.k3{{left:22px;bottom:22px;border-right:0;border-top:0}}.k4{{right:22px;bottom:22px;border-left:0;border-top:0}}
.top{{position:absolute;left:356px;right:66px;top:50px;display:flex;justify-content:flex-end;align-items:center;gap:16px;z-index:3}}
.pill{{background:rgba(120,4,10,.55);border:1.5px solid #F5C451;color:#FFE6A3;padding:9px 22px;border-radius:40px;font-size:22px;letter-spacing:3px;font-weight:700;white-space:nowrap}}
.yr{{font-size:24px;color:#F5C451;letter-spacing:2px;font-weight:700;white-space:nowrap}}
.center{{position:absolute;left:40px;right:40px;top:152px;text-align:center;z-index:2}}
.eyebrow{{font-size:24px;letter-spacing:8px;color:#F8CF6D;font-weight:700}}
.h1{{font-family:"STZHONGS","Source Han Serif SC","STSONG",serif;font-weight:900;line-height:1.12;letter-spacing:12px;margin-top:16px;background:linear-gradient(180deg,#FFF6D8 0%,#FBD574 42%,#E3A72F 78%,#B97814 100%);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 8px 20px rgba(40,0,0,.5));white-space:nowrap}}
.sub{{font-size:{_rsfs}px;color:#FFF0CE;letter-spacing:5px;font-weight:800;margin-top:18px;white-space:nowrap}}
.desc{{font-size:25px;color:#F7CFA0;letter-spacing:3px;margin-top:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.orn{{margin:24px auto 0;display:flex;align-items:center;justify-content:center;gap:14px}}
.orn:before,.orn:after{{content:"";width:150px;height:2px;background:linear-gradient(90deg,transparent,#F5C451,transparent)}}
.orn i{{width:12px;height:12px;background:#F5C451;transform:rotate(45deg);display:block}}
.features{{position:absolute;left:64px;right:64px;top:626px;display:grid;grid-template-columns:repeat(4,1fr);gap:16px;z-index:2}}
.feat{{background:linear-gradient(180deg,#A61218,#7B090E);border:2px solid #E9B949;border-radius:10px;padding:24px 8px 20px;text-align:center;box-shadow:0 10px 24px rgba(40,0,0,.35),inset 0 0 0 4px rgba(245,196,81,.12)}}
.fv{{font-size:36px;font-weight:900;color:#FFD978;letter-spacing:1px;white-space:nowrap;overflow:hidden}}
.fl{{font-size:20px;color:#FFE8C2;margin-top:10px;letter-spacing:2px;white-space:nowrap}}
.foot{{position:absolute;left:0;right:0;bottom:0;height:88px;background:linear-gradient(90deg,#D89B25,#F8D878 50%,#D89B25);color:#6B070B;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:900;letter-spacing:4px;z-index:2}}
</style></head><body><div class="stage"><div class="pat"></div><div class="halo"></div>
<div class="frame1"></div><div class="frame2"></div><div class="cnr k1"></div><div class="cnr k2"></div><div class="cnr k3"></div><div class="cnr k4"></div>
<div class="top"><div class="pill">{E(tx('main01.red.pill', f"{D['ver']}版本 · 臻藏合集"))}</div><div class="yr">{E(tx('main01.red.year', D['year']))}</div></div>
<div class="center"><div class="eyebrow">{E(tx('main01.red.eyebrow', f"— {D['sub']} · 高清臻选 —"))}</div><div class="h1" style="font-size:{FS_RED[nc]}px">{E(cw)}</div><div class="sub">{E(_rsub)}</div><div class="desc">{hero_desc}</div><div class="orn"><i></i></div></div>
<div class="features">{_rf_html}</div>
<div class="foot">{E(tx('main01.red.foot', '拍下自动发百度网盘 · 24 小时自动发货'))}</div>
</div></body></html>'''

    # 清新绿：薄荷奶绿清新封面（左上留水印安全区，深绿大字 + 浅绿底刷 + 2×2 圆角卖点卡）
    if style == 'fresh':
        FS_FRESH = {2: 254, 3: 222, 4: 190, 5: 154, 6: 124}
        _ffe = list(tx('main01.fresh.feats', [[D['res'], '高清画质'], [D['ver'], '多版本可选'], [D['vids'], '文件齐全'], [D['dur'] or '自动', '时长完整' if D['dur'] else '网盘发货']]) or [])[:4]
        _ff_html = ''
        for idx, row in enumerate(_ffe):
            if not isinstance(row, (list, tuple)) or len(row) < 2:
                continue
            _ff_html += (f'<div class="fcard"><i class="fno">{idx+1:02d}</i><div class="ftxt"><b>{E(str(row[0]))}</b>'
                         f'<span>{E(str(row[1]))}</span></div></div>')
        _fsub = str(tx('main01.*.subtitle', c['subtitle']) or '')
        _ffs = 38 if len(_fsub) <= 15 else (32 if len(_fsub) <= 20 else 26)
        return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:linear-gradient(165deg,#F5FCF7 0%,#E4F6EB 58%,#D3F0DF 100%);color:#1E5E43}}
.dot{{position:absolute;inset:0;background-image:radial-gradient(rgba(46,139,98,.13) 2px,transparent 2px);background-size:36px 36px;opacity:.45}}
.c1{{position:absolute;right:-140px;top:-130px;width:520px;height:520px;border-radius:50%;background:radial-gradient(circle,rgba(120,215,160,.38),transparent 68%)}}
.c2{{position:absolute;left:-150px;bottom:-80px;width:460px;height:460px;border-radius:50%;background:radial-gradient(circle,rgba(255,222,130,.28),transparent 68%)}}
.top-r{{position:absolute;left:356px;right:52px;top:48px;display:flex;justify-content:flex-end;align-items:center;gap:14px;z-index:3}}
.pill{{background:#2E8B62;color:#F4FFF8;padding:10px 24px;border-radius:30px;font-size:22px;font-weight:700;letter-spacing:2px;box-shadow:0 4px 0 rgba(35,110,78,.22);white-space:nowrap}}
.yr{{font-size:23px;color:#2E8B62;font-weight:800;letter-spacing:2px;white-space:nowrap}}
.kicker{{position:absolute;left:40px;right:40px;top:126px;text-align:center;font-size:26px;letter-spacing:7px;color:#4E8E6E;font-weight:700;z-index:2}}
.h1{{position:absolute;left:0;right:0;top:174px;text-align:center;font-size:{FS_FRESH[nc]}px;font-weight:900;line-height:1.12;letter-spacing:6px;color:#1B5B40;white-space:nowrap;z-index:2}}
.h1 span{{padding:0 10px;box-shadow:inset 0 -0.24em 0 #A6E8C3;border-radius:6px}}
.subw{{position:absolute;left:60px;right:60px;top:432px;text-align:center;z-index:2}}
.subw em{{display:inline-block;font-style:normal;background:#ffffff;border:2px solid #5CB98A;border-radius:40px;padding:10px 32px;font-size:{_ffs}px;font-weight:800;color:#23724F;letter-spacing:3px;box-shadow:0 5px 0 rgba(46,139,98,.12);max-width:880px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.desc{{position:absolute;left:40px;right:40px;top:516px;text-align:center;font-size:25px;color:#56866E;letter-spacing:3px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;z-index:2}}
.grid{{position:absolute;left:56px;right:56px;top:578px;display:grid;grid-template-columns:1fr 1fr;gap:16px;z-index:2}}
.fcard{{background:#ffffff;border:2px solid #CBEBDA;border-radius:20px;height:130px;display:flex;align-items:center;gap:18px;padding:0 22px;box-shadow:0 8px 20px rgba(46,139,98,.08)}}
.fno{{flex:none;width:52px;height:52px;border-radius:15px;background:#E4F7EC;color:#238458;font-style:normal;font-weight:900;font-size:24px;display:flex;align-items:center;justify-content:center;border:1.5px solid #A7DFC0}}
.ftxt b{{display:block;font-size:34px;font-weight:900;color:#1D5E43;line-height:1.15;letter-spacing:1px}}
.ftxt span{{display:block;font-size:21px;color:#5E8E75;margin-top:5px;font-weight:600}}
.foot{{position:absolute;left:0;right:0;bottom:0;height:80px;background:#235C44;color:#E9FBF0;display:flex;align-items:center;justify-content:center;font-size:28px;font-weight:700;letter-spacing:4px;z-index:2}}
</style></head><body><div class="stage"><div class="dot"></div><div class="c1"></div><div class="c2"></div>
<div class="top-r"><div class="pill">{E(tx('main01.fresh.pill', '清新精选 · 高清素材'))}</div><div class="yr">{E(tx('main01.fresh.year', D['year']))}</div></div>
<div class="kicker">{E(tx('main01.fresh.kicker', f"— {D['sub']} · 自然清新 —"))}</div>
<div class="h1"><span>{E(cw)}</span></div>
<div class="subw"><em>{E(_fsub)}</em></div>
<div class="desc">{hero_desc}</div>
<div class="grid">{_ff_html}</div>
<div class="foot">{E(tx('main01.fresh.foot', '拍下自动发百度网盘 · 24 小时自动发货'))}</div>
</div></body></html>'''

    # 古风水墨：宣纸底 + 行楷浓墨大字 + 远山淡墨 + 朱砂印章 + 卷内清单/规格卡（左上留水印安全区）
    FS_INK = {2: 268, 3: 230, 4: 196, 5: 158, 6: 128}
    _knum = ['壹', '贰', '叁', '肆', '伍', '陆']
    _ivs = [r for r in list(tx('dversions.*.items', [[v['name'], v['desc']] for v in versions]) or []) if isinstance(r, (list, tuple)) and len(r) >= 2][:4]
    _iv_html = ''
    for i, r in enumerate(_ivs):
        _iv_html += (f'<div class="vrow"><i class="vno">{_knum[i]}</i><div class="vt"><b>{E(str(r[0]))}</b>'
                     f'<span>{E(str(r[1]))}</span></div></div>')
    _ist = []
    for row in list(tx('main01.ink.stats', [[D['ver'], '版本合集'], [D['vids'], '文件数量'], [D['res'], '画质规格']]) or [])[:3]:
        if isinstance(row, (list, tuple)) and len(row) >= 2:
            _ist.append(row)
    _ist_html = ''.join(f'<div class="pstat"><b>{E(str(a))}</b><span>{E(str(b))}</span></div>' for a, b in _ist)
    _iseal = (list(tx('main01.ink.stamp', [['精选', '素材']])) + [['', '']])[0]
    _iseal = (list(_iseal) + ['', ''])[:2]
    _isub = str(tx('main01.ink.sub', c['subtitle']) or D['sub'])
    _isfs = 40 if len(_isub) <= 15 else (34 if len(_isub) <= 20 else 28)
    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1000px;height:1000px;overflow:hidden;font-family:"STKAITI","KaiTi","Noto Sans SC",serif}}
.stage{{position:relative;width:1000px;height:1000px;overflow:hidden;background:linear-gradient(180deg,#F7F2E7 0%,#F3EDE0 60%,#EDE4D2 100%);color:#1B1D19}}
.paper{{position:absolute;inset:0;background-image:radial-gradient(rgba(90,80,60,.10) 1.2px,transparent 1.2px);background-size:24px 24px;opacity:.55}}
.inkhalo{{position:absolute;right:-120px;top:-90px;width:680px;height:560px;border-radius:50%;background:radial-gradient(ellipse,rgba(50,58,50,.14),transparent 66%);filter:blur(10px)}}
.mts{{position:absolute;left:0;right:0;bottom:64px;height:170px;width:100%;opacity:.35}}
.side{{position:absolute;right:54px;top:118px;writing-mode:vertical-rl;font-family:"STXINGKA","STKAITI","KaiTi",serif;font-size:26px;letter-spacing:10px;color:#5A5C50}}
.topline{{position:absolute;left:0;right:0;top:118px;text-align:center;z-index:2}}
.kp{{display:inline-block;border:1.5px solid #3B3E35;padding:6px 26px;font-size:24px;letter-spacing:7px;color:#2B2E26;background:rgba(255,253,247,.55);font-weight:700}}
.h1{{position:absolute;left:0;right:0;top:172px;text-align:center;font-family:"STXINGKA","华文行楷","STKAITI","KaiTi",serif;font-size:{FS_INK[nc]}px;font-weight:400;line-height:1.14;letter-spacing:10px;color:#161814;-webkit-text-stroke:2px #161814;text-shadow:0 4px 12px rgba(30,30,25,.16);white-space:nowrap;z-index:2}}
.sub{{position:absolute;left:40px;right:40px;top:434px;text-align:center;font-size:{_isfs}px;font-weight:700;letter-spacing:6px;color:#2F332B;z-index:2}}
.desc{{position:absolute;left:40px;right:40px;top:500px;text-align:center;font-size:25px;letter-spacing:3px;color:#636457;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;z-index:2}}
.card{{position:absolute;left:52px;top:562px;width:544px;height:324px;background:rgba(253,250,243,.94);border:2px solid #2B2E26;padding:16px 24px 10px;box-shadow:6px 6px 0 rgba(43,46,38,.14);z-index:2}}
.card h3{{font-family:"STKAITI","KaiTi",serif;font-size:27px;font-weight:700;letter-spacing:5px;border-bottom:2px solid #2B2E26;padding-bottom:8px;margin-bottom:2px}}
.vrow{{display:flex;gap:14px;align-items:center;padding:6px 0;border-bottom:1px solid #E4DCCB}}
.vrow:last-child{{border-bottom:0}}
.vno{{flex:none;width:34px;height:34px;background:#B33226;color:#FDF8EC;font-style:normal;font-size:21px;font-weight:700;display:flex;align-items:center;justify-content:center;border-radius:4px;font-family:"STKAITI","KaiTi",serif}}
.vt b{{display:block;font-size:23px;font-weight:700;color:#1D201A;line-height:1.12}}
.vt span{{display:block;font-size:17px;color:#6A6B5E;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.pcard{{position:absolute;right:52px;top:550px;width:292px;height:346px;background:#23261F;color:#F4EFE2;padding:16px 22px 10px;box-shadow:6px 6px 0 rgba(43,46,38,.18);z-index:2}}
.ptitle{{font-size:26px;letter-spacing:5px;border-bottom:1px solid rgba(244,239,226,.3);padding-bottom:10px;font-weight:700}}
.pstat{{display:flex;flex-direction:column;padding:12px 0;border-bottom:1px dashed rgba(244,239,226,.2)}}
.pstat:last-child{{border-bottom:0}}
.pstat b{{font-size:35px;font-weight:900;color:#F0D8A8;line-height:1.05}}
.pstat span{{font-size:20px;color:#CFCCBE;margin-top:4px;letter-spacing:3px}}
.seal{{position:absolute;left:532px;top:526px;width:96px;height:96px;background:#B33226;color:#FDF6E8;border-radius:8px;display:flex;flex-direction:column;align-items:center;justify-content:center;transform:rotate(-8deg);box-shadow:0 0 0 4px rgba(179,50,38,.16);font-family:"STKAITI","KaiTi",serif;z-index:5}}
.seal b{{font-size:28px;letter-spacing:2px;line-height:1.1}}.seal span{{font-size:23px;letter-spacing:2px;line-height:1.2;margin-top:2px}}
.foot{{position:absolute;left:0;right:0;bottom:0;height:68px;background:#1E211B;color:#EFE8D6;display:flex;align-items:center;justify-content:center;font-size:25px;letter-spacing:6px;font-weight:700;z-index:3}}
</style></head><body><div class="stage"><div class="paper"></div><div class="inkhalo"></div>
<svg class="mts" viewBox="0 0 1000 170" preserveAspectRatio="none"><path d="M0 170 L0 110 Q90 45 170 92 T330 70 Q420 20 510 85 T700 60 Q790 30 880 88 L1000 55 L1000 170 Z" fill="#5D6358"/></svg>
<div class="side">{E(tx('main01.ink.side', '山水墨韵 · 臻选素材'))}</div>
<div class="topline"><span class="kp">{E(tx('main01.ink.kicker', f"{D['sub']} · 卷轴臻选"))}</span></div>
<div class="h1">{E(cw)}</div>
<div class="sub">{E(_isub)}</div>
<div class="desc">{hero_desc}</div>
<div class="card"><h3>{E(tx('main01.ink.card_title', '卷内清单'))}</h3>{_iv_html}</div>
<div class="pcard"><div class="ptitle">{E(tx('main01.ink.param_title', '规格一览'))}</div>{_ist_html}</div>
<div class="seal"><b>{E(str(_iseal[0]))}</b><span>{E(str(_iseal[1]))}</span></div>
<div class="foot">{E(tx('main01.ink.footer', f"{D['res']} · 拍下自动发网盘链接"))}</div>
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
# 试看卡：每个视频一张独立卡片，样式完全跟随所在模板（背景/卡框/字体/播放钮/屏幕纹理各不相同）
# 卡片内含 1 个 .pvscreen 播放画面区 → _shoot 自动实测热区坐标（x,y,w,h 相对整图比例）写进 manifest.hotspots。
PV_VARS = {
    'business': '--pv-bg:#061427;--pv-card:linear-gradient(180deg,#102B4E,#0B1F3B);--pv-bd:rgba(242,193,78,.45);--pv-bdw:2px;--pv-rad:16px;--pv-shadow:0 14px 34px rgba(0,0,0,.4);--pv-fg:#FFE9B8;--pv-sub:#B9CBE4;--pv-note:#8FA3BD;--pv-acc:linear-gradient(180deg,#FBE08E,#E5AE35);--pv-accfg:#3A2204;--pv-scr:radial-gradient(ellipse at 50% 44%,#9C2418 0%,#56110C 55%,#220606 100%);--pv-sbd:1px solid rgba(242,193,78,.4);--pv-srad:12px;--pv-tt:#FFE9B8;--pv-ttfont:"Noto Sans SC",sans-serif;--pv-titlefont:"Noto Sans SC",sans-serif;--pv-pat:rgba(255,255,255,.05);--pv-badge:#F2C14E;--pv-badgefg:#0A1E38;--pv-ring:rgba(242,193,78,.28)',
    'warm': '--pv-bg:#FFF4E4;--pv-card:#ffffff;--pv-bd:#2B1608;--pv-bdw:2.5px;--pv-rad:22px;--pv-shadow:7px 7px 0 #2B1608;--pv-fg:#2B1608;--pv-sub:#6B4A2E;--pv-note:#8A6A4A;--pv-acc:#FFD34D;--pv-accfg:#C21F17;--pv-scr:radial-gradient(circle at 50% 45%,#F56A35 0%,#CC2318 55%,#85120D 100%);--pv-sbd:2.5px solid #2B1608;--pv-srad:16px;--pv-tt:#FFF4DC;--pv-ttfont:"Noto Sans SC",sans-serif;--pv-titlefont:"Noto Sans SC",sans-serif;--pv-pat:rgba(255,240,207,.08);--pv-badge:#2B1608;--pv-badgefg:#FFE2B8;--pv-ring:rgba(255,211,77,.35)',
    'edu': '--pv-card:#FFFDF7;--pv-bg:#F6F1E4;--pv-bd:#1D3A33;--pv-bdw:2.5px;--pv-rad:8px;--pv-shadow:8px 8px 0 #1D3A33;--pv-fg:#1D3A33;--pv-sub:#53665F;--pv-note:#6B7A6E;--pv-acc:#F5C24B;--pv-accfg:#16362F;--pv-scr:radial-gradient(circle at 50% 45%,#2B6054 0%,#173B33 58%,#0B221D 100%);--pv-sbd:2.5px solid #1D3A33;--pv-srad:4px;--pv-tt:#F5C24B;--pv-ttfont:"Georgia","Noto Sans SC",serif;--pv-titlefont:"Noto Sans SC",sans-serif;--pv-pat:rgba(246,241,228,.07);--pv-badge:#F5C24B;--pv-badgefg:#1D3A33;--pv-ring:rgba(245,194,75,.25)',
    'tool': '--pv-bg:#0B0E13;--pv-card:#111720;--pv-bd:#2B4158;--pv-bdw:1.5px;--pv-rad:14px;--pv-shadow:0 0 0 1px rgba(124,245,208,.06);--pv-fg:#E6EDF3;--pv-sub:#93A6BC;--pv-note:#6E8899;--pv-acc:#7CF5D0;--pv-accfg:#06251C;--pv-scr:radial-gradient(circle at 50% 48%,#124449 0%,#0B2029 60%,#05090D 100%);--pv-sbd:1px solid #2A5A64;--pv-srad:10px;--pv-tt:#C8F560;--pv-ttfont:Consolas,"Noto Sans SC",monospace;--pv-titlefont:Consolas,"Noto Sans SC",monospace;--pv-pat:rgba(124,245,208,.07);--pv-badge:#7CF5D0;--pv-badgefg:#0B0E13;--pv-ring:rgba(124,245,208,.18)',
    'red': '--pv-bg:#4A0508;--pv-card:linear-gradient(180deg,#680A10,#4E060A);--pv-bd:#E9B949;--pv-bdw:2px;--pv-rad:14px;--pv-shadow:inset 0 0 0 4px rgba(245,196,81,.1),0 12px 28px rgba(0,0,0,.35);--pv-fg:#FFE7A8;--pv-sub:#F6CFA8;--pv-note:#DDA87A;--pv-acc:linear-gradient(180deg,#FFF0BE,#E5B43E);--pv-accfg:#8B0A10;--pv-scr:radial-gradient(ellipse at 50% 45%,#D63A28 0%,#8C1014 55%,#3D0306 100%);--pv-sbd:2px solid rgba(245,196,81,.65);--pv-srad:8px;--pv-tt:#FFE9B8;--pv-ttfont:"STZHONGS","Source Han Serif SC",serif;--pv-titlefont:"STZHONGS","Source Han Serif SC","STSONG",serif;--pv-pat:rgba(245,196,81,.07);--pv-badge:#F5C451;--pv-badgefg:#6B070B;--pv-ring:rgba(245,196,81,.3)',
    'fresh': '--pv-bg:#EFF9F2;--pv-card:#ffffff;--pv-bd:#BCE4CE;--pv-bdw:2px;--pv-rad:24px;--pv-shadow:0 10px 26px rgba(46,139,98,.12);--pv-fg:#1D5E43;--pv-sub:#4E7E67;--pv-note:#74A58C;--pv-acc:#FFFFFF;--pv-accfg:#238458;--pv-scr:radial-gradient(ellipse at 50% 45%,#43A87B 0%,#267A56 55%,#154A34 100%);--pv-sbd:2px solid #2E8B62;--pv-srad:18px;--pv-tt:#F2FFF7;--pv-ttfont:"Noto Sans SC",sans-serif;--pv-titlefont:"Noto Sans SC",sans-serif;--pv-pat:rgba(255,255,255,.08);--pv-badge:#2E8B62;--pv-badgefg:#FFFFFF;--pv-ring:rgba(255,255,255,.25)',
    'ink': '--pv-bg:#F6F1E5;--pv-card:#FCF9F1;--pv-bd:#2B2E26;--pv-bdw:2px;--pv-rad:4px;--pv-shadow:8px 8px 0 rgba(43,46,38,.14);--pv-fg:#181A16;--pv-sub:#4E5046;--pv-note:#757568;--pv-acc:#F6F1E5;--pv-accfg:#B33226;--pv-scr:radial-gradient(ellipse at 50% 46%,#4A5147 0%,#2B3028 56%,#161814 100%);--pv-sbd:2px solid #23261F;--pv-srad:2px;--pv-tt:#F5EFE0;--pv-ttfont:"STKAITI","KaiTi",serif;--pv-titlefont:"STXINGKA","STKAITI","KaiTi",serif;--pv-pat:rgba(245,239,224,.06);--pv-badge:#B33226;--pv-badgefg:#FDF8EC;--pv-ring:rgba(246,241,229,.22)',
}

PV_CSS = '''
.pvc-sec{@@vars@@;background:var(--pv-bg);padding:34px 40px 40px;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.pvc-card{background:var(--pv-card);border:var(--pv-bdw) solid var(--pv-bd);border-radius:var(--pv-rad);box-shadow:var(--pv-shadow);padding:22px 26px 24px}
.pvc-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;gap:12px}
.pvc-kicker{background:var(--pv-badge);color:var(--pv-badgefg);font-size:20px;font-weight:800;letter-spacing:2px;padding:7px 18px;border-radius:8px;line-height:1.2;white-space:nowrap}
.pvc-tags{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:flex-end}
.pvc-tag{font-size:18px;font-weight:700;color:var(--pv-fg);border:1.5px solid var(--pv-bd);border-radius:20px;padding:4px 14px;line-height:1.25;white-space:nowrap;font-family:Consolas,"Noto Sans SC",sans-serif}
.pvscreen{position:relative;height:360px;border-radius:var(--pv-srad);border:var(--pv-sbd);overflow:hidden;background:var(--pv-scr);cursor:pointer}
.pvscreen .pgrid{position:absolute;inset:0;background-image:linear-gradient(var(--pv-pat) 1px,transparent 1px),linear-gradient(90deg,var(--pv-pat) 1px,transparent 1px);background-size:32px 32px}
.pvscreen .pglow{position:absolute;left:50%;top:50%;width:420px;height:280px;transform:translate(-50%,-50%);background:radial-gradient(ellipse,rgba(255,222,150,.26),transparent 68%)}
.pvscreen .ptop{position:absolute;left:24px;right:24px;top:18px;display:flex;justify-content:space-between;font-size:17px;letter-spacing:2px;color:var(--pv-tt);opacity:.85;font-family:Consolas,"Noto Sans SC",sans-serif;font-weight:600}
.pvscreen .pbtn{position:absolute;left:50%;top:45%;transform:translate(-50%,-50%);width:98px;height:98px;border-radius:50%;background:var(--pv-acc);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 14px var(--pv-ring),0 14px 34px rgba(0,0,0,.35)}
.pvscreen .ptri{width:0;height:0;border-left:32px solid var(--pv-accfg);border-top:20px solid transparent;border-bottom:20px solid transparent;margin-left:9px}
.pvscreen .ptip{position:absolute;left:0;right:0;bottom:40px;text-align:center;font-family:var(--pv-ttfont);font-size:28px;font-weight:800;letter-spacing:4px;color:var(--pv-tt);text-shadow:0 3px 12px rgba(0,0,0,.45)}
.pvscreen .pprog{position:absolute;left:26px;right:26px;bottom:18px;height:4px;border-radius:2px;background:rgba(255,255,255,.18);overflow:hidden}
.pvscreen .pprog b{display:block;height:100%;width:34%;background:var(--pv-badge)}
.pvc-info{padding-top:20px}
.pvc-trow{display:flex;align-items:center;gap:14px;min-width:0}
.pvc-idx{flex:none;font-size:17px;font-weight:800;color:var(--pv-badgefg);background:var(--pv-badge);border-radius:6px;padding:4px 10px;letter-spacing:1px}
.pvc-title{font-family:var(--pv-titlefont);font-size:38px;font-weight:900;color:var(--pv-fg);line-height:1.2;letter-spacing:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pvc-desc{margin-top:10px;font-size:22px;color:var(--pv-sub);line-height:1.5;letter-spacing:.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pvc-foot{margin-top:18px;padding-top:14px;border-top:1px dashed var(--pv-bd);display:flex;justify-content:space-between;align-items:center;font-size:17px;color:var(--pv-note);letter-spacing:.5px}
.pvc-foot b{color:var(--pv-fg);font-weight:700}
/* 各风格专属细节修饰 */
.pvc-ink .pvc-title{font-size:48px;letter-spacing:2px}
.pvc-ink .pvc-kicker{border-radius:4px;font-family:"STKAITI","KaiTi",serif;font-size:22px}
.pvc-ink .pvc-tag{border-color:#8E8B7E;color:#4E5046}
.pvc-ink .pvscreen .pbtn{border:3px solid #B33226}
.pvc-ink .pvc-idx{background:#2B2E26;color:#F6F1E5}
.pvc-red .pvc-title{font-size:42px;letter-spacing:3px}
.pvc-red .pvc-kicker{border-radius:6px}
.pvc-tool .pvc-kicker{font-family:Consolas,monospace}
.pvc-tool .pvc-idx{border-radius:4px;font-family:Consolas,monospace}
.pvc-edu .pvscreen .pbtn{border-radius:18px}
.pvc-warm .pvc-kicker{border:2px solid #2B1608;border-radius:20px}
'''


def _fmt_dur(sec):
    try:
        s_ = int(round(float(sec or 0)))
    except Exception:
        s_ = 0
    return f'{s_ // 60}:{s_ % 60:02d}' if s_ > 0 else ''


def preview_card_body(style, group, item, gno, spec='', res_label=''):
    # 独立试看卡正文（含唯一一个 .pvscreen 播放画面供自动测热区）
    label = str(item.get('label') or f'片段 {gno:02d}').strip()
    desc = str(item.get('desc') or '').strip() or '点击上方画面播放，预览该版本的实际画面与效果'
    gname = str(group.get('name') or f'试看 {gno:02d}').strip()
    scr_tag = {'tool': 'preview_player --play', 'ink': '实机试看 · 墨韵呈现', 'red': '实机试看 · 臻品呈现',
               'fresh': '实机画面 · 点击试看'}.get(style, tx('dpreview.*.screentag', '实机画面预览'))
    tip = tx('dpreview.*.tip', '点击画面 播放试看')
    left_note = {'tool': '>> click_play_screen() 立即播放'}.get(style, '点击上方播放画面任意位置即可试看')
    right_note = tx('dpreview.*.note', '完整版拍下自动发网盘')
    tag_html = (f'<span class="pvc-tag">{E(res_label)}</span>' if res_label else '') + \
               (f'<span class="pvc-tag">时长 {E(spec)}</span>' if spec else '')
    return (f'<section class="pvc-sec pvc-{style}"><div class="pvc-card">'
            f'<div class="pvc-head"><span class="pvc-kicker">{E(gname)}</span><div class="pvc-tags">{tag_html}</div></div>'
            f'<div class="pvscreen"><div class="pgrid"></div><div class="pglow"></div>'
            f'<div class="ptop"><span>{E(str(scr_tag))}</span><span>NO.{gno:02d}</span></div>'
            f'<div class="pbtn"><i class="ptri"></i></div>'
            f'<div class="ptip">{E(str(tip))}</div><div class="pprog"><b></b></div></div>'
            f'<div class="pvc-info"><div class="pvc-trow"><span class="pvc-idx">片段 {gno:02d}</span>'
            f'<div class="pvc-title">{E(label)}</div></div>'
            f'<div class="pvc-desc">{E(desc)}</div>'
            f'<div class="pvc-foot"><span>{E(left_note)}</span><b>{E(str(right_note))}</b></div></div>'
            f'</div></section>')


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
    elif style == 'tool':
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

    elif style == 'red':
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#4A0508;color:#FFE9C4;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;padding:54px 46px 48px;text-align:center;overflow:hidden;background:radial-gradient(ellipse 115% 90% at 50% 0%,#D82622 0%,#9A0B12 58%,#5A0509 100%);border-bottom:2px solid rgba(245,196,81,.45)}
.hero .frame{position:absolute;inset:20px;border:1px solid rgba(245,196,81,.35)}
.hero .in{position:relative}
.kick{display:inline-block;border:1.5px solid rgba(245,196,81,.8);background:rgba(90,5,10,.4);color:#FFD978;border-radius:30px;padding:6px 22px;font-size:20px;letter-spacing:4px;font-weight:700}
.hero h1{font-family:"STZHONGS","Source Han Serif SC","STSONG",serif;font-size:86px;line-height:1.16;font-weight:900;letter-spacing:8px;margin-top:22px;background:linear-gradient(180deg,#FFF4D0,#F8CF62 48%,#DDA02B);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero h2{font-size:34px;letter-spacing:6px;font-weight:800;margin-top:10px;color:#FFF0CE}
.hero p{font-size:22px;color:#F7CFA0;letter-spacing:3px;margin-top:16px}
.sec{padding:44px 46px 8px}
.h2{display:flex;align-items:center;gap:14px;font-size:32px;font-weight:900;letter-spacing:3px;margin-bottom:24px;color:#FFD978;font-family:"STZHONGS","Source Han Serif SC",serif}
.h2:before{content:"◆";font-size:24px;color:#F5C451}
.h2:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(245,196,81,.55),transparent)}
.vers{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.ver{background:linear-gradient(180deg,#680B10,#52070B);border:1.5px solid rgba(245,196,81,.42);border-radius:10px;padding:22px}
.vh{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.vtag{font-size:15px;color:#6B070B;background:#F5C451;padding:3px 10px;border-radius:4px;font-weight:800}
.vh b{font-size:26px;font-weight:800;color:#FFE7A8}
.ver p{font-size:19px;color:#F0C39B;line-height:1.6;margin-top:10px}
.scenes{display:flex;flex-wrap:wrap;gap:12px}
.scene{border:1.5px solid rgba(245,196,81,.5);background:rgba(245,196,81,.1);color:#FFE2A8;padding:10px 20px;border-radius:30px;font-size:21px;font-weight:600}
.deliv{list-style:none;display:flex;flex-direction:column;gap:12px}
.deliv li{display:flex;align-items:center;gap:14px;background:#5C080D;border-left:4px solid #F5C451;padding:16px 18px;border-radius:0 8px 8px 0;font-size:22px;color:#FFE9C4}
.deliv i{font-style:normal;color:#F5C451;font-weight:800;font-family:Georgia,serif}
.notice{background:#5A080C;border:1px dashed rgba(245,196,81,.4);border-radius:12px;padding:20px 26px}
.notice li{font-size:20px;color:#F2C7A2;line-height:1.75;margin-left:20px}
.qa{background:#5A080C;border:1px solid rgba(245,196,81,.22);border-radius:10px;padding:18px 22px;margin-bottom:12px}
.q{font-size:23px;font-weight:800;color:#FFD978}.a{font-size:20px;color:#F2C7A2;line-height:1.7;margin-top:8px}
.foot{margin-top:44px;background:linear-gradient(90deg,#D89B25,#F8D878 50%,#D89B25);color:#6B070B;text-align:center;padding:28px 20px 32px}
.foot b{font-size:30px;letter-spacing:3px;display:block}
.foot span{font-size:19px;display:block;margin-top:8px;letter-spacing:1px}
'''
    elif style == 'fresh':
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#EFF9F2;color:#1E5E43;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.hero{position:relative;padding:54px 46px 50px;text-align:center;overflow:hidden;background:radial-gradient(circle at 50% 25%,#D9F5E5 0%,#BCECD0 60%,#A2E2C2 100%);border-bottom:3px solid #7CCCA1}
.hero:before{content:"";position:absolute;inset:18px;border:1.5px dashed rgba(46,139,98,.35);border-radius:26px}
.hero .in{position:relative}
.kick{display:inline-block;background:#2E8B62;color:#F4FFF8;border-radius:30px;padding:8px 24px;font-size:20px;letter-spacing:3px;font-weight:700}
.hero .yr{font-size:82px;font-weight:900;line-height:1;color:#237A55;letter-spacing:4px;margin-top:16px}
.hero .pill{display:inline-block;margin-top:12px;background:#ffffff;color:#23724F;border:2px solid #5CB98A;border-radius:30px;padding:6px 22px;font-size:21px;letter-spacing:2px;font-weight:800}
.hero h1{font-size:60px;font-weight:900;line-height:1.22;margin-top:16px;letter-spacing:2px;color:#1B5B40}
.hero h1 .mark{box-shadow:inset 0 -0.26em 0 #8EE2B5}
.hero p{font-size:22px;color:#3E7A5D;margin-top:14px;letter-spacing:2px;font-weight:600}
.sec{padding:42px 44px 8px}
.h2{font-size:32px;font-weight:900;letter-spacing:2px;margin-bottom:22px;display:flex;align-items:center;gap:12px;color:#1D5E43}
.h2:before{content:"";width:12px;height:30px;border-radius:6px;background:#2E8B62;display:inline-block}
.vers{display:flex;flex-direction:column;gap:14px}
.ver{background:#ffffff;border:2px solid #BCE4CE;border-radius:20px;padding:20px 24px;box-shadow:0 6px 16px rgba(46,139,98,.08)}
.vh{display:flex;align-items:center;gap:12px}
.vtag{font-size:16px;background:#DFF5E8;color:#238458;border-radius:20px;padding:4px 14px;font-weight:800}
.vh b{font-size:27px;color:#1D5E43}
.ver p{font-size:20px;color:#4E7E67;margin-top:8px;line-height:1.6}
.scenes{display:flex;flex-wrap:wrap;gap:12px}
.scene{background:#ffffff;border:2px solid #BCE4CE;color:#23724F;border-radius:30px;padding:10px 22px;font-size:21px;font-weight:700}
.deliv{list-style:none;display:flex;flex-direction:column;gap:12px}
.deliv li{display:flex;align-items:center;gap:14px;background:#ffffff;border:2px solid #D5F0E1;border-radius:16px;padding:16px 20px;font-size:22px;color:#235F45}
.deliv i{font-style:normal;width:38px;height:38px;border-radius:50%;background:#DFF5E8;color:#238458;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:17px;flex:none}
.notice{background:#E2F5EA;border-radius:18px;padding:20px 26px}
.notice li{font-size:20px;color:#3E7056;line-height:1.75;margin-left:20px}
.qa{background:#ffffff;border:2px solid #D5F0E1;border-radius:16px;padding:18px 22px;margin-bottom:12px}
.q{font-size:23px;font-weight:800;color:#23724F}.a{font-size:20px;color:#4E7E67;line-height:1.7;margin-top:8px}
.foot{margin-top:44px;background:#235C44;color:#E9FBF0;text-align:center;padding:28px 20px 34px;border-radius:32px 32px 0 0}
.foot b{font-size:30px;letter-spacing:2px;display:block}
.foot span{font-size:19px;display:block;margin-top:8px;opacity:.9}
'''
    else:  # ink
        css = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:790px;background:#F6F1E5;color:#1D201A;font-family:"STKAITI","KaiTi","Noto Sans SC",serif}
.hero{position:relative;padding:52px 46px 46px;text-align:center;overflow:hidden;background:radial-gradient(ellipse at 80% 10%,rgba(80,88,76,.16),transparent 55%),linear-gradient(180deg,#F8F4EA,#F1EADB);border-bottom:3px solid #2B2E26}
.hero .in{position:relative}
.kick{display:inline-block;border:1.5px solid #2B2E26;background:rgba(255,253,247,.7);color:#2B2E26;padding:6px 24px;font-size:21px;letter-spacing:5px;font-weight:700}
.hero h1{font-family:"STXINGKA","华文行楷","STKAITI","KaiTi",serif;font-size:104px;line-height:1.18;font-weight:400;letter-spacing:8px;margin-top:22px;color:#161814;-webkit-text-stroke:1.5px #161814}
.hero .sub{font-size:34px;font-weight:700;letter-spacing:5px;margin-top:14px;color:#2F332B}
.hero p{font-size:23px;color:#5E6053;margin-top:14px;letter-spacing:2px}
.sec{padding:42px 44px 8px}
.h2{font-size:32px;font-weight:700;letter-spacing:4px;margin-bottom:22px;display:flex;align-items:center;gap:14px;color:#1D201A}
.h2:before{content:"";width:8px;height:30px;background:#B33226;display:inline-block}
.h2:after{content:"";flex:1;height:1.5px;background:#CFC6B2}
.vers{display:flex;flex-direction:column;gap:0;background:#FCF9F1;border:2px solid #2B2E26}
.ver{display:flex;flex-direction:column;padding:20px 24px;border-bottom:1px solid #DED5C2}
.ver:last-child{border-bottom:0}
.vh{display:flex;align-items:center;gap:12px}
.vtag{font-size:17px;background:#B33226;color:#FDF8EC;padding:3px 10px;border-radius:4px;font-weight:700}
.vh b{font-size:28px;color:#1D201A}
.ver p{font-size:21px;color:#5A5B50;line-height:1.6;margin-top:8px}
.scenes{display:flex;flex-wrap:wrap;gap:12px}
.scene{border:1.5px solid #3B3E35;background:#FCF9F1;padding:9px 20px;font-size:22px;font-weight:700;color:#2B2E26}
.deliv{list-style:none;background:#FCF9F1;border:2px solid #2B2E26;padding:6px 24px}
.deliv li{display:flex;gap:14px;align-items:baseline;padding:15px 0;border-bottom:1px dashed #DED5C2;font-size:22px}
.deliv li:last-child{border:0}
.deliv i{font-style:normal;color:#B33226;font-weight:800;margin-right:6px}
.notice{background:#EFE6D2;border-left:6px solid #B33226;padding:20px 26px}
.notice li{font-size:20px;color:#4A4C42;line-height:1.8;margin-left:20px}
.qa{border-bottom:1px dashed #CFC6B2;padding:16px 0}
.q{font-size:24px;font-weight:700;color:#1D201A}.a{font-size:21px;color:#5A5B50;line-height:1.7;margin-top:6px}
.foot{margin-top:44px;background:#1E211B;color:#EFE8D6;text-align:center;padding:26px 20px 32px}
.foot b{font-size:28px;letter-spacing:4px;display:block}
.foot span{font-size:19px;display:block;margin-top:8px;opacity:.85;letter-spacing:2px}
'''

    d_desc = E(tx('dhero.*.hero_desc', CONTENT['hero_desc']))
    d_kicks = {'business': f"{D['year']} · {D['sub']}", 'warm': f"{D['year']} · {D['res']}",
               'edu': f"素材档案 · {D['sub']}", 'tool': f"pack_{D['year']} --detail",
               'red': f"{D['year']} · 国潮臻选", 'fresh': f"{D['sub']} · 清新合集",
               'ink': f"卷轴臻选 · {D['sub']}"}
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
    elif style == 'tool':
        _t = str(tx('dhero.tool.h1', D['core'])).split('\n')
        _t1 = E(_t[0]) if _t else ''
        _t2 = _t[1] if len(_t) > 1 else ''
        _t_html = (_t1 + '<br>' + (f'<span class="out">{E(_t2[:-2])}</span><span class="ac">{E(_t2[-2:])}</span>' if len(_t2) > 2 else f'<span class="ac">{E(_t2)}</span>'))
        hero_tail = (f'<h1>{_t_html}</h1><p>{E(tx("dhero.tool.sub", f"// {D['core']} · {D['sub']}"))}</p>')
    elif style == 'red':
        hero_tail = (f'<h1>{html_lines(tx("dhero.red.h1", f"{D['year']}\n{D['core']}"))}</h1>'
                     f'<h2>{E(tx("dhero.red.h2", CONTENT["subtitle"]))}</h2><p>{d_desc}</p>')
    elif style == 'fresh':
        hero_tail = (f'<div class="yr">{E(tx("dhero.fresh.yr", D["year"]))}</div>'
                     f'<div class="pill">{E(tx("dhero.fresh.pill", f"{D['ver']} · 多版本合集"))}</div>'
                     f'<h1>{html_lines(tx("dhero.fresh.h1", f"{D['core']}\n{D['sub']}"), "mark")}</h1><p>{d_desc}</p>')
    else:  # ink
        hero_tail = (f'<h1>{E(str(tx("dhero.ink.h1", D["core"])))}</h1>'
                     f'<div class="sub">{E(tx("dhero.ink.sub", D["sub"]))}</div><p>{d_desc}</p>')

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
    if style == 'red':
        chips = tx('dhero.red.chips', [f"{D['res']} 高清", f"{D['ver']}版本", '自动发货'])
        extra = '<div style="display:flex;gap:16px;justify-content:center;margin-top:26px">' + ''.join(
            f'<span style="border:1.5px solid rgba(245,196,81,.6);border-radius:30px;padding:8px 20px;font-size:20px;color:#FFE2A8;background:rgba(90,5,10,.35)">{E(str(c))}</span>' for c in chips) + '</div>'

    css += PV_CSS.replace('@@vars@@', PV_VARS[style])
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
            # 每个试看视频独立一张风格匹配卡片（编号/版本名/说明/时长 + 实测热区），可在工作台逐张改文案
            _ds = _fmt_dur((src or {}).get('duration_sec')) or str(g.get('spec') or '')
            _rl = str((src or {}).get('res_label') or '')
            entry['label'] = str(it.get('label') or entry['label'])
            entry['group_name'] = str(g.get('name') or '')
            entry['desc'] = str(it.get('desc') or '')
            entry['spec'] = _ds
            parts.append(dict(key=f'preview_{gno:02d}', title=f'试看 {gno:02d} · {it["label"]}',
                              common=False, hotspot=True, hot_videos=[entry],
                              body=preview_card_body(style, g, it, gno, spec=_ds, res_label=_rl)))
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
                        height, hp = ce.get('height'), ce.get('hotspot')
                        print('  [专属·复用]', sid, part['key'], 'h=', height)
                    else:
                        height, hp = _shoot(browser, doc, png_path, part)
                        rcache[ck] = {'hash': hx, 'file': rel, 'height': height, 'hotspot': hp}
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
    # 合并此前已渲染过的其它风格（保留多风格并存，切换已出图风格无需重拍；当前重拍风格排最前）
    _mp = os.path.join(OUT, 'manifest.json')
    try:
        _old = json.load(open(_mp, encoding='utf-8')) if os.path.exists(_mp) else {}
        _new_ids = {x['id'] for x in manifest['styles']}
        for _os_ in (_old.get('styles') or []):
            _ds_ = _os_.get('details') or []
            _pv_keys_ = [d for d in _ds_ if str(d.get('key') or '').startswith('preview_')]
            if _pv_keys_ and any(d.get('generic_preview') or not d.get('hotspots') for d in _pv_keys_):
                continue   # 仍是旧版通用试看图的缓存风格需重出升级，不当作已渲染新风格
            if _os_.get('id') and _os_['id'] not in _new_ids:
                manifest['styles'].append(_os_)
    except Exception as _e:
        print('  [警告] 合并旧 manifest 失败:', _e)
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
