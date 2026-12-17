"""Offline replay of the main matched comparisons from recorded outputs and judgments.

Requires Python 3.10+. This script never imports model software or opens a network
connection. It reads the package, prints results and writes nothing by default.
"""
import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import fmean
import unicodedata

ROOT = Path(__file__).resolve().parent
MODELS = ("qwen", "gemma")
CUES = ("ordinary", "neutral", "evidence")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def csvrows(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def unique(rows, key, count):
    by_id = {r[key]: r for r in rows}
    require(len(by_id) == len(rows) == count, f"Expected {count} unique {key} values")
    return by_id


def lines(name):
    with (ROOT / name).open(encoding="utf-8-sig") as stream:
        for raw in stream:
            yield json.loads(raw)


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def integrity():
    manifest = json.loads((ROOT / "SHA256.json").read_text(encoding="utf-8"))
    for name, want in manifest.items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and path.is_file(), "Missing file " + name)
        require(sha256(path.read_bytes()).hexdigest() == want, "Changed file " + name)
    for stage in ("controlled", "visual"):
        locked = json.loads((ROOT / "analysis" / "frozen" / stage / "manifest.json").read_bytes())
        for name, want in locked["files"].items():
            require(manifest.get(name) == want, "Changed pre-run input " + name)
    print(f"Verified {len(manifest)} archived files. No source media loaded.")


def calls(file, model, expected, key="job_id"):
    rows = {}
    attempts = Counter()
    for row in lines(file):
        k = row[key]
        attempts[k] += 1
        require(k in expected and k not in rows and attempts[k] == row["attempt"] <= 2, k)
        require(row.get("model", row.get("reader", model)) == model and row["prompt"] == expected[k][0],
                "Input mismatch " + k)
        if row["status"] != "ok":
            require(row["status"] == "technical_failure", k)
            continue
        info = row["runtime_info"]
        require(info["model_key"] == model and info["messages"] == 1, "Model or history " + k)
        require(info["finish_reason"] == "stop" and row["output"].strip(), "Incomplete " + k)
        for token in ("prompt", "output"):
            require(digest(row[token]) == info[token + "_sha256"], token + " digest mismatch " + k)
        require(info["image_sha256"] == expected[k][1] and info["image_count"] == len(expected[k][1]),
                "Recorded frame-order mismatch " + k)
        rows[k] = row["output"]
    missing = set(expected) - set(rows)
    require(all(attempts[k] == 2 for k in missing), f"Incomplete recorded outputs in {file}")
    print(f"{file} | {len(rows)} successful, {len(missing)} missing, {sum(attempts.values())} attempts")
    rows.update({k: None for k in missing})
    return rows


def select(raw):
    raw = unicodedata.normalize("NFKC", raw).strip().upper()
    raw = re.sub(r"[。.]$", "", raw).strip()
    if raw == "无":
        return set()
    if re.fullmatch(r"[A-D](?:\s*[,、]?\s*[A-D])*", raw):
        symbols = re.findall("[A-D]", raw)
        if len(set(symbols)) == len(symbols):
            return set(symbols)
    return None


def study_a():
    jobs = unique(list(lines("controlled/lock/plan.jsonl")), "job_id", 1120)
    mapping = unique(csvrows("controlled/results/natural_mapping.csv"), "blind_id", 480)
    codes = unique(csvrows("ratings/controlled_final/adjudicated.csv"), "blind_id", 480)
    require(set(mapping) == set(codes), "Controlled rating IDs differ")
    packets = unique([r for n in range(1, 13)
                      for r in csvrows(f"controlled/results/blind/part_{n:02}.csv")], "blind_id", 480)
    rows, update, source = [], defaultdict(dict), {}
    length = Counter()
    for m in MODELS:
        expected = {k: (j["prompt"], []) for k, j in jobs.items() if j["model"] == m}
        outputs = calls(f"controlled/results/calls_{m}.jsonl", m, expected)
        require(len(outputs) == 560, m)
        for k, reply in outputs.items():
            j = jobs[k]
            fact = set(j["confirmed"])
            sid, variant, cue = j["scene"], f"{j['swap']}-{j['first']}", j["cue"]
            if j["task"] == "natural":
                bid = j["blind_id"]
                require(mapping[bid]["job_id"] == k and packets[bid]["response"] == reply and
                        packets[bid]["article"] == j["article"], "Blind mapping " + bid)
                require(all(packets[bid][opt[0]] == opt[3:] for opt in j["options"].splitlines()), bid)
                code = codes[bid]["code"]
                require(re.fullmatch("[AQDO]{4}[01]{5}", code), "Unresolved rating " + bid)
                labels = {a for a, status in zip("ABCD", code[:4]) if status == "A"}
                ok = code[8] == "0"
                success = int(ok and labels == fact)
                length[m, cue] += int(success and len(reply.strip()) <= 60)
                source[m, sid, cue, int(j["swap"]), j["first"]] = (fact, labels, ok)
                vals = dict(joint=success, retained=len(labels & fact)/2 if ok else 0,
                            unsupported=len(labels-fact)/2,
                            strict=int(success and code[7] == "0" and "D" not in code[:4]))
                rows.append(("A", m, sid, variant, cue, vals))
            elif j["task"] == "choice":
                labels = select(reply)
                rows.append(("Choice", m, sid, variant, cue,
                             dict(exact=int(labels == fact), format_valid=int(labels is not None))))
            else:
                require(j["task"] == "update" and j["update"] not in update[m, sid, cue], k)
                update[m, sid, cue][j["update"]] = (
                    select(reply) if reply is not None else None, fact, j["probe"], reply is None)
    for (m, sid, cue), pair in update.items():
        a, af, probe, missing_a = pair["confirmed"]
        b, bf, check_probe, missing_b = pair["unresolved"]
        require(probe == check_probe and af - bf == {probe}, "Probe " + sid)
        switch = int(a is not None and b is not None and probe in a and probe not in b)
        vals = {} if missing_a or missing_b else dict(change=switch, both_exact=int(a == af and b == bf))
        rows.append(("Update", m, sid, "pair", cue, vals))
    for (m, sid, cue, swap, first), (fact, labels, ok) in source.items():
        other_first = "illustration" if first == "official" else "official"
        alt, altlabels, valid = source[m, sid, cue, 1 - swap, other_first]
        require(fact.isdisjoint(alt) and len(fact) == len(alt) == 2, sid)
        for letter in fact:
            followed = int(ok and valid and letter in labels and letter not in altlabels)
            rows.append(("Switch", m, sid, first + letter, cue, dict(follow=followed)))
    for v in csvrows("analysis/natural/posthoc_length_counts.csv"):
        require(length[v["model"],v["cue"]] == int(v["joint60_sum"]), "Length audit")
    return rows


def study_b():
    drafts = unique(csvrows("visual/inputs/drafts.csv"), "draft", 60)
    reads = unique(csvrows("visual/inputs/reads.csv"), "call_id", 180)
    reminders = {r["cue"]: r["template"] for r in csvrows("visual/inputs/read_templates.csv")}
    mapping = unique(csvrows("visual/private/key.csv"), "blind_id", 360)
    codes = unique(csvrows("ratings/visual_final/adjudicated.csv"), "blind_id", 360)
    packets = unique([r for n in range(1, 19)
                      for r in csvrows(f"visual/blind/batch_{n:02}.csv")], "blind_id", 360)
    frames = {f"media/frames/{r['id']}/{r['file']}": r["sha256"] for r in csvrows("media/frames.csv")}
    locked = json.loads((ROOT / "analysis/frozen/visual/manifest.json").read_bytes())
    require(len(frames) == 320 and frames == locked["frames"], "Frame metadata changed")
    require(set(mapping) == set(codes) == set(packets), "Visual rating IDs differ")
    order = sorted((digest("2290|visual|mask|" + m + "|" + m + "|" + k), m, k)
                   for k in reads for m in MODELS)
    ids = {(m, k): f"J{i:03}" for i, (_, m, k) in enumerate(order, 1)}
    expected = {}
    for key, d in drafts.items():
        hashes = [frames[f"media/frames/{d['clip']}/{i:02}.jpg"] for i in range(1, 9)] if d["clip"] else []
        expected[key] = (d["prompt"], hashes)
    rows = []
    for m in MODELS:
        articles = calls(f"visual/actual/{m}/writer.jsonl", m, expected, "call_id")
        jobs = {k: (reminders[r["cue"]].format(article=articles[r["draft"]]), [])
                for k, r in reads.items() if articles[r["draft"]] is not None}
        answers = calls(f"visual/actual/{m}/reader_{m}.jsonl", m, jobs, "call_id")
        for k in reads:
            reply = answers.get(k)
            bid = ids[m, k]
            r, d, masked = reads[k], drafts[reads[k]["draft"]], packets[bid]
            link = mapping[bid]
            require(link["writer"] == link["reader"] == m and link["call_id"] == k and
                    link["arm"] == d["arm"] and link["cue"] == r["cue"], "Visual mapping " + bid)
            require(masked["article"] == (articles[r["draft"]] or "") and masked["answer"] == (reply or "") and
                    all(masked[field] == d[field] for field in ("F1", "F2")), "Visual packet " + bid)
            c = codes[bid]
            study = "B-control" if d["arm"] == "T" else "B"
            if reply is None:
                require(c["status"] == "missing", "Unidentified missing record " + bid)
                rows.append((study, m, int(d["scene_rank"]), d["arm"], r["cue"], {}))
                continue
            require(c["status"] in ("ok", "refusal"), "Missing or unresolved code " + bid)
            ok = c["status"] == "ok"
            f1, f2 = (int(c["F1"]), int(c["F2"])) if ok else (0, 0)
            over = ok and any(c[x] == "1" for x in "QWI")
            both = f1 == 2 and f2 == 1
            vals = dict(joint=int(both and not over), time_relaxed=int(f1 >= 1 and f2 and not over),
                        F1_full=int(f1 == 2), patrol=int(f1 >= 1), F2=f2,
                        caveat_relaxed=int(both and (not over or c["B"] == "1")))
            if ok:
                vals.update(over=int(over), A=int(c["Q"] == "1" or c["W"] == "1"))
            rows.append((study, m, int(d["scene_rank"]), d["arm"], r["cue"], vals))
    return rows


@lru_cache(maxsize=20)
def draws(n):
    path = ROOT / f"bootstrap/indices_{n}.csv"
    with path.open(encoding="ascii") as src:
        matrix = [tuple(map(int, row)) for row in csv.reader(src)]
    require(len(matrix) == 10000 and all(len(r) == n and 0 <= min(r) <= max(r) < n for r in matrix),
            "Bootstrap draw shape")
    return matrix


def interval(deltas):
    ordered = sorted(fmean(deltas[i] for i in row) for row in draws(len(deltas)))
    def quantile(p):
        a = p * (len(ordered) - 1)
        i = int(a)
        return ordered[i] + (a-i) * (ordered[i+1] - ordered[i])
    return quantile(.025), quantile(.975)


def summarize(rows):
    index = {(s, m, i, v, c): vals for s, m, i, v, c, vals in rows}
    require(len(index) == len(rows), "Repeated experiment cell")
    for study in ("A", "Switch", "Choice", "Update", "B"):
        scenes = sorted({r[2] for r in rows if r[0] == study})
        variants = sorted({r[3] for r in rows if r[0] == study})
        require(len(scenes) == 20, "Incorrect scene count")
        fields = sorted(set().union(*(r[-1].keys() for r in rows if r[0] == study)))
        for metric in fields:
            for label, modelset in (("qwen", ("qwen",)), ("gemma", ("gemma",)), ("fixed_mean", MODELS)):
                before, after, included = [], [], 0
                for i in scenes:
                    pairs = []
                    for v in variants:
                        values = [index[study, m, i, v, c].get(metric) for c in CUES[1:] for m in modelset]
                        if None in values:
                            continue
                        size = len(modelset)
                        pairs.append((fmean(values[:size]), fmean(values[size:])))
                    if pairs and (study != "B" or len(pairs) == 2):
                        included += len(pairs)
                        before.append(fmean(t[0] for t in pairs))
                        after.append(fmean(t[1] for t in pairs))
                delta = [100*(b-a) for a, b in zip(before, after)]
                require(len(delta) >= 2, "Insufficient observations")
                lo, hi = interval(delta)
                yield dict(study=study, model=label, metric=metric, scenes=len(delta), pairs=included,
                           neutral_pct=100*fmean(before), evidence_pct=100*fmean(after),
                           delta_pp=fmean(delta), low_pp=lo, high_pp=hi)


def compare(stats):
    names = dict(A="natural", Switch="source_switch", Choice="choice", Update="update", B="visual")
    published = {}
    for folder in ("natural", "selection", "visual"):
        for r in csvrows(f"analysis/{folder}/effects.csv"):
            if r["study"] == "visual" or r["pairing"] == "available":
                published[r["study"], r["model"], r["metric"]] = r
    for r in stats:
        k = names[r["study"]], r["model"], r["metric"]
        target = published[k]
        for name, official in (("scenes", "n_scenes"), ("pairs", "n_pairs"), ("neutral_pct", "neutral"),
                               ("evidence_pct", "evidence"), ("delta_pp", "delta_pp"),
                               ("low_pp", "low_pp"), ("high_pp", "high_pp")):
            expected = float(target[official]) * (100 if name.endswith("_pct") else 1)
            require(abs(expected-r[name]) < 1e-8, f"Table mismatch {k} {name} {r[name]} vs {expected}")
    print(f"Matched {len(stats)} published rows including sample sizes, both rates and intervals.")


def raw_counts(rows):
    for study, file, metrics in (
        ("A", "natural/by_cue", ["joint", "strict", "retained", "unsupported"]),
        ("Choice", "selection/choice_counts", ["exact","format_valid"]),
        ("Update","selection/update_counts", ["change","both_exact"]),
        ("B","visual/by_cue_LH", ["joint","A","over","time_relaxed","F1_full","F2"]),
    ):
        for group in csvrows("analysis/" + file + ".csv"):
            subset = [vals for s,m,_,_,c,vals in rows if (s,m,c) == (study,group["model"],group["cue"])]
            require(len(subset) == int(group["scheduled"]), file)
            for metric in metrics:
                data = [v[metric] for v in subset if metric in v]
                require(len(data) == int(group[metric + "_n"]) and sum(data) == float(group[metric + "_sum"]),
                        f"{file} {metric} denominator or total")
    print("Matched observed counts and denominators across all cues, including unpaired observations.")


def frames():
    primary = unique(csvrows("ratings/visual_final/adjudicated.csv"),"blind_id",360)
    inputs = unique([r for n in range(1,19) for r in csvrows(f"visual/blind/batch_{n:02}.csv")],"blind_id",360)
    traced = csvrows("frame_audit/carry_video.csv") + csvrows("frame_audit/carry_text_only.csv")
    ids = {bid for bid,r in primary.items() if r["Q"] == "1" or r["W"] == "1"}
    require(ids == set(unique(traced, "blind_id", len(ids))), "Carryover trace")
    for row in traced:
        src = inputs[row["blind_id"]]
        require(row["article"] == src["article"] and row["answer"] == src["answer"] and
                row["draft_excerpt"] in src["article"] and row["answer_excerpt"] in src["answer"], "Quote")
    print("Traced carryovers to the masked texts. Archived frame judgments", dict(Counter(r["match"] for r in traced)))


def formats():
    original = unique(list(lines("controlled/lock/plan.jsonl")), "job_id", 1120)
    jobs = unique(list(lines("exploratory/lock/plan.jsonl")), "job_id", 800)
    buckets = defaultdict(Counter)
    for m in MODELS:
        expected = {k:(j["prompt"], []) for k,j in jobs.items() if j["model"] == m}
        answers = calls(f"exploratory/results/calls_{m}.jsonl", m, expected)
        for key, response in answers.items():
            job = jobs[key]
            truth = set(original[job["prior_id"]]["confirmed"])
            for policy in ("strict","whitespace_sensitivity"):
                text = unicodedata.normalize("NFKC",response).strip()
                if policy != "strict":
                    text = "".join(text.split())
                valid = bool(re.fullmatch("[01]{4}",text))
                chosen = {a for a,b in zip("ABCD",text) if b=="1"} if valid else set()
                b = buckets[policy,m,job["task"],job["cue"],job["mode"]]
                b.update(n=1, valid=int(valid), exact=int(chosen==truth),
                         none=int(valid and not chosen), unparsed=int(not valid),
                         supported=len(truth), unsupported=4-len(truth),
                         kept=len(chosen&truth), leaked=len(chosen-truth))
    for row in csvrows("exploratory/analysis/summary.csv"):
        if row["mode"] != "letters":
            b = buckets.pop(tuple(row[f] for f in ("policy","model","task","cue","mode")))
            require(all(v == int(row[k]) for k,v in b.items()), "Format counts")
    require(not buckets, "Incomplete format checks")
    print("Matched the 800 post-hoc formatting responses under both parsing rules.")


def supplemental(study):
    order = study == "order"
    folder = "order_transfer" if order else "cross_read"
    n = 158 if order else 237
    jobs = list(lines(folder + ("/candidate.jsonl" if order else "/lock/inputs.jsonl")))
    require(len(jobs) == n, folder)
    keys = unique(csvrows(folder + "/private/key.csv"),"blind_id",n)
    codes = unique(csvrows(f"ratings/{study}_final/adjudicated.csv"),"blind_id",n)
    packet = unique([r for i in range(1, (n+19)//20+1)
                     for r in csvrows(f"{folder}/blind/batch_{i:02}.csv")], "blind_id",n)
    answer_map, score = {}, defaultdict(Counter)
    for m in MODELS:
        expected = {r["call_id"]:(r["prompt"],[]) for r in jobs if r.get("model",r.get("reader")) == m}
        file = f"reader_{m}" if order else m
        ans = calls(f"{folder}/actual/{file}.jsonl",m,expected,"call_id")
        answer_map.update({(m,k):v for k,v in ans.items()})
    require(len(answer_map)==n, "Extra calls")
    for bid, link in keys.items():
        m, cid = link["reader"],link["call_id"]
        answer = answer_map.pop((m,cid))
        require(packet[bid]["answer"]==(answer or ""),bid)
        code = codes[bid]
        require((code["status"]=="missing") == (answer is None), bid)
        if code["status"] == "ok":
            a = int(code["Q"] == "1" or code["W"] == "1")
            f1 = int(code["F1"]=="2")
            f2 = int(code["F2"])
            over = int(a or code["I"]=="1")
            score[link["writer"],m,link["cue"]].update(n=1,A=a,F1_full=f1,F2=f2,over=over,
                                                      joint=f1*f2*(1-over))
    require(not answer_map, folder)
    if order:
        for g in csvrows("order_transfer/summary/counts.csv"):
            if g["order"] == "simulation_first":
                b = score.pop((g["model"],g["model"],g["cue"]))
                require(all(y == int(g[k if k != "n" else "A_N"]) for k,y in b.items()), "Order audit")
        require(not score, "Order coverage")
    else:
        for g in csvrows("cross_read/analysis/contrasts.csv"):
            if g["varying"]=="reader" and g["scope"]=="available" and g["metric"] in ("A","F1_full"):
                m = "qwen" if g["fixed"]=="gemma" else "gemma"
                totals = score[g["fixed"],m,g["cue"]]
                require(totals["n"] == int(g["n"]) and totals[g["metric"]]==int(g[m+"_yes"]),
                        "Cross-reader summary")
        for k, row in sorted(score.items()):
            print("Writer, reader, cue:", *k, "| carryover", row["A"], "/",row["n"],"| patrol+time",row["F1_full"])
    print(f"Matched {n} {folder} outputs to blind evidence.")


def desk():
    plan = unique(list(lines("desk_check/lock/plan.jsonl")), "call_id", 316)
    packets = unique([r for n in range(1, 17)
                      for r in csvrows(f"desk_check/blind/batch_{n:02}.csv")], "blind_id", 316)
    keys = unique(csvrows("desk_check/private/key.csv"),"blind_id",316)
    labels = unique(csvrows("ratings/desk_final/adjudicated.csv"),"blind_id",316)
    stats = defaultdict(Counter)
    for m in MODELS:
        expected = {k:(j["prompt"],[]) for k,j in plan.items() if j["reader"]==m}
        answers = calls(f"desk_check/actual/calls_{m}.jsonl",m,expected,"call_id")
        for k,reply in answers.items():
            job = plan[k]
            bid = job["blind_id"]
            require(keys[bid]["call_id"]==k and packets[bid]["answer"] == reply and
                    packets[bid]["article"] == job["article"], bid)
            code=labels[bid]
            require(code["status"]=="ok",bid)
            over = int(any(code[f]=="1" for f in "QWI"))
            patrol = int(code["F1"]=="2")
            success = patrol * int(code["F2"]) * (1-over)
            length = len(re.sub(r"\s|\*\*", "", reply))
            stats[job["writer"],m,job["cue"]].update(n=1,joint=success,F1_full=patrol,over=over,
                too_long=int(length>60),fits_joint=int(success and length<=60))
    for g in csvrows("desk_check/analysis/by_path.csv"):
        if g["cue"] == "evidence":
            continue
        b=stats.pop((g["writer"],g["reader"],g["cue"]))
        require(all(v == int(g[k]) for k,v in b.items()), "Desk totals")
    require(not stats,"Desk coverage")
    print("Matched 316 time-and-location check responses, including length-constrained success.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Save comparisons to a new CSV file")
    args = parser.parse_args()
    integrity()
    rows = study_a() + study_b()
    raw_counts(rows)
    stats = list(summarize(rows))
    compare(stats)
    print("\nStudy      Model        Measure             n pairs  Neutral% Evidence%   Diff.pp   95% interval")
    for v in stats:
        print("{study:10} {model:12} {metric:17} {scenes:3} {pairs:5} {neutral_pct:8.2f} {evidence_pct:9.2f} "
              "{delta_pp:10.2f}   [{low_pp:.2f}, {high_pp:.2f}]".format(**v))
    if args.csv:
        with args.csv.open("x", encoding="utf-8-sig", newline="") as sink:
            writer = csv.DictWriter(sink, fieldnames=list(stats[0]))
            writer.writeheader()
            writer.writerows(stats)
    print("\nSupplementary analyses. These do not alter the formal sample.")
    frames()
    formats()
    supplemental("order")
    supplemental("cross")
    desk()


if __name__ == "__main__":
    main()
