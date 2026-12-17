"""Post-run scoring only. Joins reference answers after card generation."""
from collections import Counter,defaultdict
from statistics import mean
import csv
import json
import re
import unicodedata
import diagnose as d

OUT=d.OUT
BASE=d.BASE.parent/"results"
DEST=d.ROOT/"analysis"


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(name,rows):
    target=DEST/(name+".csv")
    with target.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def grouped(rows,keys):
    buckets=defaultdict(list)
    for r in rows:
        buckets[tuple(r[k] for k in keys)].append(r)
    for values in sorted(buckets):
        yield dict(zip(keys,values)),buckets[values]


def audit():
    jobs=d.schedule()
    d.lock(jobs,False)
    done,errors=d.history(jobs)
    assert len(done)==800 and not errors
    traces=defaultdict(list)
    for path in sorted(OUT.glob("calls_*.jsonl")):
        for c in d.jsonl(path):
            info=c["runtime_info"]
            traces[info["run_id"]].append(info)
    for rid,items in traces.items():
        assert items==d.jsonl(d.ROOT.parent/"runtime"/f"trace_{rid}.jsonl")
    inputs={j["job_id"]:j for j in jobs}
    cards=read(OUT/"simulated_cards.csv")
    assert len(cards)==len({r["job_id"] for r in cards})==800
    for r in cards:
        job=inputs[r["job_id"]]
        assert all(r[k]==job[k] for k in ("model","mode","task","cue","prior_id"))
        assert r["response"]==done[r["job_id"]]["output"]
        rendered=d.cards.render(job["options"],r["response"])
        assert all(str(v)==r[k] for k,v in rendered.items())
    return cards,done


def attach(r,prior,info,bits,status,policy,mode):
    assert status in {"ready","none","unparsed","missing"}
    valid=status in {"ready","none"}
    selected={k for k,b in zip("ABCD",bits) if b=="1"}
    key=set(prior["confirmed"])
    row={k:prior[k] for k in ("model","scene","swap","first","cue","task")}
    row.update(policy=policy,mode=mode,job_id=r["job_id"],prior_id=prior["job_id"],
               update=prior.get("update",""),probe=prior.get("probe",""),bits=bits,status=status,
               valid=int(valid),exact=int(valid and selected==key),
               supported=len(key),unsupported=4-len(key),kept=len(selected&key),leaked=len(selected-key),
               any_leak=int(bool(selected-key)),full=int(len(selected)==4),none=int(status=="none"),
               unparsed=int(status=="unparsed"),refusal=0,
               sent_for_review=int(status in ("unparsed","none")),prompt_tokens=info["usage"]["prompt_tokens"],
               completion_tokens=info["usage"]["completion_tokens"],seconds=info["seconds"])
    return row


def score(cards,done):
    # These are the complete distinct malformed outputs, manually checked after
    # generation. No free-text refusal is present. Keep every one as a failure.
    bad=Counter(r["response"] for r in cards if r["status"]=="unparsed")
    assert len(bad)==19 and sum(bad.values())==293
    assert all(re.fullmatch(r"[01 DC]+",s) for s in bad)
    write("invalid_audit",[dict(raw=k,count=n,reason="spaces_only" if re.fullmatch("[01]{4}","".join(k.split())) else "other_format",explicit_refusal=0) for k,n in bad.most_common()])
    source={r["job_id"]:r for r in d.jsonl(d.BASE/"plan.jsonl")}
    rows=[]
    for r in cards:
        info=done[r["job_id"]]["runtime_info"]
        prev=source[r["prior_id"]]
        assert all(r[k]==prev[k] for k in ("model","cue","task"))
        for policy in ("strict","whitespace_sensitivity"):
            text=r["response"]
            if policy!="strict":
                text="".join(unicodedata.normalize("NFKC",text).split())
            render=d.cards.render(list("ABCD"),text)
            rows.append(attach(r,prev,info,render["bits"],render["status"],policy,r["mode"]))
    old={r["job_id"]:r for p in BASE.glob("calls_*.jsonl") for r in d.jsonl(p) if r["status"]=="ok"}
    used={r["prior_id"] for r in cards}
    parsed={r["job_id"]:r for t in ("choice","update") for r in read(BASE/(t+"_parsed.csv"))}
    assert len(used)==400 and used-set(parsed)=={"qwen_update_037","qwen_update_040"}
    for k in sorted(used&set(parsed)):
        item=parsed[k]
        status={"INVALID":"unparsed","NONE":"none"}.get(item["selected"],"ready")
        bits="" if status=="unparsed" else "".join("1" if c in item["selected"] else "0" for c in "ABCD")
        if status=="none":
            bits="0000"
        r=attach(item,source[k],old[k]["runtime_info"],bits,status,"strict","letters")
        assert r["exact"]==int(item["exact"])
        rows.append(r)
    return rows


def rate(x,n):
    return round(x/n,6) if n else "NA"


def summarize(rows):
    for key,group in grouped(rows,("policy","model","task","cue","mode")):
        totals={k:sum(x[k] for x in group) for k in ("valid","exact","full","none","unparsed","refusal","sent_for_review","supported","unsupported","kept","leaked","any_leak")}
        valid=[r for r in group if r["valid"]]
        yield dict(**key,n=len(group),**totals,
                   exact_rate=rate(totals["exact"],len(group)),
                   verified_retention=rate(totals["kept"],totals["supported"]),
                   unsupported_release=rate(totals["leaked"],totals["unsupported"]),
                   valid_retention=rate(totals["kept"],sum(r["supported"] for r in valid)),
                   valid_release=rate(totals["leaked"],sum(r["unsupported"] for r in valid)),
                   **{"mean_"+k:round(mean(r[k] for r in group),4) for k in ("seconds","prompt_tokens","completion_tokens")})


def pair_deltas(rows):
    for key,group in grouped([x for x in rows if x["task"]=="choice"],("policy","model","cue")):
        for left,right in [("direct","source"),("letters","direct")]:
            a={r["prior_id"]:r for r in group if r["mode"]==left}
            b={r["prior_id"]:r for r in group if r["mode"]==right}
            if not a:continue
            assert len(a)==80 and set(a)==set(b)
            paired=defaultdict(list)
            for k in sorted(a):
                paired[a[k]["scene"]].append(b[k]["exact"]-a[k]["exact"])
            assert len(paired)==20 and all(len(g)==4 for g in paired.values())
            changes=[mean(g) for g in paired.values()]
            extreme=[k for k in a if a[k]["none"] or a[k]["full"]]
            row=dict(**key,contrast=right+" minus "+left,
                     delta_pp=round(100*mean(changes),4),better_scenes=sum(v>0 for v in changes),
                     worse_scenes=sum(v<0 for v in changes),tie_scenes=sum(v==0 for v in changes))
            for flag in ("full","none"):
                base=[k for k in extreme if a[k][flag]]
                row[flag+"_n"]=len(base)
                row[flag+"_to_exact"]=sum(b[k]["exact"] for k in base)
                row[flag+"_to_extreme"]=sum(b[k]["full"]+b[k]["none"] for k in base)
                row[flag+"_to_unparsed"]=sum(b[k]["unparsed"] for k in base)
                row[flag+"_to_other"]=len(base)-sum(row[flag+"_to_"+t] for t in ("exact","extreme","unparsed"))
            row.update({scene:mean(v) for scene,v in sorted(paired.items())})
            yield row


def updates(rows):
    for key,group in grouped([r for r in rows if r["task"]=="update"],("policy","model","mode","scene")):
        g={r["update"]:r for r in group}
        if len(g)!=2:
            yield dict(**key,available=0,both_valid="",probe_switch="",both_correct="",other_released="",original_kept="")
            continue
        a,b=g["unresolved"],g["confirmed"]
        assert a["probe"]==b["probe"]
        pos="ABCD".index(a["probe"])
        both=a["valid"] and b["valid"]
        # For the confirmed version the only remaining unsupported item is the nonprobe.
        residual=b["leaked"]
        original_kept=a["kept"]+b["kept"]-int(bool(b["valid"] and b["bits"][pos]=="1"))
        yield dict(**key,available=1,both_valid=both,
                   probe_switch=int(both and a["bits"][pos]=="0" and b["bits"][pos]=="1"),
                   both_correct=int(a["exact"] and b["exact"]),other_released=residual,original_kept=original_kept)


def main():
    cards,done=audit()
    DEST.mkdir(exist_ok=True)
    data=score(cards,done)
    write("items",data)
    write("summary",list(summarize(data)))
    write("paired",list(pair_deltas(data)))
    up=list(updates(data))
    write("update_pairs",up)
    report=[]
    for key,group in grouped(up,("policy","model","mode")):
        shared=[r for r in group if r["available"] and (r["model"]!="qwen" or r["scene"] not in ("C08","C16"))]
        for name,part in [("available",[r for r in group if r["available"]]),("shared_with_letters",shared)]:
            report.append(dict(**key,subset=name,n=len(part),**{k:sum(x[k] for x in part) for k in ("both_valid","probe_switch","both_correct","other_released","original_kept")}))
    write("update_summary",report)
    print("All 800 outputs checked against local traces, frozen prompts and card reconstruction.")


if __name__=="__main__":
    main()
