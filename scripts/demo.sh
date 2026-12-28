#!/bin/sh
# Runs the whole system for an online demo, with sign-in. Works in GitHub Codespaces, on a Linux
# server and in Git Bash on Windows. See docs/HOSTING.md.
#
#   sh scripts/demo.sh           start it and load the demo purchase orders
#   sh scripts/demo.sh stop      stop it, keep the data
#   sh scripts/demo.sh reset     stop it and delete the data
set -eu
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1  # Git Bash on Windows must not rewrite container paths

compose() { docker compose -f docker-compose.yml -f docker-compose.demo.yml "$@"; }
get() { sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r'; }
put() { # put NAME VALUE: replace or add one line of .env
  { grep -v "^$1=" .env || true; printf '%s=%s\n' "$1" "$2"; } > .env.new && mv .env.new .env
}
random() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }

[ -f .env ] || { cp .env.example .env; put LLM_REQUESTS_PER_MINUTE 10; }
chmod 600 .env
[ -n "$(get WEB_USERS)" ] || put WEB_USERS "executive:$(random 6):ap_executive,manager:$(random 6):finance_manager"
[ -n "$(get SESSION_SECRET)" ] || put SESSION_SECRET "$(random 32)"
[ -z "${GOOGLE_API_KEY:-}" ] || put GOOGLE_API_KEY "$GOOGLE_API_KEY"

case "${1:-start}" in
  stop) compose down; exit ;;
  reset) compose down --volumes; exit ;;
  start) ;;
  *) echo "Use: sh scripts/demo.sh [start | stop | reset]" >&2; exit 2 ;;
esac

case "$(get GOOGLE_API_KEY)" in
  "" | your-gemini-api-key)
    echo "No Gemini key yet. Put it after GOOGLE_API_KEY= in .env (or in a Codespaces secret) and run this again." >&2
    exit 1 ;;
esac

compose up --build --detach
echo "Loading the demo suppliers, orders and goods receipts..."
compose run --rm --no-deps -T -v "$(pwd -W 2>/dev/null || pwd)/demo-data:/demo:ro" api seed /demo/master.json

echo
echo "Ready on port 8080. Sign in with:"
get WEB_USERS | tr ',' '\n' | while IFS=: read -r name password role; do
  echo "  $name  $password   ($role)"
done
echo "Then upload papers from demo-data/files, for example every file that starts with 0007_"
