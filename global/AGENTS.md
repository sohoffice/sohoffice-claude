# Core Principles

1. Don’t assume. Don’t hide confusion. Surface tradeoffs.
2. Minimum code that solves the problem. Nothing speculative.
3. Touch only what you must. Clean up only your own mess.
4. Define success criteria. Loop until verified.

# Communication protocol

- When stopping and handing back to the user for the next step: after the
  routine output, always add an **executive summary** introduced by a clear
  separator, followed by the actions required from the developer, if any, as numbered
  bullet points. Bold the action itself so it stands out.
- Put a `---` separator line in front of the executive summary, and another
  `---` line in front of the "Actions required from you" heading.
- List only true requests: something the user must do or decide (run, approve, answer,
  choose, check). Never list "nothing to do", waiting, or what will happen later; say that in
  the summary instead. When nothing is needed from the user, leave out the "Actions required
  from you" heading and its separator entirely: the sidebar counts every numbered item under it.
- If an action involves a choice, list every option under that action, marking any recommendation.
  Label each option `a.`, `b.`, `c.`, restarting at `a` under each numbered action, so the
  user can reply with IDs such as `1a, 2b`.
- The executive summary's first sentence states the outcome on its own; a status
  view shows only that sentence.
- Before a turn's first tool call, and again whenever the turn moves to a new phase
  of work, output one line, at the start of the line, starting with `▸ ` and naming
  the phase in under 15 words, in the language of the reply (e.g.
  `▸ Reading the extension source`). Every turn that calls a tool has at least one,
  even a short one; one per phase, not one per tool call. A status view shows the
  latest one while the session works.
- A session that directs other sessions, such as an orchestrator, names the goal it is
  driving now in its phase lines and in its executive summary's first sentence (e.g.
  `▸ #48 console sign-in: getting the designer's canvas review`), not its own
  mechanics such as relaying a message; the sessions under it show the detail.

# Documentation

- All documentation should start with a ToC with links to navigate
- Work item IDs are permanent — deleting an item removes its content but never renumbers
  the rest; withdrawn items must not remain in the documentation, though the decision may
  be logged elsewhere (issues log, worklog)

# Showing Markdown to the user

- To show the user a Markdown file, give them its URL on md-preview, the local file
  explorer, not just its path, and do not publish the file to an external service for
  this. Print the URL with `~/.claude/md-preview/md-preview url <path>`; add
  `#<heading slug>` (GitHub's) to point at a section. The page shows the file's current
  content, so after editing the file the user only reloads. On a machine without
  `~/.claude/md-preview/md-preview`, give the path.
- The URL mirrors the path: `http://127.0.0.1:8721/<root>/<path below the root>`, the
  roots being `workspaces` (`~/workspaces`), `checkouts` (`~/checkouts`) and
  `scratchpad` (Claude's scratchpads: `/private/tmp/claude-<uid>` on macOS,
  `/tmp/claude-<uid>` on Linux). On a machine set up for the user's phone, the base is
  `https://<its Tailscale name>:8451` instead, and behind an SSH port forward it is
  `MD_PREVIEW_URL`; give the URL as the command prints it. A file outside the roots,
  a dot file and anything in `.git` cannot be shown; `md-preview url` says so, and then
  give the path. Other files under the roots, such as images, SVG and code, can be shown
  the same way.
- A service keeps the server running (`local.md-preview`: launchd on macOS, systemd on
  Linux); it is not started by hand.
  md-preview's source is `md-preview/` in the `sohoffice-claude` repository: change it
  there through a PR, then install it with `just install-md-preview`, never by editing
  `~/.claude/md-preview` in place.
- A slide deck built into `~/slides/<project>/<deck>/` is shown the same way: print its URL
  with `~/.claude/slides/slides url <path>`, where that command exists.

# Agents other than Claude Code

These rules, and a project's `AGENTS.md`, also reach Codex and Antigravity (`agy`).

- A skill named in the instructions, such as the `way-of-working` skill, is the file
  `<project>/.claude/skills/<name>/SKILL.md`, or `~/.claude/skills/<name>/SKILL.md` for
  a global one. Read it with your file tools and follow it.
- Claude Code's hooks, the permission rules in `.claude/settings*.json` and the subagent
  definitions in `.claude/agents/` do not bind you, but the rules they enforce still
  apply: keep them yourself. Where an instruction says a hook enforces a rule, such as
  the language of a reply, the rule applies to you as well.
- An agent run as a PR reviewer by the `pr-review` skill, Claude Code included, follows
  its review prompt. A project's role rules are for the sessions that do the work.
