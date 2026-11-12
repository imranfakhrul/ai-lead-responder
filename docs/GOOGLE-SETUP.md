# Google setup — Cloud Console, Gmail, Calendar and the Gemini API key

Written 12 Nov 2026. Account for everything: **fakhrulagency@gmail.com**.
Never paste a key or secret into a chat — type it into `.env` or n8n yourself.
Menu names in Google Cloud change often; if a name below differs, look for the nearest match.

Sources: n8n's Google OAuth docs (redirect URL, test users, Custom OAuth for self-hosted n8n), Google's Gemini pricing page (free and paid tiers). Exact Cloud Console menu names come from guides, not checked click by click.

## Part 1 — Google Cloud project (5 min)

1. Open https://console.cloud.google.com signed in as fakhrulagency@gmail.com
2. Top bar → project picker → **New project** → name `fakhrul-agency-demos` → **Create** → select it

## Part 2 — Turn on three APIs (3 min)

https://console.cloud.google.com/apis/library → search each, click it, **Enable**:
- **Google Calendar API** — lead responder: free times and bookings
- **Gmail API** — lead responder: the email channel
- **Google Search Console API** — SEO engine

## Part 3 — Consent screen (5 min)

**APIs & Services → OAuth consent screen** (newer name: **Google Auth Platform**)
1. **Get started** / Branding: app name `Fakhrul Agency Demos`, support email fakhrulagency@gmail.com, developer contact fakhrulagency@gmail.com
2. **Audience**: **External**. It starts in **Testing** — leave it there
3. **Test users** → **Add users** → fakhrulagency@gmail.com → Save. Only test users can sign in; anyone else sees "access denied"
4. Do not press "Publish app" — publishing needs Google's review and is not needed

## Part 4 — Two OAuth clients (5 min)

**Clients** (or Credentials → Create credentials → OAuth client ID)

**Client A — for n8n (lead responder)**
- Type: **Web application**, name `n8n lead responder`
- Authorized redirect URI: `http://localhost:5679/rest/oauth2-credential/callback`
  (n8n runs on port 5679 in this project. When the n8n credential screen opens in Task 8, copy the exact "OAuth Redirect URL" it shows and check it matches character for character — a mismatch gives `redirect_uri_mismatch`)
- Create → copy **Client ID** and **Client secret** → keep them for n8n's Google credential (Task 8). Not needed in `.env`

**Client B — for the SEO engine**
- Type: **Web application**, name `seo engine`
- Authorized redirect URI: `http://localhost:8200/auth/callback` (the SEO engine's web page runs on port 8200). When the demo is hosted, add its address too, e.g. `https://<demo address>/auth/callback`
- Why Web, not Desktop (changed 12 Nov): the SEO engine now has a web page with a fixed address, so it needs the Web type and an exact redirect address. Desktop was for a command-line-only tool
- Create → **Download JSON** → save as `~/projects/ai-seo-engine/secrets/client_secret.json` when that project exists

## Part 5 — Gemini API key (3 min)

1. https://aistudio.google.com signed in as fakhrulagency@gmail.com → **Get API key** → **Create API key** → choose project `fakhrul-agency-demos`
2. Copy it into `~/projects/ai-lead-responder/.env` → `GEMINI_API_KEY=...`
3. **Free or paid?** (Google's pricing page, 12 Nov 2026)
   - Lead responder demo (`gemini-3.8-flash`): the **free tier works**. Free-tier data is "used to improve our products" — fine for invented demo data, never for client data
   - **His decision, 12 Nov: free tier for both apps.** The SEO engine's writer uses `gemini-3.8-flash` (free); its AI-answer check is parked, because Google Search grounding is not on the free tier
   - Going paid later: AI Studio → the key's project → **Set up billing** → he adds the card himself

## Part 6 — Gmail and Calendar (5 min)

- **Gmail** (fakhrulagency@gmail.com): create labels `Harbor Point leads` and `Maple Street leads`
- **Google Calendar** (same account): **Other calendars → + → Create new calendar** → `Harbor Point Immigration Law`, then `Maple Street Property Management`, both time zone **(GMT-05:00) Eastern Time - New York**

## Done when

- [ ] Project `fakhrul-agency-demos` exists, with Calendar, Gmail and Search Console APIs enabled
- [ ] Consent screen in Testing, with fakhrulagency@gmail.com as a test user
- [ ] Client A (Web, redirect URI on port 5679) — ID and secret kept safe
- [ ] Client B (Web, redirect URI on port 8200) — JSON downloaded
- [ ] `GEMINI_API_KEY` in the lead responder's `.env`
- [ ] Two Gmail labels and two business calendars
