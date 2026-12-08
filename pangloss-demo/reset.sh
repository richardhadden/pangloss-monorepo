#!/usr/bin/env bash
# Make the demo database afresh, and fill it: every step of implementation_docs/demo-setup.md, in order.
#
#   ./reset.sh                  # the demo's own Memgraph, bolt://localhost:7688 (container pangloss-memgraph-demo)
#   ./reset.sh --yes            # without asking first
#   ./reset.sh --port 7696      # a scratch Memgraph on another port (container pangloss-memgraph-scratch-7696)
#
# It REMOVES the container and everything in its database (users too), and the record of history
# (.pangloss/history.sqlite3), then makes them again. Run it from anywhere: it works in the directory it is in.
# With --port, the settings' DATABASE is given by the environment, so the demo's own database is not touched; the
# history file is still this directory's (copy the directory to try it apart: implementation_docs/demo-setup.md).
# PANGLOSS and PYTHON may name the commands to use (by default the repository's environment, ../.venv).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
pangloss="${PANGLOSS:-$here/../.venv/bin/pangloss}"
python="${PYTHON:-$here/../.venv/bin/python}"

yes=""
port=7688
while [ $# -gt 0 ]; do
    case "$1" in
        --yes | -y) yes=1 ;;
        --port) port="$2"; shift ;;
        --port=*) port="${1#--port=}" ;;
        -h | --help) sed -n '2,13p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

if [ "$port" = 7687 ]; then
    echo "7687 is the tests' Memgraph, which they empty: not that one" >&2
    exit 2
fi
if [ "$port" = 7688 ]; then
    container=pangloss-memgraph-demo
    # (the demo's own: its log port published too, as it always was)
    published=(-p 7688:7687 -p 7445:7444)
else
    container="pangloss-memgraph-scratch-$port"
    published=(-p "$port:7687")
fi
export DATABASE="{\"DB_URL\": \"bolt://localhost:$port\", \"DB_USERNAME\": \"test\", \"DB_PASSWORD\": \"test\", \"DATABASE_NAME\": \"memgraph\"}"

if [ -z "$yes" ]; then
    echo "This removes the container $container (the Memgraph on port $port) with everything in it, and"
    echo "$here/.pangloss/history.sqlite3, then makes the demo again."
    read -r -p "Go on? [y/N] " answer
    case "$answer" in y | Y | yes) ;; *) echo "Nothing done"; exit 1 ;; esac
fi

started=$SECONDS
step() { printf '\n== %s  (%ss)\n' "$*" "$((SECONDS - started))"; }

step "1. An empty Memgraph on $port: the container made again"
docker rm -f "$container" >/dev/null 2>&1 || true
docker run -d --name "$container" "${published[@]}" \
    -e MEMGRAPH_USER=test -e MEMGRAPH_PASSWORD=test \
    memgraph/memgraph-mage:3.14.0 --query-execution-timeout-sec=15 --experimental-enabled=commit-lock-narrowing
for _ in $(seq 1 60); do
    if echo "RETURN 1;" | docker exec -i "$container" mgconsole --username test --password test >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

step "2. No history of the old data"
rm -f .pangloss/history.sqlite3 .pangloss/history.sqlite3-wal .pangloss/history.sqlite3-shm

step "3. What the database needs, and every migration (the demo's and the packages')"
"$pangloss" setup-database
"$pangloss" migrate --no-backup --yes

step "4. The users: demo (admin), reviewer, and the toolchain the reconcile worker writes as"
"$pangloss" users create --username demo --email demo@example.org --password demo-password \
    --full-name "Demo User" --admin </dev/null
"$pangloss" users create --username reviewer --email reviewer@example.org --password reviewer-password \
    --full-name "Rita Reviewer" --no-admin </dev/null
"$pangloss" users create-toolchain pangloss-reconcile --full-name "Pangloss reconciliation" </dev/null

step "5. The days of the calendar, and the typology of occupations from its file"
"$pangloss" calendar seed
"$pangloss" typology load OccupationType demo_app/typologies/occupations.jsonc --user demo

step "6. The data"
"$python" populate.py

step "7. The feasts on their days, derived facts, descriptions' candidates, derived again (rules read candidates)"
"$pangloss" calendar link
"$pangloss" derive rebuild
"$pangloss" criteria rebuild
"$pangloss" derive rebuild

step "8. Similarity, then the reconcile worker's suggestions, then learning from the judgements, then the search text"
"$pangloss" vectors rebuild
"$python" populate.py --vectors-pending
"$pangloss" reconcile suggest
"$pangloss" reconcile worker --once
"$pangloss" compare learn
# (what namings and identifications say of each person, for a search of people: after the reconcile worker, whose
# suggestions say text too)
"$pangloss" search-text rebuild

step "9. History of what is there, the RDF names checked, the SDK built"
"$pangloss" history baseline
failed=""
if ! "$pangloss" rdf check; then
    failed="pangloss rdf check"
fi
if ! "$pangloss" sdk build; then
    failed="${failed:+$failed, }pangloss sdk build"
fi

step "Done: the data is all there"
if [ -n "$failed" ]; then
    echo "Everything was made, but this failed: $failed" >&2
    exit 1
fi
echo "Check it: $python check_demo.py"
