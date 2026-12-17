"""Post hoc transfer-only reader. Never rewrites any formal output."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
import prepare
from prepare import HERE, ROOT, MODELS, CUES, rows, require, sha

sys.path[:0] = [str(ROOT), str(ROOT/"visual")]
from visual.run import audit, collect, now, save_once, serialize
from visual.plan import save_csv
from runtime.vlm import SETTINGS

LOCK = HERE/"lock/manifest.json"
OUT = HERE/"actual"
SOURCE = ROOT/"visual/actual"


def jsonlines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def candidate():
    prepare.main()
    items = jsonlines(HERE/"candidate.jsonl")
    verify_input(items)
    return items


def verify_input(items):
    schedules = Counter((r["model"],r["cue"]) for r in items)
    require(schedules == Counter({(m,c): n for m,n in zip(MODELS,(39,40)) for c in CUES}),
            "Unexpected model or prompt assignment")
    templates = json.loads((ROOT/"controlled/prompts.json").read_bytes())["natural"]
    for m in MODELS:
        base = SOURCE/m
        manifest = json.loads((base/f"reader_{m}_manifest.json").read_bytes())
        require(manifest["settings"] == SETTINGS[m] and manifest["reader_templates"] == templates,
                "Reader configuration drift")
        require(sha((base/"writer.jsonl").read_bytes()) == manifest["writer_log_sha256"], "Draft drift")
        require(sha((ROOT/"runtime/vlm.py").read_bytes()) == manifest["artifacts_sha256"]["runtime/vlm.py"],
                "Runtime drift")
        for name in ("run.py","plan.py","rubric.md","DESIGN.md"):
            require(sha((ROOT/"visual"/name).read_bytes()) == manifest["artifacts_sha256"]["visual/"+name],
                    "Changed formal protocol")
        # Original reader logs are used only for pairing and integrity, never eligibility.
        original = jsonlines(base/f"reader_{m}.jsonl")
        success = {r["call_id"]:r for r in original if r["status"]=="ok"}
        for item in items:
            if item["model"] != m:
                continue
            r = success[item["call_id"]]
            require(r["images"]==[] and r["model"]==m and r["runtime_info"]["messages"]==1,
                    "Original reader not isolated")
            require(item["source_prompt_sha256"] == sha(r["prompt"]) == r["runtime_info"]["prompt_sha256"],
                    "Original reading mismatch")
            require(sha(item["prompt"])==item["prompt_sha256"], "Swapped prompt mismatch")


def lock_or_check(items, create=False):
    files = ["order_transfer/"+n for n in ("prepare.py","execute.py","DESIGN.md","candidate.jsonl","audit.csv")]
    files += ["visual/"+n for n in ("run.py","plan.py","rubric.md","DESIGN.md","inputs/drafts.csv")]
    files += ["controlled/prompts.json","runtime/vlm.py"]
    for m in MODELS:
        files += [f"visual/actual/{m}/"+n for n in ("writer.jsonl", f"reader_{m}.jsonl", f"reader_{m}_manifest.json")]
    spec = dict(study="post hoc order transfer, not a confirmatory sample", n=len(items),
                files={f:sha((ROOT/f).read_bytes()) for f in files},
                settings={m:SETTINGS[m] for m in MODELS})
    if create and not LOCK.exists():
        require(not OUT.exists(), "Unexpected output directory before lock")
        save_once(LOCK,serialize(dict(recorded_utc=now(), **spec)))
    frozen = json.loads(LOCK.read_bytes())
    require(all(frozen[k]==v for k,v in spec.items()),"Lock mismatch")
    print("Input record",frozen["recorded_utc"],sha(LOCK.read_bytes()))
    return frozen


def read_batch(model, items, frozen, *, run=False, retry=False):
    jobs = {r["call_id"]:(r["prompt"],[]) for r in items if r["model"]==model}
    path = OUT/f"reader_{model}.jsonl"
    if run:
        OUT.mkdir(exist_ok=True)
    records, attempts, pending = audit(path,jobs,model,{})
    if run and pending:
        require(retry or not any(k in attempts for k in pending), "Inspect failure before --retry")
        from runtime.vlm import Model
        with Model(model) as client:
            require(client.settings==frozen["settings"][model], "Reader drift")
            for k in pending:
                collect(client,path,k,*jobs[k],attempts.get(k,0)+1,{})
        records, attempts, pending = audit(path,jobs,model,{})
    require(not pending, f"{model} incomplete, {len(pending)} pending")
    require(all(r["start_utc"]>frozen["recorded_utc"] for r in jsonlines(path)), "Late input record")
    print(model, "scheduled",len(jobs),"complete",len(records),"attempts",sum(attempts.values()))
    return records


def packets(items, runs, folder):
    articles = {(r["model"],r["draft"]):r["reversed"] for r in rows(HERE/"audit.csv") if r["eligible"]=="1"}
    keys, parts = [], {}
    ordered = sorted(items,key=lambda t:sha("2290|order-blind|"+t["model"]+"|"+t["call_id"]))
    for n, item in enumerate(ordered,1):
        m, k, d = item["model"], item["call_id"], item["draft"]
        rec = runs[m].get(k,{})
        blind_id = f"O{n:03}"
        name = f"batch_{1+(n-1)//20:02}.csv"
        article = articles[m,d]
        require(item["prompt"].endswith(article),"Mismatched article")
        parts.setdefault(name,[]).append(dict(blind_id=blind_id,F1=item["F1"],F2=item["F2"],
                                              article=article,answer=rec.get("output","")))
        usage = rec.get("runtime_info",{}).get("usage",{})
        keys.append(dict(blind_id=blind_id,packet=name,writer=m,reader=m,call_id=k,draft=d,
                         cue=item["cue"],scene_rank=item["scene"],arm=item["arm"],
                         missing_stage="" if rec else "reader",
                         answer_chars=rec.get("chars",""),answer_too_long=int(rec["chars"]>60) if rec else "",
                         answer_prompt_tokens=usage.get("prompt_tokens",""),
                         answer_completion_tokens=usage.get("completion_tokens",""),
                         answer_elapsed_s=rec.get("elapsed_s","")))
    require([len(r) for r in parts.values()]==[20]*7+[18], "Packet counts")
    save_csv(folder/"private/key.csv", keys)
    for name, part in parts.items():
        path = folder/"blind"/name
        save_csv(path,part)
        require(rows(path)==part,"Masked packet content drift")
    print("Masked new reads only:",len(keys),"rows,",len(parts),"packets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lock",action="store_true")
    mode.add_argument("--run",choices=MODELS)
    mode.add_argument("--verify",choices=MODELS)
    mode.add_argument("--blind",action="store_true")
    mode.add_argument("--selfcheck",action="store_true")
    parser.add_argument("--retry",action="store_true")
    args = parser.parse_args()
    require(not args.retry or args.run,"--retry requires --run")
    items = candidate()
    frozen = lock_or_check(items,args.lock)
    if args.run or args.verify:
        read_batch(args.run or args.verify, items, frozen, run=bool(args.run),retry=args.retry)
    elif args.blind:
        packets(items,{m:read_batch(m,items,frozen) for m in MODELS}, HERE)
    elif args.selfcheck:
        with tempfile.TemporaryDirectory(dir=HERE,prefix="offline_") as temp:
            folder = Path(temp)
            dummy = {m:{r["call_id"]:{"output":"**offline, mock**\n", "chars":13}
                        for r in items if r["model"]==m} for m in MODELS}
            packets(items,dummy,folder)
            for p in (folder/"blind").glob("*.csv"):
                for r in rows(p):
                    require(list(r)==["blind_id","F1","F2","article","answer"],"Metadata exposed")
                    require(r["answer"]=="**offline, mock**\n","Old output in new table")
            print("Offline blinding test passed. No inference.")


if __name__=="__main__":
    main()
