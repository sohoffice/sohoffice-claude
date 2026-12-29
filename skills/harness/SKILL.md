---
name: harness
description: Duties of the harness session, which maintains skills, CLAUDE.md files, settings, hooks and other Claude Code configuration. Use in a session whose name ends with `harness` (e.g. `myapp harness`), and whenever a harness artefact is added, changed or removed, so every affected session is told to reload; also how the harness picks up the work a project queues for it as GitHub issues.
---

# Harness

## Contents

- [Scope](#scope)
- [Shared or dedicated](#shared-or-dedicated)
- [Agent sessions](#agent-sessions)
- [Subagent roles](#subagent-roles)
- [Broadcast on every update](#broadcast-on-every-update)
- [Choosing the recipients](#choosing-the-recipients)
  - [Changes that need no action](#changes-that-need-no-action)
- [Message content](#message-content)
- [Queued work](#queued-work)
- [Rules](#rules)

## Scope

A session name usually ends with its role and may carry a prefix: the project name (`myapp developer`), a ticket ID, or nothing. Names are not a reliable record of a session's project; see [Choosing the recipients](#choosing-the-recipients).

The harness session owns the configuration that shapes other sessions' behaviour:

| Level | Artefacts | Affects |
| :--- | :--- | :--- |
| Global | `~/.claude/CLAUDE.md` and its copies for Codex and Antigravity (`~/.codex/AGENTS.md`, `~/.gemini/config/AGENTS.md`), `~/.claude/skills/`, `~/.claude/settings.json`, the status line script, global hooks | All sessions |
| Project | `<project>/.claude/skills/`, `<project>/CLAUDE.md` and the files it imports, such as `<project>/AGENTS.md`, `<project>/.claude/settings*.json`, `<project>/.claude/sessions.json`, `<project>/.claude/agents/`, `<project>/.claude/apps.json`, project hooks | Sessions of that project |

Global skills are version controlled in `~/workspaces/sohoffice-claude/skills/`, a public repository. Edit them there, commit, then run `just deploy-skills` in that repository to copy them to `~/.claude/skills/`; never edit the deployed copies: the next deploy stops on them, and the daily check reports them (`just check-skills` shows the changes). Skills there that the repository does not hold (such as `synced/`) are not ours to manage. The global `CLAUDE.md` is kept the same way, in `global/AGENTS.md` of that repository: the same `just deploy-skills` copies it to `~/.claude/CLAUDE.md`, and to `~/.codex/AGENTS.md` and `~/.gemini/config/AGENTS.md` for Codex and Antigravity, and the same rule holds: never edit a deployed copy. Keep project specifics (Slack IDs, GitHub App names, project names) out of global skills and the global `CLAUDE.md`: they belong in each project's instructions.

## Shared or dedicated

One shared harness session, `sohoffice-claude harness`, run from `~/workspaces/sohoffice-claude`, serves every project that has no harness session of its own. A project served by it declares no `harness` role in its `sessions.json`, and its way of working names `sohoffice-claude harness` as the session to message about Claude configuration.

- **When a project gets its own.** When it queues work for its harness ([Queued work](#queued-work)), when the harness's work is tied to a machine other than the shared harness's, or when its configuration changes often and steadily. The human decides; without such a reason, use the shared harness.
- **Working on another project.** The shared harness starts with only its own project's instructions. Before changing another project, it reads that project's `CLAUDE.md`, the files it imports (`@AGENTS.md`) and its way of working with the Read tool, and follows them for the ticket, the PR, the review and the approval. It works in a worktree of that project, never in the main checkout, which that project's sessions use.
- **Global artefacts.** Only the shared harness changes the global skills and the other global artefacts in the table above. A dedicated harness that needs such a change opens an issue in the `sohoffice-claude` repository and messages the shared harness; it does not open the PR itself.

## Agent sessions

A project that runs one session per role declares them in `<project>/.claude/sessions.json`. The Claude Sessions VS Code extension (`vscode/claude-sessions` in `sohoffice-claude`) reads it and, when the folder opens, starts each declared session that is not already running, resuming its latest conversation:

```json
{
  "project": "myapp",
  "sessions": [
    { "role": "orchestrator", "skills": ["orchestrator"], "remoteControl": true, "model": "opus", "effort": "medium" },
    { "role": "UI developer", "parent": "orchestrator", "description": "owning the client apps", "skills": ["way-of-working", "task-execution"] }
  ]
}
```

| Field | Meaning |
| :--- | :--- |
| `project` | Session name prefix; the session is named `<project> <role>`. Defaults to the folder name |
| `launcher` | Optional; the only value is `"agent-deck"`: the project's sessions run in agent-deck, and `run-cmux-up` starts them there with `run-deck-up` and only attaches tabs to them |
| `sessions[].role` | The role, as the project's role table names it (the session name's ending) |
| `sessions[].skills` | Optional skills the session invokes at start and after a compaction, in order; the first defines the role. `"skill": "<name>"` is accepted for one skill. Without it the project's `CLAUDE.md` defines the role |
| `sessions[].description` | Optional words on the role for the system prompt, such as `owning the back end` |
| `sessions[].remoteControl` | `true` to start the session with Remote Control, so the human can drive it from claude.ai/code or the Claude app |
| `sessions[].parent` | Optional role of the session this one works under, such as `orchestrator` for a developer; the extension's view indents it below that session |
| `sessions[].model` | Optional model for the session, an alias such as `opus` or a full model ID. Without it the session takes the CLI's default |
| `sessions[].effort` | Optional effort level for the session, such as `medium`. Without it the session takes the CLI's default |
| `sessions[].machine` | Optional label of the machine the session runs on: its host name, such as `modern-caffeine`, never a group name such as `agent-host`, since `run-cmux-up` connects to it. Each machine's label is `$SOHOFFICE_MACHINE`, else the first line of `~/.config/sohoffice-claude/machine`; a Mac usually has none. A session runs only where its `machine` matches the label, and one without the field only on a machine with no label; the extension hides the others, `run-deck-up` on a machine with a label lists them, and `run-cmux-up` or `run-deck-up` on the Mac starts them on their machine and attaches a tab or a mirror session to each |

- **When to create it.** When the project defines roles (a role table in its `AGENTS.md` or `CLAUDE.md`, or one skill per role) and the human wants the sessions stood up together. Take the roles and skills from the role table; invent none. A project with one role needs no role table and no role skill: give the session a `role`, which names it, and leave `skills` out, so its `CLAUDE.md` alone says how it works.
- **Machines.** Set `machine` only where the human has decided which machine a role runs on (for example the orchestrator on `modern-caffeine`, a designer that needs macOS-only tools on the Mac). A `parent` on another machine is not linked: agent-deck parents are per machine. Sessions on two machines reach each other with SendMessage over Remote Control: both must run with Remote Control, signed in to the same Claude account, and each finds the other by its Remote Control name (`<project> <role>`), so set `remoteControl` on every role that messages across machines. A send is not confirmed delivered; ask for a reply where it matters (`sohoffice-claude` README, 〈跨機器聯絡〉). Setting up a machine (services, secrets, user settings) is in the same README, 〈在 macOS 和 Linux 上使用〉. A session on another machine hands the human files, such as a playtest build, through `~/outbox/<name>/`, which the human pulls to the Mac with `outbox-pull <name>` (same README, 〈把檔案交給 Owner（outbox）〉).
- **Harness role.** Declare a `harness` role only for a project with its own harness; see [Shared or dedicated](#shared-or-dedicated).
- **Parents.** Set `parent` where the project's way of working says one session directs another, such as an orchestrator over its developers; leave it out for a session that works on its own, such as the harness.
- **Order.** The file's order is the order the extension lists and starts the sessions in; put the role the human talks to first, such as the orchestrator.
- **Keep it in step.** Adding, renaming or removing a role or its skill updates `sessions.json` in the same change. It is a project artefact: broadcast the change like any other.
- **One way to start sessions.** If the project also starts sessions some other way, such as VS Code tasks in `.vscode/tasks.json` run on folder open, remove that in the same change, or every session starts twice.
- **agent-deck.** `run-deck-up`, run in the project folder (installed by `just install-run-deck-up` in `sohoffice-claude`), stands up the same sessions as agent-deck sessions instead: titled with the role (which may get the number of requests waiting for the human in front, such as `(3) orchestrator`, so address an agent-deck session by its ID), in the group (`-g`; default: the group the folder's sessions are already in, else `project`), with the role prompt passed as an instructions file; each resumes the role's conversation in the folder (named `<role>` or `<project> <role>`): the one the `role-context` hook recorded last, at the session's start, `/clear`, `/resume` or compact. A stopped session whose agent-deck record names another conversation is pointed at it first, since agent-deck's record misses a `/clear` (#77); with no record, a stopped session keeps agent-deck's, and only a missing one takes the newest. Only a role with none stands up anew. On a machine with no label, the Mac, it also starts each role whose `machine` names another host there, over SSH as for cmux below, and gives it a mirror: a local agent-deck session titled `<role> @<machine>` that attaches to it, attaches again by itself after a drop, and copies its `status` and `headline` annotations, so the `agent-deck web` page (`just install-agent-deck-web`) shows the sessions of both machines. A mirror is a view, never a session to message or to stand up as the role.
- **cmux.** `run-cmux-up`, run in the project folder (installed by `just install-run-cmux-up` in `sohoffice-claude`), stands up the same sessions as tabs of one cmux workspace, the one titled with `project`: each tab runs claude with the extension's arguments, and cmux replays those arguments whenever it restores the tab. A missing tab resumes the role's conversation, as above; a running tab started with other arguments is reported, and reopened on its conversation with `--restart`. A role whose `machine` names another host is started there by that host's `run-deck-up`, over SSH as `agent@<machine>` (another account with `SOHOFFICE_REMOTE_USER`), and gets a tab titled `<project> <role> @<machine>` that attaches to its agent-deck session; the script refuses an ssh config that would log in with the Claude key, and never stops or restarts a remote session (`sohoffice-claude` README, 〈別台機器上的角色〉). A role whose claude already runs in the Mac's own agent-deck gets the same kind of tab, titled `<project> <role> @agent-deck`, instead of a claude of its own, so the human can use one session from cmux and from the `agent-deck web` page (same README, 〈在本機 agent-deck 裡跑的角色〉).
- **One launcher.** One launcher starts a project's claude sessions: the extension, agent-deck or cmux. With agent-deck, set `launcher`, so `run-cmux-up` never starts a role in a tab after a reboot; the extension does not read the field.
- **Role on resume.** `--append-system-prompt` takes effect only when a conversation is created: `--resume` keeps the system prompt it started with, so a conversation first opened without the role prompt never gets it from the launcher. The `role-context` SessionStart hook (`just install-role-context` in `sohoffice-claude`) sends the launcher's role prompt again at every start, resume, clear and compact, and warns a role session that has none; install it on every machine that runs role sessions.

## Subagent roles

A role can run as a subagent of the session the human talks to, usually the orchestrator, instead of as its own session. A subagent shares its parent's process and MCP connections, so each role moved saves a whole session's memory, its own MCP servers included.

- **Which roles.** Roles whose work comes in separate pieces that each end with a report, such as requirements, design, testing or review. Keep a role as a session when its work runs for hours, keeps a server or emulator running, or uses the browser heavily; subagents share the parent's browser. The human decides which roles move.
- **Roles that build.** A role that writes code, runs for hours and needs servers can still move, when the human decides so, if its work is cut to fit. The parent owns the branch, the PR, the task status and the servers that must outlive a task. It spawns a new subagent for each task of the plan, which commits on a side branch in its own worktree and never pushes, and it merges that branch back after every task. A worklog entry at the end of each task carries what the next subagent must know, since it starts with no memory. A subagent that needs the browser gets its own, inline in `mcpServers:`, with the parent's shared browser tools in `disallowedTools:`.
- **Project definitions.** Each role is a file in `<project>/.claude/agents/<role>.md`, never in `~/.claude/agents/`: roles, their skills and their tools differ between projects, and a global definition would be offered in every project. A role's frontmatter preloads its skills with `skills:`; the preloaded content omits each skill's frontmatter.
- **Model and effort.** Each definition sets `model:` and `effort:` in its frontmatter, so a role does not follow the model of the session that spawns it; the human decides the values. The project's way of working says the spawning session passes neither in the Agent call, since a value passed there overrides the definition.
- **What the definition says.** The role, and the skill that holds its ownership and change flow. Do only what the brief asks, in the working tree it names; edit only the role's own files; and who commits, pushes and opens the PR, as the project's way of working sets it. Where a session owns the branch, as when the orchestrator plans a ticket, the subagent edits in that session's working tree and never commits; where the role opens its own PRs, such as an architect's documentation PR, the subagent keeps that duty. Messages to the human or other roles go into a final report, in a set shape, for the parent to pass on: a subagent cannot ask the human, and other sessions cannot message it.
- **Apps that must be running.** An MCP server that an app serves only while it runs, such as a design tool on a local port, goes inline in the definition's `mcpServers:` (the `.mcp.json` schema, keyed by name). It then connects when the subagent starts, not when the parent did. Add a check as the subagent's first step, and in the parent before spawning it: if the app does not answer, stop and ask the human to open it. To show the human when to open or close it, declare it in `<project>/.claude/apps.json` (`{"apps": [{"name": "<App>", "url": "<url>"}]}`): the status line script `~/.claude/statusline-agents.sh` shows it in red while it is needed and not running, in green while needed and running, and in grey, as closable, while running and not needed. It is needed while the file `<git common dir>/claude-needs/<app in lower case>` exists; the project's way of working says which session creates it before the work and deletes it after.
- **Project rules.** The project's way of working says who spawns each role and resumes it with SendMessage to its agent ID, that messages to and from it go through the parent, and that two browser-using subagents never run at once. A merge after the human's approval is run by the session that holds the approval in its own conversation, usually the parent, since an auto-mode permission check in another session cannot see it.
- **Keep it in step.** The same change removes the role from `sessions.json` and from every "message the <role> session" in the project's skills, `AGENTS.md` and `CLAUDE.md`.
- **Test before merging.** Definitions load only when a session starts, so a running session cannot spawn a new or changed one. Test it on the branch with a fresh `claude -p` that spawns the role with a check-only brief, for example to report its preloaded skills or its MCP tools.
- **Rolling out.** After the merge, the parent session restarts to load the definitions. They load from the parent's working tree, so a branch checked out there that was cut before the merge needs the default branch merged into it first. Each retired role session first hands its work in progress to the parent, leaving its changes in the working tree, and only then does the human close it.

## Broadcast on every update

Sessions load skills and instructions at start, so a change is invisible to a running session until it reloads. After adding, changing or removing a harness artefact, the harness session, without waiting to be asked:

1. Lists the running sessions (`ListAgents`).
2. Picks the recipients per [Choosing the recipients](#choosing-the-recipients).
3. If the change [needs no action](#changes-that-need-no-action), leaves out the sessions that have been idle for an hour or more.
4. Sends each one left a message (`SendMessage`, addressed by the name `ListAgents` prints).

## Choosing the recipients

- **Project-level change:** every session that works on the changed project, whatever its role. For example, an update to a skill under `myapp/.claude/skills/` goes to every myapp session (`myapp solution architect`, `myapp designer`, `myapp developer`, `myapp-37`, ...).
- **Global change:** every session in every project.
- Exclude the harness session itself.
- `ListAgents` does not show a session's project, so judge it from the name: a project-name prefix, a ticket ID known to belong to the project, or a role from the project's way of working. Exclude only sessions that clearly belong to another project. When unsure which project a session belongs to, include it.
- List in the final report which sessions were included or excluded on judgment, so the human can correct it.

### Changes that need no action

A message wakes its recipient. After an hour idle, a session's prompt cache has expired, so waking it rewrites its whole conversation to the cache. That is worth it only when the recipient has something to do.

- **Needs action:** the recipient must read a file again, restart, or work differently from now on, such as a new or changed rule in a skill or an instructions file it has loaded. Every recipient gets the message, however long it has been idle.
- **Needs no action:** the change works without the recipient, or changes nothing it does, such as a hook script replaced in place, or wording that leaves a rule as it was. Only a recipient that is busy, or has been idle for less than an hour, gets the message.
- When unsure which it is, treat the change as one that needs action.

`ListAgents` says that a session is idle, not for how long. For the sessions on this machine, in cmux and agent-deck alike, this lists the minutes since each one that is not busy last worked:

```bash
jq -r 'select(.status != "busy") | "\((now - .statusUpdatedAt / 1000) / 60 | floor)\t\(.name)"' ~/.claude/sessions/*.json
```

Claude Code does not document these files. A session whose idle time cannot be told, such as one on another machine or in the cloud, counts as idle for more than an hour unless `ListAgents` shows it busy.

## Message content

Each message states:

- what changed: the artefact path and whether it was added, changed or removed;
- the effect on the recipient: the new or changed rule, in a sentence or two;
- what to do. For a change that [needs no action](#changes-that-need-no-action): nothing, in so many words. For any other: read the changed file directly with the Read tool (invoking a skill again can serve a cached copy), or restart the session if the change is to settings or hooks that a running session does not pick up;
- where the recipient is to read a global skill again and is on another machine (`Remote Control` in `ListAgents`), that the skill reaches that machine through its own deploy, within 10 minutes where it runs `skills-sync` (in `sohoffice-claude`), so it reads the file after that;
- no reply is needed unless the recipient finds a problem.

## Queued work

A project can queue work for its harness session as GitHub issues on its project board, such as a ticket opened for each failed deploy, so no person has to relay it. The harness finds that work with `gh-tickets-watch` (in `sohoffice-claude`, installed with `just install-gh-tickets`): it runs `gh-tickets` checks, which list a board's issues by type, labels and the board's Status, in the background, and ends only when one finds an issue or fails. A background command costs the session nothing while it waits, and its end wakes the session, so a session with no queued work is never woken.

- **Project settings.** The project's instructions (its `AGENTS.md` or `CLAUDE.md`, or a file they point to) give one or more Queued work tables, each with: the board as `<owner>/<number>`; the `gh-tickets` criteria that select queued issues (type, labels, Status); how an issue is marked taken, such as a Status it is moved to; and the flow that handles one. A project that gives none has no queued work, and its harness checks nothing.
- **The watcher.** One command covers every table, one `--` group per table's criteria, checked at once and then every 2 hours:

  ```bash
  gh-tickets-watch -- --project <board> <criteria> [-- --project <board> <criteria>]...
  ```

  Run it from the project folder with the Bash tool's `run_in_background`, never in the foreground. Only one watcher runs per folder: a new one stops the one before.
- **Retire the old scheduled check.** An earlier version of this section had the harness create a recurring 2-hour check with `CronCreate`. When the watcher is started, list the session's scheduled jobs (`CronList`) and delete any job that runs the queued-work check (`CronDelete`); leave other jobs alone.
- **When to start it.** At session start, start it, which replaces any watcher left from an earlier run of the session. After a compaction, run `gh-tickets-watch --status` in the project folder, and start it only if none is running. Start it again after handling what it found, and after fixing what made it fail.
- **When it ends.** Exit 0: it printed the queued issues; take them as below. Exit 2: a check failed; tell the human the error, since it no longer watches. Exit 3: a newer watcher replaced it; nothing to do.
- **Taking an issue.** Before working on an issue, mark it taken as the project's settings say, and comment on it that the harness has taken it. Marked issues no longer match the criteria, so the watcher or another session does not find them again.
- **Handling.** Follow the project's flow. Comment each finding on the issue, so the record stays with it; close it when the flow ends there, or hand it on as the flow says.
- **Decisions only the human can make.** Ask on the issue, in the session too, and go on to the next issue instead of waiting. The issue stays marked taken while it waits. The answer counts only where the project's rules accept the human's decisions, such as the session's conversation; a comment on a shared account's issue does not.
- **Telling the human.** Report each issue taken and its outcome in the session, as any other piece of work.

## Rules

- **Broadcast every time.** Every change that needs action gets a message, however small; one that [needs no action](#changes-that-need-no-action) wakes no session that has been idle for an hour or more.
- **One message per change.** Batch several edits made together into one message per recipient.
- **Report the result.** Tell the human which sessions were notified, which were left out because they were idle, and which could not be reached.
- **Notify, don't instruct beyond the change.** A broadcast carries only the harness change, never business decisions.
