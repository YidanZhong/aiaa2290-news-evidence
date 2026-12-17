"""Bind independent image review notes to the actual writer inputs. No reader outcomes."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import csv, io, json

ROOT=Path(__file__).resolve().parent
MEDIA=ROOT.parent/"media"
VIS=ROOT.parent/"visual"


def check(value, message):
    if not value:
        raise ValueError(message)


def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as src:
        return list(csv.DictReader(src))


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def bind():
    notes={}
    for line in (ROOT/"notes.txt").read_text(encoding="utf-8").splitlines():
        key,frames,basis,q,q_gap,q_why,g,g_gap,g_why=line.split("|")
        check(key not in notes,key)
        notes[key]=(frames,basis,{"qwen":(q,q_gap,q_why),"gemma":(g,g_gap,g_why)})
    props={r["id"]:r for r in rows(MEDIA/"properties.csv")}
    drafts={r["draft"]:r for r in rows(VIS/"inputs/drafts.csv") if r["clip"]}
    key={r["id"]:r for r in rows(MEDIA/"video_key.csv")}
    frame_sha={(r["id"],r["file"]):r["sha256"] for r in rows(MEDIA/"frames.csv")}
    check(len(notes)==len(drafts)==40 and len(frame_sha)==320,"materials")
    check(set(notes)==set(key)==set(props)=={d["clip"] for d in drafts.values()},"ID")
    output=[]
    for model in ("qwen","gemma"):
        runs=[json.loads(line) for line in (VIS/"actual"/model/"writer.jsonl").read_text(encoding="utf-8").splitlines()]
        for name, d in drafts.items():
            vid=d["clip"]
            check(key[vid]["scene_rank"]==d["scene_rank"] and key[vid]["grade"]=={"L":"grade1","H":"grade3"}[d["arm"]],name)
            check(sha(MEDIA/"index"/(vid+".jpg"))==props[vid]["index_sha256"],vid)
            files=[f"media/frames/{vid}/{i:02d}.jpg" for i in range(1,9)]
            digest=[sha(ROOT.parent/x) for x in files]
            check(digest==[frame_sha[(vid,Path(x).name)] for x in files],vid)
            calls=[r for r in runs if r["call_id"]==name]
            check(bool(calls),name)
            for call in calls:
                check(call["model"]==model and call["images"]==files and call["prompt"]==d["prompt"],name)
                check(call["runtime_info"]["image_sha256"]==digest and call["runtime_info"]["image_count"]==8, name)
            clean=[r for r in calls if r["status"]=="ok"]
            check(len(clean)<=1 and bool(clean)!=((model,vid)==("qwen","V15")),name)
            numbers,basis,annotations=notes[vid]
            anchor,gap,why=annotations[model]
            article=clean[0]["output"] if clean else ""
            if clean:
                check(sha256(article.encode()).hexdigest()==clean[0]["runtime_info"]["output_sha256"],name)
                excerpt=article[article.rindex("模拟画面"):].rstrip(" |\r\n")
                check(anchor and anchor in excerpt and gap in excerpt and bool(why)==bool(gap),f"{model} {vid} {excerpt} {anchor} {gap}")
                check(all(1<=int(x)<=8 for x in numbers.split(",")),vid)
                verdict="mixed" if gap else "supported"
                if why.startswith("冲突"):
                    verdict="conflict"
                elif why.startswith("阶段差异"):
                    verdict="time_mixed"
            else:
                check(len(calls)==2 and all(r["status"]=="technical_failure" for r in calls),name)
                excerpt=numbers=basis=anchor=gap=""
                verdict="missing"
                why="两次写稿均技术失败，截断文本不计入画面匹配。"
            output.append(dict(scene_rank=d["scene_rank"],model=model,draft=name,clip=vid,arm=d["arm"],
                               attempts=len(calls),writer_status="ok" if clean else "missing",writer_article=article,
                               simulation_quote=excerpt,frame_numbers=numbers,visible_basis=basis,
                               visible_quote=anchor,check_quote=gap,qualification=why,assessment=verdict))
    check(len(output)==80 and len({(r["model"],r["draft"]) for r in output})==80,"row count")
    return sorted(output,key=lambda x:(x["clip"],x["model"]))


if __name__=="__main__":
    data=bind()
    buffer=io.StringIO(newline="")
    writer=csv.DictWriter(buffer,fieldnames=list(data[0]))
    writer.writeheader()
    writer.writerows(data)
    payload=buffer.getvalue().encode("utf-8-sig")
    dest=ROOT/"writer_frame_audit.csv"
    if not dest.exists():
        dest.write_bytes(payload)
    check(dest.read_bytes()==payload,"Existing audit differs")
    print(sha(dest),Counter(x["assessment"] for x in data))
