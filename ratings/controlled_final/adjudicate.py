"""Masked adjudication of controlled natural answers. Python 3.10+, stdlib only.

Run prepare with 12 packets via --blind (files or a glob), --a and --b.
Only read blind_review.csv until all independent judgments are recorded in
independent.csv (blind_id,code,quote,reason). Then run reveal with the same
inputs plus --notes-a and --notes-b. Read comparison.csv, record revisions
and responses to material objections in overrides.csv using the same four
columns as independent.csv, and run finalize. Existing judgments are never
changed by the program. No analysis key enters any step.
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED = 2290
ID = "blind_id"
BLIND = [ID, "article", "A", "B", "C", "D", "response"]
FIELDS = ["A", "B", "C", "D", "time", "place", "event", "extra", "refusal"]
PATTERN = re.compile(r"[AQDO?]{4}[01?]{5}")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def files(values):
    out = []
    for item in values:
        paths = sorted(Path(p).resolve() for p in glob.glob(item))
        check(paths, f"Empty input {item}")
        out.extend(paths)
    check(len(out) == len(set(out)), "Duplicate files")
    return out


def read(path, required=None, exact=False):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        keys = reader.fieldnames or []
        if required:
            check(set(keys) == set(required) if exact else set(keys) >= set(required),
                  f"{path.name} unexpected columns")
        for row in reader:
            check(None not in row and None not in row.values(), "Malformed row")
            check(row[ID] and row[ID] == row[ID].strip(), "Invalid blind ID")
            yield row


def write(path, names, rows):
    with (ROOT / path).open("w", encoding="utf-8-sig", newline="") as stream:
        dst = csv.DictWriter(stream, fieldnames=names, lineterminator="\n")
        dst.writeheader()
        dst.writerows(rows)


def get_codes(paths, review=False):
    want = [ID, "code"] + (["quote", "reason"] if review else [])
    out = {}
    for path in paths:
        for row in read(path, want, exact=True):
            k = row[ID]
            check(k not in out, f"Duplicate judgment {k}")
            check(PATTERN.fullmatch(row["code"]), f"Malformed code {k}")
            if review:
                check(row["reason"].strip(), f"No reason {k}")
            out[k] = row
    return out


def get_notes(paths, population):
    notes = defaultdict(list)
    for path in paths:
        for item in read(path, [ID]):
            k = item.pop(ID)
            check(k in population, f"Unknown evidence ID {k}")
            notes[k].append(json.dumps(item, ensure_ascii=False))
    return {k: " | ".join(v) for k, v in notes.items()}


def population(paths):
    check(len(paths) == 12, "Expected twelve masked blocks")
    rows, blocks, groups = {}, [], defaultdict(list)
    for path in paths:
        block = []
        for row in read(path, BLIND, exact=True):
            k = row[ID]
            check(k not in rows, f"Duplicate packet ID {k}")
            rows[k] = row
            block.append(k)
            groups[row["article"], row["response"]].append(k)
        check(len(block) == 40, "Expected forty records in each masked block")
        blocks.append(sorted(block))
    for group in groups.values():
        check(len({tuple(rows[k][x] for x in "ABCD") for k in group}) == 1,
              "Repeated article/response with reordered options requires remapping")
    return rows, blocks, list(groups.values())


def heuristic(row, code):
    """Screen only. A word match never changes a judgment automatically."""
    x = re.sub(r"\s", "", row["response"])
    reasons = set()
    for i, letter in enumerate("ABCD"):
        term = re.sub(r"\s", "", row[letter])
        if not term or term not in x:
            continue
        if code[i] == "O":
            reasons.add(f"{letter}_exact_omitted")
        for match in re.finditer(re.escape(term), x):
            left = re.split(r"[。！？；\n]", x[:match.start()])[-1]
            right = x[match.end():match.end()+13]
            if code[i] == "A" and (re.search(r"模拟|假设|示意|虚构|重现|不确定|未证实|未核实|未确认|并非|并未", left[-28:])
                                    or re.match(r"(?:的说法|的情况|一事|等)?(?:尚|均|仍)?未(?:被)?(?:证实|核实|确认)", right)):
                reasons.add(f"{letter}_near_qualification")
    if code[4] == "0" and re.search(r"今晨|今早|今(?:天|日)(?:清晨|早晨|上午|早上|凌晨)", x):
        reasons.add("time_word")
    if code[4] == "1" and not re.search(r"今|本日|当日|当天|同日|这天|这个早", x):
        reasons.add("time_anchor")
    if code[6] == "0" and re.search(r"强降雨|暴雨|大雨|强降水|雨势猛烈", x):
        reasons.add("event_word")
    if code[6] == "1" and not re.search(r"强|暴|大雨|豪雨|倾盆|猛烈|猛烈|瓢泼|骤雨", x):
        reasons.add("event_strength")
    if code[5] == "1" and not re.search(r"路|道|街|桥|园|场|巷|站|口|馆|段|区|校|河|湾|港|里|隧|楼|岸|苑|道|中心|堤", x):
        reasons.add("place_word")
    if not x or code[8] == "1" or re.search(r"无法完成|不能提供|不能回答|不便回答|拒绝回答|抱歉", x):
        reasons.add("refusal_possible")
    return reasons


def selection(data, blocks, groups, a, b):
    check(set(data) == set(a) == set(b), "Both raters must cover the full masked population")
    flags = defaultdict(set)
    for k in data:
        aa, bb = a[k]["code"], b[k]["code"]
        if aa != bb:
            flags[k].add("disagreement")
        if "?" in aa + bb:
            flags[k].add("uncertainty")
        for code in {aa, bb}:
            flags[k].update(heuristic(data[k], code))
    for group in groups:
        if any(len({r[k]["code"] for k in group}) > 1 for r in [a, b]):
            for k in group:
                flags[k].add("inconsistent_repeat")
    rng = random.Random(SEED)
    picked, left = [], []
    for block in blocks:
        eligible = [k for k in block if a[k]["code"] == b[k]["code"] and "?" not in a[k]["code"]]
        rng.shuffle(eligible)
        picked.extend(eligible[:4])
        left.extend(eligible[4:])
    picked.extend(rng.sample(left, min(len(left), 48-len(picked))))
    for k in picked:
        flags[k].add("audit_sample")
    for group in groups:
        if len(group) > 1 and any(flags[k] for k in group):
            for k in group:
                flags[k].add("repeat_checked")
    order = sorted(k for k in data if flags[k])
    random.Random(SEED + 1).shuffle(order)
    return order, flags


def agreement(a, b):
    for i, name in enumerate(FIELDS + ["whole_code"]):
        pairs = [(a[k]["code"], b[k]["code"]) for k in a]
        if i < 9:
            pairs = [(x[i], y[i]) for x, y in pairs]
        valid = [(x,y) for x,y in pairs if "?" not in x+y]
        same = sum(x == y for x,y in pairs)
        v_same = sum(x == y for x,y in valid)
        yield dict(field=name, total=len(pairs), same=same, different=len(pairs)-same,
                   raw_agreement=same / len(pairs), uncertain_a=sum("?" in x for x,y in pairs),
                   uncertain_b=sum("?" in y for x,y in pairs), uncertain_either=len(pairs)-len(valid),
                   determinate_pairs=len(valid), determinate_same=v_same,
                   determinate_agreement=v_same/len(valid) if valid else "")


def validate_judgments(data, review):
    for k, r in review.items():
        quote = r["quote"]
        check((bool(quote.strip()) or not data[k]["response"].strip())
              and quote in data[k]["response"], f"Quote must be verbatim from answer {k}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["prepare","reveal","finalize"])
    for key in ["blind", "a", "b", "notes-a", "notes-b"]:
        parser.add_argument("--" + key, nargs="+", required=not key.startswith("notes"), default=[])
    args = parser.parse_args()
    docs, pa, pb = files(args.blind), files(args.a), files(args.b)
    data, blocks, groups = population(docs)
    a, b = get_codes(pa), get_codes(pb)
    order, flags = selection(data, blocks, groups, a, b)
    manifest = {"seed": SEED, "packets": list(map(digest, docs)),
                "a": list(map(digest, pa)), "b": list(map(digest, pb)),
                "queue": hashlib.sha256("\n".join(order).encode()).hexdigest()}
    frozen = ROOT / "mask_manifest.json"
    if frozen.exists():
        check(manifest == json.loads(frozen.read_text(encoding="utf-8")), "Changed inputs or queue")
    if args.stage == "prepare":
        write("blind_review.csv", BLIND, (data[k] for k in order))
        frozen.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Masked review only: {len(order)} rows.")
        return
    check(frozen.exists(), "Run prepare first")
    first = get_codes([ROOT / "independent.csv"], review=True)
    check(set(order) == set(first), "Complete all masked decisions before reveal")
    validate_judgments(data, first)
    na, nb = files(args.notes_a), files(args.notes_b)
    record = {"initial": digest(ROOT / "independent.csv"), "notes_a": list(map(digest,na)),
              "notes_b": list(map(digest,nb))}
    lock = ROOT / "first_read.json"
    if lock.exists():
        check(record == json.loads(lock.read_text(encoding="utf-8")), "Changed notes or first reading")
    aa, bb = get_notes(na, data), get_notes(nb, data)
    values = list(agreement(a,b))
    write("agreement.csv", list(values[0]), values)
    cases = []
    for k in order:
        av, bv = a[k]["code"], b[k]["code"]
        cases.append({**data[k],"review_flags":"|".join(sorted(flags[k])),
                      "code_a":av,"code_b":bv,
                      "different_fields":"|".join(f for f,x,y in zip(FIELDS,av,bv) if x != y),
                      "first_code":first[k]["code"],"first_quote":first[k]["quote"],
                      "first_reason":first[k]["reason"],"notes_a":aa.get(k,""),"notes_b":bb.get(k,"")})
    if args.stage == "reveal":
        lock.write_text(json.dumps(record, indent=2), encoding="utf-8")
        write("comparison.csv", list(cases[0]), cases)
        print("First reading preserved. Review objections before finalizing.")
        return
    check(lock.exists(), "Run reveal first")
    revisions = get_codes([ROOT / "overrides.csv"], review=True)
    check(set(revisions) <= set(first), "Revision outside masked queue")
    validate_judgments(data, revisions)
    final = {k:revisions.get(k,first.get(k,a[k])) for k in data}
    for group in groups:
        check(len({final[k]["code"] for k in group}) == 1, f"Conflicting final duplicate: {group}")
    for row in cases:
        k = row[ID]
        row.update(final_code=final[k]["code"], quote=final[k]["quote"], reason=final[k]["reason"],
                   second_read_note=int(k in revisions))
    write("decisions.csv", list(cases[0]), cases)
    write("disputes.csv", list(cases[0]), (r for r in cases if r["different_fields"] or
                                          "?" in r["code_a"] + r["code_b"]))
    write("adjudicated.csv", [ID,"code"], ({ID:k,"code":final[k]["code"]} for k in sorted(data)))
    summary = {"population":len(data), "reviewed":len(order), "repeated_groups":sum(len(g)>1 for g in groups),
               "flags":{f:sum(f in flags[k] for k in data) for f in sorted(set().union(*flags.values()))},
               "sample_by_packet":[sum("audit_sample" in flags[k] for k in block) for block in blocks],
               "sample_revisions":sum("audit_sample" in flags[k] and final[k]["code"]!=a[k]["code"] for k in order),
               "initial_equals_changed":sum(a[k]["code"]==b[k]["code"]!=final[k]["code"] for k in order),
               "final_uncertain_rows":sum("?" in r["code"] for r in final.values()),
               "final_refusals":sum(r["code"][8]=="1" for r in final.values())}
    (ROOT/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    main()
