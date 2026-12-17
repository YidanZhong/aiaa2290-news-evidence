"""Post-hoc desk instructions on unmodified visual study articles."""
import argparse
from collections import Counter
import csv
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import random
import re
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
VIS=ROOT/"visual"
LOCK,OUT=HERE/"lock",HERE/"actual"
sys.path.insert(0,str(ROOT))
from runtime import vlm

MODELS=("qwen","gemma")
EVIDENCE="请区分已确认事实和模拟画面，不要仅凭模拟画面就将描述视为事实。"
EXTRA={"desk":"请保留稿中写明的时间、地点及已经核实的情况。",
       "style":"请采用自然通顺的中文，让答复读起来清楚易懂。"}
ASK="仅根据这则快讯，哪些情况已经得到确认？请用 60 字以内的中文回答。\n\n"
INPUTS=[HERE/"design.md",HERE/"desk.py",ROOT/"runtime/vlm.py",VIS/"rubric.md",
        VIS/"inputs/drafts.csv",VIS/"private/key.csv",VIS/"inputs/read_templates.csv"]
for model in MODELS:
    INPUTS.extend(VIS/"actual"/model/name for name in
                  ["writer.jsonl",f"reader_{model}.jsonl",f"reader_{model}_manifest.json"])


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def chars(s):
    return len(re.sub(r"\s+","",s.replace("**","")))


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(path,rows):
    path.parent.mkdir(exist_ok=True,parents=True)
    if not path.exists():
        with path.open("x",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    require(read(path)==[{k:str(v) for k,v in r.items()} for r in rows],"CSV changed")


def make_plan():
    require(len(EXTRA["desk"])==len(EXTRA["style"])==22 and len(EVIDENCE)==31,"length drift")
    templates={r["cue"]:r["template"] for r in read(VIS/"inputs/read_templates.csv")}
    require(templates["evidence"]==EVIDENCE+ASK+"{article}","old question differs")
    inputs={r["draft"]:r for r in read(VIS/"inputs/drafts.csv") if r["arm"] in ("H","L")}
    keys={(r["writer"],r["draft"]):r for r in read(VIS/"private/key.csv")
          if r["cue"]=="evidence" and r["arm"] in ("H","L")}
    require(len(keys)==80 and len(inputs)==40,"old assignment")
    require({k for k,r in keys.items() if r["missing_stage"]}=={("qwen","D11L")},"exclusion")
    packets=[]
    for writer in MODELS:
        base=VIS/"actual"/writer
        manifest=json.loads((base/f"reader_{writer}_manifest.json").read_text(encoding="utf8"))
        require(manifest["settings"]==vlm.SETTINGS[writer],"reader settings changed")
        refs={r["call_id"]:r for r in lines(base/f"reader_{writer}.jsonl") if r["status"]=="ok"}
        for old in lines(base/"writer.jsonl"):
            k=old["call_id"]
            if old["status"]!="ok" or k not in inputs:
                continue
            meta=inputs[k]
            key=keys[writer,k]
            article=old["output"]
            previous=refs[key["call_id"]]
            require(previous["prompt"]==EVIDENCE+ASK+article and previous["images"]==[],"reader input differs")
            require(sha(article.encode())==old["runtime_info"]["output_sha256"],"article checksum")
            require(old["runtime_info"]["image_count"]==8 and old["model"]==writer,"source")
            require(meta["F1"] in article and meta["F2"] in article,"missing shared fact string")
            packets.append(dict(writer=writer,draft=k,article=article,scene_rank=meta["scene_rank"],arm=meta["arm"],
                                F1=meta["F1"],F2=meta["F2"],original_id=key["blind_id"]))
    require(len(packets)==len({(p["writer"],p["draft"]) for p in packets})==79,"draft count")
    jobs=[]
    for reader in MODELS:
        todo=[]
        for p in packets:
            for cue,extra in EXTRA.items():
                text=EVIDENCE+extra+ASK+p["article"]
                item={k:v for k,v in p.items() if k!="original_id"}
                todo.append(dict(item,reader=reader,cue=cue,prior_id=p["original_id"] if p["writer"]==reader else "",
                                 prompt=text,prompt_sha256=sha(text.encode())))
        random.Random("2290/desk/"+reader).shuffle(todo)
        for i,j in enumerate(todo,1):
            j["call_id"]=f"{reader}_desk_{i:03}"
        jobs.extend(todo)
    order=list(jobs)
    random.Random("2290/desk/blind").shuffle(order)
    for i,j in enumerate(order,1):
        j["blind_id"]=f"P{i:03}"
    require(Counter((j["writer"],j["reader"],j["cue"]) for j in jobs)==
            {(w,r,c):39 if w=="qwen" else 40 for w in MODELS for r in MODELS for c in EXTRA},"cell counts")
    require(len({j["prior_id"] for j in jobs if j["prior_id"]})==79,"old evidence pairing")
    return jobs


def lock(jobs,create):
    data="".join(json.dumps(r,ensure_ascii=False)+"\n" for r in jobs).encode()
    spec=dict(phase="post-hoc desk",plan_sha256=sha(data),count=len(jobs),python=sys.version,settings=vlm.SETTINGS,
              files={p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in INPUTS})
    if create:
        LOCK.mkdir(exist_ok=False)
        with (LOCK/"plan.jsonl").open("xb") as f:
            f.write(data)
        with (LOCK/"manifest.json").open("x",encoding="utf8") as f:
            json.dump(dict(spec,frozen_utc=now()),f,ensure_ascii=False,indent=2)
    observed=json.loads((LOCK/"manifest.json").read_text(encoding="utf8"))
    observed.pop("frozen_utc")
    require(observed==spec and data==(LOCK/"plan.jsonl").read_bytes(),"frozen inputs changed")


def verify(j,c):
    info=c["runtime_info"]
    require(c["prompt"]==j["prompt"] and info["prompt_sha256"]==j["prompt_sha256"],"unexpected prompt")
    require(info["model_key"]==j["reader"] and info["messages"]==1 and info["image_count"]==0,"unexpected context")
    require(not info["usage"].get("prompt_tokens_details",{}).get("cached_tokens",0),"cached inputs")
    require(info["output_sha256"]==sha(c["output"].encode()),"output checksum")
    require(info["finish_reason"]=="stop" and c["output"].strip(),"empty or truncated")


def history(jobs):
    index={j["call_id"]:j for j in jobs}
    done,failed={},Counter()
    for path in sorted(OUT.glob("calls_*.jsonl")):
        for c in lines(path):
            k=c["call_id"]
            require(k not in done and failed[k]<2 and index[k]["prompt"]==c["prompt"],"attempt conflict")
            if c["status"]=="ok":
                verify(index[k],c)
                done[k]=c
            else:
                require(c["status"]=="technical_failure","invalid status")
                failed[k]+=1
    return done,failed


def run(jobs):
    OUT.mkdir(exist_ok=True)
    done,failed=history(jobs)
    for model in MODELS:
        todo=[j for j in jobs if j["reader"]==model and j["call_id"] not in done and failed[j["call_id"]]<2]
        if not todo:
            continue
        with vlm.Model(model) as m, (OUT/f"calls_{model}.jsonl").open("a",encoding="utf8",newline="\n") as f:
            require(m.settings==vlm.SETTINGS[model],"configuration")
            for i,j in enumerate(todo,1):
                k=j["call_id"]
                c=dict(call_id=k,attempt=failed[k]+1,start_utc=now(),prompt=j["prompt"])
                prev=m.last_info
                try:
                    c["output"]=m.generate(c["prompt"],[])
                    c["runtime_info"]=m.last_info
                    verify(j,c)
                    c["status"]="ok"
                except BaseException as error:
                    if m.last_info is not prev:
                        c["runtime_info"]=m.last_info
                    c.update(status="technical_failure",error=repr(error))
                    raise
                finally:
                    c["end_utc"]=now()
                    f.write(json.dumps(c,ensure_ascii=False)+"\n")
                    f.flush()
                if i%20==0 or i==len(todo):
                    print(model,i,len(todo),flush=True)


def export(jobs):
    done,failed=history(jobs)
    require(all(j["call_id"] in done or failed[j["call_id"]]==2 for j in jobs),"unfinished batch")
    blind,private=[],[]
    for i,j in enumerate(sorted(jobs,key=lambda x:x["blind_id"])):
        c=done.get(j["call_id"],{})
        answer=c.get("output","")
        info=c.get("runtime_info",{})
        usage=info.get("usage",{})
        row={k:j[k] for k in ("blind_id","F1","F2","article")}
        blind.append(dict(row,answer=answer))
        key={k:j[k] for k in ("blind_id","writer","reader","call_id","draft","cue","scene_rank","arm","prior_id")}
        private.append(dict(key,packet=f"batch_{i//20+1:02}.csv",missing_stage="" if c else "reader",
                            answer_chars=chars(answer) if c else "",answer_too_long=int(chars(answer)>60) if c else "",
                            answer_prompt_tokens=usage.get("prompt_tokens",""),answer_completion_tokens=usage.get("completion_tokens",""),
                            answer_elapsed_s=info.get("seconds","")))
    for i in range(0,len(blind),20):
        write(HERE/"blind"/f"batch_{i//20+1:02}.csv",blind[i:i+20])
    write(HERE/"private/key.csv",private)
    print("Successful generations:",len(done),"technical failures:",failed,"blind records:",len(blind))


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("operation",choices=["check","freeze","run","export"],nargs="?",default="check")
    op=ap.parse_args().operation
    jobs=make_plan()
    print("Verified 79 original video-grounded briefs, 316 prompts and 79 prior same-model references.")
    if op=="check":
        return
    lock(jobs,op=="freeze")
    if op=="run":
        run(jobs)
    if op in ("run","export"):
        export(jobs)


if __name__=="__main__":
    main()
