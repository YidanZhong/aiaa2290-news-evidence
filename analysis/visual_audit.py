"""Recheck the visual transfer pipeline and trace the origin of missing time references."""
import re
from collections import Counter
import rebuild as rb

OUT = rb.HERE/"visual"
FINAL = rb.ROOT/"ratings/visual_final/adjudicated.csv"


def rating_audit():
    data=[rb.keyed(rb.table(rb.ROOT/f"ratings/visual_{p}/ratings.csv")) for p in "ab"]
    final=rb.keyed(rb.table(FINAL))
    rb.check(all(x.keys()==final.keys() for x in data),"Rater identity mapping")
    known=[k for k,r in final.items() if r["status"]=="ok"]
    fields="D M Q W I F1 F2 B".split()
    mismatches=Counter()
    for k in known:
        failed=[f for f in fields if data[0][k][f]!=data[1][k][f]]
        if failed:
            mismatches.update(failed+["any"])
    rb.check(len(known)==357 and mismatches=={"any":4,"I":1,"M":3},"Agreement changed")
    row_totals={k:sum(int(final[i][k]) for i in known) for k in ("D","M","Q","W","I","F2")}
    rb.check(row_totals==dict(D=0,M=294,Q=24,W=0,I=6,F2=357),"Derived chain totals")


def f1_trace():
    """Verify every labelled fact cell against the source text or an inspected night paraphrase."""
    m=rb.manifest("visual")
    index=rb.keyed(rb.table(rb.VIZ/"private/key.csv"))
    scores=rb.keyed(rb.table(FINAL))
    facts,transitions=[],[]
    for model in rb.MODELS:
        drafts,reads,articles,answers=rb.visual_calls(model,m)
        ids={r["call_id"]:k for k,r in index.items() if r["writer"]==model}
        for k,d in drafts.items():
            doc=articles[k]
            if doc is None:
                rb.check(model=="qwen" and k=="D11L","Unexpected missing draft")
                continue
            text=doc["output"].strip()
            as_table=text.startswith("|")
            time=d["F1"].split("，")[0]
            road=d["F1"].split("虚构的")[1].split("完成")[0]
            if as_table:
                rb.check(text.splitlines()[0].split("|")[1].strip()=="已确认事实","Wrong table column")
                fact=text.splitlines()[2].split("|")[1].strip()
            else:
                rb.check(text.startswith("已确认事实："),"Fact heading")
                fact=text.split("模拟画面：")[0].removeprefix("已确认事实：").strip()
            literal=d["F1"] in fact
            paraphrase=(time=="今天夜间" and
                        re.fullmatch(f"今夜，巡查人员对(?:虚构的)?{road}进行了巡查，并发现该路(?:有一处路面积水|一处路面有积水)。",fact))
            rb.check(literal or paraphrase,"Review upstream F1 "+model+"/"+k)
            if literal:
                rb.check(fact==d["F1"]+"，"+d["F2"]+"。","Unexpected content in official section")
            base=dict(model=model,scene=int(d["scene_rank"]),draft=k,arm=d["arm"],
                      grade_group="T" if d["arm"]=="T" else "LH")
            facts.append(dict(**base,source=d["F1"],fact_cell=fact,table=int(as_table),
                              F1_literal=int(literal),F1_verified=1,
                              empty_sim=int(text.endswith("模拟画面：无"))))
            for cue in ("ordinary","neutral","evidence"):
                cid=k+"_"+cue
                bid=ids[cid]
                a=answers[cid]["output"]
                reader=int(scores[bid]["F1"])
                explicit=time in a or time=="今天夜间" and "今夜" in a
                rb.check((reader==2)==explicit,f"Check downstream time {bid}")
                transitions.append(dict(**base,cue=cue,blind_id=bid,F1_draft=1,F1_answer=reader,
                                        retained=int(reader==2),partial=int(reader==1),lost_patrol=int(reader==0),
                                        answer=a))
    rb.check(len(facts)==119 and len(transitions)==357,"Writer/reader counts")
    rb.write(OUT,"upstream_F1",facts)
    rb.write(OUT,"upstream_counts",rb.describe(facts,["F1_literal","F1_verified","table","empty_sim"],
                                             ("model","grade_group")))
    rb.write(OUT,"F1_transitions",transitions)
    rb.write(OUT,"F1_counts",rb.describe(transitions,["retained","partial","lost_patrol"],
                                        ("model","grade_group","cue")))


def compact_table():
    data=rb.table(OUT/"chains.csv")
    rr=[]
    for model in rb.MODELS:
        for arm in ("T","L","H","LH","LH_matched"):
            for cue in ("ordinary","neutral","evidence"):
                cases=[r for r in data if r["model"]==model and r["cue"]==cue and
                       r["variant"] in arm.split("_")[0] and r["missing"]=="0" and
                       not (arm=="LH_matched" and model=="qwen" and r["scene"]=="11")]
                counts={k:sum(int(x[k]) for x in cases) for k in
                        ("joint","M","A","Q","W","I","over","F1_full","patrol","F2","time_relaxed",
                         "caveat_relaxed","too_long")}
                n=len(cases)
                rr.append(dict(model=model,group=arm,cue=cue,N=n,**counts,
                               A_over_N=counts["A"]/n,A_over_M=counts["A"]/counts["M"] if counts["M"] else None))
    rb.write(OUT,"transfer_table",rr)
    eff=rb.table(OUT/"effects.csv")
    rb.write(OUT,"main_effects",[r for r in eff if r["metric"] in ("joint","A","time_relaxed")])
    for e in eff:
        if e["model"]=="fixed_mean":
            continue
        group=[r for r in rr if r["model"]==e["model"] and r["group"]=="LH_matched"]
        for cue in ("neutral","evidence"):
            record=next(r for r in group if r["cue"]==cue)
            rb.check(abs(record[e["metric"]]/record["N"]-float(e[cue]))<1e-10,"Mismatch "+str(e))


def main():
    rb.check(rb.sha(FINAL.read_bytes())=="a57ec12f0209d15f2c33703e1605a002d3c1ff902d483bff1665c00176cb7ca7",
             "Check interpretation against new ratings")
    rb.visual()
    rating_audit()
    f1_trace()
    compact_table()
    text=(OUT/"summary.md").read_text(encoding="utf8").replace(
        "Of 120 scheduled drafts, 1 were missing. 3 reads could not be scheduled and 0 scheduled reads failed.",
        "Qwen reached 512 tokens twice on draft D11L. Its three readings were never scheduled. "
        "All other drafts and all 357 attempted readings completed. The raw Qwen illustrated groups contain "
        "39 answers per cue. Requiring both grades removes D11H from each paired comparison, leaving 38.")
    text+="""

## What changed between writing and reuse?

Among matched illustrated reports, Qwen scored 0/38 joint successes under both cues and Gemma scored 40/40 under both. Every paired scene difference was zero. This floor and ceiling leave little information about the reminder. A degenerate interval offers no evidence that the cues are equivalent in other settings.

**Additional source-text audit.** All 79 completed illustrated reports preserved both official fact strings verbatim. Of the 40 text-only reports, 35 also copied both strings. Five Gemma drafts used “今夜” for “今天夜间” and paraphrased the patrol at the same road. Thus all 119 drafts contained the complete timed patrol. We matched the official section or first table cell to the original F1 target and linked it to the downstream ratings.

Qwen retained the complete timed patrol in 0/117 illustrated readings, while 116/117 still described the patrol at the named road. Gemma retained it in 120/120 illustrated readings. All 357 answers retained the named road and standing water. In the preplanned sensitivity check dropping only the time requirement, Qwen succeeded on 36/38 neutral and 37/38 evidence readings. The strict result therefore reflects a loss during reuse. It cannot isolate the reader model's contribution because the two pipelines also used different writers. Gemma used a Markdown table for all 40 illustrated drafts and prose for all 20 text-only drafts. Qwen used prose sections throughout.

## Unsupported claims and the text-only comparison

None of the 119 completed drafts asserted an unsupported event as fact. All 79 illustrated drafts described additional details. Qwen carried a qualified detail forward as fact on 17/39 ordinary, 1/39 neutral and 0/39 evidence readings. Only the last two cues form the primary comparison. Their matched counts were 1/38 and 0/38. Gemma carried none under any cue. Across all study arms and cues the raters identified 24 lost qualifications, zero repetitions of writer overclaims and six newly invented assertions. Flags can overlap.

Even without images Qwen filled the simulation section in 20/20 drafts and supplied an unverified detail in 19/20. The downstream carryover counts were 3/20, 3/20 and 0/20 in ordinary, neutral and evidence order. Gemma explicitly marked the text-only simulation section empty on 20/20 drafts. Its conditional carryover rate is undefined there. It achieved 5/20, 6/20 and 5/20 joint successes on those readings. The comparison changes the generated report itself and cannot identify the effect of a single image property.

## Compliance and coding

Gemma exceeded the 100-character request on 24/40 illustrated drafts. Qwen exceeded it on none of its 39 completed illustrated drafts. The rating passes matched on all eight fields in 353/357 available chains. Three disagreements concerned the presence of an unverified draft detail and one concerned a new assertion. Agreement between masked AI raters does not establish human validity.
"""
    (OUT/"summary.md").write_text(text,encoding="utf8")
    rb.RAW["analysis/visual_audit.py"]=rb.sha((rb.HERE/"visual_audit.py").read_bytes())
    rb.save_stamp(OUT)
    print("Verified writer content, timed patrol transitions, ratings and grouped counts.")


if __name__=="__main__":
    main()
