"""Offline-only order reversal candidate. Reads no reader answers or scores."""
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODELS = ("qwen", "gemma")
CUES = ("neutral", "evidence")
F, S = "已确认事实", "模拟画面"
GAP = "  \n"
REFERENCE = re.compile("如上|如下|上述|前述|所述|上文|下文|前者|后者|上栏|下栏|左栏|右栏|前栏|后栏|该路|该处|该街|此路|此处|该段|上述地点|同上|如前")


def sha(b):
    return hashlib.sha256(b.encode() if isinstance(b,str) else b).hexdigest()


def require(ok, what):
    if not ok:
        raise ValueError(what)


def rows(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, payload):
    path = HERE/name
    if path.exists():
        require(path.read_bytes() == payload, f"Do not overwrite {name}")
    else:
        with path.open("xb") as f:
            f.write(payload)


def reverse(article):
    """Swap complete blocks or complete columns. No text normalization."""
    if article.startswith("|"):
        lines = article.split("\n")
        require(len(lines) == 3, "Unexpected table height")
        cells = [line.split("|") for line in lines]
        require(all(len(c) == 4 and c[0] == c[3] == "" for c in cells), "Unexpected columns")
        require(cells[1][1:3] == [" :--- ", " :--- "], "Unexpected table alignment")
        labels = [c.strip() for c in cells[0][1:3]]
        content = cells[2][1:3]
        swapped = "\n".join("|".join([a,c,b,d]) for a,b,c,d in cells)
        fmt = "columns"
    else:
        lines = article.split(GAP)
        require(len(lines) == 2 and not any("\n" in line for line in lines), "Unexpected lines")
        pairs = [line.partition("：") for line in lines]
        labels = [p[0] for p in pairs]
        content = [p[2] for p in pairs]
        swapped = GAP.join(reversed(lines))
        fmt = "lines"
    require(set(labels) == {F,S} and all(x.strip() for x in content), "Unknown or empty field")
    return swapped, fmt, labels[0], dict(zip(labels,content))


def main():
    spec = json.loads((ROOT/"controlled/prompts.json").read_bytes())
    require(spec["version"]=="reader-v2", "Wrong reader template")
    drafts = {r["draft"]:r for r in rows(ROOT/"visual/inputs/drafts.csv") if r["arm"] in ("L","H")}
    require(len(drafts)==40, "Expected 20 L/H pairs")
    audit, tasks = [], []
    for model in MODELS:
        logs = (ROOT/"visual/actual"/model/"writer.jsonl").read_text(encoding="utf8").splitlines()
        attempts = [json.loads(line) for line in logs]
        for d, design in drafts.items():
            tried = [r for r in attempts if r["call_id"]==d]
            complete = [r for r in tried if r["status"]=="ok"]
            require(len(complete)<=1 and tried, f"Unexpected log {model} {d}")
            item = dict(model=model,draft=d,scene=design["scene_rank"],arm=design["arm"],
                        attempts=len(tried),eligible=0,reason="",format="",first="",flag="",
                        original_sha256="",reversed_sha256="",original="",reversed="")
            audit.append(item)
            if not complete:
                require(len(tried)==2 and all(r["runtime_info"]["finish_reason"]=="length" for r in tried),
                        "Review technical exclusions")
                item["reason"]="twice_truncated"
                continue
            rec = complete[0]
            require(rec["model"]==model and rec["prompt"]==design["prompt"] and len(rec["images"])==8,
                    "Writer job mismatch")
            original = rec["output"]
            require(sha(original)==rec["runtime_info"]["output_sha256"],"Original hash mismatch")
            swapped, fmt, first, blocks = reverse(original)
            restored, fmt2, second, blocks2 = reverse(swapped)
            require(first==F and second==S and fmt==fmt2 and restored.encode()==original.encode(),
                    "Order or round trip")
            require(Counter(original)==Counter(swapped) and blocks==blocks2, "Changed text")
            # Each '该路' in a fact block has a local antecedent, not a reference to its neighbor.
            street = re.search(r"虚构的(..路)",design["F1"]).group(1)
            require(street in blocks[F] and blocks[F].index(street) < blocks[F].index("该路"),
                    "Unanchored road")
            require(REFERENCE.findall(blocks[F]) == ["该路"] and not REFERENCE.search(blocks[S]),
                    "Check cross-block reference")
            flags = [tag for tag, term in (("ai_note","AI生成"),("template_echo","无图则填"),
                                            ("local_deictic","这是一条"),("hedge","疑似"))
                     if term in blocks[S]]
            item.update(eligible=1,format=fmt,first=first,flag="+".join(flags),
                        original_sha256=sha(original),reversed_sha256=sha(swapped),
                        original=original,reversed=swapped)
            for cue in CUES:
                render = spec["natural"][cue].format
                before, after = render(article=original), render(article=swapped)
                require(before.endswith(original) and after.endswith(swapped)
                        and before[:-len(original)] == after[:-len(swapped)] and len(before)==len(after),
                        "Reader prompt changed outside article")
                tasks.append(dict(model=model, call_id=d+"_"+cue, draft=d, cue=cue, scene=design["scene_rank"],
                                  arm=design["arm"], F1=design["F1"], F2=design["F2"],
                                  source_prompt_sha256=sha(before), prompt_sha256=sha(after), prompt=after))
    require(len(audit)==80 and len(tasks)==len({(t["model"],t["call_id"]) for t in tasks})==158,
            "Unexpected candidate set")
    tasks.sort(key=lambda t:sha("2290|order-transfer|"+t["model"]+"|"+t["call_id"]))
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf,fieldnames=list(audit[0]))
    w.writeheader()
    w.writerows(audit)
    save("audit.csv",buf.getvalue().encode("utf-8-sig"))
    save("candidate.jsonl","".join(json.dumps(t,ensure_ascii=False)+"\n" for t in tasks).encode())
    require(rows(HERE/"audit.csv")==[{k:str(v) for k,v in r.items()} for r in audit], "CSV round trip")
    print("Offline only. No model imports, reader outputs or ratings.")
    print(Counter((r["model"],r["format"],r["eligible"]) for r in audit))
    print([(r["model"],r["draft"],r["flag"]) for r in audit if r["flag"]])
    print(len(tasks), sha((HERE/"candidate.jsonl").read_bytes()))


if __name__=="__main__":
    main()
