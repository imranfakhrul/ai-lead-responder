"""Sends test form leads to n8n's form webhook and prints each reply.

Usage:
  python3 scripts/replay.py fixtures/form/law_enquiry.json fixtures/form/law_details.json fixtures/form/pick_slot_2.json
Files are sent in order as one conversation: a file without business_id/email reuses the previous lead's.
Each file gets a fresh message_id unless it sets one (set one and send twice to test the duplicate check).
Each business has its own workflow and webhook, chosen from business_id. --url overrides it.
"""

import json
import sys
import time
import urllib.error
import urllib.request
import uuid

WEBHOOKS = {"harbor-point-law": "http://localhost:5679/webhook/harbor-point-lead",
            "maple-street-pm": "http://localhost:5679/webhook/maple-street-lead"}


def send(payload: dict, url: str) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, {"raw": body.decode()[:200]}


def main(argv: list[str]) -> int:
    url = None
    if "--url" in argv:
        i = argv.index("--url"); url = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__); return 2
    last: dict = {}
    for path in argv:
        p = json.load(open(path))
        for key in ("business_id", "email", "phone", "name"):
            if key not in p or p[key].startswith("(same"):
                if key in last:
                    p[key] = last[key]
        p.setdefault("message_id", str(uuid.uuid4()))
        started = time.time()
        status, body = send(p, url or WEBHOOKS[p["business_id"]])
        print(f"\n--- {path}  [{status}, {time.time() - started:.1f}s]")
        print(f"lead:  {p['message']}")
        if body.get("ok"):
            print(f"agent ({body['action']}): {body.get('reply')}")
            print(f"run log: http://localhost:8100/runs/{body['run_id']}")
        else:
            print(json.dumps(body, indent=2))
        last = p
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
