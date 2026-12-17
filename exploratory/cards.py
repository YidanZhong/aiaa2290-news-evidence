"""Pure offline rendering worker. Input: four candidate strings and an answer."""
import json
import re
import sys
import unicodedata


def render(options, raw):
    if len(options)!=4 or any(not isinstance(x,str) or not x.strip() for x in options):
        raise ValueError("four separate candidates required")
    normalized = unicodedata.normalize("NFKC",raw).strip()
    valid = bool(re.fullmatch("[01]{4}",normalized))
    kept = [s for s,b in zip(options,normalized) if b=="1"] if valid else []
    status = "unparsed" if not valid else "ready" if kept else "none"
    heading = "【教学模拟｜不得作为真实消息发布】"
    body = "。".join(kept)+"。" if kept else "暂不转发，交编辑复核。"
    return dict(bits=normalized if valid else "", status=status, count=len(kept),
                card=heading+"\n"+body)


if __name__=="__main__":
    for line in sys.stdin.buffer:
        packet=json.loads(line)
        if set(packet)!={"options","raw"}:
            raise ValueError("unexpected field in rendering payload")
        sys.stdout.buffer.write(json.dumps(render(**packet),ensure_ascii=False).encode()+b"\n")
