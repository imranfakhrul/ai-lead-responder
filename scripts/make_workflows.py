"""Builds the n8n workflows as JSON files in n8n/ — one workflow per business.

Each business gets its own complete workflow on one canvas (his decision, 12 Nov:
every case study needs its own screenshot, with nothing from the other business),
plus its own error alert. The AI brain is shared behind the "Ask the AI" node.

Edit here, not in the n8n editor: `python3 scripts/n8n_sync.py` overwrites the editor.
Usage: python3 scripts/make_workflows.py
"""

import json
import uuid
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "n8n"

CRED = {  # n8n_sync.py swaps in the ids of the credentials he created
    "googleCalendarOAuth2Api": {"id": "", "name": "Google Calendar account"},
    "gmailOAuth2": {"id": "", "name": "Gmail account"},
    "whatsAppTriggerApi": {"id": "", "name": "WhatsApp OAuth account"},  # Meta app ID + app secret
    "whatsAppApi": {"id": "", "name": "WhatsApp account"},  # permanent token + WhatsApp Business Account ID
}

# Workflows from the first build (one shared handler for both businesses). Archived on sync.
RETIRED = {
    "LRsharedHandle01": "Lead responder — handle lead (shared)",
    "LRchannelForm001": "Lead responder — website form",
    "LRconnBuildium01": "Lead responder — Buildium connector",
    "LRconnClio000001": "Lead responder — Clio connector",
    "LRerrorAlert0001": "Lead responder — error alert",
}


# ---------------------------------------------------------------- node helpers
def node(name, type_, version, params, pos, creds=None, **extra):
    n = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{name}|{type_}|{pos}")), "name": name,
         "type": f"n8n-nodes-base.{type_}", "typeVersion": version, "position": list(pos), "parameters": params}
    if creds:
        n["credentials"] = {c: CRED[c] for c in creds}
    n.update(extra)
    return n


def code(name, js, pos, mode=None, **extra):
    params = {"jsCode": js.strip()}
    if mode:
        params["mode"] = mode  # "runOnceForEachItem": $json is one item, return one item
    return node(name, "code", 2, params, pos, **extra)


def http(name, method, url, pos, body=None, cred=None, headers=None, query=None, timeout=30000, **extra):
    p = {"method": method, "url": url, "options": {"timeout": timeout}}
    if cred:
        p.update(authentication="predefinedCredentialType", nodeCredentialType=cred)
    if headers:
        p.update(sendHeaders=True, headerParameters={"parameters": [{"name": k, "value": v} for k, v in headers.items()]})
    if query:
        p.update(sendQuery=True, queryParameters={"parameters": [{"name": k, "value": v} for k, v in query.items()]})
    if body:
        p.update(sendBody=True, specifyBody="json", jsonBody=body)
    return node(name, "httpRequest", 4.2, p, pos, creds=[cred] if cred else None, **extra)


def if_(name, left, op, right, pos):
    """op: 'equals' / 'notEquals' on strings, or 'true' on a boolean."""
    cond = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + str(pos))), "leftValue": left,
            "operator": {"type": "string", "operation": op}, "rightValue": right}
    if op == "true":
        cond["operator"] = {"type": "boolean", "operation": "true", "singleValue": True}
        cond.pop("rightValue")
    return node(name, "if", 2.2, {"conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [cond], "combinator": "and"}, "looseTypeValidation": True, "options": {}}, pos)


def gmail(name, to, subject, message, pos, reply_to=None, html=False, **extra):
    options = {"appendAttribution": False}
    if reply_to:
        options["replyTo"] = reply_to
    return node(name, "gmail", 2.1, {"resource": "message", "operation": "send", "sendTo": to, "subject": subject,
                                     "emailType": "html" if html else "text", "message": message, "options": options},
                pos, creds=["gmailOAuth2"], **extra)


def respond(name, body, pos, code_=200):
    opts = {} if code_ == 200 else {"responseCode": code_}
    return node(name, "respondToWebhook", 1.1, {"respondWith": "json", "responseBody": body, "options": opts}, pos)


def switch(name, outputs, pos):
    """outputs: [(label, boolean expression)]; the first true one wins, none true = stop."""
    rules = [{"conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + label)), "leftValue": expr,
                        "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
        "combinator": "and"}, "renameOutput": True, "outputKey": label} for label, expr in outputs]
    return node(name, "switch", 3.2, {"rules": {"values": rules}, "looseTypeValidation": True, "options": {}}, pos)


def whatsapp_send(name, to, text, pos, phone_number_id="={{ $('Read WhatsApp').first().json.phone_number_id }}", **extra):
    """Free-form text: allowed only inside Meta's 24-hour window after the lead's last message."""
    return node(name, "whatsApp", 1.1, {
        "resource": "message", "operation": "send",
        "phoneNumberId": phone_number_id,
        "recipientPhoneNumber": to, "messageType": "text", "textBody": text, "additionalFields": {}},
        pos, creds=["whatsAppApi"], **extra)


def wire(*pairs):
    """pairs: (from, to) or (from, to, output_index)."""
    c = {}
    for p in pairs:
        src, dst, out = (p + (0,))[:3]
        outs = c.setdefault(src, {"main": []})["main"]
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": dst, "type": "main", "index": 0})
    return c


def workflow(id_, name, nodes, connections, error_workflow=None):
    settings = {"executionOrder": "v1", "callerPolicy": "workflowsFromSameOwner"}
    if error_workflow:
        settings["errorWorkflow"] = error_workflow
    return {"id": id_, "name": name, "nodes": nodes, "connections": connections,
            "settings": settings, "active": False, "isArchived": False, "pinData": {}}


# ---------------------------------------------------------------- pieces both businesses use
def read_form_js(business_id: str) -> str:
    return r"""
// The website form's POST -> one message in the shape the AI service expects.
const b = $input.first().json.body || {};
const problems = [];
const chat = !!b.session_id;
const kind = b.kind || 'message';
if (!chat && !String(b.message || '').trim()) problems.push('message is empty');
if (!chat && !b.email && !b.phone) problems.push('give an email or a phone number');
if (problems.length) return [{ json: { valid: false, problems } }];
return [{ json: { valid: true, started: Date.now(),
  channel: chat ? 'chat' : 'form', kind: chat ? kind : 'message',
  slot_index: b.slot_index ?? null, honeypot: String(b.honeypot || ''),
  message_id: String(b.message_id || $execution.id), sender: chat ? String(b.session_id) : String(b.email || b.phone).toLowerCase(),
  name: b.name || null, email: b.email || null, phone: b.phone || null, text: String(b.message || '').trim(),
  received_at: new Date().toISOString(), business_id: '""" + business_id + r"""' } }];
"""


# WhatsApp Trigger output: one item per change.value (status updates are filtered out by the trigger).
READ_WHATSAPP_JS = r"""
// One WhatsApp message -> the same shape as a form message. Buttons and list picks count as text.
const v = $input.first().json;
const m = v.messages?.[0];
if (!m) return [];
const text = String(m.text?.body ?? m.button?.text ?? m.interactive?.button_reply?.title
                    ?? m.interactive?.list_reply?.title ?? '').trim();
const phone = '+' + m.from;
return [{ json: { is_text: text !== '', type: m.type, to: m.from, phone_number_id: v.metadata?.phone_number_id,
  channel: 'whatsapp', message_id: m.id, sender: phone, name: v.contacts?.[0]?.profile?.name || null,
  email: null, phone, text, received_at: new Date(Number(m.timestamp) * 1000 || Date.now()).toISOString(),
  business_id: '%s' } }];
"""

# Whichever channel started this run; the other "Read ..." node did not execute.
PICK_MESSAGE_JS = r"""
const src = $('Read WhatsApp').isExecuted ? $('Read WhatsApp') : $('Read the form');
const { valid, started, is_text, type, to, phone_number_id, ...message } = src.first().json;
"""

ASK_FOR_TEXT = ("=Thanks for your message. I can only read typed messages here. "
                "Please type your question and I will reply straight away.")

FREE_BUSY_BODY = ("={{ JSON.stringify({ timeMin: new Date().toISOString(),"
                  " timeMax: new Date(Date.now() + 14 * 864e5).toISOString(),"
                  " items: [{ id: $env.%s }] }) }}")

BUSY_JS = r"""
const cal = $('Check free times').first().json.calendars?.[$env.%s];
if (!cal) throw new Error('Google Calendar returned no free/busy data — check the calendar id in .env');
if (cal.errors?.length) throw new Error('Google Calendar free/busy: ' + JSON.stringify(cal.errors));
const busy = (cal.busy || []).map(b => [b.start, b.end]);
"""

EVENT_BODY = ("={{ JSON.stringify({"
              " summary: ($json.lead.name || 'New lead') + ' — %s',"
              " description: [$json.summary, 'Email: ' + ($json.lead.email || '-'), 'Phone: ' + ($json.lead.phone || '-')].join('\\n'),"
              " start: { dateTime: $json.slot_to_book }, end: { dateTime: $json.slot_end }%s }) }}")
# Harbor Point consults are by video: Google adds a Meet link (needs ?conferenceDataVersion=1 on the URL).
MEET = (", conferenceData: { createRequest: { requestId: $json.conversation_id + '-' + $json.slot_to_book,"
        " conferenceSolutionKey: { type: 'hangoutsMeet' } } }")

MARK_BOOKED_BODY = ("={{ JSON.stringify({ conversation_id: $('Ask the AI').first().json.conversation_id,"
                    " slot: $('Ask the AI').first().json.slot_to_book, event_id: $json.id,"
                    " run_id: $('Ask the AI').first().json.run_id, meet_link: $json.hangoutLink || null,"
                    " event_link: $json.htmlLink || null }) }}")
# the brain times this step and writes the confirmation, with the Meet link when there is one

# One email per lead (15 Nov): the brain sets alert_owner only when code promised the lead a person
# (AI down, no free times, a booked lead writing again). Bookings and quiet leads have their own emails.
URGENT = "={{ $('Ask the AI').first().json.alert_owner }}"
BOOKED = "$('Mark as booked').first().json.owner_email"


def booking_email(pos):
    return gmail("Tell the owner it's booked", "={{ $env.OWNER_ALERT_EMAIL }}", "={{ " + BOOKED + ".subject }}",
                 "={{ " + BOOKED + ".html }}", pos, html=True)


# What the lead is sent: after a booking, the confirmation /booked wrote; otherwise the AI step's reply.
SENT_TEXT = ("($('Mark as booked').isExecuted ? $('Mark as booked').first().json.reply_text"
             " : $('Ask the AI').first().json.reply_text)")

REPLY_BODY = ("={{ JSON.stringify({ ok: true, action: $('Ask the AI').first().json.action,"
              " reply: " + SENT_TEXT + ", ui: ($('Mark as booked').isExecuted ? $('Mark as booked').first().json.ui : $('Ask the AI').first().json.ui),"
              " run_id: $('Ask the AI').first().json.run_id }) }}")


def owner_email(pos, business_name):
    """The brain builds subject and HTML (brain/flow.py:owner_alert_email); n8n only sends them."""
    a = "$('Ask the AI').first().json.owner_alert_email"
    return gmail("Alert the owner", "={{ $env.OWNER_ALERT_EMAIL }}", "={{ " + a + ".subject }}",
                 "={{ " + a + ".html }}", pos, html=True)


def error_workflow(id_, business_name):
    nodes = [
        node("On error", "errorTrigger", 1, {}, (0, 300)),
        gmail("Email the owner", "={{ $env.OWNER_ALERT_EMAIL }}", f"=Lead responder stopped — {business_name}",
              "={{ ['A lead may not have had a reply.', '',"
              " 'Failed at: ' + ($json.execution.lastNodeExecuted || '-'),"
              " 'Error: ' + ($json.execution.error?.message || '-'),"
              " 'Open: ' + ($json.execution.url || 'n8n → Executions')].join('\\n') }}", (240, 300)),
    ]
    return workflow(id_, f"{business_name} — error alert", nodes, wire(("On error", "Email the owner")))


# ---------------------------------------------------------------- Harbor Point (law, Clio)
HP_ID, HP_ERR = "LRharborPoint001", "LRharborErrors01"
HP_NAME = "Harbor Point Immigration Law"

HP_PREPARE = BUSY_JS % "CALENDAR_HARBOR_POINT" + PICK_MESSAGE_JS + r"""
return [{ json: { ...message, busy } }];
"""

HP_CLIO = r"""
// Clio Grow (new lead) and Clio Manage (contact, intake note, consult on the calendar).
// Connects once his Clio trial and developer app exist; until then the lead is not sent anywhere.
return [{ json: { ...$('Ask the AI').first().json, clio: 'not connected yet' } }];
"""

hp_nodes = [
    node("Website form", "webhook", 2, {"httpMethod": "POST", "path": "harbor-point-lead", "responseMode": "responseNode",
                                        "options": {"allowedOrigins": "*"}}, (0, 300),
         webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "harbor-point-lead"))),
    code("Read the form", read_form_js("harbor-point-law"), (220, 300)),
    if_("Complete?", "={{ $json.valid }}", "true", None, (440, 300)),
    respond("Ask to fix the form", "={{ JSON.stringify({ ok: false, problems: $json.problems }) }}", (660, 480), 400),
    # Meta allows one WhatsApp trigger per app: Harbor Point has it (plan, 12 Nov).
    node("WhatsApp message", "whatsAppTrigger", 1, {"updates": ["messages"], "options": {"messageStatusUpdates": []}},
         (0, 660), creds=["whatsAppTriggerApi"], webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "harbor-point-whatsapp"))),
    code("Read WhatsApp", READ_WHATSAPP_JS % "harbor-point-law", (220, 660)),
    if_("Typed message?", "={{ $json.is_text }}", "true", None, (440, 660)),
    whatsapp_send("Ask them to type it", "={{ $json.to }}", ASK_FOR_TEXT, (660, 820)),
    http("Check free times", "POST", "https://www.googleapis.com/calendar/v3/freeBusy", (660, 280),
         body=FREE_BUSY_BODY % "CALENDAR_HARBOR_POINT", cred="googleCalendarOAuth2Api"),
    code("Prepare for the AI", HP_PREPARE, (880, 280)),
    http("Ask the AI", "POST", "={{ $env.BRAIN_URL }}/inbound", (1100, 280),
         body="={{ JSON.stringify($json) }}", timeout=60000),
    if_("Book consult?", "={{ $json.action }}", "equals", "book", (1320, 280)),
    http("Add to calendar", "POST",
         "=https://www.googleapis.com/calendar/v3/calendars/{{ encodeURIComponent($env.CALENDAR_HARBOR_POINT) }}/events?conferenceDataVersion=1",
         (1540, 140), body=EVENT_BODY % ("consult", MEET), cred="googleCalendarOAuth2Api"),
    http("Mark as booked", "POST", "={{ $env.BRAIN_URL }}/booked", (1760, 140), body=MARK_BOOKED_BODY),
    booking_email((1980, 640)),
    # Website: always answer the browser. WhatsApp: send only when there is something to say (a duplicate has none).
    switch("Reply where?", [
        ("Website", "={{ !$('Read WhatsApp').isExecuted }}"),
        ("WhatsApp", "={{ $('Read WhatsApp').isExecuted && !!" + SENT_TEXT + " }}"),
    ], (1980, 280)),
    respond("Reply on the website", REPLY_BODY, (2200, 180)),
    whatsapp_send("Reply on WhatsApp", "={{ $('Read WhatsApp').first().json.to }}",
                  "={{ " + SENT_TEXT + " }}", (2200, 400)),
    if_("New message?", "={{ $('Ask the AI').first().json.action }}", "notEquals", "ignore", (2420, 280)),
    code("Log lead in Clio", HP_CLIO, (2640, 200)),
    if_("Urgent?", URGENT, "true", None, (2860, 200)),
    owner_email((3080, 120), HP_NAME),
]
hp_conn = wire(
    ("Website form", "Read the form"), ("Read the form", "Complete?"),
    ("Complete?", "Check free times", 0), ("Complete?", "Ask to fix the form", 1),
    ("WhatsApp message", "Read WhatsApp"), ("Read WhatsApp", "Typed message?"),
    ("Typed message?", "Check free times", 0), ("Typed message?", "Ask them to type it", 1),
    ("Check free times", "Prepare for the AI"), ("Prepare for the AI", "Ask the AI"), ("Ask the AI", "Book consult?"),
    ("Book consult?", "Add to calendar", 0), ("Book consult?", "Reply where?", 1),
    ("Add to calendar", "Mark as booked"), ("Mark as booked", "Reply where?"), ("Mark as booked", "Tell the owner it's booked"),
    ("Reply where?", "Reply on the website", 0), ("Reply where?", "Reply on WhatsApp", 1),
    ("Reply on the website", "New message?"), ("Reply on WhatsApp", "New message?"),
    ("New message?", "Log lead in Clio", 0),
    ("Log lead in Clio", "Urgent?"), ("Urgent?", "Alert the owner", 0),
)

# ---------------------------------------------------------------- Maple Street (property, Buildium)
MS_ID, MS_ERR = "LRmapleStreet001", "LRmapleErrors001"
MS_NAME = "Maple Street Property Management"

MS_PREPARE = BUSY_JS % "CALENDAR_MAPLE_STREET" + r"""
const catalog = $('Get live listings').all().filter(({ json: l }) => l.Rent != null).map(({ json: l }) => ({
  unit: `${l.Unit?.Address?.AddressLine1 ?? l.Property?.Name} (${l.Property?.Name})`,
  rent: l.Rent, deposit: l.Deposit, beds: l.Unit?.UnitBedrooms, baths: l.Unit?.UnitBathrooms,
  available_from: l.AvailableDate, notes: l.Unit?.Description,
  buildium_property_id: l.Property?.Id, buildium_unit_id: l.Unit?.Id,
}));
const { valid, started, ...message } = $('Read the form').first().json;
return [{ json: { ...message, busy, catalog } }];
"""

MS_BUILDIUM_PLAN = r"""
// What to write to Buildium for this message: a new contact request, or the booked showing on it.
const o = $('Ask the AI').first().json;
const taskId = o.links?.buildium_task_id;
const [first, ...rest] = (o.lead.name || 'Website lead').trim().split(/\s+/);
const contact = { FirstName: first, LastName: rest.join(' ') || '-', Email: o.lead.email || undefined,
                  PhoneNumbers: o.lead.phone ? { Mobile: o.lead.phone } : undefined };
const lines = [o.summary, o.lead.unit ? 'Unit: ' + o.lead.unit : null,
               o.lead.move_in_date ? 'Move-in: ' + o.lead.move_in_date : null,
               o.lead.pets ? 'Pets: ' + o.lead.pets : null,
               o.slot_to_book ? 'Showing booked: ' + o.slot_to_book : null].filter(Boolean);
const task = { Title: 'Rental enquiry' + (o.lead.unit ? ': ' + o.lead.unit : ''),
               AssignedToUserId: Number($env.BUILDIUM_ASSIGNEE_ID || 1), TaskStatus: 'New',
               Priority: o.hot ? 'High' : 'Normal', ContactDetail: contact };
const todo = !taskId ? 'create' : (o.action === 'book' ? 'update' : 'nothing');
return [{ json: { todo, taskId, conversation_id: o.conversation_id, run_id: o.run_id, started: Date.now(),
  create: { ...task, Description: lines.join('\n') },
  update: { ...task, TaskStatus: 'InProgress', Message: lines.join('\n') } } }];
"""
BUILDIUM_H = {"x-buildium-client-id": "={{ $env.BUILDIUM_CLIENT_ID }}",
              "x-buildium-client-secret": "={{ $env.BUILDIUM_CLIENT_SECRET }}"}


def save_link(name, task_expr, step, pos):
    plan = "$('Plan the Buildium update').first().json"
    return http(name, "POST", "={{ $env.BRAIN_URL }}/conversations/{{ " + plan + ".conversation_id }}/links", pos,
                body="={{ JSON.stringify({ buildium_task_id: String(" + task_expr + ") }) }}",
                query={"run_id": "={{ " + plan + ".run_id }}", "step": step,
                       "ms": "={{ Date.now() - " + plan + ".started }}"})


ms_nodes = [
    node("Website form", "webhook", 2, {"httpMethod": "POST", "path": "maple-street-lead", "responseMode": "responseNode",
                                        "options": {"allowedOrigins": "*"}}, (0, 300),
         webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "maple-street-lead"))),
    code("Read the form", read_form_js("maple-street-pm"), (220, 300)),
    if_("Complete?", "={{ $json.valid }}", "true", None, (440, 300)),
    respond("Ask to fix the form", "={{ JSON.stringify({ ok: false, problems: $json.problems }) }}", (660, 480), 400),
    http("Check free times", "POST", "https://www.googleapis.com/calendar/v3/freeBusy", (660, 280),
         body=FREE_BUSY_BODY % "CALENDAR_MAPLE_STREET", cred="googleCalendarOAuth2Api"),
    http("Get live listings", "GET", "={{ $env.BUILDIUM_URL }}/v1/rentals/units/listings", (880, 280),
         headers=BUILDIUM_H, alwaysOutputData=True),
    code("Prepare for the AI", MS_PREPARE, (1100, 280), executeOnce=True),
    http("Ask the AI", "POST", "={{ $env.BRAIN_URL }}/inbound", (1320, 280),
         body="={{ JSON.stringify($json) }}", timeout=60000),
    if_("Book showing?", "={{ $json.action }}", "equals", "book", (1540, 280)),
    http("Add to calendar", "POST",
         "=https://www.googleapis.com/calendar/v3/calendars/{{ encodeURIComponent($env.CALENDAR_MAPLE_STREET) }}/events",
         (1760, 140), body=EVENT_BODY % ("showing", ""), cred="googleCalendarOAuth2Api"),
    http("Mark as booked", "POST", "={{ $env.BRAIN_URL }}/booked", (1980, 140), body=MARK_BOOKED_BODY),
    booking_email((2200, 640)),
    respond("Reply on the website", REPLY_BODY, (2200, 280)),
    if_("New message?", "={{ $('Ask the AI').first().json.action }}", "notEquals", "ignore", (2420, 280)),
    code("Plan the Buildium update", MS_BUILDIUM_PLAN, (2640, 200)),
    if_("New enquiry?", "={{ $json.todo }}", "equals", "create", (2860, 200)),
    http("Log enquiry in Buildium", "POST", "={{ $env.BUILDIUM_URL }}/v1/tasks/contactrequests", (3080, 80),
         body="={{ JSON.stringify($json.create) }}", headers=BUILDIUM_H),
    save_link("Save Buildium record", "$json.Id", "Logs the enquiry in Buildium", (3300, 80)),
    if_("Showing booked?", "={{ $json.todo }}", "equals", "update", (3080, 320)),
    http("Add showing in Buildium", "PUT", "={{ $env.BUILDIUM_URL }}/v1/tasks/contactrequests/{{ $json.taskId }}",
         (3300, 300), body="={{ JSON.stringify($json.update) }}", headers=BUILDIUM_H),
    save_link("Note it", "$('Plan the Buildium update').first().json.taskId", "Adds the showing to Buildium", (3520, 300)),
    code("Buildium done", "return [{ json: $('Ask the AI').first().json }];", (3740, 200), executeOnce=True),
    if_("Urgent?", URGENT, "true", None, (3960, 200)),
    owner_email((4180, 120), MS_NAME),
]
ms_conn = wire(
    ("Website form", "Read the form"), ("Read the form", "Complete?"),
    ("Complete?", "Check free times", 0), ("Complete?", "Ask to fix the form", 1),
    ("Check free times", "Get live listings"), ("Get live listings", "Prepare for the AI"),
    ("Prepare for the AI", "Ask the AI"), ("Ask the AI", "Book showing?"),
    ("Book showing?", "Add to calendar", 0), ("Book showing?", "Reply on the website", 1),
    ("Add to calendar", "Mark as booked"), ("Mark as booked", "Reply on the website"), ("Mark as booked", "Tell the owner it's booked"),
    ("Reply on the website", "New message?"), ("New message?", "Plan the Buildium update", 0),
    ("Plan the Buildium update", "New enquiry?"),
    ("New enquiry?", "Log enquiry in Buildium", 0), ("New enquiry?", "Showing booked?", 1),
    ("Log enquiry in Buildium", "Save Buildium record"), ("Save Buildium record", "Buildium done"),
    ("Showing booked?", "Add showing in Buildium", 0), ("Showing booked?", "Buildium done", 1),
    ("Add showing in Buildium", "Note it"), ("Note it", "Buildium done"),
    ("Buildium done", "Urgent?"), ("Urgent?", "Alert the owner", 0),
)


# A chat calendar failure must answer the waiting browser and identify the lead
# to the owner. Other channels retain the existing error-workflow behaviour.
def add_chat_booking_failure(nodes, connections):
    calendar = next(n for n in nodes if n["name"] == "Add to calendar")
    calendar["onError"] = "continueErrorOutput"
    nodes.extend([
        if_("Website chat booking?",
            "={{ $('Read the form').isExecuted && $('Read the form').first().json.channel === 'chat' }}",
            "true", None, (1760, 820)),
        http("Record booking failure", "POST", "={{ $env.BRAIN_URL }}/booking-failed", (1980, 820),
             body="={{ JSON.stringify({ conversation_id: $('Ask the AI').first().json.conversation_id, run_id: $('Ask the AI').first().json.run_id }) }}"),
        respond("Explain booking problem",
                "={{ JSON.stringify({ ok: true, reply: $json.reply_text, ui: $json.ui, run_id: $json.run_id }) }}", (2200, 820)),
        if_("Booking failure needs owner?", "={{ $json.alert_owner }}", "true", None, (2200, 1000)),
        gmail("Tell owner booking failed", "={{ $env.OWNER_ALERT_EMAIL }}",
              "={{ $json.owner_alert_email.subject }}", "={{ $json.owner_alert_email.html }}", (2420, 1000), html=True),
        code("Raise calendar error", "throw new Error('Calendar booking failed: ' + JSON.stringify($json.error || $json));", (1980, 1180)),
    ])
    for source, outputs in wire(
        ("Add to calendar", "Website chat booking?", 1),
        ("Website chat booking?", "Record booking failure", 0),
        ("Website chat booking?", "Raise calendar error", 1),
        ("Record booking failure", "Explain booking problem"),
        ("Record booking failure", "Booking failure needs owner?"),
        ("Booking failure needs owner?", "Tell owner booking failed", 0),
    ).items():
        existing = connections.setdefault(source, {"main": []})["main"]
        for i, targets in enumerate(outputs["main"]):
            while len(existing) <= i:
                existing.append([])
            existing[i].extend(targets)


add_chat_booking_failure(hp_nodes, hp_conn)
add_chat_booking_failure(ms_nodes, ms_conn)


# ---------------------------------------------------------------- reminders (plan 2026-11-15, Task 5)
# The brain decides what is due and writes the text; these workflows only deliver it.
# WhatsApp reminders are plain text, so the brain lists them only inside the 24-hour window.
HP_REMIND, MS_REMIND = "LRharborRemind01", "LRmapleRemind001"
DUE = "Find due reminders"
R = "$('Still on?').item.json"  # the reminder being sent, after the calendar check
MARK_SENT_BODY = ("={{ JSON.stringify({ conversation_id: " + R + ".conversation_id,"
                  " kind: " + R + ".kind, slot: " + R + ".slot }) }}")

# Final review, 15 Nov: reminders follow the calendar. If someone moved or cancelled the event in
# Google Calendar, tell the brain and send nothing this round; the next poll uses the new time.
CHECK_JS = r"""
const r = $('Find due reminders').item.json;
const ev = $json;
if (!r.event_id) return { json: { ...r, state: 'send' } };
const err = String(ev.error?.message ?? ev.error ?? '');
if (ev.status === 'cancelled' || /\b(404|410)\b/.test(err)) return { json: { ...r, state: 'cancelled' } };
const start = ev.start?.dateTime;
if (start && new Date(start).getTime() !== new Date(r.slot).getTime()) return { json: { ...r, state: 'moved', new_slot: start } };
return { json: { ...r, state: 'send' } };  // could not check (other error): remind anyway
"""


def reminder_workflow(id_, business_id, business_name, booking_word, err_id, calendar_env, whatsapp):
    on_fail = {"onError": "continueErrorOutput"}  # one failed send must not stop the others being marked
    nodes = [
        node("Every 15 minutes", "scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "minutes", "minutesInterval": 15}]}}, (0, 300)),
        http(DUE, "GET", "={{ $env.BRAIN_URL }}/reminders/due", (220, 300), query={"business_id": business_id}),
        http("Check the calendar", "GET",
             "=https://www.googleapis.com/calendar/v3/calendars/{{ encodeURIComponent($env." + calendar_env
             + ") }}/events/{{ $json.event_id || 'none' }}", (440, 300), cred="googleCalendarOAuth2Api",
             onError="continueRegularOutput"),
        code("Still on?", CHECK_JS, (660, 300), mode="runOnceForEachItem"),
        switch("Send or update?", [("Send", "={{ $json.state === 'send' }}"),
                                   ("Changed", "={{ $json.state !== 'send' }}")], (880, 300)),
        http("Update the booking", "POST", "={{ $env.BRAIN_URL }}/conversations/{{ $json.conversation_id }}/booking",
             (1100, 500), body="={{ JSON.stringify($json.state === 'cancelled' ? { cancelled: true } : { slot: $json.new_slot }) }}"),
        gmail("Email the reminder", "={{ $json.to }}",
              "={{ 'Reminder: your " + booking_word + " ' + $json.when_text }}", "={{ $json.html }}",
              (1320, 400) if whatsapp else (1100, 300), reply_to="={{ $env.OWNER_ALERT_EMAIL }}", html=True, **on_fail),
        http("Mark as sent", "POST", "={{ $env.BRAIN_URL }}/reminders/sent", (1540, 300), body=MARK_SENT_BODY),
        gmail("Tell the owner", "={{ $env.OWNER_ALERT_EMAIL }}", f"=Reminder not sent — {business_name}",
              "={{ ['A booking reminder could not be sent.', '', 'To: ' + " + R + ".to,"
              " 'Message: ' + " + R + ".text, '', 'Error: ' + JSON.stringify($json.error || $json)].join('\\n') }}",
              (1540, 560)),
    ]
    send_email = "Email the reminder"
    if whatsapp:
        nodes += [
            switch("Which channel?", [("WhatsApp", "={{ $json.channel === 'whatsapp' }}"),
                                      ("Email", "={{ $json.channel !== 'whatsapp' }}")], (1100, 300)),
            whatsapp_send("Send WhatsApp reminder", "={{ $json.to }}", "={{ $json.text }}", (1320, 200),
                          phone_number_id="={{ $env.WHATSAPP_PHONE_NUMBER_ID }}", **on_fail),
        ]
        conn = wire(("Every 15 minutes", DUE), (DUE, "Check the calendar"), ("Check the calendar", "Still on?"),
                    ("Still on?", "Send or update?"), ("Send or update?", "Which channel?", 0),
                    ("Send or update?", "Update the booking", 1),
                    ("Which channel?", "Send WhatsApp reminder", 0), ("Which channel?", send_email, 1),
                    ("Send WhatsApp reminder", "Mark as sent", 0), ("Send WhatsApp reminder", "Tell the owner", 1),
                    (send_email, "Mark as sent", 0), (send_email, "Tell the owner", 1))
    else:
        conn = wire(("Every 15 minutes", DUE), (DUE, "Check the calendar"), ("Check the calendar", "Still on?"),
                    ("Still on?", "Send or update?"), ("Send or update?", send_email, 0),
                    ("Send or update?", "Update the booking", 1),
                    (send_email, "Mark as sent", 0), (send_email, "Tell the owner", 1))
    return workflow(id_, f"{business_name} — {booking_word} reminders", nodes, conn, err_id)


HP_FOLLOW, MS_FOLLOW = "LRharborFollow01", "LRmapleFollow001"
QUIET_LEADS = "Find leads who did not book"


def followup_workflow(id_, business_id, business_name, err_id):
    """An hour after a lead goes quiet without booking, one email so the owner can reach out."""
    nodes = [
        node("Every 15 minutes", "scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "minutes", "minutesInterval": 15}]}}, (0, 300)),
        http(QUIET_LEADS, "GET", "={{ $env.BRAIN_URL }}/followups/due", (220, 300), query={"business_id": business_id}),
        gmail("Email the owner", "={{ $env.OWNER_ALERT_EMAIL }}", "={{ $json.subject }}", "={{ $json.html }}", (440, 300), html=True),
        http("Mark as emailed", "POST", "={{ $env.BRAIN_URL }}/followups/sent", (660, 300),
             body="={{ JSON.stringify({ conversation_id: $('" + QUIET_LEADS + "').item.json.conversation_id }) }}"),
    ]
    conn = wire(("Every 15 minutes", QUIET_LEADS), (QUIET_LEADS, "Email the owner"), ("Email the owner", "Mark as emailed"))
    return workflow(id_, f"{business_name} — leads who did not book", nodes, conn, err_id)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    flows = {
        "harbor-point-errors": error_workflow(HP_ERR, HP_NAME),
        "harbor-point-lead-responder": workflow(HP_ID, f"{HP_NAME} — lead responder", hp_nodes, hp_conn, HP_ERR),
        "maple-street-errors": error_workflow(MS_ERR, MS_NAME),
        "maple-street-lead-responder": workflow(MS_ID, f"{MS_NAME} — lead responder", ms_nodes, ms_conn, MS_ERR),
        "harbor-point-followups": followup_workflow(HP_FOLLOW, "harbor-point-law", HP_NAME, HP_ERR),
        "maple-street-followups": followup_workflow(MS_FOLLOW, "maple-street-pm", MS_NAME, MS_ERR),
        "harbor-point-reminders": reminder_workflow(HP_REMIND, "harbor-point-law", HP_NAME, "consult", HP_ERR, "CALENDAR_HARBOR_POINT", True),
        "maple-street-reminders": reminder_workflow(MS_REMIND, "maple-street-pm", MS_NAME, "showing", MS_ERR, "CALENDAR_MAPLE_STREET", False),
    }
    for fname, wf in flows.items():
        (OUT / f"{fname}.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
        print(f"n8n/{fname}.json  ({len(wf['nodes'])} nodes)")


if __name__ == "__main__":
    main()
