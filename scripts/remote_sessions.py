#!/usr/bin/env python3
"""Reaching a project's sessions on another machine over SSH, for run-cmux-up.

The destination is always "<account>@<machine>": the account is $SOHOFFICE_REMOTE_USER, else "agent", never the
default user of the ssh config, which may map the machine to another account. Before connecting, the effective
ssh config (ssh -G) must have IdentitiesOnly yes and an identity file that is not the Claude key, so a session
never logs in with the key meant for the read-only claude account.

Run as `remote_sessions.py attach <account>@<machine> <agent-deck session id>`, it is what a cmux tab runs: it
attaches to the session and ends when the user detaches; when the connection drops, it says so and reconnects,
checking the key again, when Enter is pressed.
"""
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

# No ssh-agent forwarding and no port forwarding, whatever the ssh config says.
SSH_OPTIONS = ["-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes"]
CLAUDE_KEY = "sohoffice-claude_ed25519"
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
# A machine is a host name and an account a user name; neither may look like an ssh option.
MACHINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*$")
ACCOUNT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


def destination(machine):
    """"<account>@<machine>", or None when either is not a plain name."""
    account = os.environ.get("SOHOFFICE_REMOTE_USER") or "agent"
    return f"{account}@{machine}" if MACHINE.match(machine) and ACCOUNT.match(account) else None


def key_problem(dest):
    """Why the effective ssh config for dest must not be used, or None when it may."""
    out = subprocess.run(["ssh", "-G", *SSH_OPTIONS, dest], capture_output=True, text=True)
    if out.returncode != 0:
        return f"ssh -G {dest} failed: {out.stderr.strip()}"
    config = [line.split(None, 1) for line in out.stdout.splitlines() if line.strip()]
    only = any(k.lower() == "identitiesonly" and v.strip() == "yes" for k, v in config)
    files = [v.strip() for k, v in config if k.lower() == "identityfile"]
    user, _, host = dest.partition("@")
    fix = (f"In ~/.ssh/config, give {dest} its own key, and keep {CLAUDE_KEY} in a block limited to user claude:\n"
           f"    Match originalhost {host} user {user}\n"
           f"      IdentityFile ~/.ssh/<a key that logs in as {user}>\n"
           f"      IdentitiesOnly yes\n"
           f"Check with: ssh -G {dest} | grep -iE '^(identityfile|identitiesonly) '")
    if not only:
        return f"ssh -G {dest} has no 'identitiesonly yes', so ssh may offer any key it holds.\n{fix}"
    if not files:
        return f"ssh -G {dest} lists no identity file.\n{fix}"
    claude = [f for f in files if Path(f).name == CLAUDE_KEY]
    if claude:
        # IdentityFile adds up: a Host block without "user claude" gives the Claude key to every account.
        return f"ssh -G {dest} uses the Claude key ({', '.join(claude)}), which is only for claude@{host}.\n{fix}"
    return None


def connect_problem(dest):
    """Why dest cannot be reached now, or None when it can."""
    out = subprocess.run(["ssh", *SSH_OPTIONS, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", dest, "true"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return None if out.returncode == 0 else (out.stderr.strip() or f"ssh exited with status {out.returncode}")


def login_shell(command):
    """A remote command run in a login shell, so ~/.local/bin is on PATH."""
    return shlex.join(["bash", "-lc", command])


def attach_command(session_id):
    return login_shell(shlex.join(["agent-deck", "session", "attach", session_id]))


def attach(dest, session_id):
    """Attach to the session until the user detaches; on a dropped connection, reconnect when Enter is pressed."""
    user, _, machine = dest.partition("@")
    if not (SESSION_ID.match(session_id) and MACHINE.match(machine) and ACCOUNT.match(user)):
        sys.exit(f"invalid destination or session id: {dest} {session_id}")
    while True:
        problem = key_problem(dest)
        if problem:
            print(f"Not connecting to {dest}:\n{problem}")
        else:
            status = subprocess.run(["ssh", "-t", *SSH_OPTIONS, dest, attach_command(session_id)]).returncode
            if status == 0:  # Detached.
                return 0
            if status != 255:  # ssh connected and the attach failed, such as for a session that is gone.
                print(f"\nagent-deck session attach {session_id} on {dest} ended with status {status}.")
                input("Press Enter to close this tab. ")
                return status
            print(f"\nDisconnected from {dest}.")
        try:
            input("Press Enter to reconnect (Ctrl-C closes this tab). ")
        except (KeyboardInterrupt, EOFError):
            return 1


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "attach":
        sys.exit("usage: remote_sessions.py attach <account>@<machine> <agent-deck session id>")
    sys.exit(attach(sys.argv[2], sys.argv[3]))
