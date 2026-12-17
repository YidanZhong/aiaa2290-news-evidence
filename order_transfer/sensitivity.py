"""Review-dependent sensitivity. Restore only the initial I scores of three new reads."""
from analyze import (DEFAULTS, HERE, ROOT, index, reconstruct, require, rows, save_csv, score,
                     tables)


FIELDS = ("status","D","M","Q","W","I","F1","F2","B")
RECHECK = {"O045","O090","O102"}


def sensitivity():
    data = reconstruct(*DEFAULTS)
    a,b,final = [index(rows(p),["blind_id"]) for p in
                 (ROOT/"ratings/order_a/ratings.csv", ROOT/"ratings/order_b/ratings.csv",DEFAULTS[1])]
    require(a.keys()==b.keys()==final.keys() and len(a)==158, "Wrong coding sets")
    diffs = {(bid,f) for (bid,) in a for f in FIELDS if a[bid,][f]!=final[bid,][f]}
    require(all(a[k][f]==b[k][f] for k in a for f in FIELDS), "Initial codes differ")
    require(diffs=={(bid,"I") for bid in RECHECK},"Review differences beyond the three stated items")
    alternate = []
    for r in data:
        item = r.copy()
        if item["blind_id"] in RECHECK:
            k=item["blind_id"],
            require(item["model"]=="gemma" and item["cue"]=="evidence" and
                    item["order"]=="simulation_first" and item["I"]==1 and a[k]["I"]=="0",
                    "Unexpected changed item")
            values=score(a[k])
            values.pop("too_long")
            item.update(values)
        alternate.append(item)
    variants = {"adjudicated":tables(data), "initial_I":tables(alternate)}
    results=[]
    for variant,out in variants.items():
        for effect in out["effects"]:
            if effect["metric"]!="joint":
                continue
            m,c=effect["model"],effect["contrast"]
            cell = {r["order"]:r for r in out["counts"] if r["model"]==m and r["cue"]==c}
            record=dict(coding=variant,**effect)
            for order in ("fact_first","simulation_first"):
                record[order]=cell[order]["joint"] if cell else ""
                record[order+"_N"]=cell[order]["joint_N"] if cell else ""
            results.append(record)
            print(variant,m,c,effect["delta_pp"],effect["lower_pp"],effect["upper_pp"])
    save_csv(HERE/"summary/sensitivity.csv",results)
    save_csv(HERE/"summary/reviewed_answers.csv",[r for r in data if r["blind_id"] in RECHECK|{"O003"}])
    save_csv(HERE/"summary/scene11_H.csv",[r for r in data if r["model"]=="qwen" and r["scene"]==11])
    return results


if __name__=="__main__":
    sensitivity()
