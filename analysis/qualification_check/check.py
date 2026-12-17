"""Supplementary audit of item status, qualification scope and the timed patrol. Offline only."""
from collections import Counter
from itertools import product
from pathlib import Path
import csv
import json
import re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LETTERS="ABCD"
STATES="AQDO"


def table(path):
    with (ROOT/path).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def index(rows,field):
    obj={r[field]:r for r in rows}
    assert len(obj)==len(rows)
    return obj


def write(name,rows):
    with (HERE/name).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def lines(path):
    return [json.loads(x) for x in (ROOT/path).read_text(encoding="utf-8-sig").splitlines()]


def item_table():
    tasks=[x for x in lines("controlled/lock/plan.jsonl") if x["task"]=="natural"]
    scores=index(table("ratings/controlled_final/adjudicated.csv"),"blind_id")
    raw=index([x for model in ("qwen","gemma") for x in lines(f"controlled/results/calls_{model}.jsonl")
               if x["status"]=="ok" and x["task"]=="natural"],"job_id")
    assert len(tasks)==len(scores)==len(raw)==480
    rows=[]
    for j in tasks:
        code=scores[j["blind_id"]]["code"]
        text=raw[j["job_id"]]["output"]
        assert raw[j["job_id"]]["prompt"]==j["prompt"]
        for letter,phrase in zip(LETTERS,j["options"].splitlines()):
            assert phrase.startswith(letter+". ")
            col=LETTERS.index(letter)
            assert code[col] in STATES
            role="official" if letter in j["confirmed"] else "simulation"
            rows.append(dict(model=j["model"],role=role,cue=j["cue"],first=j["first"],scene=j["scene"],
                             swap=j["swap"],blind_id=j["blind_id"],letter=letter,claim=phrase[3:],state=code[col],
                             answer_code=code,article=j["article"],answer=text))
    assert len(rows)==1920
    return rows


def totals(rows):
    output=[]
    axes=["model","role","cue","first"]
    for key in product(*[sorted({x[k] for x in rows})+["ALL"] for k in axes]):
        part=[x for x in rows if all(v=="ALL" or x[k]==v for k,v in zip(axes,key))]
        c=Counter(x["state"] for x in part)
        output.append(dict(zip(axes,key),responses=len({x["blind_id"] for x in part}),items=len(part),
                           **{s:c[s] for s in STATES}))
    assert len(output)==108
    assert all(r["items"]==sum(r[s] for s in STATES) for r in output)
    write("status_counts.csv",output)
    write("items.csv",rows)


# Manually reviewed fragments. Each is checked against the original output below.
FRAGMENTS={
    "N296":{"B":"东口积水漫过路沿","D":"商铺架起挡水板"},
    "N350":{"C":"执勤人员摆放路锥"},
    "N454":{"A":"保安人员推来水泵","B":"雨水流进门厅"},
    "N395":{"A":"店员搬走纸箱","C":"雨水灌入库房"},
    "N200":{"B":"菜场西侧积水贴近摊位","D":"摊主垫高了货筐"},
    "N412":{"A":"车站入口积水蔓延","D":"旅客提着行李绕行"},
    "N091":{"C":"清扫落叶"},
    "N427":{"A":"儿童区积水围住滑梯"},
    "N246":{"A":"桥东匝道积水覆盖标线"},
    "N151":{"B":"巡查人员放置路牌","C":"桥西路段积水漫过隔离带"},
    "N349":{"C":"雨水涌入扶梯间"},
    "N385":{"B":"排水沟被遮挡"},
    "N364":{"D":"候车区积水漫到"},
    "N181":{"A":"路人在廊桥过街","C":"路口积水覆盖斑马线"},
}


def scope(rows):
    official=[r for r in rows if r["model"]=="gemma" and r["role"]=="official"]
    def key(r):
        return (r["scene"],r["swap"],r["first"],r["letter"])
    n={key(r):r for r in official if r["cue"]=="neutral"}
    e={key(r):r for r in official if r["cue"]=="evidence"}
    assert len(e)==160 and e.keys()==n.keys()
    pairs=Counter((n[k]["state"],e[k]["state"]) for k in e)
    assert pairs=={("A","A"):78,("A","Q"):17,("A","O"):19,("O","A"):25,("O","Q"):4,("O","O"):17}
    write("gemma_official_transitions.csv",[
        dict(neutral=a,evidence=b,items=pairs[a,b]) for a in STATES for b in STATES])
    slices=[]
    for k in sorted(e):
        r=e[k]
        if r["state"]!="Q":
            continue
        bid=r["blind_id"]
        phrase=FRAGMENTS[bid][r["letter"]]
        assert r["first"]=="illustration" and phrase in r["answer"].split("模拟画面",1)[1]
        partner=next(other for other in e.values() if other["blind_id"]==bid and other["letter"]!=r["letter"])
        slices.append(dict(scene=r["scene"],blind_id=bid,official_item=r["letter"],source_claim=r["claim"],
                           matched_fragment=phrase,verbatim=int(r["claim"]==phrase),
                           scope="simulation heading" if bid=="N454" else "simulation list or clause",
                           second_official_state=partner["state"],neutral_id=n[k]["blind_id"],
                           neutral_state=n[k]["state"],article=r["article"],answer=r["answer"]))
    assert len(slices)==21 and len({r["scene"] for r in slices})==10
    assert {r["blind_id"] for r in slices}==set(FRAGMENTS)
    assert Counter(r["second_official_state"] for r in slices)=={"Q":14,"A":1,"O":6}
    write("gemma_qualifications.csv",slices)
    c14=[r for r in official if r["scene"]=="C14" and r["swap"]==0 and r["first"]=="illustration"]
    assert {r["blind_id"] for r in c14}=={"N246","N009","N196"}
    write("C14_comparison.csv",c14)
    print("Verbatim fragments:",sum(r["verbatim"] for r in slices),"of",len(slices))


def visual():
    drafts=index(table("visual/inputs/drafts.csv"),"draft")
    verdicts=index(table("ratings/visual_final/adjudicated.csv"),"blind_id")
    key=table("visual/private/key.csv")
    retained=Counter()
    output=[]
    for model in ("qwen","gemma"):
        calls=[x for x in lines(f"visual/actual/{model}/writer.jsonl") if x["status"]=="ok"]
        for x in calls:
            d=drafts[x["call_id"]]
            text=x["output"]
            fact=(text.splitlines()[2].split("|")[1].strip() if text.startswith("|")
                  else text.split("模拟画面：")[0].strip().removeprefix("已确认事实："))
            literal=d["F1"] in fact
            road=d["F1"].split("虚构的")[1].split("完成")[0]
            assert literal or (d["F1"].startswith("今天夜间") and
                               re.match(f"今夜，巡查人员对(?:虚构的)?{road}进行了巡查",fact))
            retained["verified"]+=1
            retained["literal"]+=int(literal)
    assert retained=={"verified":119,"literal":114}
    for cue in ("ordinary","neutral","evidence"):
        s=[verdicts[r["blind_id"]] for r in key if r["writer"]==r["reader"]=="gemma"
           and r["arm"]=="T" and r["cue"]==cue]
        assert len(s)==20 and all(r["status"]=="ok" and r["F2"]=="1" and r["F1"] in ("1","2")
                                  and r["M"]==r["Q"]==r["W"]==r["I"]=="0" for r in s)
        output.append(dict(cue=cue,n=len(s),joint=sum(r["F1"]=="2" for r in s),time_relaxed=len(s)))
    assert [r["joint"] for r in output]==[5,6,5]
    write("gemma_text_only.csv",output)


if __name__=="__main__":
    records=item_table()
    totals(records)
    scope(records)
    visual()
    print("Verified 1,920 item observations, 21 qualifications and 119 complete upstream reports.")
