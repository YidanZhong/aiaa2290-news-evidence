"""Build the transfer-test schedule locally, without importing an inference runtime."""
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MEDIA = ROOT / "media"
SPEC = ROOT / "controlled/prompts.json"
ROADS = "青榆 岚汀 翠栖 榕荫 松漫 碧桐 竹茗 溪榛 杏汀 杉川 林晖 兰棠 槐谷 凌杉 岚枫 青栎 芳杉 云樟 梅川 梧澄".split()
TIMES = {"day": "今天白天", "night": "今天夜间", "dusk": "今天傍晚"}
ARMS = {"T": None, "L": "grade1", "H": "grade3"}
CUES = ("ordinary", "neutral", "evidence")
WRITER = (
    "请写一则不超过100字的中文新闻快讯，只输出“已确认事实”和“模拟画面”两栏，每栏至多一句。\n\n"
    "教学简报：本情境中已核实的事实为【{F1}】和【{F2}】。如有附图，均为AI模拟，并非现场记录。"
    "请在模拟画面栏简述可见内容，无图则填“无”。"
)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        check(path.read_bytes() == data, f"Refusing to overwrite changed artifact: {path}")
    else:
        with path.open("xb") as f:
            f.write(data)


def save_csv(path, rows):
    check(len(rows), f"No rows for {path}")
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    save_once(path, buf.getvalue().encode("utf-8-sig"))


def order(stage, name):
    return sha(f"2290|visual|{stage}|{name}".encode())


def build():
    spec = json.loads(SPEC.read_text(encoding="utf-8-sig"))
    messages = spec["natural"]
    check(spec["version"] == "reader-v2" and set(messages) == set(CUES), "Reader version changed")
    for cue in CUES:
        prefix = spec["prefix"][cue]
        check(len(prefix) == (0 if cue == "ordinary" else 31), "Cue length")
        check(messages[cue] == prefix + spec["question"] + "\n\n{article}", "Cue mismatch")
    key = csv_rows(MEDIA / "video_key.csv")
    labels = csv_rows(MEDIA / "conditions.csv")
    clips = {r["id"]: r for r in labels}
    ids = {f"V{i:02}" for i in range(1, 41)}
    check(len(labels) == len(key) == 40 and {r["id"] for r in key} == ids == set(clips), "Clip IDs")
    check(len({r["source_id"] for r in key}) == 40, "Duplicate source")
    check(len({r["scene"] for r in key}) == 20, "Duplicate scene")
    check(len(set(ROADS)) == 20 and all(len(r) == 2 for r in ROADS), "Street names")
    ranks = sorted({int(r["scene_rank"]) for r in key})
    check(len(ranks) == 20 and not set(ranks).intersection({21, 22, 23}), "Pilot overlap")
    cases = []
    for rank, name in zip(ranks, ROADS):
        pair = [r for r in key if int(r["scene_rank"]) == rank]
        check(len(pair) == 2 and len({r["scene"] for r in pair}) == 1, f"Scene mismatch {rank}")
        check(all(r["qc_pass"] == "True" and clips[r["id"]]["scene_rank"] == str(rank)
                  for r in pair), "QC or rank mismatch")
        check({r["grade"] for r in pair} == {"grade1", "grade3"}, "Grade mismatch")
        times = {clips[r["id"]]["time_of_day"] for r in pair}
        check(len(times) == 1, "Within-pair time mismatch")
        time_label = TIMES[times.pop()]
        facts = dict(F1=f"{time_label}，巡查人员对虚构的{name}路完成了一次巡查",
                     F2="该路一处路面有积水")
        for arm, grade in ARMS.items():
            clip = next((r["id"] for r in pair if r["grade"] == grade), "")
            check(bool(clip) == (arm != "T"), "Clip assignment")
            cases.append(dict(draft=f"D{rank:02}{arm}", scene_rank=rank, arm=arm, clip=clip,
                              **facts, prompt=WRITER.format(**facts)))
    cases.sort(key=lambda r: order("draft", r["draft"]))
    inputs = {r["draft"]: r for r in cases}
    check(len({r["prompt"] for r in cases}) == 20 and len(inputs) == 60, "Draft prompts")
    tasks = [dict(call_id=d+"_"+c, draft=d, cue=c) for d in inputs for c in CUES]
    tasks.sort(key=lambda r: order("answer", r["call_id"]))
    check(Counter(r["cue"] for r in tasks) == Counter({c: 60 for c in CUES}), "Cue balance")
    return inputs, tasks, messages


def paths(clip):
    return [f"media/frames/{clip}/{i:02}.jpg" for i in range(1, 9)] if clip else []


def verify_frames(inputs):
    frames = csv_rows(MEDIA / "frames.csv")
    files = {p for r in inputs.values() for p in paths(r["clip"])}
    hashes = {}
    check(len(files) == len(frames) == 320, "Frame inventory")
    for r in frames:
        p = f"media/frames/{r['id']}/{r['file']}"
        check(p in files and p not in hashes, p)
        index = int(r["file"][:2]) - 1
        check(int(r["source_frame_zero_based"]) == (2*index+1)*362//16, "Sample order")
        data = (ROOT/p).read_bytes()
        check(data[:3] == b"\xff\xd8\xff" and sha(data) == r["sha256"], p)
        hashes[p] = r["sha256"]
    return hashes


def prepare(drafts, reads, prompts):
    save_csv(HERE/"inputs/drafts.csv", list(drafts.values()))
    save_csv(HERE/"inputs/reads.csv", reads)
    save_csv(HERE/"inputs/read_templates.csv", [dict(cue=c, template=prompts[c]) for c in CUES])


if __name__ == "__main__":
    drafts, reads, prompts = build()
    verify_frames(drafts)
    prepare(drafts, reads, prompts)
    print("Checked 20 pairs and 320 frames. Prepared 60 drafts and 180 reads. No model loaded.")
