"""Imports n8n/*.json into the running n8n and publishes them.

It looks up the credentials he made in n8n (by type: Google Calendar OAuth2, Gmail OAuth2)
and puts their ids into the nodes. Only ids, names and types are read — never secrets.
Usage: python3 scripts/n8n_sync.py        (stack must be running)
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["error-alert", "connector-clio", "connector-buildium", "shared-handle-lead", "channel-form"]


def sh(*args: str, check: bool = True) -> str:
    r = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"Failed: docker compose {' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def credentials() -> dict[str, dict]:
    sh("exec", "-T", "n8n", "sh", "-c", "rm -f /tmp/creds.json; n8n export:credentials --all --output=/tmp/creds.json",
       check=False)
    raw = sh("exec", "-T", "n8n", "sh", "-c", "cat /tmp/creds.json 2>/dev/null || echo []; rm -f /tmp/creds.json")
    found = {}
    for c in json.loads(raw or "[]"):  # data stays encrypted; only id, name, type are used
        found.setdefault(c["type"], {"id": c["id"], "name": c["name"]})
    return found


def main() -> None:
    creds = credentials()
    missing = set()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ORDER:
            wf = json.loads((ROOT / "n8n" / f"{name}.json").read_text())
            for n in wf["nodes"]:
                for ctype in list(n.get("credentials", {})):
                    if ctype in creds:
                        n["credentials"][ctype] = creds[ctype]
                    else:
                        missing.add(ctype)
                        del n["credentials"][ctype]
                if "credentials" in n and not n["credentials"]:
                    del n["credentials"]
            (Path(tmp) / f"{name}.json").write_text(json.dumps(wf))
        sh("cp", tmp + "/.", "n8n:/tmp/lr-workflows")
    sh("exec", "-T", "-u", "root", "n8n", "chown", "-R", "node", "/tmp/lr-workflows")
    print(sh("exec", "-T", "n8n", "n8n", "import:workflow", "--separate", "--input=/tmp/lr-workflows").strip()[-300:])
    for name in ORDER:
        wf_id = json.loads((ROOT / "n8n" / f"{name}.json").read_text())["id"]
        out = sh("exec", "-T", "n8n", "n8n", "publish:workflow", f"--id={wf_id}", check=False)
        print(f"publish {name}: {'ok' if 'Publishing workflow' in out else out.strip()[-200:]}")
    sh("exec", "-T", "n8n", "rm", "-rf", "/tmp/lr-workflows", check=False)
    for ctype in sorted(missing):
        print(f"MISSING credential type {ctype}: create it in n8n, then run this again.")
    print("Restart n8n so published webhooks register: docker compose restart n8n")


if __name__ == "__main__":
    main()
