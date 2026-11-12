# AI Lead Responder

A lead who writes by website form, email or WhatsApp gets a reply within a minute,
answers two or three qualifying questions, is offered three real free slots, and
gets the call or showing booked. The lead is logged in the business's own software,
and the owner is alerted about hot leads.

**Demo with invented data.** Two fictional businesses show the same agent in two industries:

| Business | Industry | Software |
|---|---|---|
| Harbor Point Immigration Law (`business/harbor-point-law.yaml`) | Immigration law | Clio Grow + Clio Manage |
| Maple Street Property Management (`business/maple-street-pm.yaml`) | Property management | Buildium (mock server built from Buildium's published API spec) |

## How it is built

- **n8n** handles the channels and integrations: form, Gmail, WhatsApp, Google Calendar, Clio, Buildium.
- **The brain** (Python, FastAPI) makes every decision: duplicate check, conversation state,
  the Gemini call, the price guard, slot choice and a timed run log.

Plan: `docs/plans/2026-11-12-ai-lead-responder.md`. Case studies: `docs/case-studies-lead-responder.md`.

## Run the tests

```sh
uv sync
uv run pytest
```

## Settings

Copy `.env.example` to `.env` and fill it in yourself. `.env` is never committed.
