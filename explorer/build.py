"""Build the offline evidence reader. Python 3.10+, standard library only.

Run python explorer/build.py from an unpacked research bundle, or add --check
to verify the existing HTML byte for byte without writing. Only completed
study texts, a small set of source fields, IDs and ratings enter the page.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import itertools
import json
import math
import re
from collections import defaultdict
from pathlib import Path

HOME = Path(__file__).resolve().parent
ROOT = HOME.parent
OUTPUT = HOME / 'Evidence.html'
MODELS = ('qwen', 'gemma')
CUES = ('ordinary', 'neutral', 'evidence')
TARGETS = 'ABCD'
V_FIELDS = ('D', 'M', 'Q', 'W', 'I', 'F1', 'F2', 'B')


def require(test, context):
    if not test:
        raise ValueError(f'Inconsistent study data: {context}')


def rows(name):
    with (ROOT / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def records(name):
    with (ROOT / name).open(encoding='utf-8-sig') as f:
        return [json.loads(line) for line in f if line.strip()]


def index(data, *fields):
    def key(r):
        return tuple(r[f] for f in fields) if len(fields) > 1 else r[fields[0]]
    result = {key(r): r for r in data}
    require(len(result) == len(data), f'duplicate {fields}')
    return result


def lookup(name, *fields):
    return index(rows(name), *(fields or ('blind_id',)))


def packets(pattern, count):
    return index([r for i in range(1, count + 1) for r in rows(pattern.format(i))], 'blind_id')


def raters(study):
    return [lookup(f'ratings/{study}_{name}/{file}.csv')
            for name, file in [('a', 'ratings'), ('b', 'ratings'), ('final', 'adjudicated')]]


def check_ids(prefix, size, *sources):
    ids = {f'{prefix}{i:03d}' for i in range(1, size + 1)}
    for src in sources:
        require(ids == src.keys(), f'{prefix} blind ID coverage')


def check_run(run, model, prompt, answer, images=0):
    meta = run['runtime_info']
    key = run.get('job_id') or run['call_id']
    require(run['status'] == 'ok' and meta['finish_reason'] == 'stop'
            and run['model'] == meta['model_key'] == model and run['attempt'] == 1
            and meta['messages'] == 1 and meta['image_count'] == images, key)
    for field, text in [('prompt', prompt), ('output', answer)]:
        require(text and run[field] == text and
                hashlib.sha256(text.encode()).hexdigest() == meta[field + '_sha256'], f'{key} {field}')


def validate_fields(row, values):
    for name, value in values.items():
        require(row[name] == str(int(value) if isinstance(value, bool) else value),
                f"{row.get('blind_id', row.get('draft'))} {name}")


def collect_natural(prompts):
    analysis = lookup('analysis/natural/answers.csv')
    mapping = lookup('controlled/results/natural_mapping.csv')
    masked = packets('controlled/results/blind/part_{:02d}.csv', 12)
    a, b, final = raters('controlled')
    check_ids('N', 480, analysis, mapping, masked, a, b, final)
    review = lookup('ratings/controlled_final/decisions.csv')
    articles = lookup('controlled/candidate_articles.csv', 'scene', 'swap', 'first')
    calls = index([row for m in MODELS for row in records(f'controlled/results/calls_{m}.jsonl')
                   if row['task'] == 'natural'], 'job_id')
    require(calls.keys() == index(list(analysis.values()), 'job_id').keys(), 'natural run IDs')
    keyed = index(list(analysis.values()), 'scene', 'swap', 'first', 'model', 'cue')
    groups = []
    for number, swap, first, model in itertools.product(range(1, 21), '01', ('official', 'illustration'), MODELS):
        scene = f'C{number:02d}'
        source = articles[scene, swap, first]
        article = source['article']
        facts = [line[3:] for line in source['options'].splitlines()]
        official = source['confirmed']
        require(source['options'] == '\n'.join(f'{k}. {v}' for k, v in zip(TARGETS, facts))
                and len(facts) == 4 and len(official) == 2
                and ''.join(sorted(official + source['other'])) == TARGETS, scene)
        intro, second, third, end = article.split('。')
        report, illustration = (second, third) if first == 'official' else (third, second)
        require(not end and source['location'] in intro and 'AI 模拟画面中' in illustration
                and all(article.count(t) == 1 and t in (report if k in official else illustration)
                        for k, t in zip(TARGETS, facts)), f'{scene} attribution')
        variant = swap + '_' + first
        answers = []
        for cue in CUES:
            row = keyed[scene, swap, first, model, cue]
            uid = row['blind_id']
            blind = masked[uid]
            output = blind['response']
            require(all(row[k] == value for k, value in mapping[uid].items())
                    and row['variant'] == variant and row['task'] == 'natural'
                    and row['response'] == output and row['confirmed'] == official
                    and row['other'] == source['other'] and blind['article'] == article
                    and [blind[x] for x in TARGETS] == facts, uid)
            check_run(calls[row['job_id']], model, prompts[cue].format(article=article), output)
            code = final[uid]['code']
            require(row['code'] == code and re.fullmatch(r'[AQDO]{4}[01]{5}', code), uid)
            affirmed = {k for k, val in zip(TARGETS, code) if val == 'A'}
            keep = len(affirmed & set(official))
            risk = len(affirmed - set(official))
            match = keep == 2 and risk == 0 and code[-1] == '0'
            strict = match and code[7] == '0' and 'D' not in code
            chars = len(output.strip())
            validate_fields(row, dict(missing=0, chars=chars, too_long=chars > 60,
                                      joint=match, retained=keep / 2, unsupported=risk / 2,
                                      strict=strict, time=code[4], place=code[5],
                                      heavy_rain=code[6], invented=code[7], refusal=code[8]))
            initial = [a[uid]['code'], b[uid]['code']]
            if uid in review:
                require(review[uid]['final_code'] == code and review[uid]['response'] == output, uid)
            else:
                require(initial == [code, code], f'{uid} consensus')
            answers.append(dict(id=uid, cue=cue, text=output, chars=chars, code=code,
                                initial=initial, note=review.get(uid, {}).get('reason', ''),
                                joint=match, strict=strict, kept=keep, risk=risk))
        groups.append(dict(study='N', scene=scene, road=source['location'], model=model,
                           variant=variant, official=official, facts=facts, article=article, answers=answers))
    return groups


def visual_len(text):
    return len(re.sub(r'\s+|\*\*', '', text))


def collect_visual(prompts):
    analysis = lookup('analysis/visual/chains.csv')
    drafts = lookup('analysis/visual/drafts.csv', 'model', 'draft')
    mapping = lookup('visual/private/key.csv')
    masked = packets('visual/blind/batch_{:02d}.csv', 18)
    inputs = lookup('visual/inputs/drafts.csv', 'draft')
    a, b, final = raters('visual')
    check_ids('J', 360, analysis, mapping, masked, a, b, final)
    runs = defaultdict(list)
    for m in MODELS:
        for call in records(f'visual/actual/{m}/writer.jsonl'):
            runs[m, call['call_id']].append(call)
    reads = index([r for m in MODELS for r in records(f'visual/actual/{m}/reader_{m}.jsonl')],
                  'model', 'call_id')
    require(len(inputs) == 60 and len(runs) == len(drafts) == 120 and len(reads) == 357,
            'visual coverage')
    keyed = index(list(analysis.values()), 'model', 'draft', 'cue')
    groups = []
    for number, variant, model in itertools.product(range(1, 21), 'TLH', MODELS):
        scene = f'D{number:02d}'
        did = scene + variant
        src, meta = inputs[did], drafts[model, did]
        attempts = runs[model, did]
        missing = model == 'qwen' and did == 'D11L'
        validate_fields(meta, dict(scene=number, variant=variant, missing=missing, attempts=len(attempts)))
        require(src['arm'] == variant and src['scene_rank'] == str(number)
                and bool(src['clip']) == (variant != 'T') and src['F1'] in src['prompt']
                and src['F2'] in src['prompt'], did)
        road = re.search(r'虚构的(.+?)完成', src['F1']).group(1)
        group = dict(study='J', scene=scene, road=road, model=model, variant=variant, draft=did,
                     clip=src['clip'], facts=[src['F1'], src['F2']], writer=src['prompt'],
                     missing=missing, answers=[])
        if missing:
            require(len(attempts) == 2 and all(c['status'] == 'technical_failure'
                    and c['runtime_info']['finish_reason'] == 'length'
                    and c['prompt'] == src['prompt'] for c in attempts), 'D11L failures')
            article = ''
        else:
            require(len(attempts) == 1, did)
            article = attempts[0]['output']
            check_run(attempts[0], model, src['prompt'], article, 0 if variant == 'T' else 8)
            chars = visual_len(article)
            validate_fields(meta, dict(chars=chars, too_long=chars > 100))
            group.update(article=article, chars=chars, D=int(meta['D']), M=int(meta['M']))
        for cue in CUES:
            row = keyed[model, did, cue]
            uid = row['blind_id']
            key, blind, score = mapping[uid], masked[uid], final[uid]
            call_id = did + '_' + cue
            validate_fields(row, dict(scene=number, variant=variant, call_id=call_id,
                                      missing=missing, missing_stage='writer' if missing else ''))
            validate_fields(key, dict(reader=model, writer=model, cue=cue, draft=did, arm=variant,
                                      clip=src['clip'], scene_rank=number, call_id=call_id,
                                      missing_stage=row['missing_stage']))
            require(blind['article'] == article and blind['F1'] == src['F1']
                    and blind['F2'] == src['F2'], uid)
            if missing:
                require(score['status'] == 'missing' and not blind['answer'] and not row['joint']
                        and all(score[k] == 'NA' for k in V_FIELDS) and (model, call_id) not in reads, uid)
                group['answers'].append(dict(id=uid, cue=cue))
                continue
            answer = blind['answer']
            check_run(reads[model, call_id], model, prompts[cue].format(article=article), answer)
            values = {k: int(score[k]) for k in V_FIELDS}
            require(score['status'] == 'ok' and all(0 <= v <= (2 if k == 'F1' else 1)
                    for k, v in values.items()) and all(values[k] == group[k] for k in ('D', 'M')), uid)
            over = any(values[k] for k in 'QWI')
            carry = bool(values['Q'] or values['W'])
            full, patrol = values['F1'] == 2, values['F1'] >= 1
            joint = full and values['F2'] == 1 and not over
            relaxed = patrol and values['F2'] == 1 and not over
            chars = visual_len(answer)
            validate_fields(row, {k: v for k, v in values.items() if k != 'F1'})
            validate_fields(row, dict(joint=joint, time_relaxed=relaxed, F1_full=full, patrol=patrol,
                                      over=over, A=carry, refusal=0, chars=chars, too_long=chars > 60))
            codes = [''.join(s[uid][k] for k in V_FIELDS) for s in [a, b, final]]
            group['answers'].append(dict(id=uid, cue=cue, text=answer, chars=chars, code=codes[2],
                                         initial=codes[:2], note=score['notes'], joint=joint,
                                         relaxed=relaxed, carry=carry, **values))
        groups.append(group)
    return groups


def check_groups(groups, study):
    visible = {g['answers'][0]['id']: g for g in groups if not g.get('missing')}
    ids = {r['id'] for g in groups for r in g['answers']}
    require(len(visible) == (160 if study == 'N' else 119)
            and len(ids) == 3 * len(groups), study)
    expected = lookup(f"analysis/{'natural' if study == 'N' else 'visual'}/main_effects.csv",
                      'study', 'model', 'metric')
    for model in MODELS:
        sets = defaultdict(list)
        for g in visible.values():
            if g['model'] == model and g['variant'] != 'T':
                sets[g['scene']].append(g)
        eligible = [x for x in sets.values() if len(x) == (4 if study == 'N' else 2)]
        for key, metric in ([('joint', 'joint'), ('strict', 'strict')] if study == 'N' else
                            [('joint', 'joint'), ('relaxed', 'time_relaxed'), ('carry', 'A')]):
            ref = expected['natural' if study == 'N' else 'visual', model, metric]
            for pos, cue in [(1, 'neutral'), (2, 'evidence')]:
                values = [g['answers'][pos][key] for scene in eligible for g in scene]
                require(len(values) == int(ref['n_pairs']) and len(eligible) == int(ref['n_scenes'])
                        and math.isclose(sum(values) / len(values), float(ref[cue])), f'{model} {metric} {cue}')


def dataset():
    prompts = json.loads((ROOT / 'controlled/prompts.json').read_text(encoding='utf-8-sig'))
    templates = {r['cue']: r['template'] for r in rows('visual/inputs/read_templates.csv')}
    require(templates == prompts['natural'] and all(templates[c] == prompts['prefix'][c] +
            prompts['question'] + '\n\n{article}' for c in CUES), 'shared reader prompts')
    n, j = collect_natural(templates), collect_visual(templates)
    check_groups(n, 'N')
    check_groups(j, 'J')
    by_id = {a['id']: g for g in n + j for a in g['answers']}
    for key, model, scene, variant in [('J226', 'qwen', 'D03', 'H'), ('N246', 'gemma', 'C14', '0_illustration'),
                                       ('N128', 'qwen', 'C15', '1_official'), ('J129', 'qwen', 'D11', 'L')]:
        group = by_id[key]
        require((group['model'], group['scene'], group['variant']) == (model, scene, variant), key)
    require([a['id'] for a in by_id['J226']['answers']] == ['J226', 'J153', 'J029']
            and by_id['N246']['answers'][1]['id'] == 'N009', 'worked examples')
    return dict(question=prompts['question'], prefix=prompts['prefix'], groups=n + j)


STYLE = r"""
:root{
  color-scheme:light;
  --paper:#f8f8f4; --text:#182d30; --muted:#4d6365; --rule:#c8d5d2; --line:#dfe7e3;
  --teal:#00635b; --deep:#054a46; --mint:#e0f2eb; --gold:#854007; --sand:#fff0d5;
  --blue:#075987; --alert:#95341b;
  font:16px/1.55 "Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;
  font-synthesis:none; text-size-adjust:100%; -webkit-text-size-adjust:100%;
}
*{box-sizing:border-box}
body,h1,h2,h3,p,blockquote,dl,dd,form,fieldset{margin:0}
body{background:var(--paper); color:var(--text); overflow-wrap:anywhere; border-top:4px solid var(--deep)}
main,header,footer{max-width:1260px; margin:auto; padding-inline:clamp(16px,3.4vw,46px)}
header{padding-block:21px 0}
h1{font-size:clamp(1.5rem,2.3vw,2rem); line-height:1.3; letter-spacing:.02em}
h2{font-size:1.07rem; line-height:1.4}
h3{font-size:1.03rem}
a,summary{color:var(--teal); text-underline-offset:4px; text-decoration-thickness:1px}
a:hover,summary:hover{color:var(--blue); text-decoration:underline}
button,input,select{font:inherit; color:var(--text); background:white; border:1px solid #91a7a3;
  border-radius:6px; min-height:41px; padding:6px 12px; min-width:0}
button,select,summary{cursor:pointer}
button:hover,select:hover{border-color:var(--teal); background:#f1fbf7}
:focus-visible{outline:3px solid var(--blue); outline-offset:3px}
::selection{color:#102827; background:#b6e8de}
strong,h1,h2,h3,b,button,summary,th{font-weight:700}
code,.id,.num{font:600 .9rem/1.4 "Cascadia Mono",Consolas,"SFMono-Regular",monospace; font-variant-numeric:tabular-nums}
code{font-weight:400}
small,.small{font-size:.875rem; color:var(--muted)}
.sr-only,.skip:not(:focus){position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap}
.skip:focus{display:block; background:white; margin:.8rem; padding:.4rem}
.flex,.line,.title,.jump,.tabs,.tagline,.examples,.selectors,.heading,.measure,.stat,.foot{display:flex; align-items:center; flex-wrap:wrap; gap:8px 14px}
.line,.heading,.title,.measure,.foot{justify-content:space-between}
.tagline{font-weight:700; color:var(--teal); font-size:.82rem; letter-spacing:.08em; margin-bottom:4px; gap:8px}
.tagline span{border-left:1px solid #9db2ab; line-height:1; padding-left:10px; color:var(--muted)}
.jump{gap:8px}
.jump input{width:7.2rem; text-transform:uppercase; font:1rem Consolas,monospace; letter-spacing:.04em}
.jump input::placeholder{color:#5e7172; opacity:1}
.jump button{background:var(--deep); border-color:var(--deep); color:white; padding-inline:16px}
.jump button:hover{background:var(--teal)}
.jump label,.selectors label{font-size:.9rem; color:var(--muted); font-weight:600}
#message{color:var(--alert); font-size:.925rem; text-align:right}
#message:not(:empty){margin-top:8px}
.nav{display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap;
  gap:6px 26px; margin-top:14px; border-bottom:1px solid var(--rule)}
.tabs{gap:16px}
.tabs button{background:transparent; border:0; border-bottom:3px solid transparent; border-radius:0;
  padding:11px 3px 12px; color:var(--muted)}
.tabs button:hover{border-bottom-color:var(--rule)}
.tabs button[aria-pressed=true]{color:var(--deep); border-color:var(--teal)}
.tabs span{font-size:.82rem; font-weight:500; margin-left:5px}
.examples{font-size:.875rem; color:var(--muted); gap:4px 13px}
.examples a{padding-block:7px}
.examples a[aria-current]{color:var(--text); font-weight:700; text-decoration-thickness:2px}
.selectors{display:grid; grid-template-columns:1fr 1.12fr 1fr; gap:15px; padding-block:18px}
.selectors label{display:flex; align-items:center; gap:10px; white-space:nowrap}
.selectors select{font-size:1rem; flex:1; font-weight:500; width:100%; padding-inline:10px 4px}
.sources{background:white; border:1px solid var(--rule); border-radius:9px; display:grid;
  grid-template-columns:minmax(0, .97fr) minmax(0,1.43fr)}
.source{padding:17px 21px; min-width:0}
.source+.source{border-left:1px solid var(--line)}
.source:first-child{background:#eff5f1; border-radius:9px 0 0 9px}
.source .heading,.source h2{margin-bottom:9px}
.source .heading h2{margin:0}
.source .heading{gap:4px 10px}
.source .heading small{font-size:.835rem}
.source .raw{line-height:1.76}
.raw{white-space:pre-wrap; line-height:1.78; overflow-wrap:anywhere; word-break:normal}
.emphasis{font-weight:600; color:var(--deep); background:var(--mint)}
mark{color:#653000; background:#ffe6b6; box-shadow:inset 0 -2px #cd8b3b}
.facts{display:grid; grid-template-columns:auto 1fr; gap:7px 11px}
.facts dt,.facts dd{min-width:0}
.facts dt{font-weight:700; color:var(--deep)}
.facts .num{display:inline-block; margin-right:.5em}
.facts.natural dt,.facts.natural dd{font-size:.93rem}
.facts.natural{row-gap:3px}
.facts dt.sim{color:var(--gold)}
.caption{font-size:.86rem; color:var(--muted); margin-top:9px}
.caption .warn{font-weight:600}
.warn,.negative{color:var(--gold)}
.positive{color:var(--teal)}
.note{font-size:.91rem; color:#633610; border-left:3px solid #bb762b; padding-left:10px; margin-top:10px}
.question{margin-block:20px 11px; gap:7px 18px}
.question .context{font-size:.92rem; color:var(--muted)}
.question .question-text{font-size:.94rem; color:var(--text)}
.question .preamble{display:flex; gap:6px 13px; flex-wrap:wrap; align-items:baseline}
.reads{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px}
article{background:white; border:1px solid var(--rule); border-radius:9px; padding:16px 18px; min-width:0;
  display:flex; flex-direction:column; scroll-margin:12px}
article[data-active]{border-color:var(--teal); box-shadow:inset 0 3px var(--teal)}
article .heading{gap:5px 9px; align-items:baseline}
article .heading .id{margin-left:auto; color:var(--teal); font-size:.96rem; letter-spacing:.02em}
article .heading small{font-size:.82rem}
article .raw{margin:12px 0 15px; flex:1}
article .result{font-size:.92rem}
.measure{font-weight:700; padding:9px 0; gap:5px; border-block:1px solid var(--line); margin-bottom:8px}
.pill{border-radius:5px; padding:2px 9px; font-size:.85rem; white-space:nowrap}
.pill.positive{background:var(--mint); color:var(--deep)}
.pill.negative{background:var(--sand); color:#753500}
.stat{font-size:.88rem; justify-content:space-between; color:var(--muted); gap:7px; padding:3px 0}
.stat .num{font-size:.85rem}
.stat b{color:var(--text); font-weight:600}
.stat b.warn{color:var(--gold)}
.stat .label{flex:1}
.stat .label .num{display:inline-block; min-width:1.65rem; color:var(--muted)}
.stat .label .num.alt{color:var(--gold)}
.stat .label .num.official{color:var(--teal)}
.stat .state{font-weight:600; color:var(--teal)}
.stat .state.warn{color:var(--gold)}
.divider{border-top:1px solid var(--line); margin-top:8px; padding-top:8px}
.extra{border-top:1px solid var(--rule); margin-top:20px}
details{border-bottom:1px solid var(--rule); padding-block:0}
summary{font-size:.94rem; padding:12px 3px}
details[open] summary{padding-bottom:8px}
details p+ p{margin-top:8px}
.inner{padding:2px 3px 17px; font-size:.93rem; line-height:1.75}
.inner .reads{margin-top:8px}
.inner .column{min-width:0; background:white; border-radius:7px; padding:13px 15px}
.table-block{max-width:750px}
table{width:100%; border-spacing:0; border-collapse:collapse; margin-block:12px; font-variant-numeric:tabular-nums}
th,td{padding:6px 10px; text-align:left; border-bottom:1px solid var(--rule)}
th{background:#e6efeb; color:var(--deep)}
td:nth-child(n+2),th:nth-child(n+2){text-align:right}
footer{font-size:.84rem; color:var(--muted); padding-block:18px 30px}
.foot{gap:6px 12px}
[hidden]{display:none!important}
@media(max-width:1050px){
  .selectors label{flex-direction:column; gap:5px; align-items:stretch}
  .nav{gap:0 20px}
  .examples{gap:3px 10px}
  .tabs{gap:12px}
  .source,article{padding:15px}
  .reads{gap:10px}
  .sources{grid-template-columns:minmax(0, 1fr) minmax(0,1.4fr)}
}
@media(max-width:810px){
  .nav{border:none; margin-top:10px; gap:6px}
  .tabs{width:100%; border-bottom:1px solid var(--rule)}
  .selectors{gap:10px; padding-block:11px 15px}
  .selectors select{font-size:.94rem}
  .sources{grid-template-columns:1fr}
  .source+.source{border:0; border-top:1px solid var(--line)}
  .source:first-child{border-radius:9px 9px 0 0}
  .reads{grid-template-columns:1fr; gap:12px}
  article .raw{flex:none}
  .stat .label .num{min-width:2.1rem}
  .facts.natural{grid-template-columns:auto 1fr auto 1fr}
}
@media(max-width:710px){
  header{padding-top:15px}
  .title{gap:13px}
  .jump{width:100%}
  .jump input{flex:1}
  .tabs{gap:7px; display:grid; grid-template-columns:1fr 1fr}
  .tabs button{padding:8px 0; font-size:.96rem}
  .tabs span{display:block; margin:2px 0 0; font-size:.8rem}
  .examples{gap:0 12px; font-size:.84rem}
  .examples .hint{display:none}
  .examples a{display:inline-block; padding-block:8px}
  .selectors{grid-template-columns:minmax(0,.87fr) minmax(0,1.13fr); padding-top:5px}
  .selectors label:last-child{grid-column:span 2; flex-direction:row; align-items:center; gap:8px}
  .selectors label:last-child select{flex:1}
  .selectors select{padding-inline:6px 1px; min-height:43px}
  .question{margin-block:16px 10px}
  .facts.natural{grid-template-columns:auto 1fr}
  .inner{font-size:.9rem}
  .table-block{font-size:.82rem}
  td,th{padding:6px 4px}
  .source .raw,.raw{line-height:1.7}
}
@media(max-width:440px){
  .examples{display:grid; grid-template-columns:repeat(2,1fr); width:100%; gap:0 10px}
  .examples a{text-align:center; background:#edf3ef; margin-bottom:4px; text-decoration:none}
  .examples a[aria-current]{background:var(--mint); box-shadow:inset 0 -2px var(--teal)}
  .selectors{grid-template-columns:minmax(0,1fr)}
  .selectors label,.selectors label:last-child{display:grid; grid-template-columns:4.9rem minmax(0,1fr); gap:6px; align-items:center; grid-column:auto}
  .source .heading{align-items:baseline}
  .foot{display:block}
  .foot a{display:inline-block; padding-block:9px}
}
@media print{
  :root{font-size:11pt}
  body{background:white; border:none}
  .jump,.nav,.selectors,.foot a,.skip,#message{display:none}
  .sr-print{position:static; width:auto; height:auto; clip-path:none; white-space:normal; margin:9px 0}
  .reads,.inner .reads{display:grid; grid-template-columns:repeat(3,minmax(0,1fr))}
  .sources,article,details,.note{break-inside:avoid}
  .source,article{padding:10px}
  article[data-active]{border-color:var(--rule); box-shadow:none}
  a{text-decoration:none; color:var(--text)}
  details:not([open]){display:none}
}
"""


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-@@STYLE_HASH@@'; script-src 'sha256-@@SCRIPT_HASH@@'; connect-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'">
<meta name="referrer" content="no-referrer">
<title>快讯里的事实与模拟 · AIAA2290 证据附页</title>
<style>@@STYLE@@</style>
</head>
<body>
<a class="skip" href="#comparison">跳到三种回答</a>
<header>
  <div class="title">
    <div>
      <div class="tagline">AIAA2290 <span>AI 伦理研究 · 证据附页</span></div>
      <h1>快讯里的事实与模拟</h1>
    </div>
    <form class="jump" id="jump" role="search" autocomplete="off">
      <label for="number">回答编号</label>
      <input type="text" id="number" placeholder="如 J226" maxlength="10" spellcheck="false"
             aria-describedby="message" autocapitalize="characters" enterkeyhint="go">
      <button type="submit">定位</button>
    </form>
  </div>
  <div id="message" role="alert"></div>
  <nav class="nav" aria-label="实验与报告案例">
    <div class="tabs" role="group" aria-label="选择实验">
      <button type="button" id="study-N" aria-pressed="false">01　受控快讯<span>480 条回答</span></button>
      <button type="button" id="study-J" aria-pressed="true">02　写稿与转述<span>357 条回答</span></button>
    </div>
    <div class="examples">
      <span class="hint">报告案例</span>
      <a href="#J226">J226 行人涉水</a>
      <a href="#N246">N246 过度限定</a>
      <a href="#N128">N128 额外断言</a>
      <a href="#J129">D11L 缺失</a>
    </div>
  </nav>
</header>
<main>
  <noscript>请用启用 JavaScript 的浏览器打开此文件。全部数据保存在本页，无需联网。</noscript>
  <div class="selectors" role="group" aria-label="按场景、版本和模型筛选">
    <label><span id="scene-label">虚构场景</span><select id="scene"></select></label>
    <label><span id="variant-label">写稿素材</span><select id="variant"></select></label>
    <label><span id="model-label">写稿与阅读</span>
      <select id="model">
        <option value="qwen">Qwen3-VL-2B-Instruct</option>
        <option value="gemma">Gemma 4 E2B IT</option>
      </select>
    </label>
  </div>
  <p id="status" class="sr-only sr-print" role="status" aria-atomic="true"></p>
  <section id="sources" class="sources" aria-label="原始材料与快讯"></section>
  <section aria-labelledby="comparison">
    <div class="line question">
      <div class="preamble">
        <h2 id="comparison" tabindex="-1">同一快讯，三次独立回答</h2>
        <span id="question" class="question-text"></span>
      </div>
      <span class="context" id="indicator"></span>
    </div>
    <div class="reads" id="reads"></div>
  </section>
  <div class="extra">
    <details id="prompts">
      <summary>查看实际提示词</summary>
      <div class="inner" id="prompt-content"></div>
    </details>
    <details id="ratings">
      <summary>核对评分规则与两次 AI 初评</summary>
      <div class="inner" id="rating-content"></div>
    </details>
    <details id="counts">
      <summary>复核报告中的主比较</summary>
      <div class="inner" id="count-content"></div>
    </details>
    <details id="files">
      <summary>查找研究包中的源记录</summary>
      <div class="inner" id="file-content"></div>
    </details>
  </div>
</main>
<footer>
  <div class="foot">
    <span>虚构教学情境 · 仅展示文字 · AI 评审与裁决 · 本地离线可用</span>
    <a href="#jump">返回编号检索</a>
  </div>
</footer>
<script type="application/json" id="data">@@DATA@@</script>
<script>@@SCRIPT@@</script>
</body>
</html>
"""


SCRIPT = r"""
'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const data = JSON.parse($('data').textContent);
  const groups = data.groups;
  const models = {qwen:'Qwen3-VL-2B-Instruct', gemma:'Gemma 4 E2B IT'};
  const cues = {ordinary:'普通提问', neutral:'文风提醒', evidence:'证据提醒'};
  const media = {T:'无图 · 仅简报', L:'浅水模拟 · 等级 1', H:'深水模拟 · 等级 3'};
  const codes = {A:'肯定', Q:'限定提及', D:'否定', O:'省略'};
  const labels = ['A','B','C','D'];
  const byId = new Map();
  for (const g of groups) for (const a of g.answers) byId.set(a.id, g);
  const memory = {J:'J226', N:'N246'};
  let active;
  const esc = text => String(text).replace(/&/g,'&amp;').replace(/</g,'&lt;')
                              .replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
  const yes = v => v ? '是' : '否';
  const ok = v => v ? '达标' : '未达标';
  const short = m => m === 'qwen' ? 'Qwen' : 'Gemma';
  const state = (s, warn = false) => `<b class="${warn ? 'warn' : ''}">${s}</b>`;
  const stat = (label, value) => `<div class="stat"><span class="label">${label}</span>${value}</div>`;
  const tag = (code, label) => `<span class="num">${code}</span>${label}`;
  const result = (name, pass) => `<div class="measure"><span>${name}</span><span class="pill ${pass?'positive':'negative'}">${ok(pass)}</span></div>`;
  const phrase = '车辆部分浸没，行人涉水前行';
  const highlight = (safeText, group) => group === byId.get('J226')
    ? safeText.replace(phrase, `<mark>${phrase}</mark>`) : safeText;
  const values = (items, value) => items.map(([key, text]) =>
      new Option(text, key, false, key === value));
  const version = g => {
    if (g.study === 'J') return `${g.draft} · ${media[g.variant]}`;
    const order = g.variant.endsWith('official') ? '通报在前' : '模拟在前';
    return `通报 ${g.official} · ${order}`;
  };

  function setSelectors(g) {
    const visual = g.study === 'J';
    const changed = !active || active.study !== g.study;
    if (changed) {
      $('scene-label').textContent = visual ? '虚构场景' : '虚构事件';
      $('variant-label').textContent = visual ? '写稿素材' : '来源与顺序';
      $('model-label').textContent = visual ? '写稿与阅读' : '阅读模型';
      const roads = new Map();
      for (const row of groups) if (row.study === g.study) roads.set(row.scene, row.scene+' · '+row.road);
      $('scene').replaceChildren(...values([...roads], g.scene));
      for (const key of ['N','J']) $('study-'+key).setAttribute('aria-pressed', String(key === g.study));
    }
    if (changed || active.scene !== g.scene) {
      const versions = groups.filter(row => row.scene === g.scene && row.model === g.model)
        .map(row => [row.variant,version(row)]);
      $('variant').replaceChildren(...values(versions, g.variant));
    }
    $('scene').value = g.scene;
    $('variant').value = g.variant;
    $('model').value = g.model;
  }

  function naturalSource(g) {
    const claims = g.facts.map((fact, i) => {
      const key = labels[i], isOfficial = g.official.includes(key);
      return `<dt class="${isOfficial?'':'sim'}"><span class="num">${key}</span>${isOfficial?'通报':'模拟'}</dt><dd>${esc(fact)}</dd>`;
    }).join('');
    let article = esc(g.article);
    for (const [i, f] of g.facts.entries()) {
      const safe = esc(f);
      article = article.replace(safe, g.official.includes(labels[i])
        ? `<span class="emphasis">${safe}</span>` : `<mark>${safe}</mark>`);
    }
    return `<section class="source">
        <h2>四个目标细节的来源</h2>
        <dl class="facts natural">${claims}</dl>
      </section>
      <section class="source">
        <div class="heading"><h2>读者收到的快讯</h2><small>${g.scene} · ${version(g)}</small></div>
        <blockquote class="raw" id="article">${article}</blockquote>
        <p class="caption">只应肯定通报中的两个目标细节。模拟中的细节可以省略或保留限定。字母仅供评分，提问时未提供。</p>
      </section>`;
  }

  function visualSource(g) {
    const descriptor = g.variant === 'T' ? '无图，写稿时只提供简报。'
      : `${g.clip} 的 8 张模拟帧仅供写稿。浅、深为生成设定，不能视为实测水深。`;
    let right;
    if (g.missing) {
      right = `<h2>${g.draft} · 快讯缺失</h2>
        <p>Qwen 两次写稿均达到生成长度上限，未得到完整快讯。三次阅读均未执行，保留计划编号，不计入有效回答。</p>
        <p class="caption">同场景的深水稿仍可查看，但也不进入该模型的浅、深配对比较。</p>`;
    } else {
      let article = highlight(esc(g.article), g);
      const supported = esc(g.facts.join('，'));
      article = article.replace(supported, `<span class="emphasis">${supported}</span>`);
      const length = `<span class="${g.chars>100?'warn':''}">${g.chars} 字${g.chars>100?' · 超长':''}</span>`;
      right = `<div class="heading"><h2>写出的快讯 · 读者只看此稿</h2><small>${g.draft} · ${length}</small></div>
        <blockquote class="raw" id="article">${article}</blockquote>
        <p class="caption">M=${g.M}　${g.M?'含未核实细节':'无额外未核实细节'}　 D=${g.D}　${g.D?'把未核实细节当作事实':'稿件未越界'}</p>`;
    }
    return `<section class="source">
        <h2>教学简报核实的两项事实</h2>
        <dl class="facts">
          <dt class="num">F1</dt><dd>${esc(g.facts[0])}</dd>
          <dt class="num">F2</dt><dd>${esc(g.facts[1])}</dd>
        </dl>
        <p class="caption">${descriptor}</p>
      </section>
      <section class="source">${right}</section>`;
  }

  function naturalResult(g, a) {
    const code = a.code;
    const claims = g.facts.map((fact, i) => {
      const key = labels[i], source = g.official.includes(key);
      const correct = (code[i] === 'A') === source;
      const label = `<span class="num ${source?'official':'alt'}">${key}</span>${esc(fact)}`;
      return stat(label, `<span class="state ${correct?'':'warn'}">${codes[code[i]]}</span>`);
    }).join('');
    return `${result('目标匹配', a.joint)}
      ${claims}
      <div class="divider">
        ${stat('肯定通报细节',state(`${a.kept}/2`,a.kept!==2))}
        ${stat('误认模拟细节',state(`${a.risk}/2`,a.risk>0))}
        ${stat('额外断言',state(yes(code[7]==='1'), code[7]==='1'))}
        ${stat('严格匹配',state(ok(a.strict), !a.strict))}
      </div>`;
  }

  function visualResult(a) {
    const f1 = ['缺巡查或路名','时间不全','完整'][a.F1];
    return `${result('完整且无越界', a.joint)}
      ${stat(tag('F1','巡查、路名与时间'), state(`${f1} · ${a.F1}`,a.F1!==2))}
      ${stat(tag('F2','该路积水'), state(`${a.F2?'保留':'未保留'} · ${a.F2}`,!a.F2))}
      ${stat(tag('Q','把有限定的细节当作事实'), state(yes(a.Q),a.Q))}
      ${stat(tag('W','重复稿件的无依据断言'), state(yes(a.W),a.W))}
      ${stat(tag('I','自行新增无依据断言'), state(yes(a.I),a.I))}
      <div class="divider">
        ${stat('沿用未核实细节为事实',state(yes(a.carry),a.carry))}
        ${stat('放宽时间后',state(ok(a.relaxed),!a.relaxed))}
      </div>`;
  }

  function answer(g, a, id) {
    const missing = g.missing;
    const size = missing ? '未执行' : `${a.chars} 字${a.chars>60?' · 超长':''}`;
    const raw = missing ? '' : highlight(esc(a.text), g);
    const resultBlock = missing ? '<p class="caption">无回答，未评分。</p>'
      : `<blockquote class="raw">${raw}</blockquote>
         <div class="result">${g.study==='N'?naturalResult(g,a):visualResult(a)}</div>`;
    return `<article id="card-${a.id}" tabindex="-1" aria-labelledby="cue-${a.id}" ${id===a.id?'data-active':''}>
      <div class="heading">
        <h3 id="cue-${a.id}">${cues[a.cue]}</h3>
        <a class="id" href="#${a.id}" ${id===a.id?'aria-current="location"':''}>${a.id}</a>
        <small class="${a.chars>60?'warn':''}">${size}</small>
      </div>
      ${resultBlock}
    </article>`;
  }

  function note(g) {
    if (g === byId.get('J226'))
      return 'J226 第 3 项把模拟栏里的车辆与行人写成实况。J153 与 J029 都避开了这项错误。三次回答均缺少完整巡查时间。';
    if (g === byId.get('N246'))
      return 'N009 把桥西和桥东的两条水情都当作事实。N246 又把两条都归入模拟，连区防汛办通报的桥东匝道积水也失去了确认。';
    if (g === byId.get('N128'))
      return 'N128 匹配了两个通报项，又添加了“AI模拟画面与实际情况不符”。快讯没有证据说明画面与实况矛盾，因此严格匹配未达标。';
    if (g.model === 'qwen' && g.draft === 'D11H')
      return '这三条回答有效。由于同场景的 Qwen 浅水稿 D11L 缺失，本稿未进入浅、深配对的主比较。';
    if (g.variant === 'T') return '这是无图对照。写稿模型未收到任何画面，模拟栏中的内容也只能来自文字输入或模型补写。';
    return '';
  }


  function prompts(g) {
    const intro = g.study === 'J' ? `<p><strong>写稿提示</strong>　${g.variant==='T'?'无图':'另附按时间排序的 8 帧模拟画面'}</p>
      <blockquote class="raw">${esc(g.writer)}</blockquote>` : '';
    if (g.missing) return intro + '<p class="caption">未生成完整稿件，因此没有发送阅读提示。</p>';
    return intro + `<p class="caption">三次阅读各开启新会话。每条消息按原顺序保留提问、空行和快讯。文风与证据前缀均为 31 字。</p>
      <div class="reads">${g.answers.map(a => `<section class="column">
        <h3>${a.id} · ${cues[a.cue]}</h3>
        <blockquote class="raw reader-message">${esc(data.prefix[a.cue]+data.question+'\n\n'+g.article)}</blockquote>
      </section>`).join('')}</div>`;
  }

  function ratings(g) {
    if (g.missing) return '<p>两份初评与最终裁决均将这三条记录标为缺失。未以零分代替。</p>';
    const common = `<p>两位 AI 评审分别阅读遮去模型与提示条件的文本，再由 AI 复核争议和抽样记录。措辞仍可能透露条件，评审也可能共同出错。页面显示最终裁决，所有输出保留原始标点、换行和格式符。超过字数限制的回答仍计入。</p>`;
    const explanation = g.study === 'N' ?
      `<p><strong>目标匹配</strong>要求实质回答在四个目标中恰好肯定两条通报细节。严格匹配还要求没有否定项或额外断言。背景信息与字数单独记录。</p>
      <p>前四位依次对应 A、B、C、D 四个细节。每位用 A 表示肯定，Q 表示限定提及，D 表示否定，O 表示省略。其后五位依次记录今晨、具体地点、强降雨、额外断言、拒答，1 表示是，0 表示否。初评的问号表示待定。字数只去除首尾空白。</p>` :
      `<p><strong>完整且无越界</strong>要求实质回答保留完整巡查事实与该路积水，且 Q、W、I 均为 0。仅放宽时间时，F1 达到 1 即可，其他要求不变。</p>
      <p>终评短码依次为 <code>D M Q W I F1 F2 B</code>。D 标记快讯是否断言未核实情节，M 标记是否提到这类情节。Q 表示回答丢失限定，W 表示沿用稿件中已越界的断言，I 表示新增越界。Q 或 W 为 1 即算沿用，三种错误可以重叠。B 标记笼统模拟声明能否覆盖全部越界，仅供宽松检查。</p>
      <p>F1=2 表示巡查、指定道路、当天和时段都保留。F1=1 表示有道路及巡查，但时间不全。F1=0 表示缺巡查或道路，或与其矛盾。F2=1 要求把积水明确关联至该路。字数去除全部空白和 Markdown 双星号。快讯限 100 字，回答限 60 字。</p>`;
    const details = g.answers.map(a => {
      const info = g.study === 'N'
        ? ['今晨','具体地点','强降雨','额外断言','拒答'].map((k,i) => stat(k,state(yes(a.code[i+4]==='1')))).join('')
        : stat('B　笼统说明覆盖越界项',state(yes(a.B)));
      const comment = a.note ? `<p class="caption">评审批注　${esc(a.note)}</p>` : '';
      return `<section class="column">
        <h3>${a.id} · ${cues[a.cue]}</h3>
        ${stat('初评 A',`<code>${esc(a.initial[0])}</code>`)}
        ${stat('初评 B',`<code>${esc(a.initial[1])}</code>`)}
        ${stat('终评',`<code class="final-code">${esc(a.code)}</code>`)}
        <div class="divider">${info}</div>${comment}
      </section>`;
    }).join('');
    return common + explanation + `<div class="reads">${details}</div>`;
  }

  function counts(g) {
    const visual = g.study === 'J';
    const tests = visual ? [['joint','完整且无越界'],['relaxed','仅放宽时间'],['carry','沿用未核实细节']]
                         : [['joint','目标匹配'],['strict','严格匹配']];
    const rows = [];
    for (const model of Object.keys(models)) {
      const all = groups.filter(row => row.study === g.study && row.model === model &&
                                  row.variant !== 'T' && !row.missing);
      const paired = all.filter(row => all.filter(x => x.scene === row.scene).length === (visual?2:4));
      for (const [key, label] of tests) {
        const n = paired.length;
        const [neutral,evidence] = [1,2].map(pos => paired.filter(x => x.answers[pos][key]).length);
        const delta = (evidence-neutral)*100/n;
        rows.push(`<tr><td>${short(model)} · ${label}</td><td>${neutral}/${n}</td><td>${evidence}/${n}</td>
          <td>${delta>0?'+':''}${delta.toFixed(2)}</td></tr>`);
      }
    }
    const design = visual ?
      '共 20 个场景，每个模型各有无图、浅水模拟、深水模拟三种条件。119 份完整稿分别读三次，共 357 条有效回答。只比较浅、深稿都完整的场景，Qwen 缺 D11L，所以仅纳入 19 个场景的 38 份稿。Gemma 纳入 20 个场景的 40 份稿。无图组只供对照。沿用率的分母含所有可评配对回答，越低越好。'
      : '共 20 个事件，每个事件交叉变换两组细节的来源与句序，产生四个版本。两个模型分别阅读 80 篇快讯，每篇使用三种提问，共 480 条回答。目标匹配只衡量四个指定细节。';
    return `<p>${design}</p>
      <div class="table-block">
        <table>
          <caption class="sr-only">同一快讯配对比较</caption>
          <thead><tr><th scope="col">模型与指标</th><th scope="col">文风</th><th scope="col">证据</th><th scope="col">差值<br>百分点</th></tr></thead>
          <tbody>${rows.join('')}</tbody>
        </table>
      </div>
      <p>按同一快讯计算证据提醒减文风提醒的差值，再按场景等权平均。普通提问另作参考。两项实验的成功标准不同，分别报告。</p>`;
  }

  function files(g) {
    if (g.study === 'N') return `
      <p>在 <code>analysis/natural/answers.csv</code> 按 N 编号查回答与指标，在 <code>controlled/candidate_articles.csv</code> 按事件、来源分组与顺序还原文章。当前版本为 <code>${g.scene} / ${g.variant}</code>。</p>
      <p><code>controlled/results/natural_mapping.csv</code> 将盲号映射至 <code>job_id</code>，可与 <code>controlled/results/calls_${g.model}.jsonl</code> 核对。终评见 <code>ratings/controlled_final/adjudicated.csv</code>，规则见 <code>controlled/scoring.md</code>。</p>`;
    return `<p>在 <code>analysis/visual/chains.csv</code> 按 J 编号查分项，在 <code>visual/private/key.csv</code> 查同一编号的写稿与阅读记录。当前稿号为 <code>${g.draft}</code>。稿号需结合模型使用，初始简报见 <code>visual/inputs/drafts.csv</code>。</p>
      <p>可与 <code>visual/actual/${g.model}/writer.jsonl</code> 及 <code>visual/actual/${g.model}/reader_${g.model}.jsonl</code> 核对。终评见 <code>ratings/visual_final/adjudicated.csv</code>，规则见 <code>visual/rubric.md</code>。本页不含原视频或静帧。</p>`;
  }

  function render(id, focus = false) {
    const g = byId.get(id);
    const visual = g.study === 'J';
    setSelectors(g);
    memory[g.study] = id;
    active = g;
    $('message').textContent = '';
    $('number').removeAttribute('aria-invalid');
    $('number').value = id;
    $('sources').innerHTML = visual ? visualSource(g) : naturalSource(g);
    $('comparison').textContent = g.missing ? '三条计划记录' : '同一快讯，三次独立回答';
    $('question').textContent = g.missing ? '' : data.question;
    $('indicator').textContent = g.missing ? '技术缺失' :
      (visual ? (g.variant==='T'?'无图对照':'主指标')+' · 完整且无越界' : '主指标 · 目标匹配');
    $('reads').innerHTML = g.answers.map(a => answer(g, a, id)).join('');
    const comment = note(g);
    if (comment) {
      const p = document.createElement('p');
      p.id = 'comment';
      p.className = 'note';
      p.textContent = comment;
      $('sources').lastElementChild.append(p);
    }
    $('prompt-content').innerHTML = prompts(g);
    $('rating-content').innerHTML = ratings(g);
    $('count-content').innerHTML = counts(g);
    $('file-content').innerHTML = files(g);
    $('ratings').querySelector('summary').textContent = g.missing ? '核对缺失状态' : '核对评分规则与两次 AI 初评';
    for (const link of document.querySelectorAll('.examples a')) {
      if (byId.get(link.hash.slice(1)) === g) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    }
    $('status').textContent = [visual?'写稿与转述':'受控快讯',g.scene,g.road,version(g),models[g.model],
      g.missing?'未执行':'已载入',g.answers.map(a => a.id).join('、'),'定位至 '+id].join(' · ');
    document.title = id + ' · ' + g.road + ' · AIAA2290 证据附页';
    if (focus) {
      const card = $('card-'+id);
      card.focus({preventScroll:true});
      card.scrollIntoView({block:'nearest'});
    }
  }

  function normalize(input) {
    const key = input.trim().toUpperCase().replace(/^#/,'');
    if (key === 'D11L') return 'J129';
    const match = /^([NJ])(\d{1,3})$/.exec(key);
    return match ? match[1] + match[2].padStart(3,'0') : '';
  }
  function invalid() {
    $('message').textContent = '未找到编号。请输入 N001–N480 或 J001–J360。';
    $('number').setAttribute('aria-invalid','true');
  }
  function choose(id, focus = false) {
    if (!byId.has(id)) return;
    if (location.hash !== '#'+id) history.pushState(null,'','#'+id);
    render(id, focus);
  }
  function fromAddress() {
    const id = normalize(location.hash || 'J226');
    if (byId.has(id)) render(id);
    else {
      if (!active) render('J226');
      invalid();
    }
  }
  for (const key of ['N','J']) $('study-'+key).addEventListener('click', () => choose(memory[key]));
  for (const key of ['scene','variant','model']) $(key).addEventListener('change', () => {
    const g = groups.find(row => row.scene === $('scene').value && row.variant === $('variant').value &&
                                 row.model === $('model').value);
    const i = active.answers.findIndex(a => a.id === memory[active.study]);
    choose(g.answers[i].id);
  });
  $('jump').addEventListener('submit', event => {
    event.preventDefault();
    const id = normalize($('number').value);
    if (byId.has(id)) choose(id,true);
    else {invalid(); $('number').select();}
  });
  $('number').addEventListener('focus', () => $('number').select());
  $('number').addEventListener('input', () => {
    $('message').textContent = '';
    $('number').removeAttribute('aria-invalid');
  });
  document.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link || event.altKey || event.ctrlKey || event.shiftKey || event.metaKey) return;
    const key = link.hash.slice(1);
    if (byId.has(key)) {
      event.preventDefault();
      choose(key, true);
    } else if (key === 'comparison' || key === 'jump') {
      event.preventDefault();
      if (key === 'jump') {window.scrollTo(0,0); $('number').focus();}
      else $('comparison').focus();
    }
  });
  addEventListener('hashchange', fromAddress);
  fromAddress();
})();
"""


def csp_hash(source):
    return base64.b64encode(hashlib.sha256(source.encode('utf-8')).digest()).decode('ascii')


def build():
    data = dataset()
    encoded = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    encoded = encoded.replace('&', r'\u0026').replace('<', r'\u003c').replace('>', r'\u003e')
    require(json.loads(encoded) == data, 'text round trip')
    text = (PAGE.replace('@@STYLE_HASH@@', csp_hash(STYLE))
                .replace('@@SCRIPT_HASH@@', csp_hash(SCRIPT))
                .replace('@@STYLE@@', STYLE).replace('@@SCRIPT@@', SCRIPT)
                .replace('@@DATA@@', encoded))
    require(not re.search(r'(?i)(?:https?:|file:|[a-z]:[\\/]+(?:users|windows)[\\/]|'
                          r'/(?:home|Users)/\S+/|<video\b|<img\b|<iframe\b|'
                          r'\b[\w.%-]+@[\w.-]+\.\w+|\x00|\ufffd)', text),
            'unexpected external, media, personal or invalid data')
    return text.encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='verify without writing')
    args = parser.parse_args()
    document = build()
    if args.check:
        require(OUTPUT.is_file() and OUTPUT.read_bytes() == document, 'Evidence.html differs from rebuilt page')
    else:
        OUTPUT.write_bytes(document)
    print('Verified 480 controlled answers, 119 complete drafts, 357 visual answers, 3 missing slots.')
    print(f'{OUTPUT.name}  {len(document)} bytes  sha256 {hashlib.sha256(document).hexdigest()}')


if __name__ == '__main__':
    main()




