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
deck-standup project=invocation_directory() group="":
    @scripts/deck-standup.py {{ if group != "" { "--group " + quote(group) } else { "" } }} {{quote(project)}}

# Link scripts/deck-standup into ~/.local/bin, so `deck-standup` in any project folder stands up its sessions
install-deck-standup:
    @mkdir -p ~/.local/bin && ln -sf "{{justfile_directory()}}/scripts/deck-standup" ~/.local/bin/deck-standup && echo "linked ~/.local/bin/deck-standup"
