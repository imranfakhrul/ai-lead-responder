#!/usr/bin/env bash
# Start, stop and inspect the lead responder stack.
#   scripts/stack.sh up      start everything; prints the public tunnel address
#   scripts/stack.sh down    stop everything (data is kept)
#   scripts/stack.sh url     print the current tunnel address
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

# The tunnel address changes on every start. n8n's WhatsApp trigger refuses to register while
# Meta still holds the old address ("already has a webhook subscription"), so drop it first;
# n8n registers the new one when it starts. Needs META_APP_ID and META_APP_SECRET in .env.
clear_whatsapp_subscription() {
  local id secret
  id="$(grep '^META_APP_ID=' .env | cut -d= -f2-)"; secret="$(grep '^META_APP_SECRET=' .env | cut -d= -f2-)"
  [ -n "$id" ] && [ -n "$secret" ] || { echo "WhatsApp: META_APP_ID/META_APP_SECRET not in .env, skipping Meta callback reset."; return 0; }
  if curl -sf -X DELETE "https://graph.facebook.com/v23.0/$id/subscriptions" \
       --data-urlencode "object=whatsapp_business_account" --data-urlencode "access_token=$id|$secret" >/dev/null; then
    echo "WhatsApp: old Meta callback removed; n8n registers the new address on start."
  else
    echo "WhatsApp: could not reset the Meta callback (check META_APP_ID/META_APP_SECRET)."
  fi
}

case "${1:-}" in
  up)
    [ -f mocks/buildium-demo.json ] || python3 -I scripts/get_buildium_spec.py
    docker compose up -d --force-recreate tunnel   # a quick tunnel can die while its container runs on
    url=""
    for _ in $(seq 1 30); do url="$(tunnel_url)"; [ -n "$url" ] && break; sleep 1; done
    [ -n "$url" ] || { echo "Tunnel gave no address after 30 s. See: scripts/stack.sh logs tunnel"; exit 1; }
    clear_whatsapp_subscription
    WEBHOOK_URL="$url/" docker compose up -d --build --wait brain buildium-mock n8n
    echo
    echo "Brain:          http://localhost:8100/health"
    echo "n8n:            http://localhost:5679"
    echo "Buildium mock:  http://localhost:4010"
    echo "Public address: $url"
    echo "WhatsApp:       Meta callback is set by n8n itself (Harbor Point workflow)"
    ;;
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
