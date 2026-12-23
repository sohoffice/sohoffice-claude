#!/usr/bin/env bash
# Checks how scripts/remote_sessions.py reads a remote session's agent-deck status and shows it on its cmux tab's
# title, with a stub ssh and a stub cmux; nothing connects and no tab is renamed.
# Usage: scripts/test-remote-status.sh
set -euo pipefail

scripts=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin" "$tmp/home"
# The stub ssh: `ssh -G` prints a good config; `-O check` and the shared connection succeed; a command prints
# $DECK, or fails as an unreachable host does when UNREACHABLE is set.
cat > "$tmp/bin/ssh" <<'EOF'
#!/usr/bin/env bash
[ "$1" = -G ] && { printf 'user agent\nidentitiesonly yes\nidentityfile ~/.ssh/agent-modern-caffeine_ed25519\n'; exit 0; }
[ -n "${UNREACHABLE:-}" ] && { echo "ssh: connect to host modern-caffeine port 22: Operation timed out" >&2; exit 255; }
for a in "$@"; do case $a in -O|-N) exit 0 ;; esac; done
# The owner_requests read: run its command here, on the script it was sent.
case "${@: -1}" in *"python3 - "*) exec sh -c "${@: -1}" ;; esac
printf '%s' "$DECK"
EOF
# The stub cmux: `tree` prints one workspace holding this tab, titled $TITLE; `rename-tab` records its arguments.
cat > "$tmp/bin/cmux" <<'EOF'
#!/usr/bin/env bash
case " $* " in
  *" tree "*) printf '{"windows":[{"workspaces":[{"id":"WS","panes":[{"surfaces":[{"id":"SURF","title":"%s"}]}]}]}]}' "$TITLE" ;;
  *" rename-tab "*) printf '%s\n' "$*" >> "$RENAMES" ;;
esac
EOF
chmod +x "$tmp/bin/ssh" "$tmp/bin/cmux"

failed=0
run() {
  PATH="$tmp/bin:$PATH" HOME="$tmp/home" PYTHONPATH="$scripts" CMUX_SURFACE_ID=SURF RENAMES="$tmp/renames" \
    python3 -c "$1"
}
expect() {
  local name=$1 want=$2 got=$3
  if [ "$got" = "$want" ]; then echo "ok: $name"; else echo "FAIL: $name: got '$got', want '$want'"; failed=1; fi
}

# status <agent-deck listing> [unreachable]: the status read for session abc-123.
status() {
  DECK=$1 UNREACHABLE=${2:-} run 'from remote_sessions import deck_status; print(deck_status("agent@modern-caffeine", "abc-123"))'
}
expect "running session" running "$(status '[{"id":"abc-123","status":"running"},{"id":"other","status":"idle"}]')"
expect "session at a question or permission prompt" waiting \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"interactive-menu"}]')"
expect "session stopped by a usage limit" waiting \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"usage-limit"}]')"
expect "finished turn at an empty prompt" idle \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"idle-at-empty-prompt"}]')"
expect "waiting with no substate" idle "$(status '[{"id":"abc-123","status":"waiting"}]')"
expect "turn over, a background subagent running" subagent \
  "$(status '[{"id":"abc-123","status":"running","substate":"background-work","background_work":{"kind":"agent"}}]')"
expect "turn over, a workflow running" subagent \
  "$(status '[{"id":"abc-123","status":"running","substate":"background-work","background_work":{"kind":"workflow","step":1,"steps":3}}]')"
expect "turn over, a background shell running" shell \
  "$(status '[{"id":"abc-123","status":"running","substate":"background-work","background_work":{"kind":"bash"}}]')"
expect "a background kind agent-deck adds later" running \
  "$(status '[{"id":"abc-123","status":"running","substate":"background-work","background_work":{"kind":"cron"}}]')"
expect "a turn still running beside a background shell" running \
  "$(status '[{"id":"abc-123","status":"running","background_work":{"kind":"bash"}}]')"
expect "at the prompt with a monitor" monitoring \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"watching","background_work":{"kind":"monitor","count":1}}]')"
expect "idle with a watcher" monitoring \
  "$(status '[{"id":"abc-123","status":"idle","substate":"watching","background_work":{"kind":"watcher","count":1}}]')"
expect "a question beside a monitor" waiting \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"interactive-menu","background_work":{"kind":"monitor"}}]')"
expect "no background work" idle \
  "$(status '[{"id":"abc-123","status":"waiting","substate":"idle-at-empty-prompt","background_work":null}]')"
expect "stopped session" stopped "$(status '[{"id":"abc-123","status":"stopped"}]')"
expect "session not listed" "not running" "$(status '[{"id":"other","status":"idle"}]')"
expect "archived session" "not running" "$(status '[{"id":"abc-123","status":"idle","archived":true}]')"
expect "a status agent-deck adds later" unknown "$(status '[{"id":"abc-123","status":"hibernating"}]')"
expect "unreadable listing" offline "$(status 'not json')"
expect "unreachable machine" offline "$(status '[]' 1)"

# The transcript path agent-deck lists, read with the status.
path_read() {
  DECK=$1 run 'from remote_sessions import deck_read; print(deck_read("agent@modern-caffeine", "abc-123")[1])'
}
expect "transcript path" /home/agent/t.jsonl \
  "$(path_read '[{"id":"abc-123","status":"waiting","transcript_path":"/home/agent/t.jsonl"}]')"
expect "no transcript path" None "$(path_read '[{"id":"abc-123","status":"waiting"}]')"
# The names the session may run under on its machine: its title, alone and after its group.
expect "session names" "['harness', 'duck-king harness']" \
  "$(DECK='[{"id":"abc-123","status":"waiting","title":"harness","group":"duck-king"}]' \
     run 'from remote_sessions import deck_read; print(deck_read("agent@modern-caffeine", "abc-123")[2])')"
expect "no names without a title" "[]" \
  "$(DECK='[{"id":"abc-123","status":"waiting","group":"duck-king"}]' \
     run 'from remote_sessions import deck_read; print(deck_read("agent@modern-caffeine", "abc-123")[2])')"

# requests <transcript lines>: the Owner's requests counted on the machine from that transcript.
requests() {
  printf '%s\n' "$@" > "$tmp/t.jsonl"
  run "from remote_sessions import owner_requests; print(owner_requests('agent@modern-caffeine', '$tmp/t.jsonl')[1])"
}
reply='{"type":"assistant","message":{"content":[{"type":"text","text":"Done.\n\n### 需要你做的事\n\n1. **Pick:**\n   a. x\n   b. y\n2. **Approve**\n"}]}}'
expect "requests of the last reply" 2 "$(requests "$reply")"
expect "none once the Owner wrote" 0 "$(requests "$reply" '{"type":"user","message":{"content":"1. a"}}')"
# cached <transcript lines>: a second read with the first's stamp and a made-up count, then one after the transcript
# grew: the made-up count is kept while the transcript is unchanged.
cached() {
  printf '%s\n' "$@" > "$tmp/t.jsonl"
  run "
from remote_sessions import owner_requests
d, p = 'agent@modern-caffeine', '$tmp/t.jsonl'
stamp, n = owner_requests(d, p)
print(n, owner_requests(d, p, (stamp, 7))[1], end=' ')
open(p, 'a').write('{\"type\":\"user\",\"message\":{\"content\":\"ok\"}}\\n')
print(owner_requests(d, p, (stamp, 7))[1])"
}
expect "an unchanged transcript keeps the last count" "2 7 0" "$(cached "$reply")"
# recorded <name> <conversation> <transcript lines>: the requests counted for a session named harness or
# "duck-king harness", whose agent-deck transcript is t.jsonl holding $reply, after role-context recorded under
# <name> that it is on <conversation>, whose transcript holds the lines (#93). A conversation with no lines has none.
records="$tmp/home/.local/state/sohoffice-claude/conversations/$(basename "$tmp")"
mkdir -p "$records"
recorded() {
  local name=$1 conversation=$2; shift 2
  rm -f "$records"/*
  printf '%s\n' "$reply" > "$tmp/t.jsonl"
  [ $# -gt 0 ] && printf '%s\n' "$@" > "$tmp/$conversation.jsonl"
  printf '%s\n' "$conversation" > "$records/$name"
  run "from remote_sessions import owner_requests
print(owner_requests('agent@modern-caffeine', '$tmp/t.jsonl', None, ['harness', 'duck-king harness'])[1])"
}
cleared=11111111-2222-3333-4444-555555555555
one='{"type":"assistant","message":{"content":[{"type":"text","text":"### 需要你做的事\n\n1. **Approve**\n"}]}}'
expect "the conversation recorded after a /clear" 1 "$(recorded harness $cleared "$one")"
expect "recorded under the group's name" 1 "$(recorded "duck-king harness" $cleared "$one")"
expect "a record whose transcript is gone" 2 "$(recorded harness 99999999-2222-3333-4444-555555555555)"
expect "a record of another session" 2 "$(recorded orchestrator $cleared "$one")"
# newest <older name> <newer name>: with both names recorded, the newer record wins: the one under <newer name>
# is on the conversation holding $one, the other on one with no requests.
newest() {
  rm -f "$records"/*
  printf '%s\n' "$reply" > "$tmp/t.jsonl"
  printf '%s\n' "$one" > "$tmp/$cleared.jsonl"
  printf '%s\n' '{"type":"assistant","message":{"content":[{"type":"text","text":"Done."}]}}' > "$tmp/$quiet.jsonl"
  printf '%s\n' "$quiet" > "$records/$1"
  printf '%s\n' "$cleared" > "$records/$2"
  touch -t 202601010000 "$records/$1"
  run "from remote_sessions import owner_requests
print(owner_requests('agent@modern-caffeine', '$tmp/t.jsonl', None, ['harness', 'duck-king harness'])[1])"
}
quiet=22222222-2222-3333-4444-555555555555
expect "the newer of two records, under the group's name" 1 "$(newest harness "duck-king harness")"
expect "the newer of two records, under the title" 1 "$(newest "duck-king harness" harness)"
rm -f "$records"/*
expect "none for a missing transcript" 0 \
  "$(run "from remote_sessions import owner_requests; print(owner_requests('agent@modern-caffeine', '$tmp/none.jsonl')[1])")"
expect "none for an unreachable machine" 0 \
  "$(UNREACHABLE=1 run "from remote_sessions import owner_requests; print(owner_requests('agent@modern-caffeine', '$tmp/t.jsonl')[1])")"

# folder <home>: where the shared connections' sockets go for that home, or None when a socket would not fit.
folder() {
  HOME=$1 PYTHONPATH="$scripts" python3 -c 'from remote_sessions import control_folder; print(control_folder())'
}
expect "a usual macOS home shares the connection" "/Users/some-long-user-name/.ssh/sohoffice-cm" \
  "$(folder /Users/some-long-user-name)"
expect "a home too long for a socket does not" None "$(folder "/Users/$(printf 'x%.0s' {1..50})")"

# show <tab title> <python state>: the rename-tab call show_status makes, if any.
show() {
  rm -f "$tmp/renames"
  TITLE=$1 run "from remote_sessions import show_status; show_status($2)"
  cat "$tmp/renames" 2>/dev/null || true
}
expect "adds the status" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine · idle" "$(show 'duck-king harness @modern-caffeine' '"idle"')"
expect "replaces the status" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine · not running" "$(show 'duck-king harness @modern-caffeine · running' '"not running"')"
expect "leaves an unchanged title alone" "" "$(show 'duck-king harness @modern-caffeine · idle' '"idle"')"
expect "takes the status off" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine" "$(show 'duck-king harness @modern-caffeine · offline' None)"
expect "replaces a background state" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine · idle" "$(show 'duck-king harness @modern-caffeine · monitoring' '"idle"')"
expect "leaves an untitled tab alone" "" "$(show '' '"idle"')"
expect "adds the requests after the status" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine · subagent · owner 2" \
  "$(show 'duck-king harness @modern-caffeine · idle' '"subagent", 2')"
expect "takes the requests off" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine · running" \
  "$(show 'duck-king harness @modern-caffeine · idle · owner 2' '"running"')"
expect "no requests without a status" \
  "rename-tab --workspace WS --surface SURF duck-king harness @modern-caffeine" \
  "$(show 'duck-king harness @modern-caffeine · idle · owner 2' 'None, 2')"

exit $failed
