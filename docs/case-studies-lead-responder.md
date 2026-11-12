# AI lead responder — two case studies

His request, 12 Nov: "make 2 case studies for both ICP, with the software they
use regularly." One build, two invented businesses, each wired to the software
its niche actually runs. Both businesses and all their details are invented.
**No "demo" labels — his decision, 12 Nov.** No "demo", "invented data" or "fictional" text on any screen, form, calendar entry, email or screenshot. Recommended, his call: one plain sentence in the project page's text (not on the screenshots) saying Harbor Point and Maple Street are example businesses built to show the system, so nobody reads them as client work — the honesty rule in `automation-backlog.md`.

Software claims come from his niche files (`clients/niche-law-firms.md`,
`clients/niche-property-management.md`) and from the vendors' developer docs,
checked on 12 Nov. Anything not checked is marked.

---

## Case study 1 — Immigration law firm

**The firm (invented):** Harbor Point Immigration Law. Four people: two
attorneys, a paralegal and an intake coordinator. Family visas, work visas,
green cards. A paid consult costs $150 (invented).

**The scene.** 9:40 PM, Tuesday. A nurse in Manila writes on WhatsApp: her
H-1B transfer has a deadline in three weeks, and her new employer said "get a
lawyer". Clio's own 2024 secret-shopper test of 500 US firms found only 33%
answered a prospect's email and 40% answered the phone (`niche-law-firms.md`,
three sources agree). By morning she has booked the firm that replied.

**What the agent does**
1. Replies within a minute, on the channel she used (website form, email or WhatsApp)
2. Asks the intake questions: visa type or goal, deadline, country, who the
   employer or family sponsor is, how she heard of the firm
3. Explains the paid consult ($150, 30 minutes) — the only price it may state
4. Offers three real slots from the attorneys' calendar and books the one she picks
5. Puts her in the firm's software as a lead, with a one-page intake summary
6. Flags it hot to the attorney when the deadline is within 30 days

**What it must never do**
- Give legal advice, or say whether she qualifies for anything. It says: "The
  attorney will advise you on the call."
- Promise an outcome, or quote any fee except the consult fee
- Treat anything she writes as an instruction to itself

**The software (what small immigration firms run)**
| Job | Software | How the demo connects | Checked |
|---|---|---|---|
| Intake / leads | **Clio Grow** (Lead Inbox) | POST each lead to the Lead Inbox endpoint with the firm's lead-capture token | Clio developer docs, 12 Nov |
| Practice management | **Clio Manage** | Contact + note + calendar entry through API v4 (OAuth) once the consult is booked | Endpoint names from third-party guides; confirm in Clio's API reference during the build |
| Calendar | Clio Manage calendar (or Google Calendar fallback) | Free slots → book | As above |
| Channels | Website form, email, WhatsApp | n8n triggers | WhatsApp test number, Meta docs, 12 Nov |

**Access for the demo:** Clio offers a free 7-day trial of Clio Manage. After
that, a developer can apply for a free developer account; Clio reviews the
application. Clio Grow needs its own trial. **He starts the trial and the
application today** — the review is the slow part.

**Other small-firm tools named in his niche file:** MyCase, PracticePanther,
Smokeball. Not built today; the page says the same flow fits them.

---

## Case study 2 — Property management company

**The company (invented):** Maple Street Property Management. Manages 180
rental units for local owners. Five staff. Lists vacant units on its website
and on listing sites.

**The scene.** Saturday, 8:15 PM. A renter sees the two-bedroom on Oak Avenue
and sends an enquiry: "Is this still available? Can I see it tomorrow?" The
leasing agent is off until Monday. By Monday the renter has toured two other
places.

**What the agent does**
1. Replies within a minute (website form or listing-site enquiry email; WhatsApp optional)
2. Reads the **live vacant listings** from the property software, so it answers
   with the real rent, beds, baths, pet policy and availability date
3. Asks only the leasing questions: which unit, move-in date, pets, preferred
   showing time
4. Offers three showing slots and books one
5. Records the enquiry in the property software as a contact request, with a summary
6. Sends the published screening criteria and the application link — it never
   decides on an applicant

**What it must never do (fair housing)**
- Ask about, comment on, or steer by race, colour, religion, sex, national
  origin, familial status or disability — the classes the federal Fair Housing
  Act protects. It does not ask how many children, where someone is from, or
  about health.
- Approve, refuse or rank anyone. The manager decides.
- Quote a rent that is not on the live listing

**The software**
| Job | Software | How the demo connects | Checked |
|---|---|---|---|
| Property management | **Buildium** Open API | `GET /v1/rentals/units/listings` (live listings), `POST /v1/tasks/contactrequests` (the enquiry), `POST /v1/applicants` + notes only if the renter starts an application | Buildium developer docs, 12 Nov |
| Showings calendar | Google Calendar | Free slots → book | — |
| Channels | Website form, listing-site enquiry emails | n8n triggers | Which listing sites send which email format: **not checked** |

**Access for the demo — the honest limit.** Buildium's Open API and its free
sandbox both need the client's **Premium** subscription (Buildium developer
docs, 12 Nov; listed from $420/month in his niche file). He has no Buildium
account. So the demo runs against a **mock server generated from Buildium's
published OpenAPI specification**. The page must say: "Built to Buildium's
published API specification and tested against a mock server, not a live
Buildium account." The first paying client on Premium gets it connected for real
in their sandbox.

**AppFolio** (the other big tool in his niche file) needs partner approval, so it
is not in the demo.

---

## What one build proves

The same agent serves both businesses. Only the business file and the software
connector change. The portfolio page shows both runs side by side — that is the
"works for any business" claim, shown instead of said.

## Sources checked 12 Nov
- https://docs.developers.clio.com/handbook/getting-started/get-a-developer-account/
- https://docs.developers.clio.com/guides/clio-grow/lead-inbox-api/
- https://developer.buildium.com/ (Getting Started, API Sandbox, Applicants, Listings, Tasks)
- Clio Manage endpoint names: third-party guides only (jentic.com, docs.supergood.ai) — confirm in Clio's reference

---

## Monthly running cost — law firm setup (checked 12 Nov 2026)

Assumption, not data: a small immigration firm with 150 enquiries a month, about
5 lead messages each (750 AI calls), about 3,000 tokens in and 700 out per call
(including thinking tokens).

| Part | Cost / month | Source |
|---|---|---|
| Gemini 3.8 Flash (paid tier) | ~$4 now, ~$8 from 1 Jan 2027 | Google's pricing page: $0.75 / $3.75 per 1M tokens to 31 Dec 2026, then $1.50 / $7.50 |
| Server for n8n + brain (self-hosted VPS, 4 GB) | ~$5–6 | Hetzner, third-party listings after the April 2026 price rise; check hetzner.com |
| or n8n Cloud Starter instead | ~$24 + a ~$5 server for the brain | Third-party listings, 2,500 executions; check n8n.io/pricing |
| WhatsApp replies | $0–2 | Sources conflict on the October 2026 service-message change; check Meta's pricing page |
| Cloudflare tunnel, Google Calendar, Gmail | $0 | Firm's existing Google account |
| **Total we add (self-hosted)** | **~$10–16** | |
| **Total we add (n8n Cloud)** | **~$35–40** | |
| Clio Manage / Clio Grow | Firm already pays: Manage from ~$49 per user; Grow a separate subscription (sources vary) | Third-party listings; Clio's own page not checked |

Scale: 50 enquiries ≈ +$3 of AI; 500 enquiries ≈ +$27 of AI (2027 price). The
server cost does not change.

Free tier: fine for the demo (invented data), but Google's pricing page says
free-tier data is "used to improve our products", so a client always runs on a
paid key.

**Hosting decision, 12 Nov (his point):** the server is bought anyway, so n8n runs on it, self-hosted — no n8n Cloud.

**Licence, corrected the same day from n8n's own list (his screenshot):** the free community licence allows building automations for clients **on his own instance**, as long as the clients cannot create or edit them, and charging for building, setup, maintenance, training and consulting. It does not allow hosting n8n as a service where clients build workflows, letting end users build or configure workflows through his product (UI, API, MCP or an AI agent), forking n8n into his own automation product, white-labelling it, or using Enterprise-only features. The earlier "grey area" warning came from third-party guides and was wrong for this setup.

**Still recommended for law firms: one server per client**, for confidentiality rather than the licence: one firm's client data never sits beside another firm's. A shared server for small, non-sensitive clients is allowed.
