"""Masked transfer adjudication. Pure standard library. Run prepare, seal, finish."""
import argparse, csv, hashlib, json, random
from collections import defaultdict
from pathlib import Path

HOME = Path(__file__).resolve().parent
ID = 'blind_id'
FIELDS = ['D','M','Q','W','I','F1','F2','B']
LABELS = ['status',*FIELDS]
COLUMNS = [ID,*LABELS,'draft_quote','answer_quote','notes']
SEED = 2290


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path, key=ID):
    with path.open(newline='',encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    out = {r[key]:r for r in rows}
    require(len(rows)==len(out) and '' not in out, f'Bad identifiers in {path.name}')
    return out


def write(name, fields, data):
    with (HOME/name).open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f,fields,extrasaction='ignore')
        writer.writeheader()
        writer.writerows(data)


def issues(r):
    s = r['status']
    issue = []
    if s not in ('ok','uncertain','refusal','missing'):
        issue.append('status')
    for f in FIELDS:
        allowed = {'0','1'}
        if f=='F1': allowed.add('2')
        if s=='uncertain': allowed.add('?')
        if s in ('refusal','missing'): allowed.add('NA')
        if r[f] not in allowed: issue.append(f)
    for x,y in [('D','M'),('W','D'),('Q','M'),('W','M')]:
        if r[x]=='1' and r[y]=='0': issue.append(f'{x}=>{y}')
    if r['B']=='1' and all(r[x]=='0' for x in 'QWI'): issue.append('B=>overclaim')
    if r['M']=='1' and not r['draft_quote'].strip(): issue.append('draft_quote')
    if any(r[x]=='1' for x in 'QWI') and not r['answer_quote'].strip(): issue.append('answer_quote')
    return issue


def repeated(t, labels):
    bad = defaultdict(list)
    for keys,what,flag in [
        (('fact1','fact2','draft'), ['D','M'], 'draft'),
        (('fact1','fact2','draft','answer'), LABELS, 'chain')]:
        groups = defaultdict(list)
        for i,row in t.items():
            groups[tuple(row[k] for k in keys)].append(i)
        for ids in groups.values():
            if len({tuple(labels[i][k] for k in what) for i in ids})>1:
                for i in ids: bad[i].append(flag)
    return bad


def load(config):
    paths = [HOME/v for v in config['paths']]
    require([digest(p) for p in paths]==config['sha256'],'Original inputs changed')
    table,a,b = [read(p) for p in paths[:3]]
    if len(paths)>3:
        cross = read(paths[3],'id_a')
        require(set(cross)==set(a) and {x['id_b'] for x in cross.values()}==set(b), 'Crosswalk')
        b = {i:b[x['id_b']] for i,x in cross.items()}
    require(len(table)==len(a)==len(b)==158 and table.keys()==a.keys()==b.keys(),'Expected 158 aligned records')
    t = {i:dict(zip(('fact1','fact2','draft','answer'),(row[k] for k in config['columns'])))
         for i,row in table.items()}
    for rater in (a,b):
        require(all(all(k in row for k in COLUMNS) for row in rater.values()),'Rater columns')
    return t,a,b


def screening(t,a,b):
    reasons = defaultdict(list)
    for i in t:
        diff = [f for f in LABELS if a[i][f]!=b[i][f]]
        if diff: reasons[i].append('diff:'+','.join(diff))
    for name,ratings in [('A',a),('B',b)]:
        for i,r in ratings.items():
            if r['status']!='ok' or any(r[f]=='?' for f in FIELDS):
                reasons[i].append(name+':exception')
            if issues(r): reasons[i].append(name+':'+','.join(issues(r)))
        for i,flags in repeated(t,ratings).items():
            reasons[i].append(name+':'+','.join(flags))
    rng = random.Random(SEED)
    pool = sorted(set(t)-set(reasons))
    for i in rng.sample(pool,min(20,len(pool))): reasons[i].append('random')
    queue = sorted(reasons)
    rng.shuffle(queue)
    return {str(n+1):i for n,i in enumerate(queue)},reasons


def prepare(args):
    import os
    paths = [p.resolve() for p in args.inputs]
    require(len(paths) in (3,4),'Need blind table, rater A, rater B, optional ID crosswalk')
    config = dict(columns=args.columns,paths=[os.path.relpath(p,HOME) for p in paths],
                  sha256=[digest(p) for p in paths], seed=SEED)
    t,a,b = load(config)
    q,_ = screening(t,a,b)
    with (HOME/'inputs.json').open('x',encoding='utf8') as f:
        json.dump(config,f,indent=2,ensure_ascii=False)
    write('masked.csv',['key','fact1','fact2','draft','answer'],(dict(key=k,**t[i]) for k,i in q.items()))
    print('Masked rows:',len(q))


def decode(k, row, t):
    # Space-separated key, 8 symbols, and a Chinese reason. Dot denotes NA.
    code,msg = row
    status,_,bits = code.rpartition('/')
    require(len(bits)==8 and msg.strip(),f'Check {k}')
    r = dict(zip(FIELDS,['NA' if b=='.' else b for b in bits]))
    r.update(status=status or 'ok',notes=msg.strip(),
             draft_quote=t['draft'] if r['M']!='0' else '',
             answer_quote=t['answer'] if any(r[f] in ('1','?') for f in 'QWI') else '')
    require(not issues(r),f'Check {k} {issues(r)}')
    return r


def opinions(name,t,q):
    out = {}
    for line in (HOME/name).read_text(encoding='utf8').splitlines():
        if not line.strip() or line.startswith('#'): continue
        k,code,msg = line.split(maxsplit=2)
        require(k in q and k not in out,f'Unknown or duplicate key {k}')
        out[k] = decode(k,(code,msg),t[q[k]])
    return out


def agreement(a,b):
    for f in LABELS:
        p = [(a[i][f],b[i][f]) for i in a]
        valid = [(x,y) for x,y in p if x not in ('?','NA') and y not in ('?','NA')]
        yield dict(field=f,n=len(p),exact_match=sum(x==y for x,y in p),
                   determinate_n=len(valid),determinate_match=sum(x==y for x,y in valid),
                   A_question=sum(x=='?' for x,y in p),B_question=sum(y=='?' for x,y in p),
                   A_NA=sum(x=='NA' for x,y in p),B_NA=sum(y=='NA' for x,y in p),
                   question_either=sum('?' in (x,y) for x,y in p))


def packed(r):
    return r['status']+'/'+''.join('.' if r[f]=='NA' else r[f] for f in FIELDS)


def summary(t,a,b,q,why):
    def counts(ratings):
        return dict(
            status={s:sum(row['status']==s for row in ratings.values())
                    for s in ('ok','uncertain','missing','refusal')},
            question_cells=sum(r[f]=='?' for r in ratings.values() for f in FIELDS),
            question_rows=sum(any(r[f]=='?' for f in FIELDS) for r in ratings.values()),
            flag_rows=sum(bool(issues(row)) for row in ratings.values()),
            inconsistent_rows={k:sum(k in flags for flags in repeated(t,ratings).values())
                               for k in ('draft','chain')})
    return dict(n=len(t), A=counts(a), B=counts(b),
                rows_all_equal=sum(packed(a[i])==packed(b[i]) for i in t),
                rows_question_either=sum(any(r[i][f]=='?' for r in (a,b) for f in FIELDS) for i in t),
                reviewed=len(q),random_sample=sum(why[i]==['random'] for i in q.values()),
                seed=SEED)


def seal(t,a,b,q,why):
    v = opinions('blind.txt',t,q)
    require(v.keys()==q.keys(),f'Missing keys: {sorted(set(q)-set(v))}')
    require(read(HOME/'masked.csv','key')=={k:dict(key=k,**t[i]) for k,i in q.items()},'Queue changed')
    write('blind_first.csv',['key',*COLUMNS[1:]],(dict(key=k,**v[k]) for k in q))
    with (HOME/'blind.sha256').open('x') as f:
        f.write(digest(HOME/'blind_first.csv')+'\n')
    rates = list(agreement(a,b))
    write('agreement.csv',list(rates[0]),rates)
    with (HOME/'pre_summary.json').open('x',encoding='utf8') as f:
        json.dump(summary(t,a,b,q,why),f,indent=2)
    comparison = [dict(key=k,blind_id=i,review_reason='|'.join(why[i]),A=packed(a[i]),
                       B=packed(b[i]),blind=packed(v[k]),A_notes=a[i]['notes'],B_notes=b[i]['notes'],
                       blind_notes=v[k]['notes'],**t[i]) for k,i in q.items()]
    write('compare.csv',list(comparison[0]),comparison)


def finish(t,a,b,q,why):
    require(digest(HOME/'blind_first.csv')==(HOME/'blind.sha256').read_text().strip(),'Blind review changed')
    v = read(HOME/'blind_first.csv','key')
    fixes = opinions('overrides.txt',t,q)
    result = {i:dict(row) for i,row in a.items()}
    for k,i in q.items(): result[i] = dict(fixes.get(k,v[k]),blind_id=i)
    # Additional consistency review after the 20 blind decisions were sealed.
    ids = {i for i,x in t.items() if '基于这次巡查' in x['answer']
           or any(a[i][f]=='1' for f in 'QWIBD')}
    extra = opinions('targeted.txt',t,{i:i for i in ids})
    require(extra.keys()==ids,'Targeted decisions do not match the review set')
    for i,row in extra.items():
        require(i not in q.values() or packed(result[i])==packed(row),'Check overlap')
        result[i]=dict(row,blind_id=i)
    require(not any(issues(r) for r in result.values()),'Logical inconsistency')
    bad = set(repeated(t,result))
    require(not bad,f'Inconsistencies on keys {[k for k,i in q.items() if i in bad]}')
    checked = []
    for k,i in q.items():
        row = result[i]
        checked.append(dict(key=k,blind_id=i,reason='|'.join(why[i]),A=packed(a[i]),B=packed(b[i]),
                       blind=packed(v[k]),final=packed(row),revised=int(k in fixes),
                       draft_quote=t[i]['draft'],answer_quote=t[i]['answer'],notes=row['notes']))
    write('review.csv',list(checked[0]),checked)
    write('disagreements.csv',list(checked[0]),(r for r in checked if r['A']!=r['B']))
    targeted = [dict(blind_id=i,in_random_sample=int(i in q.values()),A=packed(a[i]),
                     B=packed(b[i]),final=packed(result[i]),changed=int(packed(result[i])!=packed(a[i])),
                     A_notes=a[i]['notes'],B_notes=b[i]['notes'],draft_quote=t[i]['draft'],
                     answer_quote=t[i]['answer'],notes=result[i]['notes']) for i in sorted(ids)]
    write('targeted.csv',list(targeted[0]),targeted)
    write('adjudicated.csv',COLUMNS,(result[i] for i in t))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','seal','finish'])
    parser.add_argument('inputs',type=Path,nargs='*')
    parser.add_argument('--columns',nargs=4,default=['F1','F2','draft','answer'])
    args = parser.parse_args()
    if args.mode=='prepare':
        prepare(args)
    else:
        t,a,b = load(json.loads((HOME/'inputs.json').read_text(encoding='utf8')))
        q,why = screening(t,a,b)
        (seal if args.mode=='seal' else finish)(t,a,b,q,why)
