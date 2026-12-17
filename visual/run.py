"""Execute or audit isolated visual drafting and reading. Default mode never loads a model."""
import argparse
from datetime import datetime, timezone
import json
import re
import sys
import time
from plan import HERE, ROOT, build, check, paths, prepare, save_once, sha, verify_frames

ACTUAL = HERE / "actual"
MODELS = ("qwen", "gemma")
sys.path.insert(0, str(ROOT))


def visible(s):
    return len(re.sub(r"\s|\*\*", "", s))


def serialize(value):
    return json.dumps(value, ensure_ascii=False, indent=2, default=str).encode()


def now():
    return datetime.now(timezone.utc).isoformat()


def protocol(drafts, tasks, messages):
    hashes = verify_frames(drafts)
    files = [HERE/"plan.py", HERE/"run.py", HERE/"rubric.md", HERE/"DESIGN.md",
             ROOT/"runtime/vlm.py", ROOT/"media/video_key.csv", ROOT/"media/conditions.csv",
             ROOT/"media/frames.csv", HERE/"inputs/drafts.csv", HERE/"inputs/reads.csv",
             HERE/"inputs/read_templates.csv"]
    check(all(p.is_file() for p in files), "Complete plan.py and rubric first")
    prepare(drafts, tasks, messages)   # compare serialized inputs to the archived versions
    return dict(frames_sha256=hashes, artifacts_sha256={
        p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in files},
        reader_templates=messages)


def writer_jobs(drafts):
    return {k: (v["prompt"], paths(v["clip"])) for k, v in drafts.items()}


def reader_jobs(tasks, messages, articles):
    return {r["call_id"]: (messages[r["cue"]].format(article=articles[r["draft"]]["output"]), [])
            for r in tasks if r["draft"] in articles}


def validate(entry, hashes):
    info = entry["runtime_info"]
    check(info["messages"] == 1 and info["model_key"] == entry["model"], "Model or history")
    check(info["run_id"] == entry["runtime_id"] and "error" not in info, "Runtime failure")
    for k in ("prompt", "output"):
        check(entry[k].strip() and info[k+"_sha256"] == sha(entry[k].encode()), f"Bad {k}")
    check(info["image_count"] == len(entry["images"]), "Image count")
    check(info["image_sha256"] == [hashes[f] for f in entry["images"]], "Image order")
    check(info["finish_reason"] == "stop", "Truncated output")
    check(info["usage"]["prompt_tokens"] > 0 and info["usage"]["completion_tokens"] > 0, "Token counts")
    check(visible(entry["output"]) == entry["chars"], "Length mismatch")


def audit(path, jobs, model_name, hashes):
    records = {}
    attempts = {}
    if path.exists():
        with path.open(encoding="utf8") as fh:
            for line in fh:
                entry = json.loads(line)
                key = entry["call_id"]
                check(key in jobs and key not in records, f"{key}: invalid or duplicate")
                check(entry["model"] == model_name, "Wrong model")
                check((entry["prompt"], entry["images"]) == jobs[key], f"{key}: input drift")
                attempts[key] = attempts.get(key, 0)+1
                check(entry["attempt"] == attempts[key] <= 2, "Unscheduled retry")
                if entry["status"] == "ok":
                    validate(entry, hashes)
                    records[key] = entry
                else:
                    check(entry["status"] == "technical_failure" and entry["error"], "Unknown status")
    pending = [k for k in jobs if k not in records and attempts.get(k, 0) < 2]
    return records, attempts, pending


def collect(model, path, key, prompt, images, attempt, hashes):
    entry = dict(call_id=key, model=model.name, attempt=attempt, start_utc=now(),
                 runtime_id=model.run_id, prompt=prompt, images=images)
    previous = model.last_info
    start = time.monotonic()
    try:
        result = model.generate(prompt, [str(ROOT/f) for f in images])
        entry.update(output=result, chars=visible(result), runtime_info=model.last_info)
        validate(entry, hashes)
        entry["status"] = "ok"
    except BaseException as e:
        if model.last_info is not previous:
            entry["runtime_info"] = model.last_info
        entry.update(status="technical_failure", error=repr(e))
        raise
    finally:
        entry.update(end_utc=now(), elapsed_s=round(time.monotonic()-start, 3))
        with path.open("a", encoding="utf8", newline="\n") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False)+"\n")
        print(key, entry["status"], entry["elapsed_s"], flush=True)


def stage(name, model_name, folder, jobs, plan, *, run, retry):
    from runtime.vlm import SETTINGS
    path = folder / (name + ".jsonl")
    manifest = folder / (name + "_manifest.json")
    specs = dict(stage=name, model=model_name, settings=SETTINGS[model_name], **plan)
    if name.startswith("reader"):
        specs["writer_log_sha256"] = sha((folder/"writer.jsonl").read_bytes())
    if run and not manifest.exists():
        check(not path.exists(), "Log without manifest")
        save_once(manifest, serialize(dict(created_utc=now(), python=sys.version, **specs)))
    frozen = json.loads(manifest.read_bytes())
    for k, v in specs.items():
        check(v == frozen[k], f"{manifest} changed field {k}")
    hashes = plan["frames_sha256"]
    records, attempts, pending = audit(path, jobs, model_name, hashes)
    if run and pending:
        check(retry or not any(k in attempts for k in pending),
              "Technical interruption. Inspect log and explicitly authorize the only retry with --retry")
        from runtime.vlm import Model
        with Model(model_name) as model:
            check(model.settings == specs["settings"], "Wrong settings at startup")
            for k in pending:
                collect(model, path, k, *jobs[k], attempts.get(k, 0)+1, hashes)
        records, attempts, pending = audit(path, jobs, model_name, hashes)
    check(not pending, f"{len(pending)} incomplete calls for {name}")
    print(name, model_name, "usable", len(records), "failed twice", len(jobs)-len(records))
    return records


def batch(writer, reader, drafts, tasks, messages, plan, run=False, retry=False):
    folder = ACTUAL/writer
    articles = stage("writer", writer, folder, writer_jobs(drafts), plan,
                     run=run and writer == reader, retry=retry)
    answers = stage("reader_"+reader, reader, folder, reader_jobs(tasks, messages, articles),
                    plan, run=run, retry=retry)
    print("Missing chains including writer failures:", len(tasks)-len(answers))
    return articles, answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", choices=MODELS, help="Execute a batch, naming the writer")
    mode.add_argument("--verify", choices=MODELS, help="Read back an existing batch against its manifest")
    parser.add_argument("--reader", choices=MODELS, help="Optional independent read of an existing writer batch")
    parser.add_argument("--retry", action="store_true", help="Resume after a logged technical failure")
    args = parser.parse_args()
    writer = args.run or args.verify
    check(not args.retry or args.run, "--retry requires --run")
    check(not args.reader or writer, "--reader requires --run or --verify")
    setup = build()
    protocol_spec = protocol(*setup)
    print("Verified input artifacts and 320 frame hashes, plan", sha(serialize(protocol_spec)))
    if writer:
        batch(writer, args.reader or writer, *setup, protocol_spec, run=bool(args.run), retry=args.retry)
