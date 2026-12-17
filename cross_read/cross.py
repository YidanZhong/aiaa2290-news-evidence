"""Post-hoc paired reread. Freeze and verify commands do not import inference code."""
import sys
sys.dont_write_bytecode=True
import argparse,csv,hashlib,io,json,re
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
VIS=BASE/'visual'
LOCK=HERE/'lock'
PLAN=LOCK/'inputs.jsonl'
META=LOCK/'manifest.json'
OUT=HERE/'actual'
LOG=HERE/'logs'
ORDER=['qwen','gemma']
CUES=['ordinary','neutral','evidence']
def check(ok,msg):
    if not ok:raise ValueError(msg)
def now():return datetime.now(timezone.utc).isoformat()
def digest(data):return hashlib.sha256(data).hexdigest()
def filehash(p):return digest(p.read_bytes())
def textsha(s):return digest(s.encode())
def csvrows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig',newline='')))
def lines(p):return [json.loads(x) for x in p.read_bytes().splitlines()]
def obj(p):return json.loads(p.read_bytes())
def dump(r):return json.dumps(r,ensure_ascii=False,separators=(',',':')).encode()+b'\n'
def rank(kind,r):return textsha(f"2290|cross|{kind}|{r['writer']}|{r['call_id']}")
def writeonce(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    if not p.exists():
        with p.open('xb') as f:f.write(data)
    check(p.read_bytes()==data,'Changed file '+str(p))
def savecsv(p,rows):
    f=io.StringIO(newline='')
    w=csv.DictWriter(f,fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    writeonce(p,f.getvalue().encode('utf-8-sig'))
    check(rows==csvrows(p),'CSV round-trip failed')

def prepare():
    a=VIS/'actual'
    files=[HERE/'DESIGN.md',HERE/'cross.py',VIS/'rubric.md',VIS/'private/key.csv',
           VIS/'inputs/drafts.csv',VIS/'inputs/reads.csv',VIS/'inputs/read_templates.csv',
           BASE/'runtime/vlm.py',BASE/'controlled/prompts.json']
    drafts={r['draft']:r for r in csvrows(VIS/'inputs/drafts.csv')}
    source={(r['writer'],r['call_id']):r['blind_id'] for r in csvrows(VIS/'private/key.csv')}
    templates={r['cue']:r['template'] for r in csvrows(VIS/'inputs/read_templates.csv')}
    check(templates==obj(BASE/'controlled/prompts.json')['natural'],'Reader templates')
    settings={}
    jobs=[]
    for writer,reader,n in [('gemma','qwen',40),('qwen','gemma',39)]:
        folder=a/writer
        w=folder/'writer.jsonl'
        old=folder/f'reader_{writer}.jsonl'
        wm=folder/'writer_manifest.json'
        rm=folder/f'reader_{writer}_manifest.json'
        files.extend([w,old,wm,rm])
        m=obj(rm)
        check(m['reader_templates']==templates and m['writer_log_sha256']==filehash(w),'Source changed')
        for p,h in m['artifacts_sha256'].items():check(filehash(BASE/p)==h,p)
        settings[writer]=m['settings']
        orig={r['call_id']:r for r in lines(old) if r['status']=='ok'}
        articles={r['call_id']:r for r in lines(w) if r['status']=='ok' and len(r['images'])==8}
        check(len(articles)==n,'Draft count')
        expected={k for k,r in drafts.items() if r['arm'] in ['L','H'] and not (writer=='qwen' and k=='D11L')}
        check(set(articles)==expected,'Draft selection')
        for draft,r in articles.items():
            article=r['output']
            case=drafts[draft]
            check(textsha(article)==r['runtime_info']['output_sha256'],'Draft text')
            for cue in CUES:
                key=draft+'_'+cue
                prompt=templates[cue].format(article=article)
                prev=orig[key]
                check(not prev['images'] and prev['prompt']==prompt and prev['runtime_info']['prompt_sha256']==textsha(prompt),'Prompt drift')
                check(textsha(prev['output'])==prev['runtime_info']['output_sha256'],'Reference answer')
                jobs.append(dict(writer=writer,reader=reader,call_id=key,draft=draft,cue=cue,
                    scene_rank=case['scene_rank'],arm=case['arm'],clip=case['clip'],F1=case['F1'],F2=case['F2'],
                    reference_id=source[writer,key],reference_answer_sha256=textsha(prev['output']),
                    article=article,article_sha256=textsha(article),prompt=prompt,prompt_sha256=textsha(prompt)))
    jobs.sort(key=lambda r:(ORDER.index(r['reader']),rank('call',r)))
    check(len(jobs)==len({r['reference_id'] for r in jobs})==237,'Task count')
    raw=b''.join(map(dump,jobs))
    spec=dict(seed=2290,reader_order=ORDER,reader_counts=dict(Counter(r['reader'] for r in jobs)),settings=settings,
              plan_sha256=digest(raw),source_sha256={p.relative_to(BASE).as_posix():filehash(p) for p in files})
    return jobs,raw,spec

def locked(freeze=False):
    jobs,raw,spec=prepare()
    if freeze:
        check(not OUT.exists() and not LOG.exists() and not META.exists(),'Already started or frozen')
        writeonce(PLAN,raw)
        writeonce(META,json.dumps(dict(**spec,frozen_utc=now()),ensure_ascii=False,indent=2).encode())
    frozen=obj(META)
    print('Frozen:',frozen.pop('frozen_utc'),'jobs:',spec['reader_counts'],'inputs SHA256:',spec['plan_sha256'])
    check(frozen==spec and raw==PLAN.read_bytes(),'Frozen material changed')
    return jobs,spec

def audit(jobs,reader):
    wanted=[r for r in jobs if r['reader']==reader]
    count=Counter()
    valid={}
    traces=defaultdict(list)
    p=OUT/f'{reader}.jsonl'
    if p.exists():
        for e in lines(p):
            k=e['call_id']
            i=sum(1 for case in wanted if case['call_id'] in valid or count[case['call_id']]==2)
            check(i<len(wanted) and wanted[i]['call_id']==k,'Call order '+k)
            row=wanted[i]
            count[k]+=1
            check(count[k]==e['attempt']<=2 and e['reader']==reader and e['writer']==row['writer'],'Attempt '+k)
            check(e['prompt']==row['prompt'] and e['images']==[],'Input '+k)
            h=e.get('runtime_info')
            if h:
                traces[h['run_id']].append(h)
                check(h['image_count']==0 and h['image_sha256']==[] and h['messages']==1,'Article only '+k)
                check(h['model_key']==reader and h['prompt_sha256']==row['prompt_sha256'],'Identity '+k)
            if e['status']=='ok':
                check(h['finish_reason']=='stop' and h['output_sha256']==textsha(e['output']),'Output '+k)
                check(h['usage']['prompt_tokens_details']['cached_tokens']==0,'Cached '+k)
                valid[k]=e
            else:check(e['status']=='technical_failure' and e['error'],'Failure '+k)
    for rid,entries in traces.items():
        check(entries==lines(LOG/f'trace_{rid}.jsonl'),'Trace drift '+rid)
    todo=[r for r in wanted if r['call_id'] not in valid and count[r['call_id']]<2]
    print(reader,'successful',len(valid),'remaining',len(todo),'attempts',sum(count.values()))
    return valid,count,todo

def run(jobs,spec,reader,retry):
    if reader=='gemma':check(not audit(jobs,'qwen')[2],'Complete first batch first')
    _,attempts,pending=audit(jobs,reader)
    if not pending:return
    check(retry or attempts[pending[0]['call_id']]==0,'Investigate first, then --retry')
    sys.path.insert(0,str(BASE))
    from runtime import vlm
    check(vlm.SETTINGS==spec['settings'],'Settings drift')
    LOG.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    # Paths for server and both model directories were captured at import.
    # Only redirect the log directory and transient server working directory here.
    vlm.ROOT=LOG
    with vlm.Model(reader) as m:
        check(m.settings==spec['settings'][reader],'Settings drift')
        for r in pending:
            k=r['call_id']
            e=dict(reader=reader,writer=r['writer'],call_id=k,attempt=attempts[k]+1,prompt=r['prompt'],
                   images=[],start_utc=now(),run_id=m.run_id)
            old=m.last_info
            try:
                e['output']=m.generate(r['prompt'],[])
                h=m.last_info
                check(h['messages']==1 and h['image_count']==0 and h['image_sha256']==[],'Unexpected context')
                check(h['prompt_sha256']==r['prompt_sha256'] and h['output_sha256']==textsha(e['output']),'Hash')
                check(h['finish_reason']=='stop','Truncation')
                e['status']='ok'
            except BaseException as err:
                e.update(status='technical_failure',error=repr(err))
                raise
            finally:
                e['end_utc']=now()
                if m.last_info is not old:e['runtime_info']=m.last_info
                with (OUT/f'{reader}.jsonl').open('ab') as f:f.write(dump(e))
                print(reader,k,e['status'],flush=True)
    audit(jobs,reader)

def export(jobs):
    records={}
    for reader in ORDER:
        valid,counts,pending=audit(jobs,reader)
        check(not pending,'Unfinished')
        records[reader]=valid
    packets=defaultdict(list)
    keys=[]
    for n,r in enumerate(sorted(jobs,key=lambda x:rank('blind',x)),1):
        bid=f'X{n:03}'
        name=f'batch_{(n-1)//20+1:02}.csv'
        entry=records[r['reader']].get(r['call_id'])
        answer=entry['output'] if entry else ''
        packets[name].append(dict(blind_id=bid,F1=r['F1'],F2=r['F2'],article=r['article'],answer=answer))
        keys.append(dict(blind_id=bid,packet=name,**{k:r[k] for k in ['writer','reader','call_id','draft','scene_rank','arm','cue','clip','reference_id','article_sha256']},missing_stage='' if entry else 'reader',answer_chars=str(len(re.sub(r'\s|\*\*','',answer)))))
    savecsv(HERE/'private/key.csv',keys)
    for name,packet in packets.items():savecsv(HERE/'blind'/name,packet)
    print('New answers only:',len(keys),'packets:',len(packets))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['freeze','verify','run','audit','export'])
    p.add_argument('--reader',choices=ORDER)
    p.add_argument('--retry',action='store_true')
    args=p.parse_args()
    jobs,spec=locked(args.action=='freeze')
    if args.action=='run':
        check(args.reader in ORDER,'Specify --reader')
        run(jobs,spec,args.reader,args.retry)
    if args.action=='audit':
        for reader in ORDER:audit(jobs,reader)
    if args.action=='export':export(jobs)
