"""Builds the n8n workflows as JSON files in n8n/.

Why a script: the workflows live in git, every node is reviewed as code, and
`scripts/n8n_sync.py` imports them into the running n8n. Edit here, not in the editor.
Usage: python3 scripts/make_workflows.py
"""

import json
import uuid
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "n8n"

# Fixed ids so workflows can call each other and re-imports replace, not duplicate.
IDS = {
    "shared": "LRsharedHandle01",
    "form": "LRchannelForm001",
    "buildium": "LRconnBuildium01",
    "clio": "LRconnClio000001",
    "error": "LRerrorAlert0001",
}
CRED = {  # filled in by n8n_sync.py from the credentials he created
    "googleCalendarOAuth2Api": {"id": "", "name": "Google Calendar (demo)"},
    "gmailOAuth2": {"id": "", "name": "Gmail (demo)"},
}


def node(name, type_, version, params, pos, creds=None, **extra):
    n = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + type_)), "name": name,
         "type": f"n8n-nodes-base.{type_}", "typeVersion": version, "position": pos, "parameters": params}
    if creds:
        n["credentials"] = {c: CRED[c] for c in creds}
    n.update(extra)
    return n


def code(name, js, pos):
    return node(name, "code", 2, {"jsCode": js.strip()}, pos)


def http(name, method, url, pos, body=None, cred=None, headers=None, timeout=30000):
    p = {"method": method, "url": url, "options": {"timeout": timeout}}
    if cred:
        p.update(authentication="predefinedCredentialType", nodeCredentialType=cred)
    if headers:
        p.update(sendHeaders=True, headerParameters={"parameters": [{"name": k, "value": v} for k, v in headers.items()]})
    if body:
        p.update(sendBody=True, specifyBody="json", jsonBody=body)
    return node(name, "httpRequest", 4.2, p, pos, creds=[cred] if cred else None)


def if_(name, left, op, right, pos):
    """op: 'equals' / 'notEquals' on strings, or 'true' on a boolean."""
    cond = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name)), "leftValue": left,
            "operator": {"type": "string", "operation": op}, "rightValue": right}
    if op == "true":
        cond["operator"] = {"type": "boolean", "operation": "true", "singleValue": True}
        cond.pop("rightValue")
    return node(name, "if", 2.2, {"conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [cond], "combinator": "and"}, "looseTypeValidation": True, "options": {}}, pos)


def call(name, target, pos):
    return node(name, "executeWorkflow", 1.2, {
        "workflowId": {"__rl": True, "value": IDS[target], "mode": "id"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": {}, "matchingColumns": [], "schema": [],
                           "attemptToConvertTypes": False, "convertFieldsToString": True},
        "options": {"waitForSubWorkflow": True}}, pos)


def trigger(pos=(0, 0)):
    return node("When called", "executeWorkflowTrigger", 1.1, {"inputSource": "passthrough"}, list(pos))


def gmail(name, to, subject, message, pos):
    return node(name, "gmail", 2.1, {"resource": "message", "operation": "send", "sendTo": to, "subject": subject,
                                     "emailType": "text", "message": message,
                                     "options": {"appendAttribution": False}}, pos, creds=["gmailOAuth2"])


def step(name, run_expr, step_name, detail_expr, ms_expr, pos):
    body = ("={{ JSON.stringify({ name: " + step_name + ", detail: String(" + detail_expr + "), ms: "
            + ms_expr + ", ok: true }) }}")
    return http(name, "POST", "={{ $env.BRAIN_URL }}/runs/{{ " + run_expr + " }}/steps", pos, body=body)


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


def workflow(key, name, nodes, connections, error_workflow=True):
    """Only channel workflows name the error workflow: a sub-workflow's failure also fails its caller,
    so naming it in both sent two alert emails for one failure (seen 12 Nov)."""
    settings = {"executionOrder": "v1", "callerPolicy": "workflowsFromSameOwner"}
    if error_workflow:
        settings["errorWorkflow"] = IDS["error"]
    return {"id": IDS[key], "name": name, "nodes": nodes, "connections": connections,
            "settings": settings, "active": False, "pinData": {}}


# ---------------------------------------------------------------- shared handler
WINDOW = r"""
// One inbound message from any channel. Find the business's demo calendar and the 14-day window.
const inbound = $input.first().json;
const calendars = {
  'harbor-point-law': $env.CALENDAR_HARBOR_POINT,
  'maple-street-pm': $env.CALENDAR_MAPLE_STREET,
};
const calendarId = calendars[inbound.business_id];
if (!calendarId) throw new Error(`No demo calendar for ${inbound.business_id}: set it in .env and restart the stack`);
const now = new Date();
return [{ json: { inbound, calendarId, started: Date.now(),
  timeMin: now.toISOString(), timeMax: new Date(now.getTime() + 14 * 864e5).toISOString() } }];
"""

BUILD_INBOUND = r"""
// Busy times from Google Calendar + live listings from Buildium (property only) -> the brain's Inbound shape.
const w = $('Window').first().json;
const cal = $('Calendar free/busy').first().json.calendars?.[w.calendarId];
if (!cal) throw new Error('Google Calendar returned no free/busy data for the demo calendar');
if (cal.errors?.length) throw new Error('Google Calendar free/busy: ' + JSON.stringify(cal.errors));
const busy = (cal.busy || []).map(b => [b.start, b.end]);
let catalog = [];
if ($('Buildium listings').isExecuted) {
  catalog = $('Buildium listings').all().filter(({ json: l }) => l.Rent != null).map(({ json: l }) => ({
    unit: `${l.Unit?.Address?.AddressLine1 ?? l.Property?.Name} (${l.Property?.Name})`,
    rent: l.Rent, deposit: l.Deposit, beds: l.Unit?.UnitBedrooms, baths: l.Unit?.UnitBathrooms,
    available_from: l.AvailableDate, notes: l.Unit?.Description,
    buildium_property_id: l.Property?.Id, buildium_unit_id: l.Unit?.Id,
  }));
}
return [{ json: { ...w.inbound, busy, catalog } }];
"""

EVENT_BODY = ("={{ JSON.stringify({"
              " summary: ($json.lead.name || 'New lead') + ($json.business_id === 'harbor-point-law' ? ' — consult' : ' — showing') + ' (demo)',"
              " description: [$json.summary, 'Email: ' + ($json.lead.email || '-'), 'Phone: ' + ($json.lead.phone || '-'),"
              " 'Conversation ' + $json.conversation_id].join('\\n'),"
              " start: { dateTime: $json.slot_to_book }, end: { dateTime: $json.slot_end } }) }}")

shared_nodes = [
    trigger((0, 300)),
    code("Window", WINDOW, [220, 300]),
    http("Calendar free/busy", "POST", "https://www.googleapis.com/calendar/v3/freeBusy", [440, 300],
         body="={{ JSON.stringify({ timeMin: $json.timeMin, timeMax: $json.timeMax, items: [{ id: $json.calendarId }] }) }}",
         cred="googleCalendarOAuth2Api"),
    if_("Is property business?", "={{ $('Window').first().json.inbound.business_id }}", "equals", "maple-street-pm", [660, 300]),
    http("Buildium listings", "GET", "={{ $env.BUILDIUM_URL }}/v1/rentals/units/listings", [880, 200],
         headers={"x-buildium-client-id": "={{ $env.BUILDIUM_CLIENT_ID }}",
                  "x-buildium-client-secret": "={{ $env.BUILDIUM_CLIENT_SECRET }}"}),
    code("Build inbound", BUILD_INBOUND, [1100, 300]),
    http("Ask the brain", "POST", "={{ $env.BRAIN_URL }}/inbound", [1320, 300],
         body="={{ JSON.stringify($json) }}", timeout=60000),
    if_("Not ignored?", "={{ $json.action }}", "notEquals", "ignore", [1540, 300]),
    if_("Book?", "={{ $json.action }}", "equals", "book", [1760, 200]),
    http("Create calendar event", "POST",
         "=https://www.googleapis.com/calendar/v3/calendars/{{ encodeURIComponent($('Window').first().json.calendarId) }}/events",
         [1980, 100], body=EVENT_BODY, cred="googleCalendarOAuth2Api"),
    http("Tell brain: booked", "POST", "={{ $env.BRAIN_URL }}/booked", [2200, 100],
         body="={{ JSON.stringify({ conversation_id: $('Ask the brain').first().json.conversation_id,"
              " slot: $('Ask the brain').first().json.slot_to_book, event_id: $('Create calendar event').first().json.id }) }}"),
    step("Log: calendar", "$('Ask the brain').first().json.run_id", "'Adds it to Google Calendar'",
         "$('Create calendar event').first().json.id", "0", [2420, 100]),
    code("Result", "return [{ json: $('Ask the brain').first().json }];", [2640, 300]),
    if_("Which software?", "={{ $json.business_id }}", "equals", "maple-street-pm", [2860, 300]),
    call("Buildium connector", "buildium", [3080, 200]),
    call("Clio connector", "clio", [3080, 400]),
    if_("Alert owner?", "={{ $('Result').first().json.alert_owner }}", "true", None, [3300, 300]),
    gmail("Email the owner", "={{ $env.OWNER_ALERT_EMAIL }}",
          "={{ ($('Result').first().json.hot ? 'Hot lead' : 'Needs a reply') + ': ' + $('Result').first().json.business_id }}",
          "={{ [$('Result').first().json.summary, '', 'Lead: ' + JSON.stringify($('Result').first().json.lead),"
          " 'Last reply sent: ' + ($('Result').first().json.reply_text || '-'),"
          " 'Run log: http://localhost:8100/runs/' + $('Result').first().json.run_id].join('\\n') }}",
          [3520, 200]),
    code("Return", "return [{ json: $('Ask the brain').first().json }];", [3740, 300]),
]
shared_conn = wire(
    ("When called", "Window"), ("Window", "Calendar free/busy"), ("Calendar free/busy", "Is property business?"),
    ("Is property business?", "Buildium listings", 0), ("Is property business?", "Build inbound", 1),
    ("Buildium listings", "Build inbound"), ("Build inbound", "Ask the brain"), ("Ask the brain", "Not ignored?"),
    ("Not ignored?", "Book?", 0), ("Not ignored?", "Return", 1),
    ("Book?", "Create calendar event", 0), ("Book?", "Result", 1),
    ("Create calendar event", "Tell brain: booked"), ("Tell brain: booked", "Log: calendar"), ("Log: calendar", "Result"),
    ("Result", "Which software?"), ("Which software?", "Buildium connector", 0), ("Which software?", "Clio connector", 1),
    ("Buildium connector", "Alert owner?"), ("Clio connector", "Alert owner?"),
    ("Alert owner?", "Email the owner", 0), ("Alert owner?", "Return", 1), ("Email the owner", "Return"),
)
# Buildium listings returns one item per listing; Build inbound must run once.
# With no listings it still outputs one empty item, so the flow carries on (empty catalog).
for n in shared_nodes:
    if n["name"] == "Buildium listings":
        n["alwaysOutputData"] = True
    if n["name"] in ("Build inbound", "Result", "Return", "Alert owner?", "Email the owner"):
        n["executeOnce"] = True

# ---------------------------------------------------------------- Buildium connector
BUILDIUM_PLAN = r"""
// Decide what to write to Buildium for this message.
const o = $input.first().json;
const taskId = o.links?.buildium_task_id;
const [first, ...rest] = (o.lead.name || 'Website lead').trim().split(/\s+/);
const contact = { FirstName: first, LastName: rest.join(' ') || '-', Email: o.lead.email || undefined,
                  PhoneNumbers: o.lead.phone ? { Mobile: o.lead.phone } : undefined };
const lines = [o.summary, o.lead.unit ? 'Unit: ' + o.lead.unit : null,
               o.lead.move_in_date ? 'Move-in: ' + o.lead.move_in_date : null,
               o.lead.pets ? 'Pets: ' + o.lead.pets : null,
               o.slot_to_book ? 'Showing booked: ' + o.slot_to_book : null,
               'Channel conversation ' + o.conversation_id].filter(Boolean);
const task = { Title: 'Rental enquiry' + (o.lead.unit ? ': ' + o.lead.unit : ''),
               AssignedToUserId: Number($env.BUILDIUM_ASSIGNEE_ID || 1), TaskStatus: 'New',
               Priority: o.hot ? 'High' : 'Normal', ContactDetail: contact };
let todo = 'nothing';
if (!taskId && o.action !== 'ignore') todo = 'create';
else if (taskId && o.action === 'book') todo = 'update';
return [{ json: { o, todo, taskId, started: Date.now(),
  create: { ...task, Description: lines.join('\n') },
  update: { ...task, TaskStatus: 'InProgress', Message: lines.join('\n') } } }];
"""
H = {"x-buildium-client-id": "={{ $env.BUILDIUM_CLIENT_ID }}", "x-buildium-client-secret": "={{ $env.BUILDIUM_CLIENT_SECRET }}"}
buildium_nodes = [
    trigger((0, 300)),
    code("Plan", BUILDIUM_PLAN, [220, 300]),
    if_("Create?", "={{ $json.todo }}", "equals", "create", [440, 300]),
    http("Create contact request", "POST", "={{ $env.BUILDIUM_URL }}/v1/tasks/contactrequests", [660, 200],
         body="={{ JSON.stringify($json.create) }}", headers=H),
    http("Save task id", "POST", "={{ $env.BRAIN_URL }}/conversations/{{ $('Plan').first().json.o.conversation_id }}/links",
         [880, 200], body="={{ JSON.stringify({ buildium_task_id: String($json.Id) }) }}"),
    step("Log: Buildium create", "$('Plan').first().json.o.run_id", "'Logs the enquiry in Buildium'",
         "'contact request ' + $('Create contact request').first().json.Id",
         "Date.now() - $('Plan').first().json.started", [1100, 200]),
    if_("Update?", "={{ $json.todo }}", "equals", "update", [660, 420]),
    http("Update contact request", "PUT",
         "={{ $env.BUILDIUM_URL }}/v1/tasks/contactrequests/{{ $json.taskId }}", [880, 400],
         body="={{ JSON.stringify($json.update) }}", headers=H),
    step("Log: Buildium update", "$('Plan').first().json.o.run_id", "'Adds the showing to Buildium'",
         "'contact request ' + $('Plan').first().json.taskId",
         "Date.now() - $('Plan').first().json.started", [1100, 400]),
]
buildium_conn = wire(("When called", "Plan"), ("Plan", "Create?"), ("Create?", "Create contact request", 0),
                     ("Create?", "Update?", 1), ("Create contact request", "Save task id"),
                     ("Save task id", "Log: Buildium create"), ("Update?", "Update contact request", 0),
                     ("Update contact request", "Log: Buildium update"))

# ---------------------------------------------------------------- Clio connector (stub until Clio access)
clio_nodes = [
    trigger((0, 300)),
    code("Not connected yet", "// Clio Grow + Manage calls go here once his Clio trial and developer app exist.\n"
                              "return [{ json: { skipped: 'Clio not connected yet' } }];", [220, 300]),
]
clio_conn = wire(("When called", "Not connected yet"))

# ---------------------------------------------------------------- form channel
FORM_IN = r"""
// The website form's POST -> the brain's Inbound shape.
const b = $input.first().json.body || {};
const known = ['harbor-point-law', 'maple-street-pm'];
const problems = [];
if (!known.includes(b.business_id)) problems.push('business_id must be one of ' + known.join(', '));
if (!String(b.message || '').trim()) problems.push('message is empty');
if (!b.email && !b.phone) problems.push('give an email or a phone number');
if (problems.length) return [{ json: { valid: false, problems } }];
return [{ json: { valid: true,
  channel: 'form', message_id: String(b.message_id || $execution.id), sender: String(b.email || b.phone).toLowerCase(),
  name: b.name || null, email: b.email || null, phone: b.phone || null, text: String(b.message).trim(),
  received_at: new Date().toISOString(), business_id: b.business_id } }];
"""
form_nodes = [
    node("Form webhook", "webhook", 2, {"httpMethod": "POST", "path": "lead-form", "responseMode": "responseNode",
                                        "options": {"allowedOrigins": "*"}}, [0, 300],
         webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "lead-form"))),
    code("To inbound", FORM_IN, [220, 300]),
    if_("Valid?", "={{ $json.valid }}", "true", None, [440, 300]),
    node("Reply 400", "respondToWebhook", 1.1, {"respondWith": "json", "responseBody": "={{ JSON.stringify({ ok: false, problems: $json.problems }) }}",
                                                "options": {"responseCode": 400}}, [660, 450]),
    code("Drop flag", "const { valid, ...inbound } = $input.first().json;\nreturn [{ json: inbound }];", [660, 200]),
    call("Handle lead", "shared", [880, 200]),
    node("Reply to the page", "respondToWebhook", 1.1, {"respondWith": "json", "responseBody":
         "={{ JSON.stringify({ ok: true, action: $json.action, reply: $json.reply_text, run_id: $json.run_id, conversation_id: $json.conversation_id }) }}",
         "options": {}}, [1100, 200]),
    if_("Email the lead?", "={{ !!($json.reply_text && $('To inbound').first().json.email && $env.FORM_EMAIL_REPLIES === 'on') }}",
        "true", None, [1320, 200]),
    gmail("Send reply email", "={{ $('To inbound').first().json.email }}",
          "={{ $json.business_id === 'harbor-point-law' ? 'Harbor Point Immigration Law — your enquiry' : 'Maple Street Property Management — your enquiry' }}",
          "={{ $json.reply_text }}", [1540, 100]),
]
form_conn = wire(("Form webhook", "To inbound"), ("To inbound", "Valid?"), ("Valid?", "Drop flag", 0),
                 ("Valid?", "Reply 400", 1), ("Drop flag", "Handle lead"), ("Handle lead", "Reply to the page"),
                 ("Reply to the page", "Email the lead?"), ("Email the lead?", "Send reply email", 0))

# ---------------------------------------------------------------- error alert
error_nodes = [
    node("On error", "errorTrigger", 1, {}, [0, 300]),
    gmail("Email the owner", "={{ $env.OWNER_ALERT_EMAIL }}", "=Lead responder error: {{ $json.workflow.name }}",
          "={{ ['A workflow failed, so a lead may not have had a reply.', '',"
          " 'Workflow: ' + $json.workflow.name, 'Failed at: ' + ($json.execution.lastNodeExecuted || '-'),"
          " 'Error: ' + ($json.execution.error?.message || '-'),"
          " 'Open: ' + ($json.execution.url || 'n8n Executions')].join('\\n') }}", [220, 300]),
]
error_conn = wire(("On error", "Email the owner"))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    flows = {
        "error-alert": workflow("error", "Lead responder — error alert", error_nodes, error_conn, error_workflow=False),
        "connector-clio": workflow("clio", "Lead responder — Clio connector", clio_nodes, clio_conn,
                                   error_workflow=False),
        "connector-buildium": workflow("buildium", "Lead responder — Buildium connector", buildium_nodes, buildium_conn,
                                   error_workflow=False),
        "shared-handle-lead": workflow("shared", "Lead responder — handle lead (shared)", shared_nodes, shared_conn,
                                   error_workflow=False),
        "channel-form": workflow("form", "Lead responder — website form", form_nodes, form_conn),
    }
    for fname, wf in flows.items():
        (OUT / f"{fname}.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
        print(f"n8n/{fname}.json  ({len(wf['nodes'])} nodes)")


if __name__ == "__main__":
    main()
