# -*- coding: utf-8 -*-
"""从本机已有配置读取密钥写入 .env（不打印密钥），并提供 DeepSeek / 千问 VL 的调用封装。"""
import os, json, base64, io, re, urllib.request, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(ROOT, '.env')


def ensure_env():
    """没有 .env 时建一份空模板（Key 由网页「设置 → AI 模型接口」填写后写入）。"""
    if os.path.exists(ENV_PATH):
        return
    try:
        if os.path.exists(ENV_PATH + '.example'):
            import shutil
            shutil.copyfile(ENV_PATH + '.example', ENV_PATH)
            return
    except Exception:
        pass
    with open(ENV_PATH, 'w', encoding='utf-8') as f:
        f.write('DEEPSEEK_API_KEY=\nDEEPSEEK_BASE=https://api.deepseek.com/v1\nDEEPSEEK_MODEL=deepseek-flash\n'
                'QWEN_API_KEY=\nQWEN_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1\nQWEN_VL_MODEL=qwen3-vl-plus\n')


# 设置页「AI 模型接口」字段 ↔ .env 键名
AI_FIELDS = {
    'qwen': {'key': 'QWEN_API_KEY', 'base': 'QWEN_BASE', 'model': 'QWEN_VL_MODEL'},
    'deepseek': {'key': 'DEEPSEEK_API_KEY', 'base': 'DEEPSEEK_BASE', 'model': 'DEEPSEEK_MODEL'},
}
_AI_DEFAULT = {'QWEN_BASE': 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'QWEN_VL_MODEL': 'qwen3-vl-plus',
               'DEEPSEEK_BASE': 'https://api.deepseek.com/v1', 'DEEPSEEK_MODEL': 'deepseek-flash'}


def env():
    ensure_env()
    d = {}
    if os.path.exists(ENV_PATH):
        for line in open(ENV_PATH, encoding='utf-8'):
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.strip().split('=', 1)
                d[k] = v.strip().strip('"').strip("'")
    return d


def public_config():
    """给设置页回填用：不回传 Key 明文，只告诉是否已配置（留空 = 不修改）。"""
    e = env()
    out = {}
    for grp, m in AI_FIELDS.items():
        out[grp] = {'key': '', 'has_key': bool(e.get(m['key']))}
        for f in ('base', 'model'):
            out[grp][f] = e.get(m[f], '') or _AI_DEFAULT.get(m[f], '')
    return out


def save_env(patch):
    """把设置页填的 AI 接口写入 .env；留空 = 保持原值（Key 不回显，只填新值才覆盖）。"""
    cur = env()
    for grp, m in AI_FIELDS.items():
        g = (patch or {}).get(grp) or {}
        for f, k in m.items():
            if f not in g:
                continue
            v = str(g.get(f) or '').strip()
            if not v:
                cur.setdefault(k, _AI_DEFAULT.get(k, ''))
                continue            # 留空不改
            cur[k] = v
    order = ['DEEPSEEK_API_KEY', 'DEEPSEEK_BASE', 'DEEPSEEK_MODEL',
             'QWEN_API_KEY', 'QWEN_BASE', 'QWEN_VL_MODEL']
    lines = [f'{k}={cur[k]}' for k in order if k in cur]
    lines += [f'{k}={v}' for k, v in cur.items() if k not in order and v != '']
    with open(ENV_PATH, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return public_config()


def _post(url, key, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def deepseek_json(system, user, temperature=0.6):
    e = env()
    body = {
        'model': e.get('DEEPSEEK_MODEL', 'deepseek-flash'),
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
        'temperature': temperature,
        'response_format': {'type': 'json_object'},
    }
    d = _post((e.get('DEEPSEEK_BASE') or _AI_DEFAULT['DEEPSEEK_BASE']) + '/chat/completions', e['DEEPSEEK_API_KEY'], body)
    txt = d['choices'][0]['message']['content']
    return json.loads(txt)


def vl_json(img_path, prompt, maxw=1100, temperature=0.1):
    e = env()
    from PIL import Image
    im = Image.open(img_path).convert('RGB')
    if im.width > maxw:
        im = im.resize((maxw, int(im.height * maxw / im.width)))
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=82)
    uri = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
    body = {
        'model': e.get('QWEN_VL_MODEL', 'qwen3-vl-plus'),
        'messages': [{'role': 'user', 'content': [
            {'type': 'image_url', 'image_url': {'url': uri}},
            {'type': 'text', 'text': prompt}]}],
        'temperature': temperature,
    }
    d = _post((e.get('QWEN_BASE') or _AI_DEFAULT['QWEN_BASE']) + '/chat/completions', e['QWEN_API_KEY'], body)
    txt = d['choices'][0]['message']['content'].strip()
    txt = re.sub(r'^```(?:json)?\s*|\s*```$', '', txt)
    return json.loads(txt)
