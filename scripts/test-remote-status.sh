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
# The remote_status read: run its command here, on the script it was sent, in a shell that is not a login shell,
# whose profile would put the system's tmux and ps ahead of the stubs.
command=${@: -1}
case $command in *"python3 - "*) exec sh -c "${command/bash -lc/bash -c}" ;; esac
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
# The stub tmux, like tmux 3.4: the session agentdeck_harness_1's pane runs the process 4242; an exact name ("=...:")
# that matches no session gives nothing, a bare name is matched as a prefix, and "-", the last session used, is
# another session, whose pane runs 9999. With NOPANE set, tmux knows no session.
cat > "$tmp/bin/tmux" <<'EOF'
#!/usr/bin/env bash
[ -n "${NOPANE:-}" ] && { echo "can't find session" >&2; exit 1; }
case " $* " in
  *" =agentdeck_harness_1: "*) echo 4242 ;;
  *" -t ="*) ;;
  *" -t - "*) echo 9999 ;;
  *" -t agentdeck_harness"*) echo 4242 ;;
esac
EOF
# The stub ps lists the pane's claude, started an hour ago, with a reviewer's `claude -p` it runs, started now; with
# WRAPPED set, that claude runs under a shell started 3 hours ago, the pane's process; with NOCLAUDE set, the pane
# runs a shell alone. The other session's claude, 9999, started now.
cat > "$tmp/bin/ps" <<'EOF'
#!/usr/bin/env bash
if [ -n "${NOCLAUDE:-}" ]; then
  printf '4242 1 %s -bash\n' "$AGO3H"
elif [ -n "${WRAPPED:-}" ]; then
  printf '4242 1 %s /bin/bash -c claude\n4243 4242 %s claude --resume x\n4300 4243 %s claude -p review\n' \
    "$AGO3H" "$AGO1H" "$NOW"
else
  printf '4242 1 %s claude --resume x\n4300 4242 %s /usr/local/bin/claude -p review\n' "$AGO1H" "$NOW"
fi
printf '9999 1 %s claude\n' "$NOW"
EOF
chmod +x "$tmp/bin/ssh" "$tmp/bin/cmux" "$tmp/bin/tmux" "$tmp/bin/ps"
eval "$(python3 -c 'import time
for name, ago in (("AGO3H", 10800), ("AGO1H", 3600), ("NOW", 0)):
    print("export %s=\"%s\"" % (name, time.strftime("%a %b %e %H:%M:%S %Y", time.localtime(time.time() - ago))))')"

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
expect "session names without the number of requests" "['harness', 'duck-king harness']" \
  "$(DECK='[{"id":"abc-123","status":"waiting","title":"(3) harness","group":"duck-king"}]' \
     run 'from remote_sessions import deck_read; print(deck_read("agent@modern-caffeine", "abc-123")[2])')"
expect "no names without a title" "[]" \
  "$(DECK='[{"id":"abc-123","status":"waiting","group":"duck-king"}]' \
     run 'from remote_sessions import deck_read; print(deck_read("agent@modern-caffeine", "abc-123")[2])')"

# requests <transcript lines>: the Owner's requests counted on the machine from that transcript.
requests() {
  printf '%s\n' "$@" > "$tmp/t.jsonl"
  run "from remote_sessions import remote_read; print(remote_read('agent@modern-caffeine', '$tmp/t.jsonl')[1])"
}
reply='{"type":"assistant","message":{"content":[{"type":"text","text":"Done.\n\n### 需要你做的事\n\n1. **Pick:**\n   a. x\n   b. y\n2. **Approve**\n"}]}}'
expect "requests of the last reply" 2 "$(requests "$reply")"
expect "none once the Owner wrote" 0 "$(requests "$reply" '{"type":"user","message":{"content":"1. a"}}')"
# cached <transcript lines>: a second read with the first's stamp and a made-up count, then one after the transcript
# grew: the made-up count is kept while the transcript is unchanged.
cached() {
  printf '%s\n' "$@" > "$tmp/t.jsonl"
  run "
from remote_sessions import remote_read
d, p = 'agent@modern-caffeine', '$tmp/t.jsonl'
stamp, n, _, _ = remote_read(d, p)
print(n, remote_read(d, p, (stamp, 7, '', None))[1], end=' ')
open(p, 'a').write('{\"type\":\"user\",\"message\":{\"content\":\"ok\"}}\\n')
print(remote_read(d, p, (stamp, 7, '', None))[1])"
}
expect "an unchanged transcript keeps the last count" "2 7 0" "$(cached "$reply")"
# digests <transcript lines>: whether there is a digest, whether the stamp changes with a recap added to the transcript,
# whether the digest stays the same then, and after the same reply is given again.
digests() {
  printf '%s\n' "$@" > "$tmp/t.jsonl"
  run "
from remote_sessions import remote_read, reply_digest
d, p = 'agent@modern-caffeine', '$tmp/t.jsonl'
first = remote_read(d, p)
open(p, 'a').write('{\"type\":\"system\",\"subtype\":\"away_summary\",\"content\":\"recap\"}\\n')
recap = remote_read(d, p, first)
last = open(p).readline().replace('{', '{\"uuid\":\"u2\",', 1)
open(p, 'a').write(last)
again = remote_read(d, p, recap)
digest = [reply_digest(r[0]) for r in (first, recap, again)]
print(digest[0] is not None, recap[0] != first[0], digest[1] == digest[0], digest[2] == digest[0], again[1])"
}
expect "the digest changes with each reply, not with other lines" "True True True False 2" "$(digests "$reply")"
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
  run "from remote_sessions import remote_read
print(remote_read('agent@modern-caffeine', '$tmp/t.jsonl', None, ['harness', 'duck-king harness'])[1])"
}
cleared=11111111-2222-3333-4444-555555555555
one='{"type":"assistant","message":{"content":[{"type":"text","text":"### 需要你做的事\n\n1. **Approve**\n"}]}}'
expect "the conversation recorded after a /clear" 1 "$(recorded harness $cleared "$one")"
expect "recorded under the group's name" 1 "$(recorded "duck-king harness" $cleared "$one")"
expect "recorded with the number of requests in the name" 1 "$(recorded "%283%29 harness" $cleared "$one")"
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
  run "from remote_sessions import remote_read
print(remote_read('agent@modern-caffeine', '$tmp/t.jsonl', None, ['harness', 'duck-king harness'])[1])"
}
quiet=22222222-2222-3333-4444-555555555555
expect "the newer of two records, under the group's name" 1 "$(newest harness "duck-king harness")"
expect "the newer of two records, under the title" 1 "$(newest "duck-king harness" harness)"
rm -f "$records"/*
expect "none for a missing transcript" 0 \
  "$(run "from remote_sessions import remote_read; print(remote_read('agent@modern-caffeine', '$tmp/none.jsonl')[1])")"
expect "none for an unreachable machine" 0 \
  "$(UNREACHABLE=1 run "from remote_sessions import remote_read; print(remote_read('agent@modern-caffeine', '$tmp/t.jsonl')[1])")"

# state <agent-deck status> <substate> <background_work> <transcript lines>: the state the tab shows for session
# abc-123, whose transcript is t.jsonl holding the lines (none: no transcript), with no role-context record; its
# tmux session is $PANE, agentdeck_harness_1 unless set (empty: agent-deck names none).
state() {
  local status=$1 substate=$2 work=$3 pane=${PANE-agentdeck_harness_1}; shift 3
  rm -f "$tmp/t.jsonl"
  [ $# -gt 0 ] && printf '%s\n' "$@" > "$tmp/t.jsonl"
  DECK="[{\"id\":\"abc-123\",\"status\":\"$status\",\"substate\":\"$substate\",\"background_work\":$work,\"transcript_path\":\"$tmp/t.jsonl\",${pane:+\"tmux_session\":\"$pane\",}\"title\":\"harness\"}]" \
    run "from remote_sessions import read_state; print(read_state('agent@modern-caffeine', 'abc-123', {})[0])"
}
# at <seconds ago>: a transcript timestamp.
at() {
  python3 -c 'import sys, time; from datetime import datetime, timezone
print(datetime.fromtimestamp(time.time() - float(sys.argv[1]), timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))' "$1"
}
# launched <seconds ago> <id>, shell <seconds ago> <id> [<command>], ended <id>: a background subagent started, a
# background shell started (with the Bash call that ran it when a command is given), and the notification that the
# work ended.
launched() {
  printf '{"type":"user","timestamp":"%s","toolUseResult":{"agentId":"%s","isAsync":true,"status":"async_launched"},"message":{"content":[{"type":"tool_result","tool_use_id":"t1","content":"started"}]}}' "$(at "$1")" "$2"
}
shell() {
  [ -n "${3:-}" ] && printf '{"type":"assistant","timestamp":"%s","message":{"content":[{"type":"tool_use","id":"t2","name":"Bash","input":{"command":"%s","run_in_background":true}}]}}\n' "$(at "$1")" "$3"
  printf '{"type":"user","timestamp":"%s","toolUseResult":{"stdout":"","backgroundTaskId":"%s"},"message":{"content":[{"type":"tool_result","tool_use_id":"t2","content":"started"}]}}' "$(at "$1")" "$2"
}
ended() {
  printf '{"type":"user","timestamp":"%s","message":{"content":"<task-notification>\\n<task-id>%s</task-id>\\n<status>completed</status>\\n</task-notification>"}}' "$(at 1)" "$1"
}
expect "a subagent agent-deck misses" subagent "$(state waiting idle-at-empty-prompt null "$(launched 60 a1)")"
expect "a background shell agent-deck misses" shell "$(state waiting idle-at-empty-prompt null "$(shell 60 b1)")"
expect "work that ended" idle "$(state waiting idle-at-empty-prompt null "$(launched 60 a1)" "$(ended a1)")"
expect "work started before the claude process" idle \
  "$(state waiting idle-at-empty-prompt null "$(launched 7200 a1)")"
expect "a long-running shell after 3 minutes, as on a local tab" shell \
  "$(state waiting idle-at-empty-prompt null "$(shell 600 b1 'just test')")"
expect "a long-lived shell after 3 minutes, as on a local tab" idle \
  "$(state running background-work '{"kind":"bash"}' "$(shell 600 b1 'npm run dev')")"
expect "a session at a permission prompt stays waiting" waiting \
  "$(state waiting interactive-menu null "$(launched 60 a1)")"
expect "a running turn stays running" running "$(state running "" null "$(launched 60 a1)")"
expect "agent-deck's work when the transcript is gone" subagent \
  "$(state running background-work '{"kind":"agent"}')"
expect "agent-deck's work when the claude process is not found" monitoring \
  "$(NOPANE=1 state waiting watching '{"kind":"monitor"}' "$(launched 60 a1)")"
expect "agent-deck's work when its pane runs no claude" monitoring \
  "$(NOCLAUDE=1 state waiting watching '{"kind":"monitor"}' "$(launched 60 a1)")"
expect "agent-deck's work when it names no tmux session, not another session's claude" monitoring \
  "$(PANE= state waiting watching '{"kind":"monitor"}' "$(launched 60 a1)")"
expect "the tmux session by its exact name, not as a prefix" monitoring \
  "$(PANE=agentdeck_harness state waiting watching '{"kind":"monitor"}' "$(launched 60 a1)")"
expect "the claude under a wrapping shell" subagent \
  "$(WRAPPED=1 state waiting idle-at-empty-prompt null "$(launched 60 a1)")"
expect "work started before that claude, after the shell" idle \
  "$(WRAPPED=1 state waiting idle-at-empty-prompt null "$(launched 7200 a1)")"
# timed <until offset>: a second read given the first's stamp, with a made-up count and a timed work that stops
# counting <until offset> seconds from now: the made-up count is kept until then, and read again after.
timed() {
  printf '%s\n' "$(shell 60 b1 'npm run dev')" > "$tmp/t.jsonl"
  run "
import time
from remote_sessions import remote_read
d, p, pane = 'agent@modern-caffeine', '$tmp/t.jsonl', 'agentdeck_harness_1'
stamp, n, work, until = remote_read(d, p, None, (), pane)
print(work, round(until - time.time()), remote_read(d, p, (stamp, 7, 'shell', time.time() + $1), (), pane)[1])"
}
expect "a timed work's stamp is kept until it stops counting" "shell 120 7" "$(timed 60)"
expect "and read again once it has" "shell 120 0" "$(timed -1)"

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

# polls <python list of (title, state, owner, reply)>: show_status run once for each, with one record of the badge. A
# title of None leaves it as the last call made it. Prints what follows "@m" in the title after each, "-" for nothing.
polls() {
  run "
import subprocess, sys
import remote_sessions as r
title, badge = '', {}
r.this_tab = lambda: ('WS', 'SURF', title)
class Done: returncode = 0
def rename(args, **kwargs):
    global title
    title = args[-1]
    return Done
r.subprocess = type('S', (), {'run': staticmethod(rename), 'DEVNULL': None, 'TimeoutExpired': subprocess.TimeoutExpired})
for before, state, owner, reply in $1:
    title = title if before is None else before
    r.show_status(state, owner, reply, badge)
    print(title.partition('@m')[2] or '-', end=';')"
}
expect "requests cleared from the sidebar stay off until the next reply" \
  " · idle · owner 2; · idle; · shell; · idle · owner 1;" \
  "$(polls "[('h @m', 'idle', 2, 'r1'), ('h @m · idle', 'idle', 2, 'r1'), (None, 'shell', 2, 'r1'), (None, 'idle', 1, 'r2')]")"
expect "and stay off after the machine was offline or a turn ran" \
  " · idle · owner 2; · idle; · offline; · running; · idle;" \
  "$(polls "[('h @m', 'idle', 2, 'r1'), ('h @m · idle', 'idle', 2, 'r1'), (None, 'offline', 0, None), (None, 'running', 0, None), (None, 'idle', 2, 'r1')]")"
expect "requests this program took off itself come back" \
  " · idle · owner 2; · offline; · idle · owner 2;" \
  "$(polls "[('h @m', 'idle', 2, 'r1'), (None, 'offline', 0, None), (None, 'idle', 2, 'r1')]")"
expect "a rename of the whole title, as run-cmux-up does, is not a clear" \
  " · idle · owner 2; · idle · owner 2;" \
  "$(polls "[('h @m', 'idle', 2, 'r1'), ('h @m', 'idle', 2, 'r1')]")"
expect "clearing one reply does not clear one that came since" \
  " · idle · owner 2; · idle · owner 2;" \
  "$(polls "[('h @m', 'idle', 2, 'r1'), ('h @m · idle', 'idle', 2, 'r2')]")"
# A rename cmux refuses leaves the title as it was: nobody cleared it.
expect "a failed rename is not a clear" "{'shown': 'r1'}" "$(run "
import subprocess
import remote_sessions as r
r.this_tab = lambda: ('WS', 'SURF', title)
run, badge, title = subprocess.run, {}, 'h @m · idle'
class Failed: returncode = 1
class Done: returncode = 0
for result in (Failed, Done):
    subprocess.run = lambda *a, **k: result
    r.show_status('idle', 2, 'r1', badge)
print(badge)")"

# This machine's own agent-deck, "-" in the destination's place, is read without ssh, which would fail here.
cat > "$tmp/bin/agent-deck" <<'EOF'
#!/usr/bin/env bash
[ "$1" = list ] && printf '%s' "$DECK"
[ "$1 $2" = "session attach" ] && echo "attached $3"
exit 0
EOF
chmod +x "$tmp/bin/agent-deck"
expect "a session of this machine" running "$(DECK='[{"id":"abc-123","status":"running"}]' UNREACHABLE=1 \
  run 'from remote_sessions import deck_status; print(deck_status("-", "abc-123"))')"
expect "attaching to a session of this machine" "attached abc-123" "$(UNREACHABLE=1 \
  run 'from remote_sessions import attach_loop; attach_loop("-", "abc-123")')"

exit $failed
