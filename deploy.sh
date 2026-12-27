#!/usr/bin/env bash
# Deploy Nana Knits to the existing Sprite "nana-knits" from your machine.
# Prereqs: sprite CLI installed + `sprite login` done (already true: the
# Sprite exists and the GitHub connector is connected as <your-github-user>).
# Run from this directory:  bash deploy.sh
# No card, no upgrade, no new Sprite — files + one service only.
set -euo pipefail
SPRITE="${SPRITE:-nana-knits}"
ORG="${ORG:-<your-org>}"
DIR="/home/sprite/nana-knits"
cd "$(dirname "$0")"

echo "== upload code + memory (ledger/sweater) =="
sprite exec -o "$ORG" -s "$SPRITE" -- bash -c "mkdir -p $DIR/nana_data/exports"
for f in nana.py fetch.py wake.py server.py export_png.py README.md; do
  sprite exec -o "$ORG" -s "$SPRITE" --file "$f:$DIR/$f" -- true
done
# Never overwrite Nana's memory on the Sprite: seed data files only when
# the Sprite does not have them yet (redeploy must not erase her ledger).
for f in ledger.jsonl sweater.svg nana.json fetch-report.json; do
  if [ -f "nana_data/$f" ] && ! sprite exec -o "$ORG" -s "$SPRITE" -- test -f "$DIR/nana_data/$f" 2>/dev/null; then
    sprite exec -o "$ORG" -s "$SPRITE" --file "nana_data/$f:$DIR/nana_data/$f" -- true
  fi
done
[ -f nana_data/exports/care-label.txt ] && sprite exec -o "$ORG" -s "$SPRITE" \
  --file "nana_data/exports/care-label.txt:$DIR/nana_data/exports/care-label.txt" -- true

echo "== fix permissions (uploaded files may be read-only) =="
sprite exec -o "$ORG" -s "$SPRITE" -- bash -c "chmod -R a+rwX $DIR 2>/dev/null; rm -f $DIR/nana_data/sweater.svg $DIR/nana_data/nana.json $DIR/nana_data/exports/care-label.txt; ls -la $DIR $DIR/nana_data" || true

echo "== verify connector from inside the Sprite =="
sprite exec -o "$ORG" -s "$SPRITE" -- sprite-env connectors find github

echo "== one wake (fetch via connector gateway, knit what's new) =="
sprite exec -o "$ORG" -s "$SPRITE" -- bash -c \
  "cd $DIR && NANA_DATA=$DIR/nana_data python3 wake.py <your-github-user> --transport gateway"

echo "== service on :8080 (Sprite URL port) =="
sprite exec -o "$ORG" -s "$SPRITE" -- sprite-env services create nana \
  --cmd python3 --args "$DIR/server.py" --http-port 8080 || true
sprite exec -o "$ORG" -s "$SPRITE" -- sprite-env services restart nana || true
sleep 2
sprite exec -o "$ORG" -s "$SPRITE" -- bash -c \
  "curl -s http://127.0.0.1:8080/healthz && echo && curl -s http://127.0.0.1:8080/nana.json"

echo "== checkpoint =="
sprite checkpoint create -o "$ORG" -s "$SPRITE" --comment "nana-knits deployed" || true
echo "Done. Sprite URL: https://http--nana-knits--default--<your-org>.sprites.app"
echo "URL auth is org-only by default; make public only on Yudi's order:"
echo "  sprite url update --auth public -o $ORG -s $SPRITE   # check CLI help first"
