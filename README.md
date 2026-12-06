# AI Lead Responder

A lead who writes by website form, email or WhatsApp gets a reply within a minute,
answers two or three qualifying questions, is offered three real free slots, and
gets the call or showing booked. The lead is logged in the business's own software,
and the owner is alerted about hot leads.

Two example businesses show the same agent in two industries:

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

## Run the whole stack (Docker)

```sh
scripts/stack.sh up      # brain, n8n, Buildium mock and a public tunnel
scripts/stack.sh url     # the current public address
scripts/stack.sh logs buildium-mock
scripts/stack.sh down    # stop (data is kept in Docker volumes)
```

| Service | Address | What it is |
|---|---|---|
| brain | http://localhost:8100/health | The decision service |
| n8n | http://localhost:5679 | Workflows. First visit: create the n8n owner account yourself |
| buildium-mock | http://localhost:4010 | Buildium's published API spec served by Prism, answering with Maple Street's invented listings (`mocks/demo-data.json`) |
| tunnel | `scripts/stack.sh url` | Public https address so Meta can deliver WhatsApp messages to n8n |

- First start downloads Buildium's spec (`scripts/get_buildium_spec.py`) and makes `N8N_ENCRYPTION_KEY` in `.env`. Keep that key: n8n needs it to read saved credentials.
- **The tunnel address changes on every start.** Update the callback URL in Meta's WhatsApp settings after each restart. A named Cloudflare tunnel would fix this; not needed for the demo.
- Inside Docker, n8n reaches the brain at `http://brain:8100` and the mock at `http://buildium-mock:4010` (env `BRAIN_URL`, `BUILDIUM_URL`).

## Clio Manage Setup (Harbor Point)

1. Log in to Clio Manage (`https://app.clio.com`) and open **Developer Apps**:
   `https://app.clio.com/nc/#/developer_applications`
2. Click **Add / New App** and fill in:
   - **Website URL:** `https://example.com` (must be `https://`)
   - **Redirect URIs:** `http://127.0.0.1:5679/rest/oauth2-credential/callback` (Clio does not allow `localhost`)
   - **Permissions:** Select **Contacts** (Read + Write), **Matters** (Read + Write), and **Tasks** (Read + Write) — avoid "Select all" as restricted scopes can cause a save error.
3. Copy the **App Key** (`CLIO_CLIENT_ID`) and **App Secret** (`CLIO_CLIENT_SECRET`) into `.env`.
4. In `compose.yaml`, `N8N_EDITOR_BASE_URL` is set to `http://127.0.0.1:5679` (open n8n at `http://127.0.0.1:5679` so the browser session cookie matches the Clio OAuth2 callback).
5. In n8n (`http://127.0.0.1:5679`), open the `Harbor Point` workflow -> **Log lead in Clio** node -> create an **OAuth2 API** credential with:
   - **Grant Type:** `Authorization Code`
   - **Authentication:** `Body`
   - **Authorization URL:** `https://app.clio.com/oauth/authorize`
   - **Access Token URL:** `https://app.clio.com/oauth/token`
   - **Client ID / Secret:** from step 3, click **Save**, then click **Connect my account**.
6. The **New message?** node is set to `action == book` so a single clean Contact is created in Clio Manage when a consultation is booked.
