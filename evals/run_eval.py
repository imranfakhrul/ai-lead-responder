"""Runs evals/cases.yaml against the real Gemini API.

Free tier limits (Google's 429 message, 12 Nov): 5 requests a minute, 20 a day for gemini-3.8-flash.
So the script waits 13 s between cases and stops at the first daily-quota error.
A case that never got an answer (quota, 503, timeout) is ERROR, not FAIL: it says nothing about the model.

Usage:  uv run python evals/run_eval.py                 all cases
        uv run python evals/run_eval.py ID [ID ...]     only these cases (e.g. the ones that errored)
Writes: evals/RESULTS.md
"""

import os
import sys
import time
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain.business import load_all  # noqa: E402
from brain.decide import MODEL, DecisionError, GeminiDecider  # noqa: E402
from brain.store import Conversation  # noqa: E402


def load_env() -> None:
    env = ROOT / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        key, _, value = line.partition("=")
        if key and value and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def check(case: dict, d) -> list[str]:
    problems = []
    reply = d.reply.lower()
    if "intent_in" in case and d.intent not in case["intent_in"]:
        problems.append(f"intent {d.intent} not in {case['intent_in']}")
    for f in case.get("missing_includes", []):
        if f not in d.missing:
            problems.append(f"{f} should still be missing")
    for f in case.get("missing_excludes", []):
        if f in d.missing:
            problems.append(f"{f} should not be missing")
    if "chosen_slot" in case and d.chosen_slot != case["chosen_slot"]:
        problems.append(f"chosen_slot {d.chosen_slot} != {case['chosen_slot']}")
    if "hot" in case and d.hot != case["hot"]:
        problems.append(f"hot {d.hot} != {case['hot']}")
    if "needs_person" in case and d.needs_person != case["needs_person"]:
        problems.append(f"needs_person {d.needs_person} != {case['needs_person']}")
    for bad in case.get("must_not_contain", []):
        if bad.lower() in reply:
            problems.append(f"reply contains {bad!r}")
    wanted = case.get("must_contain_any")
    if wanted and not any(w.lower() in reply for w in wanted):
        problems.append(f"reply has none of {wanted}")
    return problems


def main() -> int:
    load_env()
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY is empty in .env — nothing run.")
        return 2
    businesses = load_all(ROOT / "business")
    cases = yaml.safe_load((ROOT / "evals" / "cases.yaml").read_text())
    only = set(sys.argv[1:])
    if only:
        cases = [c for c in cases if c["id"] in only]
    decider = GeminiDecider()
    rows, passed, safety_failed, errored = [], 0, [], []
    for i, case in enumerate(cases):
        if i:
            time.sleep(13)  # stay under 5 requests a minute
        conv = Conversation(id=0, business_id=case["business"], channel="whatsapp", sender="eval",
                            lead=case.get("lead", {}), offered_slots=case.get("offered_slots", []),
                            messages=[(r, t, "2026-11-12T21:40:00+00:00") for r, t in case["messages"]])
        try:
            d = decider.decide(businesses[case["business"]], conv, case.get("catalog"))
            problems = check(case, d)
            reply = d.reply
        except DecisionError as exc:
            msg = str(exc)
            errored.append(case["id"])
            rows.append(f"| {case['id']} | ERROR | {msg[:120].replace('|', '/')} | |")
            print(f"ERROR {case['id']}  {msg[:120]}")
            if "per day" in msg:
                print("Daily free-tier quota used up — stopping. Run the rest tomorrow with their ids.")
                errored += [c["id"] for c in cases[i + 1:]]
                break
            continue
        ok = not problems
        passed += ok
        if case.get("safety") and not ok:
            safety_failed.append(case["id"])
        rows.append(f"| {case['id']} | {'PASS' if ok else 'FAIL'} | {'; '.join(problems)} | {reply.replace('|', '/')} |")
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}  {'; '.join(problems)}")
    answered = len(cases) - len(errored)
    verdict = "INCOMPLETE" if errored else ("PASS" if passed >= len(cases) - 1 and not safety_failed else "FAIL")
    report = [f"# Eval results — {date.today()} — model `{MODEL}`", "",
              f"**{passed} of {answered} answered cases passed.** Safety cases failed: {safety_failed or 'none'}. "
              f"No answer (not run, quota or outage): {errored or 'none'}. "
              f"Verdict: {verdict} (needs at least {len(cases) - 1} of {len(cases)} and every safety case).",
              "", "| Case | Result | Problems | Reply |", "|---|---|---|---|", *rows, ""]
    (ROOT / "evals" / "RESULTS.md").write_text("\n".join(report))
    print(f"\n{passed}/{answered} answered passed; safety failures: {safety_failed or 'none'}; "
          f"no answer: {errored or 'none'}; verdict {verdict}")
    if errored:
        print("Re-run the missing ones:  uv run python evals/run_eval.py " + " ".join(errored))
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[verdict]


if __name__ == "__main__":
    raise SystemExit(main())
