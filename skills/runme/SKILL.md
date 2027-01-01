---
name: runme
description: How to hand the human shell commands to run — write them as named blocks in one Markdown file that a single command runs from start to end with runme, reviewed first by an independent reviewer for what it does and what it can harm, with a separator before each step, at most one password asked for, the output kept in a log the session reads back, and never a secret on the screen or in the log. Use whenever the human has to run commands themselves, such as ones that need sudo, a login, a secret or another machine, instead of pasting commands into the reply.
---

# Commands for the human to run

## Contents

- [When to use it](#when-to-use-it)
- [The file](#the-file)
- [Passwords](#passwords)
- [Secrets](#secrets)
- [Review](#review)
- [Handing it over](#handing-it-over)
- [Reading the result](#reading-the-result)
- [Rules](#rules)

## When to use it

Use it for commands only the human can run, when there are two or more of them, or one that spans lines or asks for input. A single short command goes in the reply as it is. What the session can run itself, it runs itself.

The human reads what the reviewer says of the risk, types one password at most, and the file runs to its end. So everything that needs thought is settled before: values looked up, risks reviewed, backups made by the file itself.

Running the file is not an approval. What needs the human's approval, such as a merge, is still asked for and answered in the session.

## The file

Write one Markdown file, `run-<topic>.md`, in the session's scratchpad, never in a repository: its log lands beside it.

````markdown
# Restart the proxy

<!-- password: vault -->

Restarts nginx on web1; about a minute. Step 2 drops open connections. Found on 2 May: nginx 1.26 runs from the
distribution's unit, and `nginx -t` passes. To undo: nothing to undo, the configuration does not change.

```bash {"name":"1-check"}
echo "=== 1/2 Check the configuration ==="
~/.claude/skills/runme/sudo-on.sh me@web1 'nginx -t'
```

```bash {"name":"2-restart"}
echo "=== 2/2 Restart ==="
~/.claude/skills/runme/sudo-on.sh me@web1 'systemctl restart nginx; systemctl is-active nginx'
```
````

- **Complete.** The human runs the whole file with one command and edits nothing: no placeholders, no "then do the same for the others", no step left to the reply. Look up every value first; a value only the human knows is asked for in the session, before the file is written, unless it is a [secret](#secrets).
- **A separator first.** Each block starts by printing `=== <n>/<total> <what it does> ===`, so the output shows which step it belongs to.
- **Show the output.** Never hide a command's output or errors (`>/dev/null`, `-q`, `|| true`), except output that holds a secret. End each step with a command that shows its result, such as the service's state.
- **Stops at the first failure.** Each block runs with `set -e -o pipefail`, and a failed block ends the run. A check gets a line of its own: `A && B` does not stop the block when `A` fails. Order the steps so that what follows is safe to skip, and write each so that running the file again is safe.
- **Nothing asks between the steps.** The introduction says what the file changes, what cannot be undone, and how to undo the rest; where a backup is possible, a step makes one first. When the reviewer finds something that cannot be undone, `run-all.sh` asks once, before the first step.
- **Say what you found.** The reviewer cannot see the machines. Put in the introduction the state the steps depend on, as you read it and when, and let the first step check what may have changed since.
- **A repository's script or recipe** runs only at the commit that was reviewed: the block first checks `[ "$(git rev-parse HEAD)" = <full commit> ]` and `[ -z "$(git status --porcelain)" ]`, each on a line of its own, in a checkout or worktree kept at that commit.
- **Every block runs,** named or not. Show text that is not a command outside code blocks, or give the block `"excludeFromRunAll":"true"`.
- **Folder.** A block runs in the folder the file is in, not the one the human is in: use absolute paths, or start the block with `cd`.
- **Shell.** Blocks run in the human's login shell, whatever the fence says: zsh on a Mac, usually bash on Linux. Write what both accept; for a prompt, `printf` and then `read -r`, not `read -p`.
- **Between blocks,** a plain variable is lost and an exported one is kept. Let each block set what it needs.
- **An `EXIT` trap goes in a subshell,** with the commands it covers: `( trap 'rm -rf "$tmp"' EXIT; ... )`. runme reads a
  block's variables in an `EXIT` trap of its own; a trap set in the block itself replaces it, and an `exec` skips it.
  Later blocks then lose what was exported, the password of the run too, and runme reports no error. A trap inside the
  command given to `sudo-on.sh` or `ssh` runs in another shell and is fine.

## Passwords

A file that needs a `sudo` password, or an Ansible vault, has this line of its own: `<!-- password: vault -->`. `run-all.sh` then asks for the vault password once, before the first step, and checks it. Until the run ends, the blocks have:

| Need | Use |
| :--- | :--- |
| A command as root on another machine | `~/.claude/skills/runme/sudo-on.sh <user>@<machine> '<command>'`. It runs in `bash -e -o pipefail` with nothing on standard input. Not `ssh -t … sudo`, which asks at every connection |
| The Ansible vault | Nothing: `ANSIBLE_VAULT_PASSWORD_FILE` is set. Leave out `--ask-vault-pass`, which asks all the same |
| `become` in a playbook | `-e @"$RUN_ALL_SUDO_VARS"`, in place of `-K`, which asks all the same. It finds the password under the host's inventory name |

- **Where the `sudo` passwords are.** In `~/.config/runme/sudo-passwords.yml`, encrypted with the vault password, so a session cannot read them. The human stores them once, and again when one changes, with a single command in a terminal; a machine takes every name it is used under, ssh's first, then the inventory's: `~/.claude/skills/runme/passwords.py set --vault <the project's vault file> web1,web1.example.com`. `--vault` checks that the password also opens the project's vault.
- **Where the vault password is during a run.** In the memory of one process, which answers on a socket only the human's account can open and ends with the run. Another program of the same account could ask it meanwhile; it is never in a file, an argument, the environment or the log. Never call `passwords.py` to look at a password.
- **`sudo` on this machine** is `sudo-on.sh localhost '<command>'`, with the password stored under `localhost`. Plain `sudo` is only for a machine where the human set up Touch ID for it, so that it asks for no password.
- **A project's recipe** that asks for a password by itself is changed to use the two variables when they are set.

## Secrets

A secret never appears on the screen, in the log, in the file or in a command's arguments. The session reads the log, so what is in it has left the machine.

```bash
echo "=== 2/3 Store the token ==="
printf 'Token (typing is not shown): '; read -rs token; echo
[ -n "$token" ]
echo "read ${#token} characters"
printf '%s' "$token" | gh secret set DEPLOY_TOKEN --repo example/app
unset token
```

- **Ask with `read -rs`,** say that typing is not shown, and print at most its length to show it arrived.
- **Pass it on standard input,** as above: other programs can see a command's arguments.
- **One block only.** Never `export` it, since later blocks would get it, and never use `set -x` or `echo` it.
- **Output that holds a secret,** such as a command that prints a token or a key, goes straight where it is needed or to `/dev/null`, and the block prints that it was done instead.
- A login command that asks by itself asks for its own password; say so in the introduction. Everything else is under [Passwords](#passwords).

## Review

`run-all.sh` runs only a file that an independent reviewer approved, unchanged since. First check every block's syntax (`runme print --filename <file> <name> | bash -n`), and read the list that will run (`runme list --filename <file>`). Then run the review in the background, from a checkout at the commit whose scripts the file runs, or from any repository when it runs none, and wait for its completion notice:

```bash
~/.claude/skills/runme/review.sh <absolute path>/run-<topic>.md
```

- **What it checks.** What the file does against what it says, and what it can harm: data, running services, the human's own access, open ports, secrets, running it again after a failure, and undoing it. The prompt is `review-prompt.md`; the reviewers, their order and their limits are the `pr-review` skill's.
- **Exit 0** approves: `run-<topic>.approval` holds the SHA-256 of the text and what the reviewer tells the human. **Exit 1** wants changes: read `run-<topic>.review.md`, fix the file and review it again. The next review reads the earlier one, so where you do not follow a finding, say why in the file. After five rounds, take it to the human. **Exit 2** is a failed review, to run once more; **exit 3** means no reviewer can run now, and the output says until when.
- **Any edit needs a new review,** a comment included.
- **Never write an approval yourself,** and never give the human a way around it. The check stops mistakes, not a session that means to get past it.

## Handing it over

Give, in the reply: what it does, the reviewer's risk line and what cannot be undone, which reviewer ran, whether it asks for the password, the file's md-preview URL so that they can read it first, and the one command, with the absolute path:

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

Then read the whole log and check each step's result before saying it worked. Exit 1 is any failure; the failed block's own code is in its `exited with code` line. After a failure, fix the file, have it reviewed again, start the wait again and give the same command.

## Rules

- **One file, one command.** The human copies one line and edits nothing.
- **Reviewed before it is handed over,** and again after every edit.
- **One password at most,** asked for before the first step.
- **Separator in every block, output never hidden.**
- **No secret on the screen, in the log, in the file or in arguments.**
- **Never pipe runme, such as to `tee`.** It then passes no input to the blocks, and the terminal shows a secret as it is typed. Use `run-all.sh`.
- **Not an approval.** Approvals stay in the session.
