"""Post hoc order comparison. No inference. Reads only final adjudicated codes."""
import argparse
from collections import Counter, defaultdict
from statistics import fmean
from pathlib import Path
import numpy as np
from execute import (HERE, ROOT, OUT, MODELS, SOURCE, CUES, candidate, jsonlines,
                     lock_or_check, read_batch, require, rows, save_csv, sha)

FORMAL = ROOT/"visual"
DEFAULTS = (ROOT/"ratings/visual_final/adjudicated.csv", ROOT/"ratings/order_final/adjudicated.csv")
METRICS = ("joint","F1_full","patrol","F2","Q","W","I","A","over","too_long")
ORDERS = ("fact_first","simulation_first")


def index(records, columns):
    by_key = {tuple(r[k] for k in columns):r for r in records}
    require(len(by_key)==len(records), f"Duplicate key {columns}")
    return by_key


def masked(folder, final, expected):
    source = [r for p in sorted((folder/"blind").glob("batch_*.csv")) for r in rows(p)]
    inputs = index(source, ["blind_id"])
    scores = index(rows(final), ["blind_id"])
    records = rows(folder/"private/key.csv")
    keys = index(records, ["blind_id"])
    require(len(keys)==expected and keys.keys()==inputs.keys()==scores.keys(), f"{folder} ID mismatch")
    require(all(r["reader"]==r["writer"] for r in records), "Mixed writer and reader")
    return index(records, ["reader","call_id"]), inputs, scores


def score(code):
    status = code["status"]
    require(status in ("ok","missing","refusal"), "Unresolved ratings")
    out = {k:None for k in METRICS}
    if status=="missing":
        return out
    if status=="refusal":
        out.update(joint=0,F1_full=0,patrol=0,F2=0)
        return out
    d,m,q,w,i,f1,f2,b = (int(code[k]) for k in ("D","M","Q","W","I","F1","F2","B"))
    require(all(v in (0,1) for v in (d,m,q,w,i,f2,b)) and f1 in (0,1,2), "Invalid code")
    require(w<=d<=m and q<=m and b<=max(q,w,i), "Inconsistent provenance")
    out.update(joint=int(f1==2 and f2==1 and max(q,w,i)==0),
               F1_full=int(f1==2),patrol=int(f1>=1),F2=f2,
               Q=q,W=w,I=i,A=max(q,w),over=max(q,w,i))
    return out


def reconstruct(original, additional):
    items = candidate()
    frozen = lock_or_check(items)
    versions = index([r for r in rows(HERE/"audit.csv") if r["eligible"]=="1"], ["model","draft"])
    sources = (masked(FORMAL, original, 360),masked(HERE, additional, 158))
    old = {(m,r["call_id"]):r for m in MODELS for r in jsonlines(SOURCE/m/f"reader_{m}.jsonl")
           if r["status"]=="ok"}
    new = {(m,k):v for m in MODELS for k,v in read_batch(m,items,frozen).items()}
    checks, observations = defaultdict(set), []
    for item in items:
        model, cid, draft = item["model"], item["call_id"], item["draft"]
        v = versions[model,draft]
        for side,(lookup, texts, codes) in enumerate(sources):
            k = lookup[model,cid]
            blind = k["blind_id"]
            text, code = texts[blind,], codes[blind,]
            require(all(k[f]==item[f] for f in ("draft","cue","arm")) and k["scene_rank"]==item["scene"],
                    f"{blind} key fields changed")
            article = v["reversed" if side else "original"]
            rec = (new if side else old).get((model,cid))
            require(text["article"]==article and all(text[f]==item[f] for f in ("F1","F2")),
                    f"{blind} blind input drift")
            require((code["status"]=="missing")==bool(k["missing_stage"])==(not rec), "Missingness")
            require(text["answer"]==(rec["output"] if rec else ""), f"{blind} answer mismatch")
            numbers = score(code)
            if code["status"]=="ok":
                checks[model,draft].add((code["D"],code["M"]))
            chars = prompt_tokens = completion_tokens = None
            if rec:
                info = rec["runtime_info"]
                require(sha(rec["prompt"])==item["prompt_sha256" if side else "source_prompt_sha256"]
                        and sha(rec["output"])==info["output_sha256"], f"{blind} hash discrepancy")
                chars = rec["chars"]
                prompt_tokens = info["usage"]["prompt_tokens"]
                completion_tokens = info["usage"]["completion_tokens"]
                numbers["too_long"] = int(chars>60)
            observations.append(dict(model=model,scene=int(item["scene"]),arm=item["arm"],
                                     draft=draft,call_id=cid,cue=item["cue"],order=ORDERS[side],
                                     blind_id=blind,status=code["status"],D=code["D"],M=code["M"],
                                     F1_code=code["F1"],B=code["B"], **numbers, chars=chars,
                                     prompt_tokens=prompt_tokens,completion_tokens=completion_tokens,
                                     article=article,answer=text["answer"]))
    require(len(observations)==316,"Missing paired results")
    disagreement = [k for k,values in checks.items() if len(values)>1]
    require(not disagreement,f"Review upstream D/M disagreement, original labels must stay fixed: {disagreement}")
    return observations


def interval(points):
    if len(points)<2:
        return None,None
    values = np.asarray(points, dtype=float)
    indices = np.random.default_rng(2290).integers(0,len(points),size=(10000,len(points)))
    return tuple(float(v) for v in np.percentile(values[indices].mean(axis=1),(2.5,97.5),method="linear"))


def available_mean(values):
    use = [x for x in values if x is not None]
    return fmean(use) if use else None


def tables(data):
    long_counts, matched, transitions, effects, points = [], [], [], [], []
    for m in MODELS:
        local = [r for r in data if r["model"]==m]
        lookup = index(local,["scene","arm","cue","order"])
        scenes = sorted({r["scene"] for r in local})
        changes = {}
        for cue in CUES:
            for order in ORDERS:
                cell = [r for r in local if r["cue"]==cue and r["order"]==order]
                row = dict(model=m,cue=cue,order=order,scheduled=len(cell),
                           missing=sum(r["status"]=="missing" for r in cell),
                           refusal=sum(r["status"]=="refusal" for r in cell))
                for k in METRICS:
                    values = [r[k] for r in cell if r[k] is not None]
                    row[k] = sum(values)
                    row[k+"_N"] = len(values)
                for k in ("chars","prompt_tokens","completion_tokens"):
                    row["mean_"+k] = available_mean(r[k] for r in cell)
                long_counts.append(row)
            for s in scenes:
                for a in ("L","H"):
                    pair = [lookup.get((s,a,cue,o)) for o in ORDERS]
                    if not any(pair):
                        continue
                    require(all(pair), "Incomplete order mapping")
                    f, sim = pair
                    record = dict(model=m,scene=s,arm=a,draft=f["draft"],cue=cue,
                                  old_id=f["blind_id"],new_id=sim["blind_id"],
                                  original_joint=f["joint"],reversed_joint=sim["joint"])
                    for k in METRICS:
                        diff = None if None in (f[k],sim[k]) else f[k]-sim[k]
                        changes[s,a,cue,k] = diff
                        record[k+"_difference"] = diff
                    matched.append(record)
            pairs = Counter((r["original_joint"],r["reversed_joint"]) for r in matched
                            if r["model"]==m and r["cue"]==cue and
                            None not in (r["original_joint"],r["reversed_joint"]))
            transitions.append(dict(model=m,cue=cue,complete_pairs=sum(pairs.values()),
                                    both_success=pairs[1,1],only_fact_first=pairs[1,0],
                                    only_simulation_first=pairs[0,1],both_failed=pairs[0,0]))
        for metric in METRICS:
            for contrast in ("evidence","neutral","interaction"):
                header = dict(model=m,metric=metric,contrast=contrast)
                values = []
                for s in scenes:
                    diffs = {}
                    for a in ("L","H"):
                        e,n = (changes.get((s,a,c,metric)) for c in ("evidence","neutral"))
                        if contrast=="interaction":
                            diffs[a] = None if None in (e,n) else e-n
                        else:
                            diffs[a] = e if contrast=="evidence" else n
                    difference = None
                    if None not in diffs.values():
                        difference = 100*fmean(diffs.values())
                        values.append(difference)
                    points.append(dict(**header,scene=s,L=diffs["L"],H=diffs["H"],
                                       included=int(difference is not None),delta_pp=difference))
                lo, hi = interval(values)
                effects.append(dict(**header,paired_scenes=len(values),paired_drafts=2*len(values),
                                    delta_pp=available_mean(values),lower_pp=lo,upper_pp=hi,
                                    positive=sum(x>0 for x in values),zero=values.count(0),
                                    negative=sum(x<0 for x in values)))
    return dict(observations=data,counts=long_counts,paired_drafts=matched,
                joint_transitions=transitions,scene_differences=points,effects=effects)


def self_test():
    # Synthetic values only. Qwen 11H is deliberately reversed to test complete-pair exclusion.
    items = []
    for m in MODELS:
        for s in range(1,21):
            for a in ("L","H"):
                if (m,s,a)==("qwen",11,"L"):
                    continue
                for c in CUES:
                    for o in ORDERS:
                        ok = c=="evidence" and o=="fact_first"
                        if m=="qwen" and s==11 and c=="evidence":
                            ok = not ok
                        code=score(dict(status="ok",D=0,M=1,Q=int(not ok),W=0,I=0,B=0,F1=2,F2=1))
                        items.append(dict(model=m,scene=s,arm=a,draft=f"D{s:02}{a}",cue=c,order=o,
                                          blind_id="test",status="ok",**code,chars=40,prompt_tokens=88,
                                          completion_tokens=35))
    out = tables(items)
    for row in out["effects"]:
        if row["metric"]=="joint":
            target = 0 if row["contrast"]=="neutral" else 100
            require(row["delta_pp"]==row["lower_pp"]==row["upper_pp"]==target, "Sign error")
            require(row["paired_scenes"]==(19 if row["model"]=="qwen" else 20),"Scene error")
    require(len(out["paired_drafts"])==158,"Pair count error")
    require(score(dict(status="refusal"))["joint"]==0 and score(dict(status="missing"))["joint"] is None,
            "Missing/refusal scoring")
    print("Only synthetic lists tested. No ratings opened.")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    action=p.add_mutually_exclusive_group(required=True)
    action.add_argument("--self-test",action="store_true")
    action.add_argument("--final",action="store_true")
    p.add_argument("--original",type=Path,default=DEFAULTS[0])
    p.add_argument("--additional",type=Path,default=DEFAULTS[1])
    args=p.parse_args()
    if args.self_test:
        self_test()
    else:
        results=tables(reconstruct(args.original,args.additional))
        for name,records in results.items():
            save_csv(HERE/"summary"/(name+".csv"),records)
        for r in results["effects"]:
            if r["metric"]=="joint":
                print(r)
