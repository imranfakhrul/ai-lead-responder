# A stable webhook address and demo pages that restart themselves

The named tunnel keeps the same public address when Docker restarts. The demo
pages are served by the `site` container at
`http://localhost:8791/harbor-point.html` and
`http://localhost:8791/maple-street.html`. Docker Desktop must be running;
`restart: unless-stopped` brings the containers back after Docker restarts,
unless you deliberately stopped them.

## 1. Create the tunnel yourself

1. Open the Cloudflare dashboard for the account that holds `mdfakhrulislam.com`.
   Go to **Zero Trust → Networks → Connectors** and open Cloudflare Tunnels.
   Some accounts still show **Networks → Tunnels**. The main Cloudflare
   dashboard also offers **Networking → Tunnels**.
2. Choose **Create a tunnel**. If it asks for a connector type, choose
   **Cloudflared**. Name it `lead-responder`, then choose **Create Tunnel**.
3. Choose **Docker** in the installation options. The displayed Docker command
   ends with `--token` followed by a long value. Copy only that value yourself.
   Do not paste it into chat, a document, or a command. You do not need to run
   Cloudflare's Docker command: this repository starts the connector for you.
4. Add the public route. In the current main dashboard, select the tunnel, then
   **Routes → Add route → Published application**. Older screens call this
   **Public hostname** or **Public Hostnames → Add a public hostname**.
   Fill in:

   | Field | Value |
   | --- | --- |
   | Subdomain | `leads` |
   | Domain | `mdfakhrulislam.com` |
   | Path | `^/webhook/` |
   | Service type | `HTTP` |
   | URL | `n8n:5678` |

   If the screen has one **Service URL** field instead, use `http://n8n:5678`.
   Save with **Add route** (or **Save tunnel** on the older screen).

The path is a regular expression: it allows only paths beginning with
`/webhook/`. With no other route to n8n, this keeps the n8n editor off the
internet through this named tunnel. Keep using `http://localhost:5679` for the
editor. Do not add a second route without a path restriction. Cloudflare
forwards the full webhook path unchanged.

## 2. Put the two settings in `.env`, then start

Open the local `.env` yourself. Set `CLOUDFLARE_TUNNEL_TOKEN` to the copied
value, and set `PUBLIC_URL` to `https://leads.mdfakhrulislam.com` with no trailing
slash. Keep the token in `.env` only; that file is ignored by Git. The container
receives it through `TUNNEL_TOKEN`, rather than a command-line argument.

If the old hand-started `python3 -m http.server 8791` is running, stop that
server first (Ctrl-C in its terminal). It and the new `site` container cannot
use port 8791 together. Then, from the repository root, run:

```sh
scripts/stack.sh up
```

The script starts the named tunnel, sets n8n's public webhook address, starts
the demo site, waits for n8n, and registers the WhatsApp callback with Meta.
If Cloudflare's wizard waits for a connected tunnel before it lets you add a
route, do this start first, finish the route in the dashboard, then run
`scripts/stack.sh callback` to retry the callback registration.

Check that the tunnel is **Healthy** in Cloudflare. `scripts/stack.sh url`
should print the stable address. Open both demo pages locally and send a
WhatsApp test message. Check that the public hostname's `/` does not open the
n8n editor. After the named route works, stop any fallback quick tunnel with
`docker compose --profile quick stop tunnel-quick`; it is not path-restricted.
The original service named `tunnel` is replaced by the named connector on this
first start.

If either new setting is missing, `up` prints a notice and uses `tunnel-quick`
under the `quick` Compose profile. That fallback address changes each time.
For a deliberate return to quick mode, clear both settings together so `url`
and `callback` also use the quick address.

## Documentation checked on 16 November 2026

Verified the current route fields, path forwarding, token environment variable,
and dashboard navigation against Cloudflare's docs. Current docs use
**Networking → Tunnels** and **Routes → Published application**; the changelog
also confirms **Zero Trust → Networks → Connectors**. The exact older labels
**Networks → Tunnels**, **Cloudflared**, **Docker**, and **Public hostname** are
included as screen alternatives, but are not all shown in the current creation
guide; they were not verified in a signed-in dashboard.

- [Create a tunnel in the dashboard](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)
- [Dashboard navigation changelog](https://developers.cloudflare.com/changelog/post/2026-02-20-tunnel-core-dashboard/)
- [Tunnel token environment variable](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/run-parameters/#token)
- [Path matching and forwarding](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/local-management/configuration-file/#how-traffic-is-matched)
