# Website chat instead of the static form — plan, 16 Nov 2026

## Why

His point (16 Nov): the lead responder is a receptionist, so the website should
talk, not show an old form. People don't hand over their details before they
know the price or whether the firm handles their case. A chat lets them ask
first; the details step comes when they are ready to book.

## His decisions (16 Nov)

- **When to ask for details:** an early, soft, optional email ask ("in case we
  get cut off"), then the full details form after they tap a time.
- **Both demo sites:** Harbor Point (consults) and Maple Street (showings).
- **The old form is replaced on the demo pages.** The `form` channel stays in
  the app, so a client who wants a plain form can still have one.
- **No live public demo yet.** That needs a fixed tunnel and an AI spend cap
  first. Screenshots and a short video for the case studies.

## The visitor's story

1. Lands on the demo page. A chat bubble: "Hi, I'm the Harbor Point
   assistant. Ask me anything about your immigration case."
2. Chats freely. Same AI, same rules as WhatsApp: no legal advice, prices
   checked by code, the off-topic redirect, the hot-lead rule.
3. After the agent's first real answer, if no email is known, a small
   optional card: "Leave your email in case we get cut off" [email] [Save]
   [No thanks]. Shown once. Never blocks the chat.
4. When the intake is complete, three times appear as **buttons**. No
   "Reply 1, 2 or 3" on the website.
5. Tap a time → a small form **inside the chat**: name, email (prefilled if
   given), phone (optional), [Book consult]. Nothing is sent until they press
   Book.
6. Book → confirmation card: the time, "Join Google Meet" button, "This is
   your confirmation." Reminders go to their email as today. The attorney
   gets the booking email.
7. Leaves without booking → the "did not book" email an hour later, as today.
   If they left no email or phone, the email says so plainly ("They left no
   contact details") instead of showing reach-out buttons.

## How it is built

### Brain (`brain/`)

- New channel `"chat"` on `Inbound`. `sender` = a session id made in the
  browser (`chat-<uuid>`). Everything else (conversation memory, duplicate
  check, run log, follow-ups, reminders by email) is the same path.
- `Inbound` gets an optional `kind`: `"message"` (default), `"contact"`
  (the soft email card) or `"book"` (the in-chat form), plus `slot_index`
  for `"book"`.
  - `"contact"`: no AI call. Validate and save the email to the lead. Reply
    with nothing visible except a small "Saved" state (`action="ignore"` is
    fine, or a `reply` the widget renders as a quiet note — choose one and
    test it).
  - `"book"`: no AI call. Validate name and email (required) and phone
    (optional), save them to the lead, then the **same** booking checks as
    `slot_choice`: index must be in `offered_slots`, still free, not inside
    `min_notice_hours`. Free → `action="book"`. Taken or gone → three fresh
    times, as today.
  - An already-booked conversation sending `"book"` again must not book
    twice (the 15 Nov bug). Test it.
- `Outbound` gets `ui: dict | None` for the chat channel only:
  - `{"slots": [{"index": 0, "label": "Mon 16 Nov, 9:00 AM (New York time)"}, ...]}`
    with `offer_slots`. For `chat`, the reply text ends after the lead-in
    line; no numbered list, no "Reply 1, 2 or 3". WhatsApp and form text
    stay exactly as they are.
  - `{"ask_email": true}` once per conversation: on the agent's first
    non-redirect answer when the lead has no email. Remember it was asked
    (a column or a lead flag) so it never repeats.
- `/booked` for a chat conversation returns the confirmation text plus
  `ui: {"booked": {"label": ..., "meet_link": ...}}` so the widget can draw
  the card.
- Abuse limits, in code and tested, because the chat is open to anyone:
  message text at most 1,000 characters; at most 10 messages a minute and 60
  a conversation per sender (over → one fixed line, no AI call); a honeypot
  field the widget leaves empty (filled → `ignore`).
- `followups.py` / `emails.py`: when the lead has no email and no phone, the
  "did not book" email says "They left no contact details" in place of the
  buttons. Channel label "Website chat".

### n8n (`scripts/make_workflows.py`, then regenerate the JSON)

- The website webhook accepts the chat payload (`kind`, `slot_index`,
  `session_id`, honeypot) as well as the old form. Map `channel` to `chat`
  when `session_id` is present.
- The website reply returns JSON `{ok, reply, ui, run_id}`. On the book
  path, it returns after "Mark as booked", carrying the confirmation and the
  booked card. Check the existing "Reply where?" routing handles this; keep
  WhatsApp and form untouched.
- CORS: the demo pages are served from `127.0.0.1:8791`; the webhook must
  answer the browser's preflight. Check what the form does today and keep it.

### Widget (`form/`)

- `form/chat.js` + `form/chat.css`, one embeddable widget: a
  `<script src="chat.js" data-business="harbor-point-law" data-webhook="…">`
  tag. Plain JS, no framework, no external requests except the webhook.
- Bubble bottom-right; panel 380px wide on desktop, full screen on a phone.
  Accent colour and greeting per business (from data attributes or a small
  per-business config in the page).
- "Typing…" dots while waiting. Errors in plain words, never a stack trace.
- Slot buttons, the soft email card, the in-chat form with browser
  validation, the confirmation card with the Meet button.
- Transcript and session id kept in `localStorage` (wrapped in try/catch) so
  a reload keeps the chat. A "Start over" link clears it.
- Keyboard: Enter sends, focus moves to the form when it opens, buttons are
  real `<button>`s, the panel has an accessible name.
- `form/harbor-point.html` and `form/maple-street.html` become simple demo
  landing pages (firm name, one paragraph, the widget). No static form.

## Done when

- `uv run pytest` passes, with new tests for: chat channel text has no
  numbered list; `ui.slots` present on offer; `ask_email` once only;
  `contact` and `book` make no AI call; book validates fields; book on taken
  or past slot re-offers; double book refused; abuse limits; no-contact
  "did not book" email.
- Both demo pages work in a browser at phone (390px) and desktop width,
  against the live stack, with no console errors: question → price answer →
  email card → times → tap → form → booked card with a Meet link.
- `docs/BUILD-LOG.md` has an entry.
- Not in scope: a public live demo, a lead confirmation email, the case
  study rewrite.
