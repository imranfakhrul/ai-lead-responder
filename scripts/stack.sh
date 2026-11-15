#!/usr/bin/env bash
# Start, stop and inspect the lead responder stack.
#   scripts/stack.sh up      start everything; prints the public tunnel address
#   scripts/stack.sh down    stop everything (data is kept)
#   scripts/stack.sh url     print the current tunnel address
#   scripts/stack.sh callback   point Meta's WhatsApp callback at the current tunnel
#   scripts/stack.sh logs X  follow one service's logs (brain, n8n, buildium-mock, tunnel)
#   scripts/stack.sh testmode on|off   on = brain answers with a script, no Gemini (replies start "[test reply")
set -euo pipefail
cd "$(dirname "$0")/.."

[ -f .env ] || { echo "No .env — copy .env.example to .env and fill it in first."; exit 1; }

# n8n encrypts saved credentials with this key. Made once, kept in .env, never printed.
if ! grep -qE '^N8N_ENCRYPTION_KEY=.+' .env; then
  sed -i.bak '/^N8N_ENCRYPTION_KEY=/d' .env && rm -f .env.bak
  [ -z "$(tail -c1 .env)" ] || echo >> .env   # .env may not end with a newline
  echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)" >> .env
  echo "Made N8N_ENCRYPTION_KEY in .env (keep it: without it n8n cannot read saved credentials)."
fi
export N8N_ENCRYPTION_KEY="$(grep '^N8N_ENCRYPTION_KEY=' .env | cut -d= -f2-)"

tunnel_url() {
  docker compose logs tunnel 2>/dev/null | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -1 || true
}

# The tunnel address changes on every start. n8n registers the WhatsApp callback with Meta only
# when the workflow is first published, not on later starts (it trusts its stored webhooks), so
# point Meta at the new address here, the same way n8n's trigger does: verify token = the
# trigger node's id, which n8n checks when Meta calls back. Needs META_APP_ID/SECRET in .env.
register_whatsapp_callback() {
  local base="$1" id secret node_id hook_id
  id="$(grep '^META_APP_ID=' .env | cut -d= -f2-)"; secret="$(grep '^META_APP_SECRET=' .env | cut -d= -f2-)"
  [ -n "$id" ] && [ -n "$secret" ] || { echo "WhatsApp: META_APP_ID/META_APP_SECRET not in .env, skipping the Meta callback."; return 0; }
  read -r node_id hook_id < <(python3 -I -c 'import json,sys; n=[n for n in json.load(open(sys.argv[1]))["nodes"] if n["type"].endswith("whatsAppTrigger")][0]; print(n["id"], n["webhookId"])' n8n/harbor-point-lead-responder.json)
  if curl -sf -X POST "https://graph.facebook.com/v23.0/$id/subscriptions" \
       --data-urlencode "object=whatsapp_business_account" \
       --data-urlencode "callback_url=$base/webhook/$hook_id/webhook" \
       --data-urlencode "verify_token=$node_id" --data-urlencode 'fields=["messages"]' \
       --data-urlencode "include_values=true" --data-urlencode "access_token=$id|$secret" >/dev/null; then
    echo "WhatsApp: Meta now sends messages to the new address."
  else
    echo "WhatsApp: Meta did not accept the new callback. Check n8n is up and the Harbor Point workflow is published."
  fi
}

case "${1:-}" in
  up)
    [ -f mocks/buildium-demo.json ] || python3 -I scripts/get_buildium_spec.py
    docker compose up -d --force-recreate tunnel   # a quick tunnel can die while its container runs on
    url=""
    for _ in $(seq 1 30); do url="$(tunnel_url)"; [ -n "$url" ] && break; sleep 1; done
    [ -n "$url" ] || { echo "Tunnel gave no address after 30 s. See: scripts/stack.sh logs tunnel"; exit 1; }
    WEBHOOK_URL="$url/" docker compose up -d --build --wait brain buildium-mock n8n
    register_whatsapp_callback "$url"
    echo
    echo "Brain:          http://localhost:8100/health"
    echo "n8n:            http://localhost:5679"
    echo "Buildium mock:  http://localhost:4010"
    echo "Public address: $url"
    ;;
  callback) register_whatsapp_callback "$(tunnel_url)" ;;   # point Meta at the current tunnel again
  down) docker compose down ;;
  url)  tunnel_url ;;
  logs) docker compose logs -f "${2:?which service?}" ;;
  testmode)
    case "${2:-}" in
      on)  BRAIN_DECIDER=scripted docker compose up -d --build --wait brain >/dev/null 2>&1 && echo "Test mode ON: no AI, replies start with [test reply]." ;;
      off) docker compose up -d --build --wait brain >/dev/null 2>&1 && echo "Test mode OFF: replies come from Gemini." ;;
      *)   if [ "$(docker compose exec -T brain printenv BRAIN_DECIDER 2>/dev/null)" = "scripted" ]; then
             echo "Test mode: ON (no AI)"; else echo "Test mode: OFF (Gemini)"; fi ;;
    esac ;;
  *)    sed -n '2,7p' "$0"; exit 1 ;;
esac
