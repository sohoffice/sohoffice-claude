# sohoffice-claude

- [What this repository is](#what-this-repository-is)
- [Layout](#layout)
- [Making a change](#making-a-change)
- [Review settings](#review-settings)
- [Going on by itself](#going-on-by-itself)
- [Tests](#tests)

## What this repository is

Tools every project shares for working with coding agents: the global skills and global rules, hooks, scripts and
the services they install. `README.md` is the overview for people; each component has its own README with its use,
installation and tests. `just --list` lists the deploy and install commands.

## Layout

- `skills/<skill>/`: a global skill, deployed to `~/.claude/skills/<skill>/` by `just deploy-skills`.
- `global/AGENTS.md`: the global rules, deployed by the same command to `~/.claude/CLAUDE.md` (Claude Code),
  `~/.codex/AGENTS.md` (Codex) and `~/.gemini/config/AGENTS.md` (Antigravity).
- `scripts/`: the deploy script, the session launchers and the service installer that the components share.
- One top-level folder for each other component, such as `md-preview/` or `background-status/`, as `README.md`'s
  〈目錄結構〉 lists them.

## Making a change

- Every change goes through a PR linked to an issue of this repository, as the `commit-pr` skill says.
- Edit the global skills and rules here, never their deployed copies: a deploy stops on a copy changed outside this
  repository. After the merge, deploy from the main clone, `~/workspaces/sohoffice-claude`.
- A component that a `just install-...` command installs runs from its installed copy: install it again from the main
  clone after the merge.
- A change that concerns sessions, such as how they are started, named, watched or shown, covers both ways of running
  them, agent-deck and cmux, on their own and together. Its issue says what each does, and it is tested in both.
- The same scripts run on macOS and on Linux (the agent host); what differs is kept in the few places `README.md`'s
  〈在 macOS 和 Linux 上使用〉 names.
- Code, comments, skills, `AGENTS.md` files and the commits on a branch are in English. READMEs, issues, PRs (whose
  title becomes the squash commit's title on `main`) and messages to people are in Traditional Chinese.

## Review settings

For the `pr-review` skill, this repository uses the defaults: no reviewer App (the reviewer approves with a PR
comment), no PR channel, the human's approval for every PR, and the default reviewer effort.

## Going on by itself

The harness session goes from one ticket to the next without the Owner typing `/clear`, with the
`orchestrator-continue` skill, which its `sessions.json` entry lists. These are this repository's settings for it.

- **The next ticket.** An open issue of this repository (`gh issue list --state open --limit 500 --json
  number,title,labels`): one the Owner named in the conversation first, then by label, `P0`, `P1`, `P2`; within a
  label, one already begun before a new one, then the oldest. An issue the harness opens gets the label it suggests,
  and the report to the Owner says which and why. Skip an issue that:
  - has no such label: ask the Owner for one in the next report;
  - has the `waiting` label: what is left waits on a date, on someone else or on the Owner, such as an answer or a step
    only they can do. The harness adds the label, with a comment that names what the issue waits for, before it leaves
    such an issue. Before picking a ticket, it checks these issues and takes the label off each whose wait is over;
  - has an open PR that waits on the Owner: on their approval, or on their decision about a PR raised to them.
- **Waiting on the Owner is not a stop point.** While a PR waits on the Owner, go on with another ticket, in its own
  worktree. At most two PRs wait at a time.
- **Stop points.** Stop, tell the Owner why, and do not run `orchestrator-continue` when:
  - no issue is left to pick;
  - two PRs wait on the Owner;
  - a merged change needs a step only the Owner can do, and the other work depends on it.
- **Work for other projects** goes on as the `harness` skill says. A message from another session is handled first; it
  pauses a pending clear, which goes on by itself afterwards. If it changes the next piece of work, run
  `orchestrator-continue` again; if it leads to a stop point, run `orchestrator-continue --cancel`.

## Tests

Run the tests of what you changed; none needs network access or touches the installed copies.

| Component | Command |
| :--- | :--- |
| Skill and rules deploy | `scripts/test-skills.sh` |
| skills-sync | `skills-sync/test-skills-sync.sh` |
| pr-review's `run-review.sh`, Codex hook | `scripts/test-run-review.sh`, `python3 scripts/test-codex-hook.py` |
| runme | `python3 scripts/test-runme.py` |
| installed-versions, or anything a `just install-...` command installs | `python3 scripts/test-installed-versions.py` |
| run-deck-up, run-cmux-up | `python3 scripts/test-deck-up.py`, `python3 -B scripts/test-mirror.py`, `python3 scripts/test-cmux-up.py` |
| Sessions on another machine | `scripts/test-remote-sessions.sh`, `scripts/test-remote-status.sh`, `python3 -B scripts/test-mirror.py` |
| outbox-pull | `scripts/test-outbox-pull.sh` |
| slides, md-preview | `python3 slides/test-slides.py` |
| background-status | `python3 -B background-status/test-background-status.py` |
| compact-language | `python3 -B compact-language/test-compact-language.py` |
| fleet-status | `python3 -B fleet-status/test-fleet-status.py` |
| claude-sessions's reply summary | `node vscode/claude-sessions/test-summary.mjs` |
| idle-guard | `python3 -B idle-guard/test-idle-guard.py` |
| session-watchdog | `python3 -B session-watchdog/test-session-watchdog.py` |
| role-context | `python3 role-context/test-role-context.py` |
| gh-tickets | `python3 gh-tickets/test-gh-tickets.py`, `python3 gh-tickets/test-gh-tickets-watch.py` |
| doc-items | `python3 doc-items/test-doc-items.py` |
| orchestrator-continue | `python3 orchestrator-continue/test-orchestrator-continue.py` |
| version-check | `python3 -B version-check/test-version-check.py` |
