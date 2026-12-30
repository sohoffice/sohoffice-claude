# Print all available commands
help:
    @just --list

# Copy the skills in skills/ to ~/.claude/skills, deleting what the repo deleted, and global/AGENTS.md to ~/.claude/CLAUDE.md, ~/.codex/AGENTS.md and ~/.gemini/config/AGENTS.md; stops on changes made there
deploy-skills force="":
    @scripts/skills.sh deploy {{force}}

# Report changes made in ~/.claude/skills or the deployed global rules outside this repo since the last deploy
check-skills:
    @scripts/skills.sh check

# List which commit each installed component is at, and whether it is the latest on main; changes nothing
installed-versions:
    @scripts/installed-versions.py

# Stand up the sessions a project declares in .claude/sessions.json as agent-deck sessions (already running ones are left alone)
run-deck-up project=invocation_directory() group="":
    @scripts/deck-up.py {{ if group != "" { "--group " + quote(group) } else { "" } }} {{quote(project)}}

# Link scripts/run-deck-up into ~/.local/bin, so `run-deck-up` in any project folder stands up its sessions
install-run-deck-up:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/run-deck-up" ~/.local/bin/run-deck-up && echo "linked ~/.local/bin/run-deck-up"

# Stand up the sessions a project declares in .claude/sessions.json as tabs of its cmux workspace (pass "--restart" to reopen tabs started with other arguments)
run-cmux-up project=invocation_directory() restart="":
    @scripts/cmux-up.py {{restart}} {{quote(project)}}

# Link scripts/run-cmux-up into ~/.local/bin, so `run-cmux-up` in any project folder stands up its sessions in cmux
install-run-cmux-up:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/run-cmux-up" ~/.local/bin/run-cmux-up && echo "linked ~/.local/bin/run-cmux-up"

# Link scripts/outbox-pull into ~/.local/bin, so `outbox-pull <name>` copies what a session on agent-host left in ~/outbox/<name>/ to this Mac
install-outbox-pull:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/outbox-pull" ~/.local/bin/outbox-pull && echo "linked ~/.local/bin/outbox-pull"

# Copy md-preview to ~/.claude/md-preview and (re)start its launchd agent, local.md-preview
install-md-preview:
    @md-preview/install.sh

# Copy slides to ~/.claude/slides and (re)start its service, local.slides, which serves the decks in ~/slides
install-slides:
    @slides/install.sh

# Write agent-deck web's own settings and token to ~/.config/agent-deck-web and (re)start its service, local.agent-deck-web, on 127.0.0.1:8420; mode is read-only (default) or input, which lets the page type into sessions
install-agent-deck-web mode="read-only":
    @agent-deck-web/install.sh "{{mode}}"

# Keep an SSH tunnel to another machine's md-preview, on 127.0.0.1:<port> here: just install-md-preview-tunnel agent@modern-caffeine 18721
install-md-preview-tunnel dest port:
    @md-preview/install-tunnel.sh "{{dest}}" "{{port}}"

# Link gh-tickets and gh-tickets-watch into ~/.local/bin: `gh-tickets --project <owner>/<number>` lists a board's issues by type, label and status; gh-tickets-watch waits in the background until such a check finds one
install-gh-tickets:
    @mkdir -p ~/.local/bin && for f in gh-tickets gh-tickets-watch; do ln -sf "{{justfile_directory()}}/gh-tickets/$f" ~/.local/bin/$f && echo "linked ~/.local/bin/$f"; done

# Link doc-items into ~/.local/bin: it indexes the work items in a project's docs/, reads one of them, not the whole document, and checks their size
install-doc-items:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/doc-items/doc-items" ~/.local/bin/doc-items && echo "linked ~/.local/bin/doc-items"

# Link orchestrator-continue into ~/.local/bin
install-orchestrator-continue:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/orchestrator-continue/orchestrator-continue" ~/.local/bin/orchestrator-continue && echo "linked ~/.local/bin/orchestrator-continue"

# Copy role-context to ~/.claude/role-context and register it as a SessionStart hook, so every session gets its role prompt again on each start, resume and compact
install-role-context:
    @role-context/install.sh

# Copy compact-language to ~/.claude/compact-language and register it as a PreCompact and a SessionStart (compact) hook, so compaction summaries and the replies after them keep the language setting's language
install-compact-language:
    @compact-language/install.sh

# Copy idle-guard to ~/.claude/idle-guard and register it as a UserPromptSubmit hook, so the Owner's first prompt after an hour of idle is stopped with the cost of rewriting the expired prompt cache and a hint to /clear
install-idle-guard:
    @idle-guard/install.sh

# Copy background-status to ~/.claude/background-status and register it as a Stop, StopFailure, Interrupt, SessionStart, SessionEnd and UserPromptSubmit hook, so a local cmux tab's title shows the session's background work and the Owner's requests (macOS only; install the cmux sidebar first)
install-background-status:
    @background-status/install.sh

# Copy fleet-status to ~/.claude/fleet-status and register it as a Stop, UserPromptSubmit, SessionStart and SessionEnd hook, so agent-deck's list shows how many requests a session leaves for the Owner, and agent-deck web's Fleet shows what it waits for the Owner on under "Needs input", and one whose background work goes on under "In progress"
install-fleet-status:
    @fleet-status/install.sh

# Copy skills-sync to ~/.claude/skills-sync and (re)load local.skills-sync, which deploys the global skills and rules from this clone's latest main every 10 minutes
install-skills-sync:
    @skills-sync/install.sh

# Copy version-check to ~/.claude/version-check and (re)load local.version-check, which checks once a day whether this machine's models and tools are behind and keeps one issue of this repo for what is
install-version-check:
    @version-check/install.sh

# Copy session-watchdog to ~/.claude/session-watchdog and (re)load its launchd agent, local.session-watchdog
install-session-watchdog:
    @session-watchdog/install.sh

# Copy the agents-tree custom sidebar to ~/.config/cmux/sidebars; pick it from the sidebar button's right-click menu
install-cmux-sidebar:
    @cmux-sidebar/install.sh
