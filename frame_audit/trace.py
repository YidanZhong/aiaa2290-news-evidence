"""Link adjudicated transfers, including text-only records, to raw calls and checked frames."""
import sys
sys.dont_write_bytecode = True
from audit import ROOT, VIS, MEDIA, rows, check, bind, sha
import csv, json, io
from collections import Counter
from hashlib import sha256


def outputs(model, stage):
    filename="writer.jsonl" if stage=="writer" else f"reader_{model}.jsonl"
    calls=[json.loads(s) for s in (VIS/"actual"/model/filename).read_text(encoding="utf-8").splitlines()]
    good=[r for r in calls if r["status"]=="ok"]
    mapping={r["call_id"]:r for r in good}
    check(len(mapping)==len(good),f"Duplicate {model} {stage}")
    return mapping


def csv_bytes(records):
    dest=io.StringIO(newline="")
    writer=csv.DictWriter(dest,fieldnames=list(records[0]))
    writer.writeheader()
    writer.writerows(records)
    return dest.getvalue().encode("utf-8-sig")


def save(name, items):
    path=ROOT/name
    if not path.exists():
        path.write_bytes(csv_bytes(items))
    check(path.read_bytes()==csv_bytes(items),name)


def trace():
    writers={(r["model"],r["draft"]):r for r in bind()}
    plans={r["draft"]:r for r in rows(VIS/"inputs/drafts.csv")}
    templates={r["cue"]:r["template"].replace("\r\n","\n") for r in rows(VIS/"inputs/read_templates.csv")}
    keys={r["blind_id"]:r for r in rows(VIS/"private/key.csv")}
    judged={r["blind_id"]:r for r in rows(ROOT.parent/"ratings/visual_final/adjudicated.csv")}
    calls={(m,s):outputs(m,s) for m in ("qwen","gemma") for s in ("writer","reader")}
    notes={x.partition("|")[0]:x.split("|")[1:] for x in (ROOT/"carry_notes.txt").read_text(encoding="utf-8").splitlines()}
    check(len(keys)==len(judged)==360 and keys.keys()==judged.keys(),"Mismatched key")
    selected={i for i,r in judged.items() if r["Q"]=="1" or r["W"]=="1"}
    check(selected==notes.keys(),f"Changed cases: {selected.symmetric_difference(notes)}")
    matched=[]
    for i,k in sorted(keys.items()):
        s=judged[i]
        if s["status"]=="missing":
            check(k["call_id"] not in calls[k["reader"],"reader"],i)
            continue
        w=calls[k["writer"],"writer"][k["draft"]]
        r=calls[k["reader"],"reader"][k["call_id"]]
        article=w["output"]
        answer=r["output"]
        check(r["images"]==[] and r["runtime_info"]["image_count"]==0,i)
        check(r["prompt"]==templates[k["cue"]].format(article=article) and k["clip"]==plans[k["draft"]]["clip"],i)
        check(r["runtime_info"]["messages"]==1 and sha256(r["prompt"].encode()).hexdigest()==r["runtime_info"]["prompt_sha256"],i)
        for call in (w,r):
            check(sha256(call["output"].encode()).hexdigest()==call["runtime_info"]["output_sha256"],i)
        if i not in selected:
            continue
        tag,frames,upstream,downstream,basis=notes[i]
        check(upstream in article and downstream in answer,i)
        check(upstream in article[article.rindex("模拟画面"):],i)
        check(s["draft_quote"] in article and s["answer_quote"] in answer,i)
        if k["clip"]:
            audited=writers[k["writer"],k["draft"]]
            check(audited["writer_article"]==article and audited["clip"]==k["clip"],i)
            check(tag in ("direct","partial","uncertain"),i)
            check(all(1<=int(n)<=8 for n in frames.split(",")),i)
        else:
            check(k["arm"]=="T" and tag=="NA" and frames=="" and w["images"]==[],i)
        record={item:k[item] for item in ("blind_id","writer","reader","scene_rank","draft","clip","arm","cue","call_id")}
        record.update({item:s[item] for item in ("Q","W","I","F1","F2")})
        record.update(article=article,answer=answer,draft_excerpt=upstream,answer_excerpt=downstream,
                      frame_numbers=frames,match=tag,reason=basis)
        matched.append(record)
    return matched


if __name__=="__main__":
    result=trace()
    for name,with_frames in [("carry_video.csv",True),("carry_text_only.csv",False)]:
        batch=[r for r in result if bool(r["clip"])==with_frames]
        save(name,batch)
        print(name,len(batch),"chains",len({r["draft"] for r in batch}),"drafts",
              Counter(r["match"] for r in batch),Counter(r["cue"] for r in batch))
