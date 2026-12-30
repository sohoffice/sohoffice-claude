# Installs a per-user background service from one description, on macOS as a launchd agent and on Linux as a
# systemd user unit. Sourced by the install.sh of md-preview, slides, session-watchdog, skills-sync and others.
#
# service_install <label> <description> <keepalive | every:SECONDS> <log file> <program> [args...]
#   keepalive      start at load and restart whenever it exits (a server)
#   every:SECONDS  run at load, then every SECONDS (a periodic job)
# Safe to run again: a changed description takes effect.

service_install() {
  case $(uname -s) in
    Darwin) _service_launchd "$@" ;;
    Linux) _service_systemd "$@" ;;
    *) echo "service: unsupported system $(uname -s)" >&2; return 1 ;;
  esac
}

# The replacements are quoted: Bash 5.2's patsub_replacement would read a bare & in them as the matched text.
# Bash 3.2 keeps those quotes literally inside "${...}", so each replacement is an assignment.
_xml() { local s=${1//&/'&amp;'}; s=${s//</'&lt;'}; s=${s//>/'&gt;'}; printf '%s' "$s"; }

_service_launchd() {
  local label=$1 description=$2 schedule=$3 log=$4 a
  shift 4
  local plist=$HOME/Library/LaunchAgents/$label.plist service=gui/$(id -u)/$label
  mkdir -p "$(dirname "$plist")"
  {
    printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
      '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
      "<!-- $(_xml "$description") (written by scripts/service.sh) -->" \
      '<plist version="1.0"><dict>'
    printf '  <key>Label</key><string>%s</string>\n' "$(_xml "$label")"
    printf '  <key>ProgramArguments</key><array>\n    '
    for a in "$@"; do printf '<string>%s</string>' "$(_xml "$a")"; done
    printf '\n  </array>\n'
    case $schedule in
      keepalive) printf '  <key>RunAtLoad</key><true/>\n  <key>KeepAlive</key><true/>\n' ;;
      every:*) printf '  <key>StartInterval</key><integer>%d</integer>\n  <key>RunAtLoad</key><true/>\n' "${schedule#every:}" ;;
      *) echo "service: unknown schedule $schedule" >&2; return 1 ;;
    esac
    printf '  <key>StandardOutPath</key><string>%s</string>\n' "$(_xml "$log")"
    printf '  <key>StandardErrorPath</key><string>%s</string>\n' "$(_xml "$log")"
    printf '</dict></plist>\n'
  } > "$plist"
  plutil -lint -s "$plist"
  # Reload the agent, so a changed plist takes effect too; bootout returns before the job is gone.
  if launchctl print "$service" >/dev/null 2>&1; then
    launchctl bootout "$service"
    for _ in $(seq 50); do launchctl print "$service" >/dev/null 2>&1 || break; sleep 0.1; done
  fi
  launchctl bootstrap "gui/$(id -u)" "$plist"
}

# One systemd word: quoted, with the characters systemd expands escaped.
_unit_word() { local s=${1//\\/\\\\}; s=${s//\"/\\\"}; s=${s//%/%%}; s=${s//\$/\$\$}; printf '"%s"' "$s"; }

_service_systemd() {
  local label=$1 description=$2 schedule=$3 log=$4 a cmd=
  shift 4
  local dir=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
  for a in "$@"; do cmd+="${cmd:+ }$(_unit_word "$a")"; done
  mkdir -p "$dir"
  {
    printf '# Written by sohoffice-claude'"'"'s scripts/service.sh.\n[Unit]\nDescription=%s\n\n[Service]\n' "$description"
    # Services get a short PATH; add the per-user and common tool locations the job may need.
    printf 'Environment=%s\n' "$(_unit_word "PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin")"
    printf 'ExecStart=%s\nStandardOutput=append:%s\nStandardError=append:%s\n' "$cmd" "$log" "$log"
    case $schedule in
      keepalive) printf 'Restart=always\nRestartSec=1\n\n[Install]\nWantedBy=default.target\n' ;;
      every:*) printf 'Type=oneshot\n' ;;
      *) echo "service: unknown schedule $schedule" >&2; return 1 ;;
    esac
  } > "$dir/$label.service"
  if [[ $schedule == every:* ]]; then
    printf '[Unit]\nDescription=Run %s every %s seconds\n\n[Timer]\nOnActiveSec=0\nOnUnitActiveSec=%ds\n\n[Install]\nWantedBy=timers.target\n' \
      "$label" "${schedule#every:}" "${schedule#every:}" > "$dir/$label.timer"
  else
    rm -f "$dir/$label.timer"
  fi
  systemctl --user daemon-reload
  if [[ $schedule == every:* ]]; then
    systemctl --user enable "$label.timer" >/dev/null
    systemctl --user restart "$label.timer"
  else
    systemctl --user enable "$label.service" >/dev/null
    systemctl --user restart "$label.service"
  fi
  # Without linger, systemd stops the user's services at logout. The host's setup enables it, never this script.
  if [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" != yes ]; then
    echo "warning: linger is off for $(id -un), so $label stops at logout; the host's setup should run: sudo loginctl enable-linger $(id -un)" >&2
  fi
}
