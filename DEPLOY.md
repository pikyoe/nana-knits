# Deploy Nana Knits to the Sprite

State at 2026-12-26 ~17:00 WIB: Sprite `nana-knits` exists and is Running
(org `<your-org>`, Free, $1.00 credit, expires Jan 1 2027, no card).
GitHub connector connected as `<your-github-user>` (prefix `nana-knits`, scopes
`repo` + `read:org`). Code + memory are built and verified on the VM.
What remains is copying files into the Sprite and starting the service —
that needs the `sprite` CLI on your machine (already installed/logged in;
he created the Sprite with it). No documented route from the VM exists
without his Fly credentials, and none was invented.

## One command (your machine, from this directory)

```bash
bash deploy.sh
```

It uploads `nana.py fetch.py wake.py server.py export_png.py README.md`
plus `nana_data/` (ledger, sweater, state, care label) via
`sprite exec --file`, verifies the connector from inside
(`sprite-env connectors find github`), runs one gateway wake, creates the
`nana` service on port 8080, health-checks it, and checkpoints.

## Manual equivalent

```bash
sprite exec -o <your-org> -s nana-knits -- bash -c "mkdir -p /home/sprite/nana-knits/nana_data/exports"
sprite exec -o <your-org> -s nana-knits --file nana.py:/home/sprite/nana-knits/nana.py -- true
# ... repeat per file, or pipe: cat nana.py | sprite exec -s nana-knits -- bash -c "cat > /home/sprite/nana-knits/nana.py"
sprite exec -o <your-org> -s nana-knits -- sprite-env connectors find github
sprite exec -o <your-org> -s nana-knits -- bash -c "cd /home/sprite/nana-knits && NANA_DATA=/home/sprite/nana-knits/nana_data python3 wake.py <your-github-user> --transport gateway"
sprite exec -o <your-org> -s nana-knits -- sprite-env services create nana --cmd python3 --args /home/sprite/nana-knits/server.py --http-port 8080
sprite checkpoint create -o <your-org> -s nana-knits -m "nana-knits deployed"
```

## How the connector call works (verified in Fly docs 2026-12-26)

Sprites 2 gateway: `http://sprite.internal/v1/gateway/github/<connection_id>/<path>`.
Inside the Sprite, `sprite-env connectors find github` returns
`connector.gateway_base_url`; `fetch.py` discovers it automatically (or
takes `$GITHUB_GATEWAY_BASE_URL`). No Authorization header is sent — the
gateway identifies the Sprite and attaches the OAuth credential. The
token never enters the Sprite. (Sprites 1 gateway
`https://api.sprites.dev/v1/gateway/...` 404s on Sprites 2.)

## Credit discipline

$1.00, expires Jan 1 2027. Server is read-only and never polls GitHub;
wakes are manual/sparse (`wake.py`). Sprite sleeps when idle. Check
Billing daily; submit target Jan 1 midday WIB. URL stays org-authenticated
until Yudi orders it public for the demo post.
