#!/usr/bin/env python3
"""The one password of a run: asked for once, kept in memory, handed to the run's commands over a private socket.

  passwords.py                         print the vault password (what ANSIBLE_VAULT_PASSWORD_FILE runs)
  passwords.py sudo <machine>          print that machine's sudo password
  passwords.py serve <socket> <pid>    ask for the vault password, then answer the two above until <pid> ends;
                                       prints the pid of the process that answers. run-all.sh runs it.
  passwords.py set [--vault <file>] <machine>[,<other name>...]...
                                       store machines' sudo passwords, encrypted with the vault password

The sudo passwords are in SUDO_FILE, an ansible-vault file that is also a vars file: a playbook given it with
`-e @<file>` finds each host's password under its inventory name.
"""
import getpass
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
from pathlib import Path

SUDO_FILE = Path(os.environ.get("RUN_ALL_SUDO_VARS") or Path.home() / ".config/runme/sudo-passwords.yml")
SOCKET = "RUN_ALL_PASSWORDS"
ENTRY = re.compile(r'^  "(.+?)": !unsafe (".*")$', re.M)
# What `ansible-vault view` shows in place of the vault password.
MASK = "$REDACTED$"
TRIES = 3


def fail(message, code=1):
    print(f"passwords.py: {message}", file=sys.stderr)
    sys.exit(code)


def ansible_vault(password, *args, text=""):
    """Run ansible-vault with the password on a pipe, so it is in no file and no argument. None when it fails."""
    read, write = os.pipe()
    os.write(write, password.encode() + b"\n")
    os.close(write)
    try:
        done = subprocess.run(["ansible-vault", args[0], "--vault-password-file", f"/dev/fd/{read}", *args[1:]],
                              input=text, capture_output=True, text=True, pass_fds=[read])
    except FileNotFoundError:
        fail("ansible-vault is not installed (brew install ansible)")
    finally:
        os.close(read)
    return done.stdout if done.returncode == 0 else None


def read_sudo(password):
    """The stored sudo passwords by machine, or None when the password does not open the file."""
    # Not `view`: it masks the vault password wherever it shows, also inside a sudo password.
    text = ansible_vault(password, "decrypt", "--output", "-", str(SUDO_FILE))
    return None if text is None else {name: json.loads(value) for name, value in ENTRY.findall(text)}


def damaged(sudo):
    """The machines whose stored password is lost: an earlier version read with `view`, so its `set` could store the
    mask over another machine's password."""
    return sorted(name for name, value in sudo.items() if MASK in value)


def ask_vault(prompt, opens):
    """Ask for the vault password until opens(password) is not None; return both."""
    for _ in range(TRIES):
        # As ansible strips a password it reads from a file, here from ansible_vault(), but not one a script prints.
        password = getpass.getpass(prompt).strip(" \t\n\r\v\f")
        found = opens(password) if password else None
        if found is not None:
            return password, found
        print("That password does not open it.", file=sys.stderr)
    fail("no right password")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def serve(path, run):
    if not SUDO_FILE.exists():
        fail(f"{SUDO_FILE} does not exist; make it with: {Path(__file__).resolve()} set <machine>...")
    password, sudo = ask_vault("Vault password, to run it (typing is not shown; Ctrl-C stops): ", read_sudo)
    # Before anything runs: a playbook reads the file itself, so it would use the damaged password.
    if lost := damaged(sudo):
        fail(f"the stored sudo password is damaged for {', '.join(lost)}; "
             f"store it again with: {Path(__file__).resolve()} set {' '.join(lost)}")
    os.umask(0o077)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen()
    child = os.fork()
    if child:
        print(child)
        return
    os.setsid()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    quiet = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(quiet, fd)
    while alive(run):
        if not select.select([listener], [], [], 1)[0]:
            continue
        connection, _ = listener.accept()
        with connection:
            connection.settimeout(5)
            try:
                kind, _, name = connection.makefile().readline().strip().partition(" ")
                answer = {"password": password} if kind == "vault" else {"password": sudo.get(name)}
                connection.sendall(json.dumps(answer).encode())
            except OSError:
                pass


def get(request):
    path = os.environ.get(SOCKET)
    if not path:
        fail("no password in this run: the file needs the line <!-- password: vault --> and run-all.sh")
    with socket.socket(socket.AF_UNIX) as connection:
        try:
            connection.connect(path)
        except OSError:
            fail("the run that held the password has ended")
        connection.sendall(request.encode() + b"\n")
        password = json.loads(connection.makefile().read())["password"]
    if password is None:
        fail(f"no sudo password stored for {request.partition(' ')[2]} in {SUDO_FILE}")
    print(password)


def ask_twice(prompt):
    for _ in range(TRIES):
        password = getpass.getpass(prompt)
        if password and getpass.getpass("Again: ") == password:
            return password
        print("Empty, or not the same twice.", file=sys.stderr)
    fail("no password")


def store(args):
    vault = None
    if args[:1] == ["--vault"]:
        vault, args = args[1:2], args[2:]
        if not vault or not Path(vault[0]).is_file():
            fail("--vault needs an existing vault file")
        vault = vault[0]
    names = [arg.split(",") for arg in args]
    if not names or not all(re.fullmatch(r"[A-Za-z0-9._-]+", name) for group in names for name in group):
        fail("usage: passwords.py set [--vault <file>] <machine>[,<other name>...]...", 2)
    if SUDO_FILE.exists():
        password, sudo = ask_vault("Vault password: ", read_sudo)
        if vault and ansible_vault(password, "view", vault) is None:
            fail(f"that password opens {SUDO_FILE} but not {vault}")
    elif vault:
        password, _ = ask_vault("Vault password: ", lambda typed: ansible_vault(typed, "view", vault))
        sudo = {}
    else:
        password, sudo = ask_twice("New vault password: "), {}
    for name in damaged(sudo):
        del sudo[name]
        print(f"The stored sudo password was damaged and is removed: {name}. Unless you store it now, store it again.",
              file=sys.stderr)
    for group in names:
        sudo.update(dict.fromkeys(group, ask_twice(f"sudo password on {group[0]}: ")))
    lines = [f"  {json.dumps(name)}: !unsafe {json.dumps(value, ensure_ascii=False)}" for name, value in sorted(sudo.items())]
    text = "\n".join(["sudo_passwords:", *lines, 'ansible_become_password: "{{ sudo_passwords[inventory_hostname] }}"', ""])
    SUDO_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.umask(0o077)
    new = SUDO_FILE.with_suffix(".new")
    if ansible_vault(password, "encrypt", "--output", str(new), "-", text=text) is None:
        fail("ansible-vault could not encrypt the passwords; nothing was changed")
    new.replace(SUDO_FILE)
    print(f"stored in {SUDO_FILE}, encrypted: {', '.join(sorted(sudo))}")


def main(args):
    if not args:
        get("vault")
    elif args[0] == "sudo" and len(args) == 2:
        get(f"sudo {args[1]}")
    elif args[0] == "serve" and len(args) == 3:
        serve(args[1], int(args[2]))
    elif args[0] == "set":
        store(args[1:])
    else:
        fail("usage: passwords.py [sudo <machine> | set <machine>... | serve <socket> <pid>]", 2)


try:
    main(sys.argv[1:])
except KeyboardInterrupt:
    print(file=sys.stderr)
    sys.exit(130)
