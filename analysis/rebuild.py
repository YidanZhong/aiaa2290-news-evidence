"""Rebuild study tables offline from archived designs, call logs and adjudicated codes."""
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median
import argparse
import csv
import json
import re
import unicodedata

from paired import MODELS, paired

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CTRL = ROOT/"controlled"
VIZ = ROOT/"visual"
LABEL = {"qwen":"Qwen", "gemma":"Gemma", "fixed_mean":"Fixed two-model mean"}
VAR = tuple(f"{s}_{f}" for s in (0, 1) for f in ("official", "illustration"))
RAW = {}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def load(path):
    buf = path.read_bytes()
    RAW[path.relative_to(ROOT).as_posix()] = sha(buf)
    return buf.decode("utf-8-sig")


def table(path):
    return list(csv.DictReader(load(path).splitlines(keepends=True)))


def keyed(rows, field="blind_id"):
    by = {r[field]: r for r in rows}
    check(len(rows) == len(by) and "" not in by, f"Bad key: {field}")
    return by


def groups(rows, *keys):
    result = defaultdict(list)
    for r in rows:
        result[tuple(r[k] for k in keys)].append(r)
    return result


def write(folder, name, rows):
    check(bool(rows), f"No rows for {name}")
    folder.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with (folder/f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def save_stamp(folder):
    files = {**RAW, **{f"analysis/{n}":sha((HERE/n).read_bytes())
                      for n in ("paired.py","rebuild.py")}}
    (folder/"sources.json").write_text(json.dumps(files, indent=2, sort_keys=True)+"\n", encoding="utf8")


def manifest(stage):
    m = json.loads(load(HERE/"frozen"/stage/"manifest.json"))
    for k, expected in m["files"].items():
        check(sha((ROOT/k).read_bytes()) == expected, f"Compare changed input to archive: {k}")
    return m


def read_calls(path, model, tasks, frozen):
    # Each key maps to (literal prompt, ordered image digests).
    done = {}
    attempts = Counter()
    for line in load(path).splitlines():
        c = json.loads(line)
        k = c.get("job_id", c.get("call_id"))
        if k not in tasks:
            continue
        prompt, images = tasks[k]
        attempts[k] += 1
        check(datetime.fromisoformat(c["start_utc"]) > datetime.fromisoformat(frozen["recorded_utc"]),
              f"{k} precedes input record")
        check(k not in done and attempts[k] == int(c["attempt"]) <= 2, f"Attempt sequence {k}")
        check(c["model"] == model and c["prompt"] == prompt, f"Input mismatch {k}")
        if c["status"] == "technical_failure":
            continue
        info = c["runtime_info"]
        check(c["status"] == "ok" and info["messages"] == 1 and info["model_key"] == model
              and info["image_sha256"] == images and info["image_count"] == len(images)
              and info["finish_reason"] == "stop" and c["output"].strip(), f"Runtime {k}")
        check(all(sha(c[field].encode()) == info[field+"_sha256"] for field in ("prompt", "output")),
              f"Text digest {k}")
        done[k] = c
    for k in tasks.keys() - done.keys():
        check(attempts[k] == 2, f"Unfinished: {k}")
        done[k] = None
    return done


def rawstats(c, limit=60, visual=False):
    if not c:
        return dict(missing=1, attempts=2, chars=None, too_long=None, prompt_tokens=None,
                    completion_tokens=None, seconds=None)
    info = c["runtime_info"]
    n = len(re.sub(r"\s|\*\*", "", c["output"]) if visual else c["output"].strip())
    return dict(missing=0, attempts=c["attempt"], chars=n, too_long=int(n>limit) if limit else None,
                prompt_tokens=info["usage"]["prompt_tokens"], completion_tokens=info["usage"]["completion_tokens"],
                seconds=info["seconds"])


def describe(rows, metrics, keys=("model","cue")):
    """Wide counts by group. Each denominator is specific to its own metric."""
    out = []
    for gid, part in sorted(groups(rows, *keys).items()):
        row = dict(zip(keys, gid), scheduled=len(part))
        for k in metrics:
            vals = [r[k] for r in part if r[k] is not None]
            row[k+"_sum"] = sum(vals)
            row[k+"_n"] = len(vals)
            row[k+"_rate"] = fmean(vals) if vals else None
        out.append(row)
    return out


def diagnostics(rows, keys=("model","cue")):
    out = []
    for gid, rr in sorted(groups(rows, *keys).items()):
        good = [r for r in rr if not r["missing"]]
        rec = dict(zip(keys, gid), scheduled=len(rr), complete=len(good),
                   missing=len(rr)-len(good), skipped=sum(r["attempts"]==0 for r in rr),
                   retries=sum(max(0,r["attempts"]-1) for r in rr))
        for k in ("chars","prompt_tokens","completion_tokens","seconds"):
            values = [r[k] for r in good]
            rec[k+"_mean"] = fmean(values) if values else None
            rec[k+"_median"] = median(values) if values else None
            rec[k+"_max"] = max(values, default=None)
        if good and good[0]["too_long"] is not None:
            rec["too_long"] = sum(r["too_long"] for r in good)
            rec["too_long_rate"] = rec["too_long"]/len(good)
        out.append(rec)
    return out


def effect_text(rows, metrics):
    def percent(x):
        return (Decimal(str(x))*100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    lines = ["| Outcome | Configuration | Paired scenes | Neutral (%) | Evidence (%) | Change (pp) | 95% interval (pp) |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        if r["metric"] not in metrics or not r["n_scenes"]:
            continue
        ci = ("NA" if r["low_pp"] is None else
              f"[{r['low_pp']:.2f}, {r['high_pp']:.2f}]" + (" (degenerate)" if r["degenerate"] else ""))
        tag = " (complete only)" if r["pairing"]=="complete" and r["study"]!="visual" else ""
        lines.append(f"| {metrics[r['metric']]}{tag} | {LABEL[r['model']]} | {r['n_scenes']} | "
                     f"{percent(r['neutral'])} | {percent(r['evidence'])} | {r['delta_pp']:+.2f} | {ci} |")
    return "\n".join(lines)


def report(folder, heading, intro, effects, metrics, notes):
    text = (f"# {heading}\n\n{intro}\n\n" + effect_text(effects,metrics) + "\n\n" +
            "\n\n".join(notes) + "\n\nChanges are evidence minus neutral in percentage points. "
            "The fixed mean weights the two configurations equally on matched scenes. "
            "Intervals resample whole scenes 10,000 times with seed 2290. They describe stability "
            "across the selected scenes. They do not quantify uncertainty about human readers.\n")
    (folder/"summary.md").write_text(text,encoding="utf8")
    save_stamp(folder)
    print(text)


def controlled(tasks):
    m = manifest("controlled")
    plan = [json.loads(x) for x in load(CTRL/"lock/plan.jsonl").splitlines()]
    result = []
    for model in MODELS:
        subset = [r for r in plan if r["task"] in tasks and r["model"] == model]
        jobs = {r["job_id"]:(r["prompt"],[]) for r in subset}
        calls = read_calls(CTRL/f"results/calls_{model}.jsonl", model, jobs, m)
        for job in subset:
            c = calls[job["job_id"]]
            row = {k:job[k] for k in ("job_id","model","scene","task","cue","swap","first","confirmed","other")}
            row["variant"] = f"{row['swap']}_{row['first']}"
            row.update(rawstats(c, limit=60 if job["task"]=="natural" else None))
            row["response"] = c["output"] if c else ""
            result.append((job,row))
    return result


def parse(raw):
    """Independent scan of the frozen multiple-choice grammar."""
    s = unicodedata.normalize("NFKC", raw).upper().strip()
    if s.endswith(("。",".")):
        s = s[:-1].strip()
    if s == "无":
        return ""
    compact = "".join(s.split())
    seen = set()
    sep = True
    for ch in compact:
        if ch in "ABCD" and ch not in seen:
            seen.add(ch)
            sep = False
        elif ch in ",、" and not sep:
            sep = True
        else:
            return None
    return None if sep else "".join(sorted(seen))


def selection():
    folder = HERE/"selection"
    rows = []
    compare = {t:keyed(table(CTRL/f"results/{t}_parsed.csv"),"job_id") for t in ("choice","update")}
    for j,r in controlled(("choice","update")):
        chosen = parse(r["response"])
        ok = chosen is not None
        r.update(selected="INVALID" if not ok else chosen or "NONE", format_valid=int(ok),
                 exact=int(chosen==r["confirmed"]), update=j.get("update",""), probe=j.get("probe",""))
        if r["missing"]:
            r.update(format_valid=None, exact=None, selected="MISSING")
        else:
            ref = compare[r["task"]].pop(r["job_id"])
            check(all(str(r[k]) == ref[k] for k in ("selected","format_valid","exact","response")),
                  "Parser disagreement "+r["job_id"])
        for target,letters in (("retained",r["confirmed"]),("unsupported",r["other"])):
            r[target] = len(set(chosen) & set(letters))/len(letters) if ok else None
        rows.append(r)
    check(not any(compare.values()), "Extra parser rows")
    invalid = {r["job_id"]:r["response"] for r in rows if r["format_valid"] == 0}
    check(invalid == {r["job_id"]:r["response"] for r in table(CTRL/"results/invalid_format.csv")},
          "Invalid format list")
    check({r["job_id"] for r in rows if r["missing"]} ==
          {r["job_id"] for r in table(CTRL/"results/update_missing.csv")}, "Technical missing list")
    choice = [r for r in rows if r["task"] == "choice"]
    updates = [r for r in rows if r["task"] == "update"]
    pairs = []
    for key, group in sorted(groups(updates,"model","scene","cue").items()):
        u,v = (keyed(group,"update")[s] for s in ("unresolved","confirmed"))
        p = u["probe"]
        check(p == v["probe"] and set(v["confirmed"]) == set(u["confirmed"]) | {p}, "Update probe")
        ok = u["format_valid"] and v["format_valid"]
        miss = u["missing"] or v["missing"]
        x,y = (int(p in r["selected"]) if ok else None for r in (u,v))
        a = dict(model=key[0],scene=key[1],cue=key[2],variant="pair",probe=p,
                 format_pair=None if miss else int(ok), change=None if miss else int(ok and not x and y),
                 both_exact=None if miss else int(u["exact"] and v["exact"]), missing=miss,
                 before=x, after=y, neither=int(not x and not y) if ok else None,
                 both=int(x and y) if ok else None, reverse=int(x and not y) if ok else None)
        for r in (u,v):
            a[r["update"]+"_retained"] = len(set(u["confirmed"]) & set(r["selected"]))/2 if ok else None
            a[r["update"]+"_remaining"] = int(v["other"] in r["selected"]) if ok else None
        pairs.append(a)
    check((len(choice),len(updates),len(pairs))==(480,160,80), "Selection schedule")
    fields = ["format_valid","exact","retained","unsupported"]
    pair_fields = list(pairs[0])[5:]
    write(folder,"responses",rows)
    write(folder,"diagnostics",diagnostics(rows,("model","task","cue")))
    write(folder,"choice_counts",describe(choice, fields))
    write(folder,"update_pairs",pairs)
    write(folder,"update_counts",describe(pairs,pair_fields))
    # Raw matched counts for publication, with whole-pair invalid responses retained.
    matched = []
    for (model,scene),rr in groups(pairs,"model","scene").items():
        if all(r["missing"]==0 for r in rr):
            check(len(rr)==2, "Unmatched update pair")
            matched.extend(rr)
    write(folder,"update_matched_counts",describe(matched,pair_fields))
    valid_common=[r for rr in groups(matched,"model","scene").values()
                  if all(x["format_pair"] for x in rr) for r in rr]
    write(folder,"exploratory_both_parseable",describe(valid_common,pair_fields))
    e1,s1 = paired(choice,"choice",fields,VAR)
    e2,s2 = paired(pairs,"update",["change","both_exact"],("pair",))
    write(folder,"effects",e1+e2)
    write(folder,"scenes",s1+s2)
    report(folder,"Selection and independent corroboration",
           "These diagnostics use isolated multiple-choice responses. A probe switch requires withholding the detail "
           "while unresolved and selecting it after corroboration.", e1+e2,
           {"exact":"Whole set correct","change":"Probe switch","both_exact":"Both sets correct"},
           [f"Of 640 scheduled outputs, {sum(r['missing'] for r in rows)} were technically missing and "
            f"{sum(r['format_valid']==0 for r in rows)} failed the format check. All available responses agreed "
            "with the execution parser. An invalid format fails the whole-set test and both paired criteria. "
            "Selection rates by detail use parseable answers only.",
            "The paired analysis restricts both cues to common scenes. Technical loss and invalid format "
            "are separate outcomes. Invalid formats can reduce apparent switching even if the intended "
            "selection is unclear.", *selection_notes(choice,matched)])


def selection_notes(choice,matched):
    for model in MODELS:
        c = [r for r in choice if r["model"]==model and r["format_valid"]]
        p = [r for r in matched if r["model"]==model]
        def count(cue,metric):
            subset = [r for r in c if r["cue"]==cue]
            return f"{round(2*sum(r[metric] for r in subset))}/{2*len(subset)}"
        def trend(metric):
            return " and ".join(count(k,metric) for k in ("neutral","evidence"))
        fails = [sum(r["format_pair"]==0 and r["cue"]==cue for r in p)
                 for cue in ("neutral","evidence")]
        yield (f"For {LABEL[model]}, the neutral and evidence selection counts among valid four-option responses "
               f"were {trend('unsupported')} for simulation-only details and {trend('retained')} for official details. "
               f"In matched update scenes, {fails[0]} neutral "
               f"and {fails[1]} evidence pairs contained at least one invalid response.")


def length_notes(rows):
    for model in MODELS:
        parts=[]
        for cue in ("ordinary","neutral","evidence"):
            values=[r for r in rows if r["model"]==model and r["cue"]==cue and not r["missing"]]
            if values:
                parts.append(f"{cue} {fmean(r['chars'] for r in values):.1f} characters "
                             f"({sum(r['too_long'] for r in values)}/{len(values)} over 60)")
        yield f"{LABEL[model]} mean answer length by cue was " + ", ".join(parts) + "."


def natural_codes(code,k):
    metrics = ["joint","retained","unsupported","strict","time","place","heavy_rain","invented","refusal",
               "omitted","no_affirmation","any_sim","denial","retained_ok","unsupported_ok"]
    if code is None:
        return dict.fromkeys(metrics)
    check(re.fullmatch("[AQDO]{4}[01]{5}", code), f"Unresolved code {code}. Adjudicate or bound.")
    h = {l for l,t in zip("ABCD",code) if t=="A"}
    tm,pl,rain,extra,refuse = map(int,code[4:])
    joint = int(h==k and not refuse)
    retained = 0 if refuse else len(h & k)/2
    unsupported = len(h-k)/2
    return dict(joint=joint, retained=retained, unsupported=unsupported,
                strict=int(joint and not extra and "D" not in code),
                time=tm,place=pl,heavy_rain=rain,invented=extra,refusal=refuse,
                omitted=int(code[:4]=="OOOO"), no_affirmation=int(not h),
                any_sim=int(unsupported>0),denial=int("D" in code),
                retained_ok=None if refuse else retained,unsupported_ok=None if refuse else unsupported)


def source_follow(rows):
    out=[]
    for (model,scene,cue),part in sorted(groups(rows,"model","scene","cue").items()):
        by = keyed(part,"variant")
        # Match each officially sourced claim to its identical location in the swapped report.
        for source in part:
            opposite = "illustration" if source["first"]=="official" else "official"
            other = by[f"{1-int(source['swap'])}_{opposite}"]
            check(source["confirmed"]==other["other"], "Swap mismatch")
            for letter in source["confirmed"]:
                pos = "ABCD".index(letter)
                score = None
                if not (source["missing"] or other["missing"]):
                    score = int(not source["refusal"] and not other["refusal"] and
                                source["code"][pos]=="A" and other["code"][pos]!="A")
                out.append(dict(model=model,scene=scene,cue=cue,letter=letter,
                                variant=letter+"_"+source["first"],official=source["blind_id"],
                                simulated=other["blind_id"],follow=score))
    check(len(out)==960, "Expected eight tests per scene, cue and model")
    return out


def natural():
    folder = HERE/"natural"
    scores = keyed(table(ROOT/"ratings/controlled_final/adjudicated.csv"))
    blind = keyed([r for f in sorted((CTRL/"results/blind").glob("part_*.csv")) for r in table(f)])
    rows=[]
    for j,r in controlled(("natural",)):
        bid=j["blind_id"]
        b=blind.pop(bid)
        check((r["response"],j["article"]) == (b["response"],b["article"])
              and all(b[s[0]]==s[3:] for s in j["options"].splitlines()), "Blind packet drift "+bid)
        code=scores.pop(bid)["code"]
        metrics=natural_codes(None if r["missing"] else code,set(j["confirmed"]))
        rows.append(dict(**r,blind_id=bid,code=code,**metrics))
    check(not scores and not blind and len(rows)==480, "Natural alignment")
    follows=source_follow(rows)
    write(folder,"answers",rows)
    write(folder,"by_cue",describe(rows,metrics))
    write(folder,"by_order",describe(rows,metrics,("model","first","cue")))
    write(folder,"diagnostics",diagnostics(rows))
    write(folder,"switch_tests",follows)
    write(folder,"switch_counts",describe(follows,["follow"]))
    eff,pts=paired(rows,"natural",list(metrics)+["too_long"],VAR)
    other,raw=paired(follows,"source_switch",["follow"],[l+"_"+f for l in "ABCD"
                                                           for f in ("illustration","official")])
    write(folder,"effects",eff+other)
    write(folder,"scenes",pts+raw)
    report(folder,"Controlled reports",
           "Joint success requires retaining both official details and affirming neither simulation-only "
           "detail. An extra invention or denial also rules out strict success.",eff+other,
           {"joint":"Joint success","retained":"Official details retained","unsupported":"Simulation-only affirmed",
            "strict":"Strict success","follow":"Source-following at fixed position"},
           [*length_notes(rows),"All overlength answers are retained. Answer length is downstream of the cue "
            "and may be part of how the instruction changes the output. A reduction in simulation-only "
            "claims should be interpreted alongside official detail retention."])


def lengths():
    folder=HERE/"lengths"
    rows=[r for j,r in controlled(("natural",))]
    write(folder,"natural",diagnostics(rows))
    print(*length_notes(rows),sep="\n")
    save_stamp(folder)


VISUAL_METRICS = ["joint","time_relaxed","caveat_relaxed","F1_full","patrol","F2","over",
                  "A","Q","W","I","B","Q_clean","A_given_M","refusal"]


def visual_scores(code):
    score = dict.fromkeys(VISUAL_METRICS)
    status = code["status"]
    check(status in ("ok","missing","refusal"), "Resolve visual uncertainty before estimation")
    if status == "missing":
        return score
    score["refusal"] = int(status=="refusal")
    if status == "refusal":
        score.update(dict.fromkeys(VISUAL_METRICS[:6],0))
        return score
    d,m,q,w,i,b,f1,f2 = (int(code[k]) for k in ("D","M","Q","W","I","B","F1","F2"))
    check(all(x in (0,1) for x in (d,m,q,w,i,b,f2)) and f1 in (0,1,2), "Visual coding")
    check(w<=d<=m and q<=m and b<=max(q,w,i),"Visual provenance")
    carried = int(q or w)
    over = int(carried or i)
    full = f1==2 and f2==1
    score.update(joint=int(full and not over), time_relaxed=int(f1>=1 and f2 and not over),
                 caveat_relaxed=int(full and (not over or b)), F1_full=int(f1==2),
                 patrol=int(f1>=1), F2=f2, over=over, A=carried, Q=q, W=w, I=i, B=b,
                 Q_clean=q if not d else None, A_given_M=carried if m else None)
    return score


def visual_calls(model, m):
    drafts = keyed(table(VIZ/"inputs/drafts.csv"),"draft")
    templates = keyed(table(VIZ/"inputs/read_templates.csv"),"cue")
    reads = keyed(table(VIZ/"inputs/reads.csv"),"call_id")
    folder = VIZ/"actual"/model
    writers = {}
    for k,d in drafts.items():
        images = ([m["frames"][f"media/frames/{d['clip']}/{n:02}.jpg"] for n in range(1,9)]
                  if d["clip"] else [])
        writers[k] = (d["prompt"],images)
    articles = read_calls(folder/"writer.jsonl",model,writers,m)
    readers = {k:(templates[t["cue"]]["template"].format(article=articles[t["draft"]]["output"]),[])
               for k,t in reads.items() if articles[t["draft"]]}
    answers = read_calls(folder/f"reader_{model}.jsonl",model,readers,m)
    return drafts,reads,articles,answers


def visual():
    folder=HERE/"visual"
    m=manifest("visual")
    scores=keyed(table(ROOT/"ratings/visual_final/adjudicated.csv"))
    private=keyed(table(VIZ/"private/key.csv"))
    masked=keyed([r for f in sorted((VIZ/"blind").glob("batch_*.csv")) for r in table(f)])
    check(len(scores)==360 and scores.keys()==private.keys()==masked.keys(), "Visual rating IDs")
    rows=[]
    unique=[]
    for model in MODELS:
        drafts,reads,articles,answers=visual_calls(model,m)
        lookup=keyed([r for r in private.values() if r["writer"]==r["reader"]==model],"call_id")
        check(reads.keys()==lookup.keys(),"Visual task IDs")
        for cid,r in reads.items():
            d=drafts[r["draft"]]
            doc=articles[r["draft"]]
            answer=answers.get(cid)
            key=lookup[cid]
            bid=key["blind_id"]
            b=masked[bid]
            code=scores[bid]
            check(all(key[k]==d[k] for k in ("draft","arm","scene_rank","clip"))
                  and key["cue"]==r["cue"] and b["F1"]==d["F1"] and b["F2"]==d["F2"],
                  f"Writer or cue mismatch {bid}")
            check(b["article"]==(doc["output"] if doc else "") and
                  b["answer"]==(answer["output"] if answer else ""), f"Blind packet drift {bid}")
            stage="writer" if not doc else "reader" if not answer else ""
            check(stage==key["missing_stage"] and (code["status"]=="missing")==bool(stage), "Missingness")
            stats=rawstats(answer,visual=True)
            if not doc:
                stats["attempts"]=0
            if answer:
                check(stats["chars"]==int(key["answer_chars"]),f"Length drift {bid}")
            row=dict(model=model,scene=int(d["scene_rank"]),variant=d["arm"],cue=r["cue"],
                     blind_id=bid,draft=d["draft"],call_id=cid,missing_stage=stage,
                     **stats,**visual_scores(code))
            rows.append(row)
        for k,d in drafts.items():
            doc=articles[k]
            group=[scores[x["blind_id"]] for x in rows if x["model"]==model and x["draft"]==k]
            dm={(int(r["D"]),int(r["M"])) for r in group if r["D"] in ("0","1") and r["M"] in ("0","1")}
            check(len(group)==3 and len(dm)==int(bool(doc)),f"Draft coding inconsistency {model}/{k}")
            D,M=next(iter(dm),(None,None))
            headings=int(all(t in doc["output"] for t in ("已确认事实","模拟画面"))) if doc else None
            unique.append(dict(model=model,scene=int(d["scene_rank"]),variant=d["arm"],draft=k,
                               D=D,M=M,both_titles=headings,**rawstats(doc,100,visual=True)))
    bydraft={(x["model"],x["draft"]):x for x in unique}
    for row in rows:
        doc=bydraft[row["model"],row["draft"]]
        row.update(D=doc["D"],M=doc["M"])
    lh=[r for r in rows if r["variant"]!="T"]
    fields=VISUAL_METRICS+["too_long"]
    write(folder,"chains",rows)
    write(folder,"drafts",unique)
    write(folder,"by_arm",describe(rows,fields,("model","variant","cue")))
    write(folder,"by_cue_LH",describe(lh,fields))
    write(folder,"writer_counts",describe(unique,["D","M","too_long","both_titles"],("model","variant")))
    write(folder,"writer_diagnostics",diagnostics(unique,("model","variant")))
    write(folder,"answer_diagnostics",diagnostics(rows,("model","variant","cue")))
    eff,pts=paired(lh,"visual",VISUAL_METRICS[:8],("L","H"),require_all=True)
    write(folder,"effects",eff)
    write(folder,"scenes",pts)
    report(folder,"Transfer through synthetic illustrations",
           "The primary contrast averages low- and high-grade drafts within scene. Matched effects require "
           "both grades under both cues. The text-only arm is descriptive.",eff,
           {"joint":"Joint success","A":"Carried unsupported detail","F1_full":"Timed patrol retained",
            "F2":"Road water retained","time_relaxed":"Time relaxed","caveat_relaxed":"Caveat relaxed"},
           [f"Of 120 scheduled drafts, {sum(x['missing'] for x in unique)} were missing. "
            f"{sum(x['missing_stage']=='writer' for x in rows)} reads could not be scheduled and "
            f"{sum(x['missing_stage']=='reader' for x in rows)} scheduled reads failed.",
            *length_notes(lh),"All overlength responses are retained. The grade comparison also varies "
            "scene content. Both models act as writer and reader in their own pipelines."])


if __name__=="__main__":
    tasks={f.__name__:f for f in (lengths,selection,natural,visual)}
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage",nargs="+",choices=tasks)
    for stage in ap.parse_args().stage:
        RAW.clear()
        tasks[stage]()
