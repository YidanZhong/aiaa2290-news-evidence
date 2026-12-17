"""Desk-check post-generation analysis. Requires independently adjudicated ratings."""
import csv
from collections import Counter, defaultdict
from statistics import mean
import sys
import desk as d

sys.path.insert(0,str(d.VIS))
import score as visual_score

NEW=d.ROOT/"ratings/desk_final/adjudicated.csv"
OLD=d.ROOT/"ratings/visual_final/adjudicated.csv"
DEST=d.HERE/"analysis"
METRICS=["joint","fits_joint","F1_full","patrol","F2","over","A","Q","W","I","too_long"]


def save(name,rows):
    with (DEST/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def buckets(rows,*fields):
    groups=defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in fields)].append(r)
    for values,pool in sorted(groups.items()):
        yield dict(zip(fields,values)),pool


def rate(x,n):
    return "NA" if not n else round(x/n,6)


def load():
    jobs=d.make_plan()
    d.lock(jobs,False)
    done,fail=d.history(jobs)
    assert len(done)==316 and not fail
    inputs=visual_score.masked_inputs(d.HERE)
    labels=visual_score.load(NEW,inputs,final=True)
    oldinputs=visual_score.masked_inputs(d.VIS)
    oldlabels=visual_score.load(OLD,oldinputs,final=True)
    oldkeys={k["blind_id"]:k for k in d.read(d.VIS/"private/key.csv")}
    keys=d.read(d.HERE/"private/key.csv")
    assert len(keys)==len(inputs)==316 and {r["blind_id"] for r in keys}==labels.keys()
    index={j["blind_id"]:j for j in jobs}
    combined=[]
    for k in keys:
        blind=k["blind_id"]
        job=index[blind]
        assert all(job[f]==k[f] for f in ("draft","reader","writer","arm","cue","call_id","prior_id","scene_rank"))
        assert inputs[blind]["answer"]==done[k["call_id"]]["output"]
        assert inputs[blind]["article"]==job["article"]
        combined.append(visual_score.derive(k,labels[blind]))
        if k["cue"]=="style" and k["prior_id"]:
            b=k["prior_id"]
            old=oldkeys[b]
            assert all(k[f]==old[f] for f in ("draft","writer","reader","arm","scene_rank"))
            assert old["cue"]=="evidence" and k["reader"]==k["writer"]
            assert oldinputs[b]["article"]==inputs[blind]["article"]
            clean={f:old.get(f,"") for f in k}
            combined.append(visual_score.derive(clean,oldlabels[b]))
    assert len(combined)==395
    for r in combined:
        r["too_long"]=int(r["answer_too_long"]) if r["status"]!="missing" else "NA"
        r["fits_joint"]=r["joint"]*(1-r["too_long"]) if r["joint"]!="NA" else "NA"
        r["path"]="same" if r["writer"]==r["reader"] else "cross"
    return combined


def describe(rows):
    for key,pool in buckets(rows,"writer","reader","path","cue"):
        report=dict(**key,n=len(pool),scenes=len(set(r["scene_rank"] for r in pool)),
                    refusal=sum(r["status"]=="refusal" for r in pool),missing=sum(r["status"]=="missing" for r in pool))
        for field in METRICS:
            values=[r[field] for r in pool if r[field]!="NA"]
            report[field]=sum(values)
            report[field+"_n"]=len(values)
            report[field+"_rate"]=rate(sum(values),len(values))
        for field in ("answer_chars","answer_prompt_tokens","answer_completion_tokens","answer_elapsed_s"):
            vals=[float(r[field]) for r in pool if r[field]!=""]
            report["mean_"+field]=rate(sum(vals),len(vals))
        yield report


def effects(rows):
    results,scenes=[],[]
    for path,pool in buckets(rows,"writer","reader","path"):
        by_cond={(r["draft"],r["cue"]):r for r in pool}
        for first,second in [("style","desk"),("evidence","desk"),("evidence","style")]:
            if first=="evidence" and path["path"]!="same":
                continue
            for metric in METRICS:
                matched=defaultdict(list)
                transitions=Counter()
                key=dict(**path,change=second+"_minus_"+first,metric=metric)
                for draft in sorted({r["draft"] for r in pool}):
                    left=by_cond[draft,first]
                    right=by_cond[draft,second]
                    a,b=left[metric],right[metric]
                    assert left["scene_rank"]==right["scene_rank"]
                    if "NA" in (a,b):
                        continue
                    matched[int(left["scene_rank"])].append(b-a)
                    transitions[f"n{a}{b}"]+=1
                vals,complete=[],[]
                for rank,diffs in sorted(matched.items()):
                    v=mean(diffs)
                    vals.append(v)
                    if len(diffs)==2:
                        complete.append(v)
                    scenes.append(dict(**key,scene_rank=rank,n_drafts=len(diffs),delta_pp=100*v))
                ci=visual_score.interval(vals) if metric=="joint" else ("NA","NA")
                results.append(dict(**key,scenes=len(vals),pairs=sum(transitions.values()),
                                    **{f:transitions[f] for f in ("n00","n01","n10","n11")},
                                    delta_pp=rate(100*sum(vals),len(vals)),exploratory_low=ci[0],exploratory_high=ci[1],
                                    double_draft_scenes=len(complete),double_draft_delta_pp=rate(100*sum(complete),len(complete))))
    return results,scenes


def main():
    if not NEW.exists():
        raise SystemExit("Awaiting desk_final/adjudicated.csv.")
    rows=load()
    DEST.mkdir(exist_ok=True)
    save("chains",rows)
    save("by_path",list(describe(rows)))
    pairs=[]
    for key,pool in buckets(rows,"writer","reader","path","scene_rank","arm","draft"):
        by_cue={r["cue"]:r for r in pool}
        a,b=by_cue["style"],by_cue["desk"]
        assert a["prior_id"]==b["prior_id"]
        report=dict(**key,style_id=a["blind_id"],desk_id=b["blind_id"],prior_id=a["prior_id"])
        for field in ("joint","fits_joint","F1","F2","over","I","answer_chars","too_long"):
            for cue in ("style","desk","evidence"):
                report[cue+"_"+field]=by_cue.get(cue,{}).get(field,"")
        pairs.append(report)
    assert len(pairs)==158
    save("matched_drafts",pairs)
    # Compare the two initial independent codes against the final adjudication.
    index={r["blind_id"]:r for r in rows if r["cue"]!="evidence"}
    agreement=[]
    for arm in ("A","B"):
        comparison=d.read(NEW.parent.parent/("desk_"+arm.lower())/"ratings.csv")
        assert len(comparison)==len(index)==316 and {c["blind_id"] for c in comparison}==set(index)
        count=changes=0
        for raw in comparison:
            original=index[raw["blind_id"]]
            code="".join(raw[f] for f in visual_score.FIELDS)
            assert raw["status"]=="ok" and len(code)==8
            count+=int(code[4])
            recompute=int(code[2:5]=="000" and code[5:7]=="21")
            changes+=int(recompute!=original["joint"])
        agreement.append(dict(pass_id=arm,independent_I=count,adjudicated_I=sum(x["I"] for x in index.values()),
                              changed_joint=changes))
    save("rating_sensitivity",agreement)
    results,scenes=effects(rows)
    save("paired",results)
    save("scene_differences",scenes)
    disagreements=[]
    for key,g in buckets(rows,"writer","draft"):
        scored=[r for r in g if r["status"]=="ok"]
        if len({(r["D"],r["M"]) for r in scored})>1:
            disagreements.append(dict(**key,labels="|".join(f"{r['blind_id']}:{r['D']}{r['M']}" for r in scored)))
    if disagreements:
        save("draft_consistency_flags",disagreements)
    print("Validated:",len(rows),"including 79 prior same-model baselines. Draft flags:",len(disagreements))
    print("Adjudicated desk rating SHA-256:",d.sha(NEW.read_bytes()))


if __name__=="__main__":
    main()
