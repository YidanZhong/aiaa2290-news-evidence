"""Controlled text study. Default is a dry check, no model loads or writes."""
import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import unicodedata

import draft_stimuli as stim

HERE = Path(__file__).resolve().parent
LOCK, OUT = HERE / "lock", HERE / "results"
sys.path.insert(0,str(HERE.parent))
from runtime import vlm

TASKS = ("natural","choice","update")
MODELS = ("qwen","gemma")
SIZES = dict(natural=240,choice=240,update=80)
SOURCES = ("prompts.json","design.md","scoring.md","candidate_articles.csv",
           "candidate_updates.csv","prompt_examples.csv","draft_stimuli.py","batch.py",
           "../runtime/vlm.py")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    if not path.exists():
        path.parent.mkdir(exist_ok=True,parents=True)
        with path.open("x",encoding="utf-8-sig",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    require(read_csv(path)==[{k:str(v) for k,v in r.items()} for r in rows],f"CSV conflict: {path}")


def parse(raw):
    x = unicodedata.normalize("NFKC",raw).strip().upper()
    x = re.sub(r"[。.]$","",x).strip()
    if x=="无":
        return ""
    if not re.fullmatch(r"[A-D](?:\s*[,、]?\s*[A-D])*",x):
        return None
    letters = re.findall("[A-D]",x)
    return "".join(sorted(letters)) if len(set(letters))==len(letters) else None


def schedule():
    articles = list(stim.candidates())
    stim.check(articles)
    updates = list(stim.updates(articles))
    for rows, src in [(articles,"candidate_articles"),(updates,"candidate_updates")]:
        as_csv = [{k:str(v) for k,v in item.items()} for item in rows]
        require(read_csv(HERE/(src+".csv"))==as_csv,"generated materials differ from "+src)
    records = []
    for model in MODELS:
        for task in TASKS:
            jobs = []
            for item in (updates if task=="update" else articles):
                for cue in (("neutral","evidence") if task=="update" else tuple(stim.PREFIX)):
                    text = stim.prompt(item,task,cue)
                    jobs.append(dict(model=model,task=task,cue=cue,**item,prompt=text,prompt_sha256=sha(text.encode())))
            require(len(jobs)==len({r["prompt"] for r in jobs})==SIZES[task],"prompt count")
            random.Random("2290/"+model+"/"+task).shuffle(jobs)
            for i,job in enumerate(jobs,1):
                job["job_id"] = f"{model}_{task}_{i:03}"
            records.extend(jobs)
    natural = [r for r in records if r["task"]=="natural"]
    random.Random("2290/blind/reader-v2").shuffle(natural)
    for i,r in enumerate(natural,1):
        r["blind_id"]=f"N{i:03}"
    require(len(records)==1120 and len(natural)==480,"design dimensions")
    return records


def freeze(records, make=False):
    lines = "".join(json.dumps(r,ensure_ascii=False)+"\n" for r in records).encode()
    meta = dict(settings=vlm.SETTINGS,python=sys.version,
                sha256={name:sha((HERE/name).read_bytes()) for name in SOURCES},
                plan_sha256=sha(lines),counts=dict(SIZES),model_order=list(MODELS))
    if make:
        LOCK.mkdir(exist_ok=False)
        with (LOCK/"plan.jsonl").open("xb") as f:
            f.write(lines)
        with (LOCK/"manifest.json").open("x",encoding="utf8") as f:
            json.dump(dict(meta,frozen_utc=utc()),f,ensure_ascii=False,indent=2)
    observed=json.loads((LOCK/"manifest.json").read_text(encoding="utf8"))
    observed.pop("frozen_utc")
    require(observed==meta and (LOCK/"plan.jsonl").read_bytes()==lines, "frozen plan drift")


def verify(r, call):
    info = call["runtime_info"]
    require(call["job_id"]==r["job_id"] and r["prompt"]==call["prompt"],"prompt mismatch")
    require(info["model_key"]==r["model"] and info["messages"]==1,"model or history")
    require(info["image_count"]==0 and not info["image_sha256"],"unexpected images")
    require(info["prompt_sha256"]==r["prompt_sha256"],"prompt checksum")
    require(sha(call["output"].encode())==info["output_sha256"],"output checksum")
    require(not info["usage"].get("prompt_tokens_details",{}).get("cached_tokens",0),"cached input")
    require(call["output"].strip() and info["finish_reason"]=="stop","empty or truncated")


def history(records):
    index = {r["job_id"]:r for r in records}
    done = {}
    failures = Counter()
    for path in sorted(OUT.glob("calls_*.jsonl")):
        for line in path.read_text(encoding="utf8").splitlines():
            c=json.loads(line)
            k=c["job_id"]
            require(k not in done and failures[k] < 2,"too many attempts")
            require(index[k]["prompt"] == c["prompt"],"attempt prompt drift")
            if c["status"]!="ok":
                require(c["status"]=="technical_failure","unrecognized status")
                failures[k]+=1
                continue
            verify(index[k],c)
            done[k]=c
    return done,failures


def generate(records, selected, model_keys):
    OUT.mkdir(exist_ok=True)
    done,failures = history(records)
    for model in model_keys:
        todo=[r for r in records if r["model"]==model and r["task"] in selected
              and r["job_id"] not in done and failures[r["job_id"]] < 2]
        if not todo:
            continue
        with vlm.Model(model) as m, (OUT/f"calls_{model}.jsonl").open("a",encoding="utf8",newline="\n") as f:
            require(m.settings==vlm.SETTINGS[model],"runtime settings")
            for i,r in enumerate(todo,1):
                call=dict(job_id=r["job_id"],model=model,task=r["task"],prompt=r["prompt"],start_utc=utc())
                call["attempt"]=1+failures[r["job_id"]]
                prev=m.last_info
                try:
                    call["output"]=m.generate(r["prompt"],[])
                    call["runtime_info"]=m.last_info
                    verify(r,call)
                    call["status"]="ok"
                except BaseException as exc:
                    if m.last_info is not prev:
                        call["runtime_info"]=m.last_info
                    call.update(status="technical_failure",error=repr(exc))
                    raise
                finally:
                    call["end_utc"]=utc()
                    f.write(json.dumps(call,ensure_ascii=False)+"\n")
                    f.flush()
                if i%20==0 or i==len(todo):
                    print(model,r["task"],i,len(todo),flush=True)


def export(records):
    done,failures=history(records)
    print("Complete calls:",Counter((c["model"],c["task"]) for c in done.values()),flush=True)
    for task in TASKS:
        jobs=[r for r in records if r["task"]==task]
        if not all(r["job_id"] in done or failures[r["job_id"]]==2 for r in jobs):
            continue
        missing=[dict(job_id=r["job_id"],status="technical_missing") for r in jobs if r["job_id"] not in done]
        if missing:
            write_csv(OUT/f"{task}_missing.csv",missing)
            jobs=[r for r in jobs if r["job_id"] in done]
        if not jobs:
            continue
        if task=="natural":
            jobs.sort(key=lambda r:r["blind_id"])
            rows=[]
            mapping=[]
            for r in jobs:
                fields={s[0]:s[3:] for s in r["options"].splitlines()}
                response=done[r["job_id"]]["output"]
                rows.append(dict(blind_id=r["blind_id"],article=r["article"],**fields,response=response))
                mapping.append({k:r[k] for k in ("blind_id","job_id","model","scene","swap","first","cue","confirmed","other")})
            for i in range(0,len(rows),40):
                write_csv(OUT/"blind"/f"part_{i//40+1:02}.csv",rows[i:i+40])
            write_csv(OUT/"natural_mapping.csv",mapping)
        else:
            rows=[]
            for r in jobs:
                raw=done[r["job_id"]]["output"]
                chosen=parse(raw)
                row={k:r[k] for k in ("job_id","model","scene","swap","first","cue","confirmed","other")}
                if task=="update":
                    row.update(update=r["update"],probe=r["probe"])
                row.update(response=raw,selected="INVALID" if chosen is None else chosen or "NONE",
                           format_valid=int(chosen is not None),exact=int(chosen==r["confirmed"]))
                rows.append(row)
            write_csv(OUT/f"{task}_parsed.csv",rows)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("operation",choices=["check","freeze","run","export"],default="check",nargs="?")
    ap.add_argument("--models",nargs="+",choices=MODELS,default=MODELS)
    ap.add_argument("--tasks",nargs="+",choices=TASKS,default=TASKS)
    args=ap.parse_args()
    require(len(set(args.models))==len(args.models),"duplicate model argument")
    for raw,val in [("aC","AC"),("Ｄ、Ｂ。","BD"),("无。",""),("A A",None),("选A",None),("ABC","ABC"),("A， B","AB"),("AE",None)]:
        require(parse(raw)==val,"parser check")
    records=schedule()
    print("Reader",stim.SPEC["version"],"plan checked:",len(records),"text-only requests.",flush=True)
    if args.operation=="check":
        return
    freeze(records,make=args.operation=="freeze")
    if args.operation=="run":
        generate(records,args.tasks,args.models)
    if args.operation in ("run","export"):
        export(records)


if __name__=="__main__":
    main()
