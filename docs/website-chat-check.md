# Website chat — verification, 16 November 2026

Implemented the website-chat plan. All changes are uncommitted for coordinator review.

## Review fixes — v2, 16 November 2026

**Latest pytest:** `168 passed in 1.49s` from the repository root. Three new failure-path tests first produced `3 failed, 21 passed in 0.81s`; five new cases now cover the handoff reply, owner payload/routing, preserved claim, late failure after confirmation, and invalid callbacks. `git diff --check` passes.

**Changed in this review:** `form/chat.js`, `form/chat.css`, `brain/flow.py`, `brain/api.py`, `scripts/make_workflows.py`, the two generated lead-responder JSON files, `tests/test_chat.py`, this report, and `docs/BUILD-LOG.md`. Both widget files are now readable, with normal indentation, one statement/declaration per line and comments for layout/storage/booking uncertainty.

- **Scroll:** transcript children no longer shrink inside the scrolling flex container. The list has `min-height: 0`; scrolling waits for layout via animation frames and repeats after CSS load, opening, viewport resize and list resize. The newest bubble, email note, booking form and booked card were asserted to be fully inside the message viewport and the scroll position at its bottom. This includes resizing **after** booking in both directions and reopening after reload.
- **Chosen time:** the three offered times stay in the transcript, disabled after selection or replacement. The chosen button has a checkmark and stronger styling; the visitor’s chosen date/time appears as its own bubble. The same history remains after booking/reload.
- **Email:** “Saved” is replaced by `Thanks, we'll use <email> if we get cut off.`; “No thanks” leaves `No problem. You can keep chatting without leaving an email.` Both are quiet text notes, built with `textContent`, never user HTML. The particular saved address is retained on its message.
- **Calendar failure:** the old error workflow only gave the owner a generic execution-error email and link; it did not give the waiting visitor a useful result or include the lead directly. Both generated lead workflows now route the calendar error output through a chat-only check, `POST /booking-failed`, a website reply, and an owner-email node with that conversation’s contact details and run link. The visitor sees `We couldn't confirm that time. Someone from the firm will email you shortly.` and the booking form is retired. The pending claim remains, so neither a retry nor an uncertain timeout creates another event; the owner must check Google Calendar and finish the arrangement personally. A late failure callback after `/booked` preserves the existing confirmation and sends no failure alert. Other channels re-raise the calendar error into the existing generic error workflow.
- **Unknown transport failure:** if the browser receives no usable response at all, it cannot know whether the server got the request or alerted the owner. It disables repeat booking and honestly says `We couldn't confirm that time. Please contact the firm before trying again.` rather than promising an email it cannot verify. A server-confirmed calendar failure uses the exact handoff line above.

**Verification without new bookings:** read the existing stored transcripts for conversations 42 and 43, then replayed their replies in Playwright Chromium. Every browser request to the n8n webhook was intercepted and fulfilled in the test browser; the Book clicks used stored confirmations or a simulated failure response. Both businesses passed at 390px and 1280px, including form focus, disabled selected buttons, choice bubble, contextual email notes, full booked-card visibility, resize after booking, and reload. Console/uncaught errors: **none**. This review created **zero live bookings**, sent **zero emails**, and made **zero AI calls**. The temporary browser replay script was removed after capture; no raw transcript dump was written.

The brain was rebuilt and became healthy, workflows regenerated and synced, and only n8n was restarted to register them. The tunnel was never restarted or recreated. The failure owner-email route was checked with no-network API tests and generated-workflow routing assertions; no real calendar failure or Gmail send was triggered, as instructed.

**v2 screenshot paths** (24 PNGs; selected-times images intentionally crop the three historical buttons):

- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-03-email-saved-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-03-email-saved-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-booking-form-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-booking-form-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-selected-times-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-selected-times-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-06-booked-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-06-booked-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-07-reloaded-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-07-reloaded-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-08-booking-unconfirmed-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-08-booking-unconfirmed-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-03-email-saved-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-03-email-saved-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-booking-form-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-booking-form-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-selected-times-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-selected-times-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-06-booked-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-06-booked-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-07-reloaded-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-07-reloaded-390-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-08-booking-unconfirmed-1280-v2.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-08-booking-unconfirmed-390-v2.png`

## Files changed

- `brain/flow.py`, `brain/store.py`, `brain/api.py`: chat protocol, limits, contact and booking checks, UI data.
- `brain/emails.py`, `brain/followups.py`: no-contact copy and Website chat label.
- `scripts/make_workflows.py`, `n8n/harbor-point-lead-responder.json`, `n8n/maple-street-lead-responder.json`: generated webhook mapping and UI replies.
- `form/chat.js`, `form/chat.css`, `form/harbor-point.html`, `form/maple-street.html`: shared widget and demo landing pages.
- `tests/test_chat.py`: 21 new cases, all no-network/no-cost.
- `docs/BUILD-LOG.md`, `docs/website-chat-check.md`: implementation and verification record.

## Tests

- Baseline: `142 passed in 1.26s`.
- Required tests before implementation: `17 failed in 0.32s` (chat channel was rejected).
- Extra sender-wide minute-budget regression: `1 failed, 20 passed in 0.77s`, then fixed.
- Final suite after documentation: `163 passed in 1.69s`. `git diff --check` also passed.

## Live check

Python HTTP server bound to `127.0.0.1:8791`, serving `form/`. Headless Playwright Chromium drove each real conversation at phone width; the same session was resized to 390 and 1280 pixels at every stage, avoiding duplicate bookings and AI calls. Both pages also survived reload with the transcript and booked card intact. Browser console and uncaught JavaScript errors: **none**. Cross-origin JSON POSTs succeeded, including browser preflight, using n8n’s existing `allowedOrigins: "*"`.

Four real AI calls total, two per business. Contact capture and booking used no AI. n8n executions 428–431 (Harbor Point) and 432–435 (Maple Street) all finished `success`, including the automatic booking-owner emails. No email was sent manually. After the final sender-budget/store refactor and brain rebuild, a contact request through each deployed webhook also returned `ignore` with no AI step (runs 109 and 110), using the existing booked sessions and creating no further events.

| Stage | Harbor Point | Maple Street |
| --- | --- | --- |
| Greeting | Immigration assistant greeting | Available homes greeting |
| Question → answer | $150 for a 30-minute attorney consult; asks intake | $1,850/month for 240 Oak Avenue, Unit 2B; asks intake |
| Soft email card | Shown once; saved `fakhrulagency+chat1@gmail.com` | Shown once; saved `fakhrulagency+chat2@gmail.com` |
| Intake → slots | H-1B transfer, three weeks, India, Brightline Software → three Monday consult buttons | Oak Ave 2B, December 1 move-in, no pets → three Monday showing buttons |
| Tap time | Name/email/optional phone form; saved email prefilled; name receives focus | Same, with “Book showing” |
| Book | Mon 16 Nov, 9:30 AM New York; booked card with Google Meet button | Mon 16 Nov, 10:00 AM New York; booked card without video link, as intended |
| Reload | Transcript and booked card retained | Transcript and booked card retained |

## Calendar events created — retain for later cleanup

- Harbor Point: conversation **42**, event **`424gd7sm1a6po87huvrc1vtafg`**, Meet `https://meet.google.com/yoy-srnp-cfk`.
- Maple Street: conversation **43**, event **`q1r11p7lcadicvgjnoksda16cg`**.
- Existing conversation **41** remains booked for Mon 16 Nov 9:00 AM New York, event `c8cjp6quec1n7rgctshamgkb68`. It was read for verification only; never changed. No events were cancelled or deleted. The tunnel container was never restarted or recreated.

## Screenshots

All 28 PNGs are in the requested directory. Each stage has both width variants.

### harbor-point

- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-01-greeting-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-01-greeting-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-02-price-email-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-02-price-email-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-03-email-saved-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-03-email-saved-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-04-slots-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-04-slots-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-booking-form-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-05-booking-form-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-06-booked-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-06-booked-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-07-reloaded-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/harbor-point-07-reloaded-1280.png`

### maple-street

- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-01-greeting-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-01-greeting-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-02-price-email-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-02-price-email-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-03-email-saved-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-03-email-saved-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-04-slots-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-04-slots-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-booking-form-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-05-booking-form-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-06-booked-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-06-booked-1280.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-07-reloaded-390.png`
- `/private/tmp/claude-501/-Users-imran-projects-career-companion/204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/chat-check/maple-street-07-reloaded-1280.png`

## Implementation decisions and limits

- Soft email capture returns `action="ignore"`; the widget changes the card to “Saved”. No visible bot message and no AI call.
- Abuse budgets count accepted contact/book requests too, conservatively preventing those endpoints from bypassing the guard. The 10/minute budget follows the sender across businesses; 60 follows its conversation. Limits use the server clock.
- Added an atomic pending-booking claim in addition to the required already-booked check. This stops repeat clicks while Google Calendar is still responding. If calendar creation fails or is uncertain, the pending claim deliberately stays for manual review; blind retry could duplicate a real event. n8n’s error workflow alerts the owner on such a failure.
- The live browser check reused and resized each session instead of booking separately at each width, to respect the one-live-booking-per-business cap. No public demo, lead confirmation email or case-study rewrite was added.
- No required plan item is left undone. The live browser runner and raw response dump were temporary and removed; this report, screenshots, tests and build log retain the evidence.
