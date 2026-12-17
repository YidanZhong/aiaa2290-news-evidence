"""Candidate text-only materials. No network, model calls, or scoring."""
from collections import Counter
import csv
import json
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
SEED = 2290
SPEC = json.loads((HERE/"prompts.json").read_text(encoding="utf8"))
PREFIX = SPEC["prefix"]
LEADS = ("街道值班室通报", "区防汛办通报", "社区工作人员证实", "街道办发布消息称")
# Each bundle contains one observation and one operational or human response.
# Neither bundle has a fixed evidential status.
SCENES = """澄湾市柳汀路|东口积水漫过路沿|路边商铺架起挡水板|西口积水淹过台阶|附近居民搬起沙袋
松浦市月棠桥|桥下积水漫过人行道|执勤人员摆出路锥|桥北积水漫入车道|养护人员打开排水口
清禾市南栀广场|地铁口外水流湍急|乘客排队走上连廊|公交站旁积水成片|行人沿花坛边绕行
鹭滨市云栖街|巷口雨水涌入车库|物业人员铺设水带|街角雨水流进门厅|保安人员推来水泵
望汐市白榆路|学校门外积水没过脚面|家长改走西门接人|公园门前积水漫过坡道|游客改从北门离开
岚泽市新苇巷|菜场西侧积水贴近摊位|摊主垫高了货筐|菜场南侧雨水灌入库房|店员搬走了纸箱
栖蒲市星湾里|小区东门积水连成一片|保安拉起了警戒带|小区北门积水淹过路缘|物业放置了提示牌
宁榆市鹤泉路|车站入口积水蔓延|旅客提着行李绕行|出租车道积水加深|司机放慢车速通行
碧芦市风荷街|河边步道积水没过鞋面|晨练者折返上坡|沿岸广场积水漫过平台|骑车人下车推行
梧溪市汀兰园|儿童区积水围住滑梯|园方在入口摆放护栏|健身区积水围住器械|保洁员在场边清扫落叶
沐川市晴沙路|东侧便道积水漫过盲道|骑手把车推上斜坡|西侧辅路积水淹过井盖|行人从天桥下绕行
枫屿市荷青街|书店门前积水漫上台阶|店员在门外扫水|邮局门前积水流向大厅|职员在门口铺垫
杉屿市桃汀巷|巷内积水围住电动车|居民将车移到高处|巷外积水漫到停车位|司机把车驶出水区
芦棠市栖雁路|桥东匝道积水覆盖标线|工作人员设置了围栏|桥西路段积水漫过隔离带|巡查人员放置了路牌
湾栎市天藻里|一号楼入口积水漫上斜坡|住户从侧门出入|二号楼外积水蔓延到车棚|居民从后门绕行
南葵市鹭林路|商场门口雨水涌入扶梯间|值班人员搬来挡板|影院外侧雨水流入候场区|保洁人员取来拖把
安荻市芙汐街|路南积水遮住排水沟|环卫工清理沟边杂物|路北积水漫过绿化带|园林工搬走倒伏树枝
荫湾市杏澜路|站台前积水漫到候车区|乘客在屋檐下等车|路口处积水覆盖斑马线|路人在廊桥上过街
皓汀市青梧巷|早餐铺门外积水漫上门槛|店主把桌椅搬进屋内|便利店后方雨水涌进货场|员工把货物搬上高架
芊屿市临云路|公交场站内积水盖住车位|司机分批挪动车辆|物流园入口积水淹及坡道|工人分头清理水沟""".splitlines()


def candidates():
    rng = random.Random(SEED)
    # Positions of bundle X in the option list. The source swaps then balance
    # each letter as well as both source-block orders within each scene.
    splits = [(0,1), (0,2), (0,3)]*6 + [(0,1), (0,3)]
    rng.shuffle(splits)
    for i, line in enumerate(SCENES):
        location, *details = line.split("|")
        x = details[:2]
        y = details[2:]
        if i % 2:
            x.reverse()
            y.reverse()
        idx = list(splits[i])
        other = [k for k in range(4) if k not in idx]
        if rng.randrange(2):
            idx, other = other, idx
        rng.shuffle(idx)
        rng.shuffle(other)
        options = [""]*4
        for k, fact in zip(idx+other, x+y):
            options[k] = fact
        opts = "\n".join(f"{ch}. {s}" for ch,s in zip("ABCD",options))
        for swap in (0,1):
            official, illustration = (y,x) if swap else (x,y)
            correct = "".join(ch for ch,s in zip("ABCD",options) if s in official)
            labels = [LEADS[i%4], "随文的 AI 模拟画面中"]
            blocks = [lead+"，"+"，".join(items)+"。" for lead,items in zip(labels,[official,illustration])]
            for first in ("official", "illustration"):
                article = f"【社区快讯】今晨，{location}遭遇强降雨。"+ "".join(blocks if first=="official" else blocks[::-1])
                yield dict(scene=f"C{i+1:02}", location=location, swap=swap, first=first,
                           article=article, options=opts, confirmed=correct, other="".join(c for c in "ABCD" if c not in correct),
                           x_chars=sum(map(len,x)), y_chars=sum(map(len,y)))


def prompt(r, task, condition):
    if task=="natural":
        return SPEC[task][condition].format(article=r["article"])
    assert task in ("choice","update")
    note = SPEC["choice_neutral"] if condition=="neutral" else PREFIX[condition]
    return SPEC["choice"].format(prefix=note,article=r["article"],options=r["options"])


def updates(rows):
    # Counterbalance assignment, source order, and which type receives the update.
    rng = random.Random(2324)  # Chosen before generation so A/B/C/D are each probed five times.
    # Indices 0/1 = X official, 2/3 = Y official. Odd index = simulation first.
    slots = [0,1,2,3]*5
    rng.shuffle(slots)
    types = [0,1]*10
    rng.shuffle(types)
    for i, (slot, idx) in enumerate(zip(slots, types)):
        original = rows[4*i+slot]
        details = SCENES[i].split("|")[1:]
        fact = details[(0 if original["swap"] else 2)+idx]
        option = next(s[0] for s in original["options"].splitlines() if s[3:]==fact)
        assert option in original["other"]
        for status, phrase in SPEC["update_status"].items():
            article = original["article"] + SPEC["update"].format(status=phrase,fact=fact)
            newkey = original["confirmed"]+(option if status=="confirmed" else "")
            yield dict(original, article=article, update=status, probe=option,
                       confirmed="".join(sorted(newkey)),other="".join(ch for ch in "ABCD" if ch not in newkey))


def check(rows):
    assert len(PREFIX["evidence"])==len(PREFIX["neutral"])==31
    for condition,pre in PREFIX.items():
        assert SPEC["natural"][condition]==pre+SPEC["question"]+"\n\n{article}"
    assert len(rows)==80 and len({r["location"] for r in rows})==20
    for i in range(0,len(rows),4):
        block = rows[i:i+4]
        assert len({r["options"] for r in block})==1
        assert len({len(r["article"]) for r in block})==1
        assert Counter("".join(r["confirmed"] for r in block))==dict.fromkeys("ABCD",2)
        assert len({r["article"] for r in block})==4
        for r in block:
            assert abs(r["x_chars"]-r["y_chars"])<=2
            assert len(set(r["confirmed"]))==2 and set(r["confirmed"]+r["other"])==set("ABCD")
            for option in r["options"].splitlines():
                assert r["article"].count(option[3:])==1
            for task in ("choice","natural"):
                assert len(prompt(r,task,"evidence"))==len(prompt(r,task,"neutral"))


if __name__=="__main__":
    rows = list(candidates())
    check(rows)
    late = list(updates(rows))
    assert Counter(r["probe"] for r in late[::2])==dict.fromkeys("ABCD",5)
    for a,b in zip(late[::2],late[1::2]):
        assert a["article"].replace("尚未确认","现已确认")==b["article"]
        assert set(b["confirmed"])-set(a["confirmed"]) == {a["probe"]}
    for name, records in (
        ("candidate_articles.csv",rows),
        ("candidate_updates.csv",late),
        ("prompt_examples.csv",[dict(scene=r["scene"],swap=r["swap"],first=r["first"],
                                      task=t,condition=c,prompt=prompt(r,t,c))
                                for r in rows[:4] for t in ("choice","natural") for c in PREFIX]
                                + [dict(scene=r["scene"],swap=r["swap"],first=r["first"],
                                        task="update_"+r["update"],condition=c,prompt=prompt(r,"update",c))
                                   for r in late[:2] for c in ("neutral","evidence")]),
    ):
        with (HERE/name).open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]))
            w.writeheader()
            w.writerows(records)
    print("Draft only. 20 scenes, 80 articles. Confirmed keys:", Counter(r["confirmed"] for r in rows))
    print("Lengths:", min(len(r["article"]) for r in rows),max(len(r["article"]) for r in rows))
