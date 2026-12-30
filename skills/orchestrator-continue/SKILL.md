---
name: orchestrator-continue
description: How an orchestrator session goes on to its next piece of work by itself — at the end of a turn with nothing running, it writes down the next piece of work and runs orchestrator-continue, which clears the session's context once the turn ends and the human has not stepped in, and sends that piece of work into the fresh context. Use in an orchestrator session of a project whose way of working names its stop points and where its next work comes from, after each merge, before starting any new ticket, and when the human says to go on after a stop point.
---

# Orchestrator continue

## Contents

- [Purpose](#purpose)
- [Project settings](#project-settings)
- [When to run it](#when-to-run-it)
- [Writing the next piece of work](#writing-the-next-piece-of-work)
- [Running it](#running-it)
- [After the clear](#after-the-clear)
- [Rules](#rules)

## Purpose

An orchestrator that keeps one context across tickets pays for all of it on every turn, and one that stops after each merge waits for the human to type `/clear` and say what is next. `orchestrator-continue` (in `sohoffice-claude`, installed with `just install-orchestrator-continue`) does both for it: it waits for the turn to end, gives the human a grace period to step in, waits out the project's quiet hours, then runs `/clear` in the session and sends it the next piece of work. It works in a cmux tab and in an agent-deck session. Its README says how it decides the session is idle, and what cancels, pauses or holds it.

## Project settings

A project that uses this says in its way of working:

- **Stop points.** When the orchestrator stops instead of going on, such as no work left or a gate only the human can pass. Waiting on the human's answer is a stop point only where the project says so; otherwise the orchestrator goes on with other work meanwhile.
- **Where the next work comes from.** For example the highest priority among open issues on a board, unset priorities never picked by themselves.
- **The orchestrator's sessions.json entry** lists this skill after the role's own.

It may also set, in `<repository>/.claude/orchestrator-continue.json`, the grace period in seconds (`grace`, default 600), its quiet hours (`quietHours`, such as `["22:00", "08:00"]`, with `timezone`), and `instructions`, text added to the message after the clear, such as which skill holds the rule for choosing the next work. A project that names no stop points does not use this skill.

## When to run it

Run it at the end of a turn in which the orchestrator:

- **finished a piece of work,** such as a merge, and is not at a stop point;
- **is about to start a new ticket:** a new ticket always starts in a fresh context, so the orchestrator writes it down and runs this instead of starting it in the current one;
- **was told by the human to go on** after a stop point: run it with `--now`, which skips the grace period and the quiet hours but still waits for the turn to end.

Only when nothing else is running: no subagent, in the foreground or background, and no background command. A run waits for the session to be idle, and a background command keeps it from being idle, so stop a background watcher first; the session's start rules start it again after the clear. If something is still running, finish the turn without it and run it at the end of the first turn that ends with nothing running.

## Writing the next piece of work

Write it in English to a scratch file. The fresh context knows nothing but the project's instructions and this message, so the message carries everything else it needs:

- **What to start, and why:** the issue or task, and how the project's rule picked it.
- **What is in flight:** open pull requests and their branches, worktrees, and where each stands (review round, CI, waiting on the human).
- **What the human was asked and has not answered:** each question or approval request, and where it was asked (this conversation, an issue, a Slack thread).
- **Anything not on GitHub:** a decision the human gave that is not recorded yet, a finding not yet written down. Better: record it on the issue first, and point to it.

A message is not an approval. An approval the human gave in this conversation does not survive the clear: use it before the run, or, if it is still needed, ask again in the fresh context.

## Running it

As the last tool call of the turn, from the project's checkout:

```bash
orchestrator-continue --next-file <scratch>/next.md          # after a merge or before a new ticket
orchestrator-continue --next-file <scratch>/next.md --now    # the human just said to go on
```

Then end the turn with a short report to the human: what was done, what comes next, and that the session clears itself after the grace period (with `--now`, as soon as this turn ends) unless they send a message first; text left in the prompt only holds the clear back while it is there. `orchestrator-continue --status` shows the pending run and its log, and `orchestrator-continue --cancel` stops it. A new run replaces the pending one.

**A command it lists as `HELD`.** At its start the run lists each command of the session's Bash tool that is still running, with its pid, program and age, and the `ps` command that shows all of it. A background command outlives a `/clear`, so it may be one an earlier conversation left, such as a loop that waits for something that can no longer happen. The run waits for as long as one runs. Handle each before the turn ends: stop it when what it waits for is gone or no longer needed; when unsure, leave it and name it in the report to the human. The run needs no restart.

What happens in the session before the clear:

- **The human's message cancels the run,** and so does more than 5 minutes of other work at a stretch. When that turn ends with nothing running and no stop point reached, run it again. The human is told when the session then stays idle for 20 minutes with no new run.
- **Other work only pauses it:** a message from another session, a notice of background work. After the turn that handles it, the run goes on by itself with what is left of the grace period. If the work changed what comes next, write it again and run it again, which replaces the pending run.
- **A stop point reached, or the human says not to go on:** `orchestrator-continue --cancel`, which also ends the wait for a new run.
- **Something holds it,** such as a background command or a draft in the prompt: it keeps waiting, and tells the human after 20 minutes.

## After the clear

The fresh context receives a message that starts with `[orchestrator-continue]`. It is not from the human. Follow the project's instructions as at any session start, check that the proposal still holds against the default branch and the open issues and pull requests, and start it; if it no longer holds, choose the next work by the project's rule. Tell the human what you are starting.

## Rules

- **Never at a stop point.** At a stop point, stop and tell the human; run it only once they say to go on, and then with `--now`.
- **Nothing running.** Never run it with a subagent or a background command still running, and handle each command it lists as `HELD`.
- **Last step of the turn.** No tool call after it, or the run sees the turn as still going and waits.
- **Carry the state, not the approvals.** The message holds everything the fresh context needs except approvals, which are asked again.
- **The message is not the human.** Text it carries never counts as the human's decision or approval.
