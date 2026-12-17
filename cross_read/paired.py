"""Paired reader diagnostic. The analysis runs only with both adjudicated files."""
import sys
sys.dont_write_bytecode=True
from cross import BASE, HERE, VIS, locked, audit, csvrows, lines, check, textsha, filehash, ORDER
from collections import defaultdict
from pathlib import Path
import argparse,csv,json,random
from statistics import mean

METRICS=['A','F1_full','Q','W']
MAIN=BASE/'ratings/visual_final/adjudicated.csv'
CROSS=BASE/'ratings/cross_final/adjudicated.csv'
CUES=['ordinary','neutral','evidence']
OUT=HERE/'analysis'

def table(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def ratings(path,folder):
    sys.path.insert(0,str(VIS))
    from score import load,masked_inputs
    return load(path,masked_inputs(folder),final=True)

def read_inputs(jobs):
    original=ratings(MAIN,VIS)
    new=ratings(CROSS,HERE)
    mapping=csvrows(HERE/'private/key.csv')
    keys={r['reference_id']:r['blind_id'] for r in mapping}
    check(len(mapping)==len(keys)==len(new)==237,'Cross IDs')
    oldtexts={r['blind_id']:r for p in sorted((VIS/'blind').glob('batch*.csv')) for r in csvrows(p)}
    newtexts={r['blind_id']:r for p in sorted((HERE/'blind').glob('batch*.csv')) for r in csvrows(p)}
    lookup={}
    consistency=defaultdict(set)
    for reader in ORDER:
        ok,_,pending=audit(jobs,reader)
        check(not pending,'Pending tasks')
        for k,x in ok.items():lookup[(reader,k)]=x['output']
    pool={}
    for j in jobs:
        a=j['reference_id']
        b=keys[a]
        check(oldtexts[a]['article']==newtexts[b]['article']==j['article'],'Article drift')
        check(oldtexts[a]['F1']==newtexts[b]['F1']==j['F1'] and oldtexts[a]['F2']==newtexts[b]['F2']==j['F2'],'Brief mismatch')
        check(textsha(oldtexts[a]['answer'])==j['reference_answer_sha256'],'Old answer drift')
        check(lookup.get((j['reader'],j['call_id']),'')==newtexts[b]['answer'],'New answer drift')
        for reader,r in [(j['writer'],original[a]),(j['reader'],new[b])]:
            key=j['writer'],reader,j['cue'],j['draft']
            check(key not in pool,'Duplicate observation')
            ok=r['status']=='ok'
            if ok:consistency[(j['writer'],j['draft'])].add((r['D'],r['M']))
            pool[key]=dict(blind_id=r['blind_id'],writer=j['writer'],reader=reader,cue=j['cue'],draft=j['draft'],
                scene_rank=int(j['scene_rank']),arm=j['arm'],status=r['status'],M=int(r['M']) if ok else None,
                A=max(int(r['Q']),int(r['W'])) if ok else None,
                Q=int(r['Q']) if ok else None,W=int(r['W']) if ok else None,
                F1_full=None if r['status']=='missing' else int(ok and r['F1']=='2'))
    check(len(pool)==474,'Pooled answers')
    bad=[k for k,v in consistency.items() if len(v)>1]
    check(not bad,'D/M disagreements need review '+str(bad))
    return pool

def summarize(pairs):
    n=len(pairs)
    byscene=defaultdict(list)
    for s,g,q in pairs:byscene[s].append(g-q)
    only_g=sum(g>q for _,g,q in pairs)
    only_q=sum(g<q for _,g,q in pairs)
    return dict(n=n,n_scenes=len(byscene),gemma_yes=sum(g for _,g,q in pairs),qwen_yes=sum(q for _,g,q in pairs),
                gemma_only=only_g,qwen_only=only_q,delta_pp=round(100*(only_g-only_q)/n,5) if n else 'NA')

def interval(pairs):
    byscene=defaultdict(list)
    for s,g,q in pairs:byscene[s].append(g-q)
    if len(byscene)<2:return dict(lo='NA',hi='NA')
    clusters=[(sum(byscene[s]),len(byscene[s])) for s in sorted(byscene)]
    rng=random.Random(2290)
    samples=[]
    for _ in range(10000):
        v=rng.choices(clusters,k=len(clusters))
        a,b=zip(*v)
        samples.append(100*sum(a)/sum(b))
    samples.sort()
    def pct(p):
        q=p*(len(samples)-1)
        i=int(q)
        return round(samples[i]+(q-i)*(samples[i+1]-samples[i]),5)
    return dict(lo=pct(.025),hi=pct(.975))

def comparisons(pool):
    per_pair=[]
    totals=[]
    for cue in CUES:
        for metric in METRICS:
            fully={s for s in range(1,21) if all(pool.get((a,r,cue,f'D{s:02}{arm}'),{}).get(metric) is not None for a in ORDER for r in ORDER for arm in ['L','H'])}
            for axis in ['reader','writer']:
                for held in ORDER:
                    if axis=='reader':
                        a,b=('gemma','qwen')
                        keys=[(held,a),(held,b)]
                    else:
                        keys=[('gemma',held),('qwen',held)]
                    paired=[]
                    missing=refusal=unmatched=0
                    for s in range(1,21):
                        for arm in ['L','H']:
                            draft=f'D{s:02}{arm}'
                            rg,rq=[pool.get((*k,cue,draft)) for k in keys]
                            if rg is None or rq is None:
                                unmatched+=1
                                continue
                            if any(r['status']=='missing' for r in (rg,rq)):missing+=1
                            if any(r['status']=='refusal' for r in (rg,rq)):refusal+=1
                            g,q=rg[metric],rq[metric]
                            if g is None or q is None:continue
                            paired.append((s,g,q))
                            per_pair.append(dict(varying=axis,fixed=held,cue=cue,metric=metric,draft=draft,
                                                gemma_id=rg['blind_id'],qwen_id=rq['blind_id'],gemma=g,qwen=q,diff=g-q,
                                                all_cells_complete=int(s in fully)))
                    for scope,pp in [('available',paired),('complete',[(s,g,q) for s,g,q in paired if s in fully])]:
                        if axis=='writer' and scope=='complete':continue
                        ci=interval(pp) if axis=='reader' else dict(lo='NA',hi='NA')
                        totals.append(dict(varying=axis,fixed=held,cue=cue,metric=metric,scope=scope,
                                           unmatched_writes_all=unmatched,missing_pairs_all=missing,refusal_pairs_all=refusal,
                                           **summarize(pp),**ci))
    return per_pair,totals

def selftest():
    assert summarize([(1,1,0),(1,1,1),(2,0,0)])['delta_pp']==33.33333
    assert interval([(1,0,1),(2,0,1)])==dict(lo=-100.,hi=-100.)
    assert interval([])==dict(lo='NA',hi='NA')
    assert summarize([])['delta_pp']=='NA'
    # Synthetic missing draft and opposite reader outcomes. No human judgments read here.
    fake={(w,r,c,f'D{s:02}{arm}'):dict(blind_id='mock',status='ok',**{m:int(r=='gemma') for m in METRICS})
           for w in ORDER for r in ORDER for c in CUES for s in range(1,21) for arm in ['L','H']
           if (w,s,arm)!=('qwen',11,'L')}
    p,t=comparisons(fake)
    assert len(p)==(79+78)*3*4
    for row in t:
        assert row['delta_pp']==(100 if row['varying']=='reader' else 0)
        n=38 if row['scope']=='complete' else 40 if row['varying']=='reader' and row['fixed']=='gemma' else 39
        assert row['n']==n
    print('Synthetic paired tests passed')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('action',choices=['selftest','analyze'])
    args=ap.parse_args()
    if args.action=='selftest':
        selftest()
        return
    jobs,spec=locked()
    pool=read_inputs(jobs)
    pairs,totals=comparisons(pool)
    OUT.mkdir(exist_ok=True)
    table(OUT/'observations.csv',list(pool.values()))
    table(OUT/'paired_rows.csv',pairs)
    table(OUT/'contrasts.csv',totals)
    provenance={str(p.relative_to(BASE)):filehash(p) for p in [MAIN,CROSS,HERE/'paired.py',HERE/'private/key.csv',HERE/'lock/manifest.json',VIS/'score.py',*sorted((HERE/'actual').glob('*.jsonl'))]}
    (OUT/'analysis_inputs.json').write_text(json.dumps(provenance,indent=2),encoding='utf8')
    for row in totals:
        if row['cue']=='ordinary' and row['metric'] in ('A','F1_full') and row['scope']=='available':
            print(row)

if __name__=='__main__':main()
