"""Local, stage-specific input record. No model imports, inference or network calls."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COMMON = [
    "analysis/PROTOCOL.md", "analysis/freeze.py", "runtime/vlm.py",
    "controlled/prompts.json",
]
INPUTS = {
    "controlled": [
        "controlled/" + name for name in (
            "design.md", "scoring.md", "candidate_articles.csv", "candidate_updates.csv",
            "draft_stimuli.py", "prompt_examples.csv", "batch.py",
            "lock/manifest.json", "lock/plan.jsonl",
        )
    ],
    "visual": [
        "visual/" + name for name in (
            "DESIGN.md", "rubric.md", "plan.py", "run.py", "blind.py",
            "inputs/drafts.csv", "inputs/reads.csv", "inputs/read_templates.csv",
        )
    ] + [
        "media/" + name for name in (
            "video_key.csv", "conditions.csv", "frames.csv", "sources.csv", "properties.csv",
        )
    ],
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(blob):
    return sha256(blob).hexdigest()


def local(name):
    path = (ROOT/name).resolve()
    require(path.is_relative_to(ROOT) and path.relative_to(ROOT).as_posix() == name,
            f"Use a path relative to AIAA2290_Study with forward slashes: {name}")
    return path


def text(blob):
    return blob.decode("utf-8-sig")


def rows(blob):
    return list(csv.DictReader(StringIO(text(blob), newline="")))


def audit(data, stage):
    spec = json.loads(text(data["controlled/prompts.json"]))
    require(spec["version"] == "reader-v2", "Reader version")
    lengths = {"ordinary": 0, "neutral": 31, "evidence": 31}
    require(set(spec["prefix"]) == set(lengths), "Cues")
    for cue, n in lengths.items():
        p = spec["prefix"][cue]
        require(len(p) == n and spec["natural"][cue] == p + spec["question"] + "\n\n{article}",
                f"Reader cue drift: {cue}")
    if stage == "controlled":
        design = text(data["controlled/design.md"])
        require(all(p in design for p in spec["prefix"].values()), "Design cue differs from template")
        require(len(spec["choice_neutral"]) == 31, "Choice cue length")
        articles = rows(data["controlled/candidate_articles.csv"])
        updates = rows(data["controlled/candidate_updates.csv"])
        scenes = {f"C{i:02d}" for i in range(1, 21)}
        require(len(articles) == 80 and {(r["scene"], r["swap"], r["first"]) for r in articles}
                == {(s, n, f) for s in scenes for n in "01" for f in ("official", "illustration")},
                "Controlled factorial")
        require(len(updates) == 40 and {(r["scene"], r["update"]) for r in updates}
                == {(s, u) for s in scenes for u in ("confirmed", "unresolved")}, "Update pairs")
        lock = data.get("controlled/lock/manifest.json")
        plan = data.get("controlled/lock/plan.jsonl")
        if lock and plan:
            m = json.loads(lock)
            require(m["plan_sha256"] == digest(plan), "Locked schedule digest")
            for name, expected in m["sha256"].items():
                key = (ROOT/"controlled"/name).resolve().relative_to(ROOT).as_posix()
                require(digest(data[key]) == expected, f"Locked file differs: {key}")
            jobs = [json.loads(line) for line in plan.splitlines()]
            require(len(jobs) == len({j["job_id"] for j in jobs}) == 1120, "Controlled job IDs")
            require(len({j["blind_id"] for j in jobs if j["task"] == "natural"}) == 480, "Blind IDs")
            expected_keys = {(model, task, r["scene"], str(r["swap"]), r["first"], r.get("update"), cue)
                             for model in ("qwen", "gemma") for task in ("natural", "choice", "update")
                             for r in (updates if task == "update" else articles)
                             for cue in lengths if task != "update" or cue != "ordinary"}
            require(expected_keys == {(j["model"], j["task"], j["scene"], str(j["swap"]), j["first"],
                                       j.get("update"), j["cue"]) for j in jobs}, "Schedule cells")
            for j in jobs:
                cue = j["cue"]
                prefix = spec["choice_neutral"] if cue == "neutral" else spec["prefix"][cue]
                expected = (spec["natural"][cue].format(article=j["article"]) if j["task"] == "natural"
                            else spec["choice"].format(prefix=prefix, article=j["article"], options=j["options"]))
                require(j["prompt"] == expected and digest(expected.encode()) == j["prompt_sha256"],
                        f"Schedule template drift: {j['job_id']}")
        return {}
    templates = rows(data["visual/inputs/read_templates.csv"])
    require(len(templates) == 3 and {r["cue"]: r["template"] for r in templates} == spec["natural"],
            "Visual reader templates differ")
    drafts = rows(data["visual/inputs/drafts.csv"])
    reads = rows(data["visual/inputs/reads.csv"])
    scenes = {int(r["scene_rank"]) for r in drafts}
    require(len(scenes) == 20 and not scenes.intersection({21, 22, 23}), "Visual scenes")
    require(len(drafts) == len({r["draft"] for r in drafts}) == 60
            and {(int(r["scene_rank"]), r["arm"]) for r in drafts}
            == {(s, a) for s in scenes for a in "TLH"}, "Draft factorial")
    require(len(reads) == 180 and {(r["draft"], r["cue"]) for r in reads}
            == {(d["draft"], c) for d in drafts for c in lengths}, "Read factorial")
    clips = {r["clip"] for r in drafts if r["arm"] != "T"}
    require(len(clips) == 40 and "" not in clips, "Clip assignment")
    frames = rows(data["media/frames.csv"])
    indexed = {f"media/frames/{r['id']}/{r['file']}": r["sha256"] for r in frames}
    require(len(frames) == 320 and set(indexed)
            == {f"media/frames/{c}/{i:02d}.jpg" for c in clips for i in range(1, 9)}, "Frame set")
    for name, expected in indexed.items():
        require(digest(local(name).read_bytes()) == expected, f"Frame drift: {name}")
    return indexed


def pack(data):
    # Store exact small input bytes for later comparison after legitimate repairs.
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name in sorted(data):
            z.writestr(ZipInfo(name), data[name], compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def check(stage):
    folder = HERE/"frozen"/stage
    manifest = (folder/"manifest.json").read_bytes()
    print("Manifest SHA-256", digest(manifest))
    m = json.loads(manifest)
    require(m["stage"] == stage, "Stage mismatch")
    blob = (folder/"inputs.zip").read_bytes()
    require(digest(blob) == m["archive_sha256"], "Input archive digest mismatch")
    with ZipFile(BytesIO(blob)) as z:
        require({k: digest(z.read(k)) for k in z.namelist()} == m["files"], "Archived input drift")
    print("Archived inputs match.", m["recorded_utc"])
    changed = []
    for name, h in (m["files"] | m["frames"]).items():
        path = local(name)
        if not path.is_file() or digest(path.read_bytes()) != h:
            changed.append(name)
    if changed:
        raise SystemExit("Live files differ. Compare with the archived inputs and log repairs:\n"
                         + "\n".join(changed))
    print("Live inputs match.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=INPUTS)
    parser.add_argument("action", choices=("preview", "record", "verify"), default="preview", nargs="?")
    parser.add_argument("--review", nargs="+", default=[], help="Final frame review paths, relative to study")
    args = parser.parse_args()
    stage = args.stage
    if args.action == "verify":
        return check(stage)
    for name in args.review:
        require(name.startswith(("visual_qc/", "media/", "visual/"))
                and local(name).suffix in (".csv", ".md", ".json", ".txt"), "Expected text review file")
    paths = COMMON + INPUTS[stage] + args.review
    data = {n: local(n).read_bytes() for n in paths if local(n).is_file()}
    pending = [n for n in paths if not data.get(n)]
    if stage == "visual" and not args.review:
        pending.append("Final frame review via --review")
    frames = audit(data, stage)
    files = {name: digest(value) for name, value in sorted(data.items())}
    print(stage, len(files), "text inputs,", len(frames), "frame hashes")
    print("Input list SHA-256", digest(json.dumps(files, sort_keys=True).encode()))
    if pending:
        print("Pending:", *pending, sep="\n  ")
    if args.action == "preview":
        print("Preview only. No files written.")
        return
    require(not pending, "Incomplete input list")
    output = "results" if stage == "controlled" else "actual"
    require(not any((ROOT/stage/output).rglob("*.jsonl")), "Formal logs already exist. Check timing.")
    archive = pack(data)
    manifest = dict(stage=stage, recorded_utc=datetime.now(timezone.utc).isoformat(),
                    status="Local input record only. No public preregistration.",
                    archive_sha256=digest(archive), files=files, frames=frames)
    folder = HERE/"frozen"/stage
    folder.mkdir(parents=True, exist_ok=False)
    (folder/"inputs.zip").write_bytes(archive)
    (folder/"manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8", newline="\n")
    check(stage)


if __name__ == "__main__":
    main()
