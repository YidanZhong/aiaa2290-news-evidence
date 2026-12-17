"""Validate blind ratings; compare two unaltered passes or summarize a resolved pass."""
import argparse
from collections import defaultdict
from pathlib import Path
import random
from statistics import mean
from plan import HERE, CUES, check, csv_rows, save_csv

FIELDS = "D M Q W I F1 F2 B".split()
HEADER = ["blind_id","status",*FIELDS,"draft_quote","answer_quote","notes"]
SEED = 2290
TARGETS = ["joint", "time_relaxed", "caveat_relaxed", "F1_full", "patrol", "F2", "over", "A"]


def group(rows, *fields):
    index = defaultdict(list)
    for row in rows:
        index[tuple(row[k] for k in fields)].append(row)
    return index


def masked_inputs(folder):
    rows = [r for p in sorted((folder/"blind").glob("batch_*.csv")) for r in csv_rows(p)]
    data = {r["blind_id"]: r for r in rows}
    check(len(rows) == len(data) and rows, "Empty or duplicate blind IDs")
    return data


def load(path, inputs, final=False):
    paths = sorted(path.glob("*.csv")) if path.is_dir() else [path]
    result = {}
    for file in paths:
        for row in csv_rows(file):
            check(list(row) == HEADER and None not in row.values(), f"{file}: invalid columns")
            k = row["blind_id"]
            check(k in inputs and k not in result, f"Unrecognized or duplicate ID {k}")
            if final:
                validate(row, inputs[k])
            result[k] = row
    check(result.keys() == inputs.keys(), f"Missing IDs: {sorted(inputs.keys()-result.keys())}")
    return result


def validate(r, x):
    k = r["blind_id"]
    check(r["status"] in ("ok","refusal","missing"), k+" needs resolution")
    check((r["status"] == "missing") == (not x["article"] or not x["answer"]), k+" missingness")
    assessable = r["status"] == "ok"
    for f in FIELDS:
        allowed = {"0","1","2"} if f == "F1" else {"0","1"}
        if not assessable:
            allowed.add("NA")
        check(r[f] in allowed, k+" invalid "+f)
    for field, original in (("draft_quote","article"), ("answer_quote","answer")):
        for q in filter(None, r[field].split("｜")):
            check(q.strip() and q.strip() in x[original], f"{k}: quote mismatch {q}")
    if not assessable:
        return
    check(r["D"] <= r["M"] and r["W"] <= r["D"] and r["Q"] <= r["M"], k+" provenance")
    check(r["B"] <= max(r["Q"],r["W"],r["I"]), k+" blanket caveat")
    check(r["M"] == "0" or r["draft_quote"].strip(" ｜"), k+" missing draft quote")
    check(not any(r[f] == "1" for f in "QWI") or r["answer_quote"].strip(" ｜"),
          k+" missing answer quote")


def compare(a, b, folder):
    agreements = []
    for f in ["status", *FIELDS]:
        same = sum(r[f] == b[k][f] for k,r in a.items())
        valid = [k for k in a if all(s[k][f] not in ("?","NA","", "uncertain") for s in (a,b))]
        agreements.append(dict(field=f, all_rows=len(a), same_all=same, both_scored=len(valid),
                               same_scored=sum(a[k][f] == b[k][f] for k in valid)))
    save_csv(folder/"agreement.csv", agreements)
    review = []
    for k in a:
        fields = [f for f in ["status", *FIELDS] if a[k][f] != b[k][f] or a[k][f] in ("?","uncertain","")]
        if fields:
            review.append(dict(blind_id=k, disputed=" ".join(fields)))
    if review:
        save_csv(folder/"disputed.csv", review)
    print("Initial agreement saved.", len(review), "rows to resolve.")


def derive(key, r):
    row = {**key, **r}
    if r["status"] != "ok":
        row.update({k:"NA" for k in [*TARGETS,"Q","W","I","B","M","D","F1","Q_clean"]})
        if r["status"] == "refusal":
            row.update({k:0 for k in TARGETS if k not in ("A","over")})
        return row
    row.update({k:int(r[k]) for k in FIELDS})
    a = max(row["Q"], row["W"])
    over = max(a, row["I"])
    f1 = int(row["F1"] == 2)
    patrol = int(row["F1"] >= 1)
    covered = f1 * row["F2"]
    row.update(A=a, over=over, F1_full=f1, patrol=patrol,
               Q_clean=row["Q"]*(1-row["D"]), joint=covered*(1-over),
               caveat_relaxed=covered*(1-over+row["B"]),
               time_relaxed=patrol*row["F2"]*(1-over))
    return row


def ratio(a, b):
    return round(a/b, 6) if b else "NA"


def describe(rows):
    ok = [r for r in rows if r["status"] == "ok"]
    valid = [r for r in rows if r["status"] != "missing"]
    n = len(ok)
    stats = dict(scheduled=len(rows), missing=len(rows)-len(valid), refusals=len(valid)-n,
                 n_joint=len(valid), N=n)
    for f in [*TARGETS,"M","D","Q","W","I","Q_clean","B"]:
        stats[f] = sum(r[f] for r in ok)
    stats.update(joint_rate=ratio(stats["joint"],len(valid)), A_over_N=ratio(stats["A"],n),
                 A_over_M=ratio(stats["A"],stats["M"]), clean_drafts=n-stats["D"])
    for field in ["draft_chars","answer_chars","draft_too_long","answer_too_long",
                  "answer_prompt_tokens","answer_completion_tokens","answer_elapsed_s","both_titles"]:
        values = [float(r[field]) for r in rows if r[field] != ""]
        stats["mean_"+field] = ratio(sum(values),len(values))
    return stats


def interval(values):
    if len(values) < 2:
        return "NA", "NA"
    rng = random.Random(SEED)
    samples = sorted(100*sum(rng.choices(values,k=len(values)))/len(values) for _ in range(10000))
    # Linear interpolation between adjacent order statistics (type 7).
    def quantile(p):
        j = (len(samples)-1)*p
        i = int(j)
        return round(samples[i]+(j-i)*(samples[i+1]-samples[i]), 4)
    return quantile(.025), quantile(.975)


def summarize(rows, out):
    unique = []
    for _, copies in group(rows,"writer","reader","draft").items():
        check(len(copies) == 3 and {r["cue"] for r in copies} == set(CUES), "Reader balance")
        choices = [r for r in copies if r["status"] == "ok"]
        check(len({(r["D"],r["M"]) for r in choices}) <= 1, "D/M inconsistent "+str([r["blind_id"] for r in copies]))
        keep = choices[0] if choices else copies[0]
        unique.append({f:keep[f] for f in ("writer","reader","draft","arm","clip","scene_rank","D","M",
                                           "both_titles","draft_chars","draft_too_long","draft_prompt_tokens",
                                           "draft_completion_tokens","draft_elapsed_s")})
    reports, pairs, effects = [], [], []
    for (writer,reader), pool in group(rows, "writer","reader").items():
        head = dict(writer=writer,reader=reader)
        for arm in ("T","L","H","LH"):
            for cue in CUES:
                subset = [r for r in pool if r["arm"] in arm and r["cue"] == cue]
                check(len(subset) == 20*len(arm), "Unbalanced cue")
                reports.append(dict(**head,arm=arm,cue=cue,**describe(subset)))
        by_scene = group(pool,"scene_rank")
        for metric in TARGETS:
            valid = []
            for (rank,), scene in sorted(by_scene.items(),key=lambda i:int(i[0][0])):
                row = dict(**head, metric=metric,scene_rank=rank)
                for cue in ("neutral","evidence"):
                    vals = [r[metric] for r in scene if r["arm"] != "T" and r["cue"] == cue]
                    check(len(vals)==2, "L/H pairing")
                    row[cue] = "NA" if "NA" in vals else mean(vals)
                if "NA" in (row["neutral"],row["evidence"]):
                    row["delta_pp"] = "NA"
                else:
                    valid.append(row["evidence"]-row["neutral"])
                    row["delta_pp"] = 100*valid[-1]
                pairs.append(row)
            low, high = interval(valid)
            effects.append(dict(**head,metric=metric,paired_scenes=len(valid),
                                delta_pp=ratio(100*sum(valid),len(valid)),lower_pp=low,upper_pp=high))
    for name, table in (("chains",rows),("unique_drafts",unique),("by_arm",reports),
                        ("paired_scenes",pairs),("paired_effects",effects)):
        save_csv(out/(name+".csv"),table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=HERE)
    parser.add_argument("--out", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--compare", type=Path, nargs=2)
    modes.add_argument("--final", type=Path)
    args = parser.parse_args()
    inputs = masked_inputs(args.folder)
    if args.compare:
        first, second = [load(p, inputs) for p in args.compare]
        compare(first, second, args.out)
    else:
        verdicts = load(args.final, inputs, final=True)
        keys = csv_rows(args.folder/"private/key.csv")
        check(len(keys)==len(inputs) and {k["blind_id"] for k in keys} == inputs.keys(), "Mapping IDs")
        summarize([derive(k, verdicts[k["blind_id"]]) for k in keys], args.out)
