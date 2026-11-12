# Going live with a real Buildium client

Written 12 Nov 2026. Source: Buildium's own API docs (the "Getting Started" text inside the spec at developer.buildium.com).

## Before you agree to the job
- Ask which Buildium plan they are on. **The Open API needs a Premium subscription.** Not Premium → they upgrade (their cost), or the lead goes to their team by email or a sheet instead of into Buildium.
- Ask who in their company is a Buildium **administrator**. Only an administrator can turn on the API and create keys.

## What the client's administrator does (you can guide them on a call; they click)
1. **Turn on the API:** Settings → Application settings → System preferences → Api settings → turn on **Open API** → Save.
2. **Create a key:** Settings → Developer Tools → **Create API Key** → name it (e.g. "Lead responder") → tick only what the agent needs:
   - rental listings: read
   - tasks / contact requests: read and write
   - applicants: write (if applicants are created)
3. The secret is shown **once only**. They put the client ID and secret straight into n8n's credential screen themselves, or send them through a password manager's secure share. Never by email or chat.

## Sandbox first
- A free **sandbox account** comes with Premium: a separate copy of Buildium where tests cannot touch real tenants or money.
- Base URLs: sandbox `https://apisandbox.buildium.com/`, live `https://api.buildium.com/`.
- Order: mock (this repo) → their sandbox (with sandbox keys) → their live account.

## What changes in this project
- `BUILDIUM_URL` in `compose.yaml`: `http://buildium-mock:4010` → the sandbox URL, then the live URL.
- The Buildium credential in n8n: the client's keys (headers `x-buildium-client-id`, `x-buildium-client-secret`).
- `business/<client>.yaml`: their hours, rules and services.
- The workflows stay the same. The mock is built from the same spec, so the requests already match.
- Remove the `buildium-mock` service from that client's stack.
