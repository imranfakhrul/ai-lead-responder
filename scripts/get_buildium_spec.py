"""Download Buildium's published OpenAPI spec and build the demo mock's spec.

Writes mocks/buildium-openapi.json (Buildium's spec as published) and
mocks/buildium-demo.json (the same spec with Maple Street's invented listings from
mocks/demo-data.json set as response examples, so Prism answers with them).

developer.buildium.com is a Redoc page with the spec embedded in `__redoc_state`.
The spec is Buildium's, so it is downloaded, not committed.
Usage: python3 scripts/get_buildium_spec.py
"""

import json
import urllib.request
from pathlib import Path

MOCKS = Path(__file__).resolve().parent.parent / "mocks"
OUT = MOCKS / "buildium-openapi.json"
DEMO = MOCKS / "buildium-demo.json"
NEEDED = ["/v1/rentals/units/listings", "/v1/tasks/contactrequests", "/v1/applicants"]


def main() -> None:
    req = urllib.request.Request("https://developer.buildium.com/", headers={"User-Agent": "spec-fetch"})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
    start = html.index("{", html.index("__redoc_state"))
    spec = json.JSONDecoder().raw_decode(html[start:])[0]["spec"]["data"]
    missing = [p for p in NEEDED if p not in spec["paths"]]
    if missing:
        raise SystemExit(f"Spec downloaded but these endpoints are missing: {missing}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(spec))
    print(f"{spec['info']['title']} {spec['info']['version']}: {len(spec['paths'])} paths -> {OUT}")
    build_demo(spec)


def build_demo(spec: dict) -> None:
    data = json.loads((MOCKS / "demo-data.json").read_text())
    paths = spec["paths"]

    def set_example(path: str, method: str, code: str, example) -> None:
        paths[path][method]["responses"][code]["content"]["application/json"]["example"] = example

    set_example("/v1/rentals/units/listings", "get", "200", data["listings"])
    set_example("/v1/tasks/contactrequests", "post", "201", data["contact_request_created"])
    set_example("/v1/applicants", "post", "201", data["applicant_created"])
    DEMO.write_text(json.dumps(spec))
    print(f"Demo spec with {len(data['listings'])} invented listings -> {DEMO}")


if __name__ == "__main__":
    main()
