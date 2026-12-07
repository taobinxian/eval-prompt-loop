"""Render self-contained reports from validated, redacted experiment data."""
from html import escape
import re


MODE = {'offline': '离线模拟 · 样例输出', 'api': 'API 实测', 'manual': '手工评分'}


def esc(value):
    return escape(str(value))


def difference(a, b):
    return round(b - a, 2)


def signed(value):
    return f'{value:+g}'


def mark(value):
    text = esc(value).replace('|', '&#124;').replace('\n', ' ')
    return re.sub(r'([\\*`_\[\]])', r'\\\1', text)


def fence(text, language='text'):
    ticks = '`' * max(3, 1 + max(map(len, re.findall(r'`+', text)), default=0))
    return f'{ticks}{language}\n{text.rstrip()}\n{ticks}'


def prompt_markdown(patches):
    return '\n\n'.join(f'# 补齐提示词 · {mark(name)}\n\n' + fence(item['prompt'])
                       for name, item in patches.items()) + '\n'


def markdown(data):
    pack, calibration = data['pack'], data['calibration']
    first, second = (data[r]['judgments'] for r in ('round1', 'round2'))
    lines = [
        f'# {mark(pack["title"])} · 评测报告', '', MODE[data['mode']], '', mark(pack['description']), '',
        '## 校准与两轮结果', '',
        '校准 PASS · ' + ' / '.join(f'{tier} {score:g}' for tier, score in calibration['scores'].items()),
        f'跨度 {calibration["spread"]:g} 分 · 平均变化 {signed(data["average_gain"])} 分 · 第二轮最高分 {mark(data["top_model"])}',
        '', '| 模型 | 首轮 / 100 | 次轮 / 100 | 变化 |', '| --- | ---: | ---: | ---: |',
    ]
    for model, card in first.items():
        a, b = card['total'], second[model]['total']
        lines.append(f'| {mark(model)} | {a:g} | {b:g} | {signed(difference(a, b))} |')
    lines.extend(['', '## 模型与维度', '', '| 模型 | 维度 | 首轮 / 5 | 次轮 / 5 | 变化 |',
                  '| --- | --- | ---: | ---: | ---: |'])
    for model, card in first.items():
        for dim in pack['dimensions']:
            key = dim['id']
            a, b = card['dimensions'][key]['score'], second[model]['dimensions'][key]['score']
            lines.append(f'| {mark(model)} | {mark(dim["name"])} | {a:g} | {b:g} | {signed(difference(a, b))} |')
    lines.extend(['', '## Agent Team 分工', '', '| 阶段 | 推荐模型 | 得分 / 100 | 理由 |',
                  '| --- | --- | ---: | --- |'])
    for row in data['team']:
        lines.append(f'| {mark(row["stage"])} | {mark(row["model"])} | {row["score"]:g} | {mark(row["rationale"])} |')
    lines.extend(['', '## 提示词演进', '', '### 原始提示词', '', fence(pack['baseline_prompt'])])
    for name, patch in data['patches'].items():
        lines.extend(['', f'### {mark(name)}', ''])
        lines.extend(f'- {mark(d["name"])}（加权失分 {d["weighted_loss"]:g}）：{mark("；".join(d["fixes"]))}'
                     for d in patch['deficits'])
        lines.extend(['', fence(patch['prompt']), '', fence(patch['diff'], 'diff')])
    lines.extend(['', '## 裁判反馈'])
    for round_name, cards in [('首轮', first), ('次轮', second)]:
        for name, card in cards.items():
            lines.extend(['', f'### {round_name} · {mark(name)}', ''])
            for dim in pack['dimensions']:
                a = card['dimensions'][dim['id']]
                lines.append(f'- {mark(dim["name"])} {a["score"]:g}/5')
                for ok, label in [('strengths', '优势'), ('weaknesses', '缺项'), ('fix_suggestions', '改进')]:
                    lines.append(f'  - {label}：{mark("；".join(a[ok]))}')
    lines.extend(['', '分工基于本次输入及同一 Rubric 的第二轮分数。剩余缺项需用更多输入复测。',
                  '离线模式使用样例与规则信号，分数不代表真实模型能力。'])
    return '\n'.join(lines) + '\n'


CSS = """
:root{color-scheme:light;--paper:#f3f5f2;--card:#fff;--ink:#182823;--muted:#506258;--line:#ccd8cf;--accent:#115c41;--wash:#e6f2e9;--track:#e2eae3;--bar:#267554;--neg:#98352a;--neg-bg:#faeae5}
:root[data-theme=dark]{color-scheme:dark;--paper:#101a17;--card:#172520;--ink:#e4f0e6;--muted:#adbfaf;--line:#364c40;--accent:#9cdbb8;--wash:#203d2e;--track:#2d4538;--bar:#76c69b;--neg:#ffc0b1;--neg-bg:#4b2c26}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
button,summary{cursor:pointer}button:focus-visible,summary:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
a{color:var(--accent)}button{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);padding:8px 13px;border-radius:8px}
.shell{max-width:1280px;margin:auto;padding:0 34px}header{border-bottom:1px solid var(--line)}.topbar{display:flex;justify-content:space-between;align-items:center;padding-block:16px;gap:12px}
.brand{display:flex;align-items:center;gap:10px;font-weight:740;font-size:15px}.logo{color:var(--card);background:var(--accent);border-radius:7px;padding:4px 8px;font-size:16px}
main{padding-bottom:45px!important}.hero{display:grid;grid-template-columns:1.5fr 1fr;align-items:center;gap:34px;padding:38px 0 23px}
.label{font-size:12px;font-weight:730;letter-spacing:.10em;color:var(--muted)}h1,h2,h3,p{margin:0}h1{font-size:clamp(28px,4vw,47px);line-height:1.14;letter-spacing:-.04em;margin:8px 0 10px}
.hero p,.lede,.muted{color:var(--muted)}.hero p{font-size:15px}.badge,.gain{display:inline-block;border-radius:5px;padding:3px 8px;font-size:12px;font-weight:750;background:var(--wash);color:var(--accent)}
.calibration{border:1px solid var(--line);border-radius:12px;background:var(--card);padding:15px 18px}.calibration-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:11px}
.tiers{display:grid;grid-template-columns:repeat(3,1fr);gap:11px}.tier{font-size:12px;color:var(--muted)}.tier strong{color:var(--ink);display:block;font-size:21px;font-variant-numeric:tabular-nums}
.bar{display:block;background:var(--track);height:5px;border-radius:6px;overflow:hidden;margin-top:4px}.bar i{display:block;height:100%;background:var(--bar);width:var(--value)}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:27px}.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:13px 16px}
.kpi span{display:block;font-size:12px;color:var(--muted)}.kpi strong{display:block;font-size:23px;line-height:1.22;margin-top:4px;font-variant-numeric:tabular-nums}.kpi strong.model{font-size:17px;line-height:1.65}
section+section{margin-top:26px}.section-title{display:flex;align-items:end;justify-content:space-between;gap:12px;margin-bottom:10px}.section-title h2{font-size:22px;line-height:1.3;letter-spacing:-.02em}
.panel{border:1px solid var(--line);border-radius:12px;background:var(--card);padding:16px}.matrix{padding:0;overflow:hidden}.matrix table{width:100%;table-layout:fixed;border-collapse:collapse}
.matrix th,.matrix td{padding:11px 13px;text-align:left;vertical-align:middle;border-bottom:1px solid var(--line)}.matrix thead th{font-size:12px;color:var(--muted);background:var(--wash)}
.matrix tbody tr:last-child>*{border-bottom:0}.matrix tbody th{font-size:13px}.pair{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:13px;font-variant-numeric:tabular-nums}
.gain{padding:1px 5px;white-space:nowrap}.gain.neg{color:var(--neg);background:var(--neg-bg)}.old{color:var(--muted)}
.team{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.stage h3{font-size:15px;margin:4px 0 7px}.stage p{font-size:12px;color:var(--muted);margin-top:7px}.stage .winner{font-size:13px;font-weight:700;color:var(--ink)}
details{border:1px solid var(--line);border-radius:9px;background:var(--card);margin:8px 0;padding:11px 14px}summary{font-weight:700}details[open]>summary{margin-bottom:10px}
.prompt-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:10px 0}pre{margin:6px 0 0;background:var(--paper);padding:10px;border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.6 ui-monospace,monospace;max-height:420px;overflow:auto}
ul{margin:7px 0;padding-left:20px}.feedback{display:grid;grid-template-columns:1fr 1fr;gap:14px}.feedback h3{font-size:14px}.feedback p{margin:6px 0;font-size:13px}footer{border-top:1px solid var(--line);padding:18px 0 30px;color:var(--muted);font-size:12px}
@media(max-width:850px){.hero{grid-template-columns:1fr 1fr;gap:14px}.team{grid-template-columns:repeat(2,1fr)}.matrix th,.matrix td{padding:8px}}
@media(max-width:600px){.shell{padding-inline:15px}.topbar{padding-block:11px}.hero{grid-template-columns:1fr;gap:12px;padding:19px 0 12px}.hero p{font-size:13px}.calibration{padding:10px 12px}.kpis{grid-template-columns:1fr 1fr;gap:8px;margin-bottom:19px}.kpi{padding:9px 11px}.kpi strong{font-size:20px}.kpi strong.model{font-size:14px}.section-title{display:block}.section-title h2{font-size:19px}.lede{font-size:12px}.matrix thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}.matrix table,.matrix tbody{display:block}.matrix tr{display:grid;grid-template-columns:1fr 1fr;gap:0 10px;padding:9px 12px;border-bottom:1px solid var(--line)}.matrix tr:last-child{border-bottom:0}.matrix th,.matrix td{display:block;border:0;padding:5px 0}.matrix tbody th{grid-column:1/-1}.matrix td::before{content:attr(data-label);font-size:12px;color:var(--muted)}.team{gap:8px}.stage{padding:11px}.prompt-grid,.feedback{grid-template-columns:1fr}}
"""


def gate_tiers(cal):
    chunks = []
    for tier, label in [('poor', '差'), ('medium', '中'), ('good', '好')]:
        score = cal['scores'].get(tier)
        metric = f'<strong>{score:g}</strong>{bar(score)}' if score is not None else '<strong>—</strong>'
        chunks.append(f'<div class="tier">{label} / {tier}{metric}</div>')
    return ''.join(chunks)


def failed_calibration_report(pack, cal):
    text = ['# 校准未通过', '', '评分卡修正后重新运行评测。', '']
    text.extend(f'- {mark(item)}' for item in cal['failed_checks'] + cal['advice'])
    items = ''.join(f'<li>{esc(item)}</li>' for item in cal['failed_checks'] + cal['advice'])
    html = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">"""
        f'<title>校准未通过 · {esc(pack["title"])}</title><style>{CSS}</style>'
        f'<main class="shell"><div class="hero"><div><h1>{esc(pack["title"])}</h1><p>校准未通过</p></div>'
        f'<div class="calibration"><div class="calibration-top"><strong>三档 Rubric 校准</strong>'
        f'<span class="gain neg">FAIL</span></div><div class="tiers">{gate_tiers(cal)}</div></div></div>'
        f'<section class="panel"><h2>修正后重新校准</h2><ul>{items}</ul></section></main></html>'
    )
    return '\n'.join(text) + '\n', html


def bar(score, maximum=100):
    return f'<span class="bar" aria-hidden="true"><i style="--value:{score/maximum*100:g}%"></i></span>'


def change(a, b, maximum):
    delta = difference(a, b)
    cls = 'gain neg' if delta < 0 else 'gain'
    return (f'<span class="pair"><span><span class="old">{a:g}</span> → <strong>{b:g}</strong></span>'
            f'<span class="{cls}">{signed(delta)}</span></span>' + bar(b, maximum))


def html_report(data):
    pack, cal = data['pack'], data['calibration']
    first, second = (data[r]['judgments'] for r in ('round1', 'round2'))
    title = esc(pack['title'])
    tiers = gate_tiers(cal)
    metrics = [('校准分差', f'{cal["spread"]:g} 分'), ('两轮平均变化', f'{signed(data["average_gain"])} 分'),
               ('第二轮最高分', data['top_model']), ('推荐分工', f'{len(data["team"])} 个阶段')]
    kpis = ''.join(f'<div class="kpi"><span>{label}</span><strong class="{"model" if i == 2 else ""}">{esc(value)}</strong></div>'
                   for i, (label, value) in enumerate(metrics))
    dims = pack['dimensions']
    headings = ''.join(f'<th scope="col">{esc(d["name"])} · {d["weight"]}%</th>' for d in dims)
    rows = []
    for model, a in first.items():
        b = second[model]
        cells = [f'<td data-label="总分 / 100">{change(a["total"], b["total"], 100)}</td>']
        for dim in dims:
            key = dim['id']
            cells.append(f'<td data-label="{esc(dim["name"])}">{change(a["dimensions"][key]["score"], b["dimensions"][key]["score"], 5)}</td>')
        rows.append(f'<tr><th scope="row">{esc(model)}</th>{"".join(cells)}</tr>')
    team = ''.join(
        f'<article class="panel stage"><span class="label">阶段 {i:02d}</span><h3>{esc(row["stage"])}</h3>'
        f'<span class="winner">{esc(row["model"])}</span> <span class="gain">{row["score"]:g}/100</span>'
        f'<p>{esc(row["rationale"])}</p></article>' for i, row in enumerate(data['team'], 1))
    patches = []
    for name, patch in data['patches'].items():
        deficits = ''.join(f'<li>{esc(d["name"])} · 加权失分 {d["weighted_loss"]:g}：{esc("；".join(d["fixes"]))}</li>'
                           for d in patch['deficits']) or '<li>首轮没有观察到失分。</li>'
        patches.append(
            f'<details {"open" if len(data["patches"]) == 1 else ""}><summary>{esc(name)} · 提示词与首轮缺项</summary>'
            f'<div class="prompt-grid"><div><span class="label">原始提示词</span><pre>{esc(pack["baseline_prompt"])}</pre></div>'
            f'<div><span class="label">补齐提示词</span><pre>{esc(patch["prompt"])}</pre></div></div>'
            f'<h3>失分修复项</h3><ul>{deficits}</ul><details><summary>查看逐行差异</summary><pre>{esc(patch["diff"])}</pre></details></details>')
    feedback = []
    for model in first:
        rounds = []
        for label, card in [('首轮', first[model]), ('次轮', second[model])]:
            blocks = []
            for dim in dims:
                item = card['dimensions'][dim['id']]
                notes = ''.join(f'<p><strong>{label}：</strong>{esc("；".join(item[key]))}</p>'
                                for key, label in [('strengths','优势'), ('weaknesses','缺项'), ('fix_suggestions','改进')])
                blocks.append(f'<div class="panel"><h3>{esc(dim["name"])} · {item["score"]:g}/5</h3>{notes}</div>')
            rounds.append(f'<div><h3>{label} · {card["total"]:g}/100</h3>{"".join(blocks)}</div>')
        feedback.append(f'<details><summary>{esc(model)} · 裁判反馈</summary><div class="feedback">{"".join(rounds)}</div></details>')
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title} · Eval Prompt Loop</title><style>{CSS}</style>
<script>try{{document.documentElement.dataset.theme=localStorage.getItem('epl-theme')==='dark'?'dark':'light'}}catch{{}}</script>
</head><body><header><div class="shell topbar"><div class="brand"><span class="logo" aria-hidden="true">↻</span>Eval Prompt Loop</div>
<button id="theme" type="button" aria-pressed="false">暗色主题</button></div></header>
<main class="shell"><div class="hero"><div><span class="label">{MODE[data['mode']]}</span><h1>{title}</h1><p>{esc(pack['description'])}</p></div>
<div class="calibration"><div class="calibration-top"><strong>三档 Rubric 校准</strong><span class="badge">PASS</span></div><div class="tiers">{tiers}</div></div></div>
<div class="kpis">{kpis}</div>
<section><div class="section-title"><h2>模型 × 维度</h2><p class="lede">首轮 → 次轮 · 总分 / 100 · 维度 / 5</p></div>
<div class="panel matrix"><table aria-label="模型与维度双轮得分"><thead><tr><th scope="col">模型</th><th scope="col">总分</th>{headings}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>
<section><div class="section-title"><h2>推荐 Agent Team</h2><p class="lede">按第二轮各阶段得分选择</p></div><div class="team">{team}</div></section>
<section><div class="section-title"><h2>提示词演进</h2><p class="lede">保留原始输入，补齐顺序与失分项</p></div>{"".join(patches)}</section>
<section><div class="section-title"><h2>裁判反馈</h2><p class="lede">展开对比两轮逐维判断</p></div>{"".join(feedback)}</section>
</main><footer><div class="shell">{"样例输出仅演示评测流程，不代表实测模型排名。" if data['mode']=='offline' else "分工仅基于本次输入和 Rubric。仍需更多代表性输入复测。"} · {esc(pack['pack_id'])}</div></footer>
<script>
const button=document.getElementById('theme'), root=document.documentElement;
function sync(){{const dark=root.dataset.theme==='dark';button.textContent=dark?'亮色主题':'暗色主题';button.setAttribute('aria-pressed',String(dark));}}
button.addEventListener('click',()=>{{root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';try{{localStorage.setItem('epl-theme',root.dataset.theme)}}catch{{}}sync();}});sync();
</script></body></html>
"""
