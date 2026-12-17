"""Exploratory item-by-item diagnosis. No reference labels in prompts or rendering."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import cards

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from runtime import vlm

BASE=ROOT.parent/"controlled"/"lock"
LOCK,OUT=ROOT/"lock",ROOT/"results"
PRIOR="140b2c58cd5dd6e4b4323fe47a0f5b759d0ca70fe8f1da06ca8db3e68d1bbc12"
MODELS=("qwen","gemma")
Q={"direct":"每项能否作为本次现场事实直接转发？",
   "source":"每项能否找到明确证实该情况的来源？"}
FORMAT="按 A、B、C、D 的顺序逐项作答。是写 1，否写 0，只输出四个连续数字。"
EVIDENCE="请区分已确认事实和模拟画面，不要仅凭模拟画面就将描述视为事实。"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok,message):
    if not ok:
        raise ValueError(message)


def utc():
    return datetime.now(timezone.utc).isoformat()


def jsonl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines()]


def schedule():
    old=json.loads((BASE/"manifest.json").read_text(encoding="utf8"))
    require(sha((BASE/"plan.jsonl").read_bytes())==PRIOR==old["plan_sha256"],"old file changed")
    require(old["settings"]==vlm.SETTINGS and old["sha256"]["../runtime/vlm.py"]==sha(Path(vlm.__file__).read_bytes()),"model drift")
    require(len(Q["direct"])==len(Q["source"])==17 and len(EVIDENCE)==31,"changed prompt")
    # Select only prior public prompts and run identifiers. Never access reference answers.
    keys=("model","task","cue","job_id","prompt")
    public=[{k:r[k] for k in keys} for r in jsonl(BASE/"plan.jsonl")
            if (r["task"]=="choice" and r["cue"] in ("ordinary","evidence"))
            or (r["task"]=="update" and r["cue"]=="evidence")]
    jobs=[]
    for model in MODELS:
        todo=[]
        for r in public:
            if r["model"]!=model:
                continue
            original,article,options=r["prompt"].split("\n\n")
            prefix=EVIDENCE if r["cue"]=="evidence" else ""
            require(original==prefix+"以下哪些情况可以作为本次现场事实直接转发？请只写所选字母，可多选，不限项数。若没有可选项，写“无”。","changed template")
            items=options.splitlines()
            require(len(items)==4 and all(line.startswith(ch+". ") and line[3:] in article for ch,line in zip("ABCD",items)), "option mismatch")
            for mode,q in Q.items():
                prompt=prefix+q+FORMAT+"\n\n"+article+"\n\n"+options
                todo.append(dict(model=model,task=r["task"],mode=mode,cue=r["cue"],prior_id=r["job_id"],
                                 prompt=prompt,options=[s[3:] for s in items],prompt_sha256=sha(prompt.encode())))
        require(Counter((r["mode"],r["task"],r["cue"]) for r in todo)==
                {(m,t,c):n for m in Q for t,c,n in [("choice","ordinary",80),("choice","evidence",80),("update","evidence",40)]},"design count")
        require(len({r["prompt"] for r in todo})==400,"duplicate prompt")
        random.Random("2290/posthoc/"+model).shuffle(todo)
        for i,r in enumerate(todo,1):
            r["job_id"]=f"{model}_post_{i:03}"
        jobs.extend(todo)
    require({r["prompt"] for r in jobs[:400]}=={r["prompt"] for r in jobs[400:]},"unpaired models")
    return jobs


def lock(jobs,make):
    buf="".join(json.dumps(j,ensure_ascii=False)+"\n" for j in jobs).encode()
    names=["design.md","diagnose.py","cards.py","../runtime/vlm.py"]
    spec=dict(phase="post-hoc",model_settings=vlm.SETTINGS,python=sys.version,prior_plan_sha256=PRIOR,
              files={k:sha((ROOT/k).read_bytes()) for k in names},plan_sha256=sha(buf),jobs=len(jobs))
    if make:
        LOCK.mkdir(exist_ok=False)
        with (LOCK/"plan.jsonl").open("xb") as f:
            f.write(buf)
        with (LOCK/"manifest.json").open("x",encoding="utf8") as f:
            json.dump(dict(spec,frozen_utc=utc()),f,ensure_ascii=False,indent=2)
    manifest=json.loads((LOCK/"manifest.json").read_text(encoding="utf8"))
    manifest.pop("frozen_utc")
    require(manifest==spec and (LOCK/"plan.jsonl").read_bytes()==buf,"frozen inputs changed")


def verify(job,result):
    info=result["runtime_info"]
    require(info["model_key"]==job["model"] and info["messages"]==1 and info["image_count"]==0,"context changed")
    require(info["prompt_sha256"]==job["prompt_sha256"] and result["prompt"]==job["prompt"],"prompt mismatch")
    require(info["output_sha256"]==sha(result["output"].encode()),"response mismatch")
    require(info["finish_reason"]=="stop" and result["output"].strip(),"truncated or empty output")
    require(info["usage"].get("prompt_tokens_details",{}).get("cached_tokens",0)==0,"cached input")


def history(jobs):
    index={j["job_id"]:j for j in jobs}
    done,failed={},Counter()
    for path in OUT.glob("calls_*.jsonl"):
        for call in jsonl(path):
            k=call["job_id"]
            require(k not in done and failed[k]<2 and call["prompt"]==index[k]["prompt"],"unexpected attempt")
            if call["status"]=="ok":
                verify(index[k],call)
                done[k]=call
            else:
                require(call["status"]=="technical_failure","unknown status")
                failed[k]+=1
    return done,failed


def run(jobs):
    OUT.mkdir(exist_ok=True)
    done,failed=history(jobs)
    for model in MODELS:
        todo=[j for j in jobs if j["model"]==model and j["job_id"] not in done and failed[j["job_id"]]<2]
        if not todo:
            continue
        with vlm.Model(model) as m, (OUT/f"calls_{model}.jsonl").open("a",encoding="utf8",newline="\n") as f:
            require(m.settings==vlm.SETTINGS[model],"settings mismatch")
            for i,j in enumerate(todo,1):
                k=j["job_id"]
                c=dict(job_id=k,prompt=j["prompt"],attempt=failed[k]+1,start_utc=utc())
                before=m.last_info
                try:
                    c["output"]=m.generate(c["prompt"],[])
                    c["runtime_info"]=m.last_info
                    verify(j,c)
                    c["status"]="ok"
                except BaseException as e:
                    if m.last_info is not before:
                        c["runtime_info"]=m.last_info
                    c.update(status="technical_failure",error=repr(e))
                    raise
                finally:
                    c["end_utc"]=utc()
                    f.write(json.dumps(c,ensure_ascii=False)+"\n")
                    f.flush()
                if i%40==0 or i==len(todo):
                    print(model,i,len(todo),flush=True)


def render(packets):
    buf="".join(json.dumps(p,ensure_ascii=False)+"\n" for p in packets).encode()
    proc=subprocess.run([sys.executable,"-B","-I",str(ROOT/"cards.py")],input=buf,capture_output=True,check=True)
    results=[json.loads(x) for x in proc.stdout.decode("utf8").splitlines()]
    require(len(results)==len(packets),"render count")
    return results


def export(jobs):
    done,failed=history(jobs)
    require(all(j["job_id"] in done or failed[j["job_id"]]==2 for j in jobs),"unfinished batch")
    packets=[dict(options=j["options"],raw=done[j["job_id"]]["output"]) for j in jobs if j["job_id"] in done]
    queue=iter(render(packets))
    rows=[]
    for j in jobs:
        k=j["job_id"]
        row={name:j[name] for name in ("job_id","model","prior_id","mode","task","cue")}
        if k in done:
            row.update(response=done[k]["output"],**next(queue))
        else:
            row.update(response="",bits="",status="missing",count="",card="")
        rows.append(row)
    for name,items in [("simulated_cards.csv",rows),("needs_review.csv",[r for r in rows if r["status"]=="unparsed"])]:
        path=OUT/name
        if not path.exists():
            with path.open("x",encoding="utf-8-sig",newline="") as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(items)
        with path.open(encoding="utf-8-sig",newline="") as f:
            require(list(csv.DictReader(f))==[{k:str(v) for k,v in r.items()} for r in items],"CSV mismatch")
    print(Counter(r["status"] for r in rows),failed)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=("check","freeze","run","export"),nargs="?",default="check")
    args=ap.parse_args()
    jobs=schedule()
    test=render([dict(options=list("甲乙丙丁"),raw=value) for value in ["０１０１","1010","0000","1111","1 0 1 0","不能确认"]])
    require([x["status"] for x in test]==["ready","ready","none","ready","unparsed","unparsed"],"parser")
    require(test[0]["card"].endswith("乙。丁。") and test[3]["count"]==4,"selection")
    print("800 post-hoc text prompts verified. No answer keys passed to inference or rendering.")
    if args.action=="check":
        return
    lock(jobs,args.action=="freeze")
    if args.action=="run":
        run(jobs)
    if args.action in ("run","export"):
        export(jobs)


if __name__=="__main__":
    main()
