"""Audit completed batches, then export condition-masked review packets of 20 rows."""
import argparse
from plan import HERE, build, check, csv_rows, order, save_csv
from run import MODELS, batch, protocol


def stats(entry, limit, prefix):
    fields = dict(chars="", too_long="", prompt_tokens="", completion_tokens="", elapsed_s="")
    if entry:
        usage = entry["runtime_info"]["usage"]
        fields.update(chars=entry["chars"], too_long=int(entry["chars"] > limit),
                      prompt_tokens=usage["prompt_tokens"], completion_tokens=usage["completion_tokens"],
                      elapsed_s=entry["elapsed_s"])
    return {prefix+k: v for k, v in fields.items()}


def export(folder, setup, runs):
    inputs, tasks, messages = setup
    hidden = []
    for (writer, reader), (drafts, answers) in runs.items():
        for task in tasks:
            case = inputs[task["draft"]]
            d = drafts.get(task["draft"], {})
            a = answers.get(task["call_id"], {})
            article, answer = d.get("output", ""), a.get("output", "")
            error = ("writer" if not d else "reader" if not a else "")
            row = dict(F1=case["F1"], F2=case["F2"], article=article, answer=answer)
            key = dict(writer=writer, reader=reader, **task, scene_rank=case["scene_rank"],
                       arm=case["arm"], clip=case["clip"], missing_stage=error,
                       both_titles=int(all(t in article for t in ["已确认事实","模拟画面"])) if d else "",
                       **stats(d, 100, "draft_"), **stats(a, 60, "answer_"))
            hidden.append((order("mask", writer+"|"+reader+"|"+task["call_id"]), row, key))
    check(len(hidden) == 180*len(runs) == len({x[0] for x in hidden}), "Key count")
    keys, packets = [], {}
    for n, (_, row, key) in enumerate(sorted(hidden), 1):
        blind_id = f"J{n:03}"
        filename = f"batch_{1+(n-1)//20:02}.csv"
        keys.append(dict(blind_id=blind_id, packet=filename, **key))
        packets.setdefault(filename, []).append(dict(blind_id=blind_id, **row))
    save_csv(folder/"private/key.csv", keys)
    for name, rows in packets.items():
        check(len(rows) == 20, "Short review packet")
        path = folder/"blind"/name
        save_csv(path, rows)
        check(csv_rows(path) == rows, "Review packet failed to round-trip")
    print(len(keys), "mapped chains across", len(packets), "label-masked packets.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", nargs="+", choices=MODELS, help="Pool same-model chains for review")
    p.add_argument("--reader", choices=MODELS, help="Export one optional cross-reader batch separately")
    args = p.parse_args()
    check(len(set(args.models)) == len(args.models), "Duplicate model")
    if args.reader:
        check(len(args.models) == 1 and args.reader != args.models[0], "Specify one different writer")
    setup = build()
    manifest = protocol(*setup)
    runs = {}
    for writer in args.models:
        reader = args.reader or writer
        runs[writer, reader] = batch(writer, reader, *setup, manifest)
    out = HERE if not args.reader else HERE/("cross_"+writer+"_"+reader)
    export(out, setup, runs)
