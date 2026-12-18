---
name: runme
description: How to hand the human shell commands to run — write them as named blocks in one Markdown file that a single command runs from start to end with runme, with a separator before each step and the output kept in a log the session reads back, and never a secret on the screen or in the log. Use whenever the human has to run commands themselves, such as ones that need sudo, a login, a secret or another machine, instead of pasting commands into the reply.
---

# Commands for the human to run

## Contents

- [When to use it](#when-to-use-it)
- [The file](#the-file)
- [Secrets](#secrets)
- [Handing it over](#handing-it-over)
- [Reading the result](#reading-the-result)
- [Rules](#rules)

## When to use it

Use it for commands only the human can run, when there are two or more of them, or one that spans lines or asks for input. A single short command goes in the reply as it is. What the session can run itself, it runs itself.

Running the file is not an approval. What needs the human's approval, such as a merge, is still asked for and answered in the session.

## The file

Write one Markdown file, `run-<topic>.md`, in the session's scratchpad, never in a repository: its log lands beside it.

````markdown
# Restart the proxy

Restarts nginx on this machine; about a minute. Step 2 drops open connections.

```bash {"name":"1-check"}
echo "=== 1/2 Check the configuration ==="
sudo nginx -t
```

```bash {"name":"2-restart"}
echo "=== 2/2 Restart ==="
sudo systemctl restart nginx
systemctl is-active nginx
```
````

- **Complete.** The human runs the whole file with one command and edits nothing: no placeholders, no "then do the same for the others", no step left to the reply. Look up every value first; where only the human knows one, the block asks for it with `read`.
- **A separator first.** Each block starts by printing `=== <n>/<total> <what it does> ===`, so the output shows which step it belongs to.
- **Show the output.** Never hide a command's output or errors (`>/dev/null`, `-q`, `|| true`), except output that holds a secret. End each step with a command that shows its result, such as the service's state.
- **Stops at the first failure.** Each block runs with `set -e -o pipefail`, and a failed block ends the run. Order the steps so that what follows is safe to skip, and write each so that running the file again is safe.
- **Ask before what cannot be undone.** Nothing asks before a block runs, so the block that deletes or overwrites says what it will do and asks: `printf 'Delete it? [y/N] '; read -r ok; [ "$ok" = y ]`. Say it in the file's introduction too.
- **Every block runs,** named or not. Show text that is not a command outside code blocks, or give the block `"excludeFromRunAll":"true"`.
- **Folder.** A block runs in the folder the file is in, not the one the human is in: use absolute paths, or start the block with `cd`.
- **Shell.** Blocks run in the human's login shell, whatever the fence says: zsh on a Mac, usually bash on Linux. Write what both accept; for a prompt, `printf` and then `read -r`, not `read -p`.
- **Between blocks,** a plain variable is lost and an exported one is kept. Let each block set what it needs.

## Secrets

A secret never appears on the screen, in the log, in the file or in a command's arguments. The session reads the log, so what is in it has left the machine.

```bash
echo "=== 2/3 Store the token ==="
printf 'Token (typing is not shown): '; read -rs token; echo
[ -n "$token" ] && echo "read ${#token} characters"
printf '%s' "$token" | gh secret set DEPLOY_TOKEN --repo example/app
unset token
```

- **Ask with `read -rs`,** say that typing is not shown, and print at most its length to show it arrived.
- **Pass it on standard input,** as above: other programs can see a command's arguments.
- **One block only.** Never `export` it, since later blocks would get it, and never use `set -x` or `echo` it.
- **Output that holds a secret,** such as a command that prints a token or a key, goes straight where it is needed or to `/dev/null`, and the block prints that it was done instead.
- Let a tool that asks by itself, such as `sudo`, `ssh` or a login command, ask for its own password.

## Handing it over

Before giving it to the human, check every block's syntax (`runme print --filename <file> <name> | bash -n`), and read the list that will run (`runme list --filename <file>`). Then give, in the reply: what it does and what cannot be undone, the file's md-preview URL so that they can read it first, and the one command, with the absolute path:

```bash
~/.claude/skills/runme/run-all.sh <absolute path>/run-<topic>.md
```

It must run in a terminal. The human needs `runme` installed (`brew install runme`).

## Reading the result

`run-all.sh` keeps what the terminal showed in `run-<topic>.log` beside the file, and ends it with `=== run-all exit <code> ===`; a new run replaces it. Just before giving the human the command, the first time and every time after, start this in the background. It deletes the log of the run before, whose last line would end the wait at once, and then waits for the new one, so the human does not have to report back:

```bash
log=<absolute path>/run-<topic>.log
rm -f "$log"; until grep -q '^=== run-all exit' "$log" 2>/dev/null; do sleep 2; done; cat "$log"
```

Then read the whole log and check each step's result before saying it worked. Exit 1 is any failure; the failed block's own code is in its `exited with code` line. After a failure, fix the file, start the wait again and give the same command.

## Rules

- **One file, one command.** The human copies one line and edits nothing.
- **Separator in every block, output never hidden.**
- **No secret on the screen, in the log, in the file or in arguments.**
- **Never pipe runme, such as to `tee`.** It then passes no input to the blocks, and the terminal shows a secret as it is typed. Use `run-all.sh`.
- **Not an approval.** Approvals stay in the session.
