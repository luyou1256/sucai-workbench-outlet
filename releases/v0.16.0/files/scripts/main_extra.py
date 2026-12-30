# -*- coding: utf-8 -*-
"""主图第 2–5 张：效果/多版本预览、服务模式(自动发货)、发货与售后、白底图。
4 套风格共用一套结构，只换主题变量；文案取自 data/content.json。"""
import html
from texts import tx, html_lines
from tpl import dyn

E = html.escape

THEMES = {
    'business': dict(
        bg='radial-gradient(ellipse 120% 80% at 50% -10%,#1c4f8c 0%,#0d2a4d 50%,#061427 100%)',
        fg='#F4F7FC', sub='#A9BDD8', dim='#8399B5',
        accent='#F2C14E', accent2='#F6D078', accent_fg='#0A1E38',
        card='linear-gradient(180deg,rgba(255,255,255,.075),rgba(255,255,255,.025))',
        card_border='rgba(242,193,78,.32)', card_shadow='', radius='14px',
        title_css='background:linear-gradient(180deg,#FFF2C6,#F7D374 40%,#D9A031 78%,#B77E1A);-webkit-background-clip:text;background-clip:text;color:transparent;',
        em_css='', kicker_css='letter-spacing:7px;',
        foot_bg='linear-gradient(90deg,#E7B23F,#F6D078 50%,#E7B23F)', foot_fg='#0A1E38', foot_extra='',
        num_font='Georgia,serif',
        extra_css='''.deco{background-image:linear-gradient(rgba(255,255,255,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.05) 1px,transparent 1px);background-size:50px 50px;-webkit-mask-image:radial-gradient(ellipse at 50% 30%,#000 30%,transparent 82%)}
.frame{position:absolute;inset:26px;border:1px solid rgba(242,193,78,.38);pointer-events:none}''',
        deco_html='<div class="deco"></div><div class="frame"></div>',
        kicker={'preview': 'MULTI-VERSION COLLECTION', 'service': 'AUTO DELIVERY · 24H', 'after': 'AFTER-SALES GUARANTEE'},
        extra_foot='',
    ),
    'warm': dict(
        bg='#FFF3E0', fg='#2B1608', sub='#6B4A2E', dim='#8A6A4A',
        accent='#D8351D', accent2='#FFD34D', accent_fg='#fff',
        card='#ffffff', card_border='#2B1608', card_shadow='5px 5px 0 #2B1608;', radius='18px',
        title_css='color:#2B1608;',
        em_css='background:linear-gradient(180deg,transparent 56%,#FFD34D 56%,#FFD34D 92%,transparent 92%);padding:0 10px;color:#2B1608;',
        kicker_css='background:#2B1608;color:#FFE2B8;padding:8px 26px;border-radius:30px;letter-spacing:3px;display:inline-block;font-size:23px;',
        foot_bg='#2B1608', foot_fg='#FFE2B8', foot_extra='',
        num_font='"Noto Sans SC",sans-serif',
        extra_css='''.deco{background-image:radial-gradient(#E8C9A3 1.6px,transparent 1.6px);background-size:34px 34px;opacity:.5}''',
        deco_html='<div class="deco"></div>',
        kicker={'preview': '多版本合集 · 画面示意', 'service': '自动发货 · 不用等人工', 'after': '售后保障 · 失效补发'},
        extra_foot='',
    ),
    'edu': dict(
        bg='#F6F1E4', fg='#1D3A33', sub='#5E6F69', dim='#7A8A83',
        accent='#B07A1E', accent2='#F5C24B', accent_fg='#1D3A33',
        card='#FFFDF7', card_border='#1D3A33', card_shadow='5px 5px 0 #1D3A33;', radius='4px',
        title_css='color:#1D3A33;',
        em_css='box-shadow:inset 0 -30px 0 #F5C24B;color:#1D3A33;',
        kicker_css='background:#1D3A33;color:#F6F1E4;padding:7px 18px;letter-spacing:5px;display:inline-block;font-size:21px;',
        foot_bg='#1D3A33', foot_fg='#F6F1E4', foot_extra='',
        num_font='Georgia,serif',
        extra_css='''.deco{background-image:radial-gradient(#D9D0B8 1.4px,transparent 1.4px);background-size:30px 30px;opacity:.55}''',
        deco_html='<div class="deco"></div>',
        kicker={'preview': '素材档案 / 画面预览', 'service': '发货说明 / 服务模式', 'after': '售后条款 / 补发说明'},
        extra_foot='',
    ),
    'tool': dict(
        bg='#0B0E13', fg='#E6EDF3', sub='#93A6BC', dim='#6E8899',
        accent='#7CF5D0', accent2='#C8F560', accent_fg='#0B0E13',
        card='#121821', card_border='#223040', card_shadow='', radius='12px',
        title_css='color:#E6EDF3;',
        em_css='color:#C8F560;',
        kicker_css='font-family:Consolas,monospace;letter-spacing:1px;font-size:21px;color:#7CF5D0;',
        foot_bg='#0F1A1F', foot_fg='#7CF5D0', foot_extra='border-top:1px solid #2A4A55;',
        num_font='Consolas,monospace',
        extra_css='''.deco{background-image:linear-gradient(rgba(124,245,208,.055) 1px,transparent 1px),linear-gradient(90deg,rgba(124,245,208,.055) 1px,transparent 1px);background-size:40px 40px}
.glow{position:absolute;width:700px;height:700px;left:-240px;top:-300px;background:radial-gradient(circle,rgba(124,245,208,.16),transparent 66%);filter:blur(8px)}
.glow2{position:absolute;width:620px;height:620px;right:-240px;bottom:-300px;background:radial-gradient(circle,rgba(200,245,96,.12),transparent 66%);filter:blur(8px)}''',
        deco_html='<div class="deco"></div><div class="glow"></div><div class="glow2"></div>',
        kicker={'preview': '$ preview_grid --versions=9', 'service': '$ deliver_service --mode=auto', 'after': '$ after_sales --policy=3m'},
        extra_foot='',
    ),
    'red': dict(
        bg='radial-gradient(ellipse 120% 80% at 50% -8%,#C8181F 0%,#9A0F15 52%,#6B070B 100%)',
        fg='#FFF5DC', sub='#F3D59B', dim='#DDBE8A',
        accent='#F5C451', accent2='#FFE08A', accent_fg='#6B070B',
        card='linear-gradient(180deg,rgba(255,240,205,.10),rgba(255,220,150,.04))',
        card_border='rgba(245,196,81,.45)', card_shadow='', radius='14px',
        title_css='color:#FFE08A;text-shadow:0 4px 0 rgba(90,5,8,.45);',
        em_css='background:#FFE08A;color:#7A090E;padding:0 14px;border-radius:10px;',
        kicker_css='border:1px solid rgba(245,196,81,.7);color:#FFE08A;padding:7px 24px;border-radius:30px;letter-spacing:4px;display:inline-block;font-size:21px;',
        foot_bg='linear-gradient(90deg,#E3AE38,#FFE08A 50%,#E3AE38)', foot_fg='#6B070B', foot_extra='',
        num_font='"STZHONGS","Source Han Serif SC","STSONG","SimSun",serif',
        extra_css='''.deco{background-image:radial-gradient(rgba(255,224,138,.16) 1.5px,transparent 1.5px);background-size:36px 36px;opacity:.5}
.frame{position:absolute;inset:26px;border:2px solid rgba(245,196,81,.42);pointer-events:none}''',
        deco_html='<div class="deco"></div><div class="frame"></div>',
        kicker={'preview': '多版本合集 · 画面预览', 'service': '自动发货 · 拍下即发', 'after': '售后保障 · 安心选购'},
        extra_foot='',
    ),
    'fresh': dict(
        bg='linear-gradient(165deg,#F2FAF4 0%,#E4F5E9 58%,#D8F0E2 100%)',
        fg='#1E3A2F', sub='#4E7D67', dim='#729988',
        accent='#2E8B62', accent2='#A8E6C5', accent_fg='#fff',
        card='#FFFFFF', card_border='#CBEBD8', card_shadow='0 10px 24px rgba(46,139,98,.08);', radius='22px',
        title_css='color:#1E3A2F;',
        em_css='background:linear-gradient(180deg,transparent 58%,#A8E6C5 58%,#A8E6C5 94%,transparent 94%);color:#1E3A2F;',
        kicker_css='background:#2E8B62;color:#FFFFFF;padding:8px 24px;border-radius:30px;letter-spacing:3px;display:inline-block;font-size:21px;',
        foot_bg='#1F5C43', foot_fg='#E8FFF3', foot_extra='',
        num_font='"Noto Sans SC",sans-serif',
        extra_css='''.deco{background-image:radial-gradient(#BCE5CC 2px,transparent 2px);background-size:34px 34px;opacity:.45}''',
        deco_html='<div class="deco"></div>',
        kicker={'preview': '多版本合集 · 内容一览', 'service': '自动发货 · 无需久等', 'after': '售后保障 · 全程无忧'},
        extra_foot='',
    ),
    'ink': dict(
        bg='linear-gradient(180deg,#F6F1E6 0%,#EFE8D8 100%)',
        fg='#1E201C', sub='#5E5B52', dim='#8A8477',
        accent='#B33226', accent2='#1E201C', accent_fg='#F6F1E6',
        card='rgba(255,252,245,.85)', card_border='#2B2D28', card_shadow='4px 4px 0 rgba(30,32,28,.85);', radius='4px',
        title_css='font-family:"STKAITI","KaiTi","STSONG","SimSun",serif;color:#1E201C;',
        em_css='box-shadow:inset 0 -22px 0 rgba(30,32,28,.14);color:#1E201C;',
        kicker_css='background:#1E201C;color:#F6F1E6;padding:7px 22px;letter-spacing:5px;display:inline-block;font-size:20px;',
        foot_bg='#1E201C', foot_fg='#F4EFE4', foot_extra='',
        num_font='"STKAITI","KaiTi","STSONG",serif',
        extra_css='''.deco{background-image:radial-gradient(rgba(60,55,45,.08) 1.2px,transparent 1.2px);background-size:26px 26px;opacity:.6}
.frame{position:absolute;inset:24px;border:1.5px solid rgba(30,32,28,.35);pointer-events:none}''',
        deco_html='<div class="deco"></div><div class="frame"></div>',
        kicker={'preview': '卷二 · 内容一览', 'service': '自动交付 · 即拍即得', 'after': '承诺保障 · 售后无忧'},
        extra_foot='',
    ),
}

def _sub(tpl, t):
    for k, v in t.items():
        tpl = tpl.replace('@@' + k + '@@', str(v))
    return tpl


BASE_CSS = '''
*{margin:0;padding:0;box-sizing:border-box}
body{width:1000px;height:1000px;overflow:hidden;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif}
.stage{position:relative;width:1000px;height:1000px;overflow:hidden;background:@@bg@@;color:@@fg@@}
.deco{position:absolute;inset:0}
.head{position:absolute;left:56px;right:56px;top:52px;text-align:center}
.kicker{font-size:22px;font-weight:600;color:@@accent@@;@@kicker_css@@}
.title{font-size:106px;line-height:1.14;font-weight:900;letter-spacing:3px;margin-top:16px;@@title_css@@}
.title em{font-style:normal;@@em_css@@}
.sub{font-size:29px;color:@@sub@@;margin-top:16px;letter-spacing:2px}
.card{background:@@card@@;border:2px solid @@card_border@@;border-radius:@@radius@@;box-shadow:@@card_shadow@@}
.foot{position:absolute;left:0;right:0;bottom:0;height:88px;display:flex;align-items:center;justify-content:center;font-size:28px;font-weight:700;letter-spacing:2px;background:@@foot_bg@@;color:@@foot_fg@@;@@foot_extra@@}
@@extra_css@@
'''

PREVIEW_CSS = '''
.pvgrid{position:absolute;left:56px;right:56px;top:452px;display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.pv{padding:10px 10px 8px}
.scr{position:relative;height:132px;border-radius:8px;overflow:hidden;background:radial-gradient(ellipse at 50% 62%,var(--c2) 0%,transparent 58%),linear-gradient(160deg,var(--c1),var(--c3))}
.scr:before{content:"";position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.07) 1px,transparent 1px);background-size:26px 26px}
.scr .beam{position:absolute;top:-40px;width:120px;height:220px;background:linear-gradient(180deg,rgba(255,255,255,.28),transparent 70%);filter:blur(6px)}
.scr .bl{left:18px;transform:rotate(20deg)} .scr .br{right:18px;transform:rotate(-20deg)}
.scr .bar{position:absolute;left:0;right:0;bottom:0;height:26px;background:linear-gradient(0deg,rgba(0,0,0,.45),transparent)}
.scr .play{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:44px;height:44px;border-radius:50%;background:rgba(255,255,255,.9);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 7px rgba(255,255,255,.16)}
.scr .play i{width:0;height:0;border-left:15px solid rgba(10,20,35,.85);border-top:9px solid transparent;border-bottom:9px solid transparent;margin-left:3px}
.scr .dur{position:absolute;right:8px;bottom:6px;font-family:Consolas,monospace;font-size:14px;color:#fff;background:rgba(0,0,0,.45);padding:1px 6px;border-radius:4px}
.pvlb{display:flex;align-items:center;justify-content:space-between;margin-top:9px}
.pvlb b{font-size:22px;font-weight:700;letter-spacing:1px}
.pvlb span{font-size:16px;color:@@dim@@}
.pvnote{position:absolute;left:0;right:0;bottom:100px;text-align:center;font-size:19px;color:@@dim@@;letter-spacing:1px}
'''

SERVICE_CSS = '''
.steps{position:absolute;left:56px;right:56px;top:474px;display:grid;grid-template-columns:1fr 1fr;gap:18px}
.st{display:flex;align-items:center;gap:18px;padding:22px 24px;height:138px}
.st .no{font-family:@@num_font@@;font-size:46px;font-weight:800;color:@@accent@@;line-height:1;flex:none;width:64px}
.st b{display:block;font-size:32px;font-weight:800;letter-spacing:1px}
.st span{display:block;font-size:21px;color:@@sub@@;margin-top:6px;letter-spacing:1px}
.steps + .tip{position:absolute;left:0;right:0;bottom:104px;text-align:center;font-size:20px;color:@@dim@@;letter-spacing:2px}
'''

AFTER_CSS = '''
.rows{position:absolute;left:56px;right:56px;top:474px;display:flex;flex-direction:column;gap:16px}
.row{display:flex;align-items:center;gap:22px;padding:20px 26px;height:118px}
.ic{width:58px;height:58px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:900;background:@@accent@@;color:@@accent_fg@@;font-family:@@num_font@@}
.row b{display:block;font-size:31px;font-weight:800;letter-spacing:1px}
.row span{display:block;font-size:21px;color:@@sub@@;margin-top:4px;letter-spacing:1px}
'''

# 预览格子只保留 6 套配色；名称/时长按当前商品 content.json 的 versions 生成（不再写死原商品）
TILE_LOOK = [
    ('#8f1d14', '#f2c14e', '#2a0705'),
    ('#0f3d63', '#7cf5d0', '#061427'),
    ('#1d3a33', '#f5c24b', '#0c211c'),
    ('#3b1d5e', '#f7a8ff', '#150a26'),
    ('#5e2a10', '#ffd08a', '#1f0c05'),
    ('#0d3f45', '#8ff0e0', '#04201f'),
]


def _tile_defaults(content, D):
    """主图 02 预览格子的默认文案：取 content.versions 的前 6 个（名称 + 单条时长）。"""
    rows = []
    for v in (content.get('versions') or [])[:6]:
        if isinstance(v, dict) and v.get('name'):
            rows.append([str(v['name']), D.get('dur') or ''])
    if not rows:
        rows = [[f'版本 {i+1:02d}', D.get('dur') or ''] for i in range(4)]
    return rows


def _head(t, kick, title, sub):
    return (f'<div class="head"><div class="kicker">{E(kick)}</div>'
            f'<div class="title">{title}</div><div class="sub">{E(sub)}</div></div>')


def main_extra_html(style, kind, content):
    D = dyn(content)
    t = THEMES[style]
    css = _sub(BASE_CSS, t)
    deco = t['deco_html']
    mk = {'preview': 'main02', 'service': 'main03', 'after': 'main04'}[kind]
    kick = tx(f'{mk}.{style}.kicker', t['kicker'][kind])
    if kind == 'preview':
        tile_rows = tx('main02.*.tiles', _tile_defaults(content, D))
        tiles = ''
        for k, row in enumerate(tile_rows):
            name, dur = (list(row) + ['', ''])[:2]
            c1, c2, c3 = TILE_LOOK[k % len(TILE_LOOK)]
            tiles += (f'<div class="card pv"><div class="scr" style="--c1:{c1};--c2:{c2};--c3:{c3}">'
                      f'<span class="beam bl"></span><span class="beam br"></span><span class="bar"></span>'
                      f'<span class="play"><i></i></span><span class="dur">{E(str(dur))}</span></div>'
                      f'<div class="pvlb"><b>{E(str(name))}</b><span>{E(D["res"])}</span></div></div>')
        title_html = html_lines(tx('main02.*.title', f"{D['ver']}版本\n画面预览"), 'em')
        sub = tx('main02.*.sub', ' · '.join(str(v.get('name', '')) for v in (content.get('versions') or [])) or D['sub'])
        note = tx('main02.*.note', '* 画面为版式示意，实际内容以网盘内文件为准')
        foot = tx('main02.*.foot', D['spec'])
        body = (deco + _head(t, kick, title_html, sub)
                + f'<div class="pvgrid">{tiles}</div>'
                + f'<div class="pvnote">{E(str(note))}</div>'
                + f'<div class="foot">{E(str(foot))}</div>')
        css += _sub(PREVIEW_CSS, t)
    elif kind == 'service':
        steps = tx('main03.*.steps', [['拍下付款', '选好版本 直接下单'], ['系统自动发链接', '百度网盘链接自动发送'],
                                      ['保存 / 下载', '打开链接 转存到自己的网盘'], ['随时使用', '素材留在网盘 随时下载']])
        cards = ''.join(
            f'<div class="card st"><div class="no">{i+1:02d}</div><div><b>{E(str(row[0]))}</b><span>{E(str(row[1]))}</span></div></div>'
            for i, row in enumerate(steps) if len(row) >= 2)
        title_html = html_lines(tx('main03.*.title', '自动发货\n24H 值守'), 'em')
        sub = tx('main03.*.sub', '拍下即发百度网盘链接 · 无需等人工')
        tip = tx('main03.*.tip', '拍下后不用找我 · 系统自动发货 · 半夜下单也能收到')
        foot = tx('main03.*.foot', '虚拟商品 自动发货 · 拍前请确认版本与用途')
        body = (deco + _head(t, kick, title_html, sub)
                + f'<div class="steps">{cards}</div>'
                + f'<div class="tip">{E(str(tip))}</div>'
                + f'<div class="foot">{E(str(foot))}</div>')
        css += _sub(SERVICE_CSS, t)
    else:  # after
        rows = tx('main04.*.rows', [['链接失效 免费补发', '购买起 3 个月内有效 · 凭订单联系'],
                                     ['素材丢失 联系即补', '提供订单信息 · 核实后补发'],
                                     ['拍前请确认', '虚拟数字素材 · 不支持退换']])
        icons = ['✓', '↻', '!']
        cards = ''.join(
            f'<div class="card row"><div class="ic">{icons[i % 3]}</div><div><b>{E(str(row[0]))}</b><span>{E(str(row[1]))}</span></div></div>'
            for i, row in enumerate(rows) if len(row) >= 2)
        title_html = html_lines(tx('main04.*.title', '售后无忧\n失效补发'), 'em')
        sub = tx('main04.*.sub', '链接失效 / 素材丢失 · 凭订单联系补发')
        foot = tx('main04.*.foot', '补发自购买起 3 个月内有效 · 虚拟商品不支持退换')
        body = (deco + _head(t, kick, title_html, sub)
                + f'<div class="rows">{cards}</div>'
                + f'<div class="foot">{E(str(foot))}</div>')
        css += _sub(AFTER_CSS, t)
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css}</style></head><body><div class="stage">{body}</div></body></html>'


# --------------------------------------------------------------------------- #
#  第 5 张：白底图（纯白 #FFFFFF、无文字、主体居中占 ~70%，通用一张缓存复用）
# --------------------------------------------------------------------------- #
def whitebg_html(mode='normal', tip=None):
    """白底图：纯白 #FFFFFF + 底部一行提示。
    mode='normal'   → 更多介绍请看详情页
    mode='tryview'  → 详情页可点击试看（该商品详情页有试看视频热点时用）
    """
    if tip is None:
        tip = tx('whitebg.tryview', '详情页可点击试看') if mode == 'tryview' else tx('whitebg.normal', '更多介绍请看详情页')
    tip = html.escape(str(tip))
    icon = '<span class="tri"></span>' if mode == 'tryview' else ''
    return '''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1000px;height:1000px;overflow:hidden;background:#fff}
.stage{position:relative;width:1000px;height:1000px;background:#fff}
.stack{position:absolute;left:0;top:14px;width:1000px;height:1000px;transform:scale(.85);transform-origin:50% 42%}
.scr{position:absolute;border-radius:30px;overflow:hidden;background:linear-gradient(160deg,#16345a,#0b2245 55%,#071630);box-shadow:0 26px 60px rgba(10,30,60,.18)}
.scr:before{content:"";position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.07) 1.5px,transparent 1.5px),linear-gradient(90deg,rgba(255,255,255,.07) 1.5px,transparent 1.5px);background-size:36px 36px}
.scr:after{content:"";position:absolute;inset:0;background:radial-gradient(ellipse 70% 55% at 50% 58%,rgba(242,193,78,.26),transparent 72%)}
.b2{width:470px;height:300px;left:130px;top:170px;transform:rotate(-9deg);background:linear-gradient(160deg,#12304f,#091a30);box-shadow:0 22px 50px rgba(10,30,60,.16)}
.b3{width:470px;height:300px;left:400px;top:140px;transform:rotate(8deg);background:linear-gradient(160deg,#1c2a52,#0d1530);box-shadow:0 22px 50px rgba(10,30,60,.16)}
.f1{width:640px;height:380px;left:180px;top:320px;background:linear-gradient(160deg,#1e4f8c,#0d2a4d 55%,#061427);box-shadow:0 30px 70px rgba(8,25,55,.28)}
.f1 .beams{position:absolute;inset:0}
.f1 .beam{position:absolute;top:-60px;width:150px;height:500px;background:linear-gradient(180deg,rgba(242,193,78,.42),rgba(242,193,78,.06) 60%,transparent 80%);filter:blur(9px)}
.f1 .bl{left:56px;transform:rotate(20deg)} .f1 .br{right:56px;transform:rotate(-20deg)}
.play{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:140px;height:140px;border-radius:50%;background:linear-gradient(180deg,#F7D374,#D9A031);display:flex;align-items:center;justify-content:center;box-shadow:0 14px 34px rgba(0,0,0,.35),0 0 0 14px rgba(255,255,255,.10)}
.play i{width:0;height:0;border-left:44px solid #091d33;border-top:27px solid transparent;border-bottom:27px solid transparent;margin-left:12px}
.cap{position:absolute;left:0;right:0;bottom:78px;display:flex;align-items:center;justify-content:center;gap:16px;font-family:"Noto Sans SC","Source Han Sans SC",sans-serif;font-size:58px;font-weight:800;letter-spacing:4px;color:#2A3543;line-height:1}
.cap .tri{width:0;height:0;border-left:30px solid #D9A031;border-top:18px solid transparent;border-bottom:18px solid transparent;margin-left:4px}
</style></head><body><div class="stage"><div class="stack">
<div class="scr b2"></div>
<div class="scr b3"></div>
<div class="scr f1"><span class="beams"><span class="beam bl"></span><span class="beam br"></span></span><span class="play"><i></i></span></div>
</div><div class="cap">__TIP__</div></div></body></html>'''.replace('__TIP__', icon + tip)
