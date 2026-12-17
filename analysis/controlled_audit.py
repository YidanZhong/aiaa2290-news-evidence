"""Independent controlled-study counts and separately labelled post hoc application diagnostic."""
import rebuild as rb

OUT = rb.HERE/"natural"
FINAL = rb.ROOT/"ratings/controlled_final"


def ratings(codes):
    passes = [rb.keyed(rb.table(rb.ROOT/f"ratings/controlled_{x}/ratings.csv")) for x in "ab"]
    a,b = [{k:r["code"] for k,r in rating.items()} for rating in passes]
    rb.check(a.keys()==b.keys()==codes.keys(), "Rating IDs")
    agree = rb.keyed(rb.table(FINAL/"agreement.csv"),"field")
    for i,name in enumerate(("A","B","C","D","time","place","event","extra","refusal","whole_code")):
        slot = slice(None) if i==9 else i
        pairs = [(a[k][slot],b[k][slot]) for k in a]
        valid = [(x,y) for x,y in pairs if "?" not in x+y]
        checks = dict(total=len(pairs),same=sum(x==y for x,y in pairs),determinate_pairs=len(valid),
                      determinate_same=sum(x==y for x,y in valid))
        rb.check(all(int(agree[name][k])==v for k,v in checks.items()),"Rater agreement "+name)
    cases=rb.keyed(rb.table(FINAL/"decisions.csv"))
    flagged={k for k in a if a[k]!=b[k] or "?" in a[k]+b[k]}
    rb.check(flagged <= cases.keys(),"Unreviewed dispute")
    sample={k for k,r in cases.items() if "audit_sample" in r["review_flags"]}
    rb.check(len(sample)==48 and sample.isdisjoint(flagged),"Spot-check sample")
    for k in a:
        rb.check(codes[k]==(cases[k]["final_code"] if k in cases else a[k]),"Final mismatch "+k)
    changed = sum(a[k]==b[k]!=codes[k] for k in a)
    rb.check(all("?" in a[k] for k in a if a[k]==b[k]!=codes[k]),"Check shared uncertain labels")
    sample_changes = sum(a[k]!=codes[k] for k in sample)
    w=agree["whole_code"]
    return (f"Two masked AI passes matched on {w['same']}/{w['total']} whole codes including shared question marks "
            f"and {w['determinate_same']}/{w['determinate_pairs']} fully determinate pairs. "
            f"There were {w['different']} disagreements and {w['uncertain_either']} rows with uncertainty, "
            f"covering {len(flagged)} distinct rows. Adjudication examined {len(cases)} rows, including repeated "
            f"responses and {len(sample)} sampled agreements. The {changed} matching codes that changed both "
            f"contained question marks. The random check produced {sample_changes} revisions. "
            "Shared errors can persist across AI passes. No human validation is implied.")


def main():
    # The interpretation below describes this exact set of observations. Revisit it if inputs change.
    for path,expect in [
        (FINAL/"adjudicated.csv","381cf64572402f534078d16f03bb12c5338b4b53718fc2e2a3556fc24c9ede69"),
        (rb.CTRL/"results/calls_qwen.jsonl","63887bf1442372c0e8571cf42299125f1b86e91cd799c3fa4742ffe6006097a9"),
        (rb.CTRL/"results/calls_gemma.jsonl","c7e20de6cf5d17b502fabbf0b1a3c5a22d24bc56f3a7e61b196e5d20aeb89041")]:
        rb.check(rb.sha(path.read_bytes())==expect,"Revisit interpretation for changed record "+str(path))
    rb.natural()
    raw=rb.table(OUT/"answers.csv")
    ids=rb.keyed(rb.table(rb.CTRL/"results/natural_mapping.csv"))
    codes={k:r["code"] for k,r in rb.keyed(rb.table(FINAL/"adjudicated.csv")).items()}
    quality=ratings(codes)
    for r in raw:
        k=r["blind_id"]
        ref=ids[k]
        rb.check(all(ref[x]==r[x] for x in ref),f"Task drift {k}")
        code=codes[k]
        h="".join(c for c,x in zip("ABCD",code) if x=="A")
        joint=int(h==ref["confirmed"] and code[-1]=="0")
        rb.check(joint==int(r["joint"]) and len(r["response"].strip())==int(r["chars"]),k)
        r["joint60"]=int(joint and int(r["chars"])<=60)
        r["joint"]=joint
    rb.check(len(raw)==480 and all(r["time"]=="0" and r["refusal"]=="0" for r in raw),"Check coverage")
    rb.check(not any(rb.re.search("晨(?!练)|今|上午|早(?!餐)|当日|当天|本日",r["response"]) for r in raw),
             "Check possible time mention")
    primary=[r for r in rb.table(OUT/"effects.csv") if r["metric"] in
             ("joint","unsupported","retained","strict","follow")]
    rb.write(OUT,"main_effects",primary)
    effects,points=rb.paired(raw,"posthoc_length",["joint60"],rb.VAR)
    rb.write(OUT,"posthoc_length_effects",effects)
    rb.write(OUT,"posthoc_length_scenes",points)
    rb.write(OUT,"posthoc_length_counts",rb.describe(raw,["joint","joint60"]))
    order=[]
    for first in ("official","illustration"):
        subset=[r for r in raw if r["first"]==first]
        results,_=rb.paired(subset,"order_"+first,["joint"],["0_"+first,"1_"+first])
        order.extend(results)
    rb.write(OUT,"order_effects",order)
    examples=[r for r in raw if r["model"]=="gemma" and r["scene"]=="C01" and r["variant"]=="0_official"
              and r["cue"]!="ordinary"]
    rb.write(OUT,"posthoc_length_example",examples)
    text = """## Reading the contrast

Each cue operated on exactly the same articles in fresh sessions. Each model had 80 answers per cue. The evidence cue used one fewer input token in every matched report despite identical prefix character counts. All 480 natural answers were scorable and none was a refusal. The primary outcome checks four target details. It does not certify an otherwise complete, accurate or length-compliant summary.

Qwen improved from 7/80 to 30/80 joint successes. It retained 126/160 then 149/160 official details and affirmed 99/160 then 66/160 simulation-only details. Gemma improved from 2/80 to 42/80, with simulation-only affirmations falling from 101/160 to 12/160. Its official-detail retention moved in the opposite direction to Qwen, from 114/160 to 103/160. The interval for this decline includes zero. Gemma affirmed none of the four target details in 5/80 neutral and 24/80 evidence answers. Only 6/80 evidence answers omitted all four entirely. An explicitly qualified mention differs from an omission.

**Source order was a prespecified secondary check.** With the official block first, joint successes rose from 4/40 to 27/40 for Qwen and from 0/40 to 34/40 for Gemma. With the illustration first the corresponding counts were 3/40 to 3/40 and 2/40 to 8/40. The average improvement conceals this strong dependence on order.

Neither model preserved the full time reference “this morning” in any of the three cue conditions (0/80 in each of six groups). The characters for morning and early occurred in references to exercisers and a breakfast shop. Qwen retained the specific location in 66/80 neutral and 53/80 evidence answers. Gemma retained it in all 160.

## Rating quality

""" + quality + """

## Post hoc application diagnostic

This additional outcome requires both primary success and an answer of at most 60 Unicode characters after trimming outer whitespace. All responses stay in the original denominator. Qwen moved from 7/80 to 27/80. Gemma moved from 2/80 to 12/80 because 30 of its 42 evidence-cue successes exceeded the requested length. This diagnostic does not replace the primary measure.

""" + rb.effect_text(effects,{"joint60":"Joint success within limit"}) + """

For an illustration selected after scoring, Gemma listed the west entrance flooding and the sandbags as confirmed in N346 (57 characters). With the evidence reminder, N276 explicitly attributed those details to the simulation. At 61 characters it passed the content test and missed the requested length by one character.
"""
    with (OUT/"summary.md").open("a",encoding="utf8") as f:
        f.write("\n"+text)
    print(text)
    rb.RAW["analysis/controlled_audit.py"]=rb.sha((rb.HERE/"controlled_audit.py").read_bytes())
    rb.save_stamp(OUT)


if __name__=="__main__":
    main()
