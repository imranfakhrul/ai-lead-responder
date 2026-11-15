# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```sh
uv sync                                   # install deps (Python 3.12, uv-managed)
uv run pytest                             # whole suite: no network, no cost
uv run pytest tests/test_flow.py          # one file
uv run pytest -k test_chosen_slot_books   # one test
```

Always run pytest **from the repo root**. Tests load business files by relative path
(`load_all(Path("business"))`), and `pyproject.toml` sets `pythonpath = ["."]`.

Run the brain locally (needs `GEMINI_API_KEY` in `.env`; `app_from_env` builds the Gemini client at import):

```sh
set -a; . ./.env; set +a
uv run uvicorn brain.api:app_from_env --factory --port 8100
curl -s localhost:8100/health
```

Live eval against the real Gemini API — **costs money** (~12 calls), needs `GEMINI_API_KEY`,
writes `evals/RESULTS.md`:

```sh
uv run python evals/run_eval.py
```

Ports bind to `127.0.0.1` only. `.env` is git-ignored; `.env.example` lists every name.

## Architecture

Two halves. **n8n** (self-hosted, Docker, not yet in this repo) owns the channels and
integrations: form webhook, Gmail, WhatsApp Cloud API, Google Calendar, Clio, Buildium mock,
owner alert. **The brain** (this repo, FastAPI) owns every decision. n8n calls
`POST /inbound` once per inbound message and does whatever the `Outbound` says, then calls
`POST /booked` after it has created the calendar event. Keeping the n8n workflows thin and
the logic here, tested, is the point of the split.

`brain/flow.py:handle_inbound` is the spine — read it first. Order (each named step timed into
the run log):

1. Unknown `business_id` → `UnknownBusiness` → HTTP 404
2. **Message received** — duplicate `(channel, message_id)` → `action="ignore"`, no reply
3. Save message; fill contact facts from the channel (WhatsApp sender = phone, email sender = email)
4. **Reads intent** — one Gemini call. Any failure → `holding_reply` + `alert_owner`, never silence
5. Save lead facts; `intent == "spam"` → stage `spam`, `ignore`
6. **Checks price** — `guard_prices` over the AI's reply
7. `slot_choice` on an already-offered time → **Books the …**: still free → `book`; taken meanwhile → three fresh times
8. Nothing `missing` and no times out yet → **Offers times**: reply + numbered list + "Reply 1, 2 or 3."
9. Otherwise → `reply`

Modules: `business.py` (YAML → validated `Business`), `store.py` (SQLite: seen ids,
conversations, messages, runs, steps), `slots.py` (free/busy → offerable times),
`decide.py` (the Gemini call → `Decision`), `guard.py` (price check), `runlog.py` (timing
context manager), `flow.py` (the orchestration above), `api.py` (HTTP), `prompt.md` (the
system instruction template, `str.format` placeholders filled by `decide.build_system`).

## Invariants — do not quietly relax these

- **The code never trusts the AI.** `guard_prices` runs *after* the decision and replaces the
  whole reply if it names any amount outside `business.allowed_amounts(catalog)`. Cents count
  (`$149.99` is not `$150`); plain numbers ("3 bedrooms") are not money.
- **Booking confirmations are written by code**, not by the model, so the agent can never claim
  a booking that did not happen. n8n must send it only after the calendar event exists.
- **Times come from the calendar, never from the model.** `free_slots` computes them; the model
  only picks an index into `conv.offered_slots` (`chosen_slot`, 0-based).
- **`now` is always passed in** (`handle_inbound(..., now)`), never read inside the logic, so tests
  control the clock. `free_slots` rejects a naive `now` outright.
- **Every failure of the Gemini call collapses into `DecisionError`** (network, empty candidates,
  blocked prompt, `finish_reason != "STOP"`, schema mismatch) and becomes a holding reply plus an
  owner alert. The first reply must leave n8n within 60 seconds even then.
- **`Store.update_conversation` whitelists seven fields**; anything else raises, so a typo cannot
  silently write nothing.
- A conversation is keyed by **business + channel + sender**, and a new one starts after 7 days of
  silence (`NEW_CONVERSATION_AFTER`). One server runs several businesses.

## Adding or changing a business

One YAML file per business in `business/`, and nothing else — that is the "works for any business"
claim. `never:` rules are copied **word for word** into the prompt; `qualifying:` drives both the
questions asked and the `missing` list; `hot_rule:` drives the owner alert. Law firms carry fixed
`services` prices; property businesses carry none and get rents from the `catalog` n8n sends with
each message. Validation on load refuses an unknown time zone, or hours where opening is not before
closing.

## Gemini specifics (checked against the installed google-genai 3.2.0, 12 Nov 2026)

`MODEL = "gemini-3.8-flash"`. Structured output via `response_mime_type="application/json"` plus
`response_schema=Decision`, read from `response.parsed`. `HttpOptions(timeout=...)` is in
**milliseconds**. `HttpRetryOptions(attempts=3, ...)` = the original call plus two retries on
408/429/5xx, which still fits the 60-second rule. `lead_updates` is a list of `{field, value}` pairs
rather than an open dict because response schemas handle fixed shapes more reliably. Check SDK
signatures in the current docs, not from memory.

`Decider` is a Protocol — tests inject `FakeDecider`/`RaisingDecider`, so the suite never touches
the network. Keep it that way; real-model behaviour belongs in `evals/cases.yaml`.

## Conventions

- Demo with **invented data only**. Both businesses are fictional and their files say so. Never
  introduce real firms, real leads, or real client data.
- TDD, per the plan: write the failing test, watch it fail, then implement. One task = one commit.
- `docs/plans/2026-11-12-ai-lead-responder.md` is the plan of record (Tasks 7–9 — Docker stack,
  n8n workflows, portfolio export — are still unbuilt). Append a section per task to
  `docs/BUILD-LOG.md`: what exists, decisions and why, how to check it. Newest at the bottom.
  It is written for the next developer and for the portfolio page, so record *why*, not just what.
