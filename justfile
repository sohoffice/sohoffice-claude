# Print all available commands
help:
    @just --list

# Copy the skills in skills/ to ~/.claude/skills, deleting what the repo deleted; stops on changes made there
deploy-skills force="":
    @scripts/skills.sh deploy {{force}}

# Report changes made in ~/.claude/skills outside this repo since the last deploy
check-skills:
    @scripts/skills.sh check

# Stand up the sessions a project declares in .claude/sessions.json as agent-deck sessions (already running ones are left alone)
run-deck-up project=invocation_directory() group="":
    @scripts/deck-up.py {{ if group != "" { "--group " + quote(group) } else { "" } }} {{quote(project)}}

# Link scripts/run-deck-up into ~/.local/bin, so `run-deck-up` in any project folder stands up its sessions
install-run-deck-up:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/run-deck-up" ~/.local/bin/run-deck-up && echo "linked ~/.local/bin/run-deck-up"

# Stand up the sessions a project declares in .claude/sessions.json as tabs of its cmux workspace (pass "--restart" to reopen tabs started with other arguments)
run-cmux-sessions-up project=invocation_directory() restart="":
    @scripts/cmux-sessions-up.py {{restart}} {{quote(project)}}

# Link scripts/run-cmux-sessions-up into ~/.local/bin, so `run-cmux-sessions-up` in any project folder stands up its sessions in cmux
install-run-cmux-sessions-up:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/run-cmux-sessions-up" ~/.local/bin/run-cmux-sessions-up && echo "linked ~/.local/bin/run-cmux-sessions-up"

# Link scripts/outbox-pull into ~/.local/bin, so `outbox-pull <name>` copies what a session on agent-host left in ~/outbox/<name>/ to this Mac
install-outbox-pull:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/outbox-pull" ~/.local/bin/outbox-pull && echo "linked ~/.local/bin/outbox-pull"

# Copy md-preview to ~/.claude/md-preview and (re)start its launchd agent, local.md-preview
install-md-preview:
    @md-preview/install.sh

# Copy session-watchdog to ~/.claude/session-watchdog and (re)load its launchd agent, local.session-watchdog
install-session-watchdog:
    @session-watchdog/install.sh
