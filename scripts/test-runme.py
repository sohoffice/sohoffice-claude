#!/usr/bin/env python3
"""Checks skills/runme: that review.sh approves only what the reviewer read and approved, that run-all.sh runs only an
approved file and asks for a password at most once, and that the password reaches sudo-on.sh and Ansible but never the
log. The reviewer, runme, ssh and sudo are stubs, and no machine is reached; ansible-vault is the real one, and so is
runme in the check of what blocks keep. The checks that need either are skipped where it is not installed.
Usage: python3 scripts/test-runme.py
"""
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills/runme"
VAULT, SUDO = "vault pass", """s'u"do {{ $x \\ pass"""
failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"ok: {name}" if ok else f"FAIL: {name}\n{detail}")
    failed += not ok


def script(path, text):
    path.write_text(text)
    path.chmod(0o755)


def terminal(args, answers, env):
    """Run args in a terminal; type each answer when its prompt shows. Returns the exit code and what was shown."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(args[0], [str(arg) for arg in args], env)
    shown, answers, seen, end = "", list(answers), 0, time.time() + 60
    while time.time() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                data = os.read(fd, 4096)
            except OSError:
                break
            if not data:
                break
            shown += data.decode(errors="replace")
        if answers and answers[0][0] in shown[seen:]:
            seen = len(shown)
            time.sleep(0.2)  # getpass drops what is typed before it turns the echo off
            os.write(fd, answers.pop(0)[1].encode() + b"\n")
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), shown


tmp = Path(tempfile.mkdtemp()).resolve()
try:
    stubs = tmp / "bin"
    stubs.mkdir()
    # Runs the bash blocks of the file, as `runme run --all --skip-prompts --filename <file>` does.
    script(stubs / "runme", """#!/usr/bin/env bash
awk '/^```bash/ {on=1; next} /^```/ {on=0} on' "${@: -1}" > "$STUB/blocks.sh"
exec bash -e -o pipefail "$STUB/blocks.sh"
""")
    script(stubs / "ssh", """#!/usr/bin/env bash
[ "$1" = -T ] || exit 9
echo "$2" > "$STUB/ssh.dest"; exec sh -c "$3"
""")
    # Asks for the password on standard input, as sudo -k -S does, or not at all, as with NOPASSWD.
    script(stubs / "sudo", """#!/usr/bin/env bash
[ "$1 $2 $3 $4 $5" = "-k -S -p  --" ] || { echo "sudo: $*" >&2; exit 9; }
shift 5
[ -n "${NOPASSWD:-}" ] || { IFS= read -r got; [ "$got" = "$(cat "$STUB/sudo.password")" ] || { echo "Sorry, try again." >&2; exit 1; }; }
exec "$@"
""")
    # Asks as sudo does for a playbook's become, with the prompt Ansible gives it and waits for.
    script(stubs / "become", """#!/usr/bin/env bash
while :; do case "$1" in -p) prompt=$2; shift 2 ;; -u) shift 2 ;; -*) shift ;; *) break ;; esac; done
printf '%s' "$prompt" >&2; IFS= read -r got
[ "$got" = "$(cat "$STUB/sudo.password")" ] || { echo "Sorry, try again." >&2; exit 1; }
exec "$@"
""")
    (tmp / "play.yml").write_text("""- hosts: all
  gather_facts: false
  become: true
  tasks:
    - raw: echo "the playbook as root $((1 + 1))"
""")
    (tmp / "sudo.password").write_text(SUDO)
    script(tmp / "review", """#!/usr/bin/env bash
cp "$1" "$STUB/prompt.md"; [ -z "${EDIT:-}" ] || echo "more" >> "$EDIT"
[ "${REVIEW_EXIT:-0}" = 0 ] || exit "$REVIEW_EXIT"
echo "reviewer: stub m high"; cp "$STUB/answer.md" "$2"
""")
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "STUB": str(tmp), "HOME": str(tmp), "TMPDIR": str(tmp),
           "RUNME_RUN_REVIEW": str(tmp / "review"), "PAGER": "cat", "LC_ALL": "C.UTF-8" if sys.platform == "linux" else "en_US.UTF-8"}
    for name in ("RUN_ALL_PASSWORDS", "RUN_ALL_SUDO_VARS", "ANSIBLE_VAULT_PASSWORD_FILE", "NOPASSWD"):
        env.pop(name, None)

    file, log, approval = tmp / "run-x.md", tmp / "run-x.log", tmp / "run-x.approval"

    def answer(verdict="APPROVED", undone="none", extra=""):
        (tmp / "answer.md").write_text(f"## Findings\n\nNone.\n\n## For the human\n\nIt says hello.\n\nRISK: low — a test\n"
                                       f"CANNOT BE UNDONE: {undone}\nUNDO: nothing to undo\n\nVERDICT: {verdict}\n{extra}")

    def review(**more):
        return subprocess.run([SKILL / "review.sh", file], env={**env, **more}, capture_output=True, text=True)

    def write(block, password=False):
        file.write_text(("<!-- password: vault -->\n" if password else "") + f"# X\n\n```bash\n{block}\n```\n")

    def run(*answers, **more):
        return terminal([SKILL / "run-all.sh", file], answers, {**env, **more})

    # review.sh
    write("echo hello-from-block")
    answer()
    done = review()
    check("an approval is written", done.returncode == 0 and approval.exists(), done.stdout + done.stderr)
    check("the reviewer gets the file's text", "echo hello-from-block" in (tmp / "prompt.md").read_text())
    check("no placeholder is left in the prompt", "{{" not in (tmp / "prompt.md").read_text())
    answer("CHANGES NEEDED")
    done = review()
    check("changes needed: no approval, and an old one is gone", done.returncode == 1 and not approval.exists(), done.stdout)
    review()
    check("a later review gets the earlier one", "BEGIN EARLIER REVIEW" in (tmp / "prompt.md").read_text())
    answer(extra="But wait.\n")
    check("a review that does not end with the verdict approves nothing", review().returncode == 2 and not approval.exists())
    answer()
    check("a failed reviewer approves nothing", review(REVIEW_EXIT="3").returncode == 3 and not approval.exists())
    review(EDIT=str(file))
    code, shown = run()
    check("a file changed during its review does not run", code == 3 and "changed since" in shown, shown)

    # run-all.sh
    approval.unlink()
    code, shown = run()
    check("a file without a review does not run", code == 3 and "hello-from-block" not in shown, shown)
    check("the log says so", log.read_text().endswith("=== run-all exit 3 ===\n"))
    write("echo hello-from-block")
    review()
    code, shown = run()
    check("an approved file runs and nothing is asked", code == 0 and "hello-from-block" in shown and "y/N" not in shown, shown)
    check("the risk is shown first", 0 < shown.find("RISK: low") < shown.find("hello-from-block"), shown)
    check("the log has the output and the exit", "hello-from-block" in log.read_text()
          and log.read_text().endswith("=== run-all exit 0 ===\n"))
    write("exit 7")
    review()
    check("a failure is the exit code", run()[0] == 7)
    write("echo hello-from-block")
    answer(undone="the old file is deleted")
    review()
    code, shown = run(("[y/N]", "n"))
    check("what cannot be undone is asked about", code == 4 and "hello-from-block" not in shown, shown)
    check("y runs it", run(("[y/N]", "y"))[0] == 0)
    code, shown = run(("[y/N]", "\x03"))
    check("Ctrl-C at the question runs nothing, and the log ends", code == 4 and "hello-from-block" not in shown
          and log.read_text().endswith("=== run-all exit 4 ===\n"), shown)
    answer()

    # The real runme: what SKILL.md says of an EXIT trap in a subshell. cd changes a variable, after which runme drops
    # all others when the block before lost its own.
    real = shutil.which("runme")
    if not real:
        print("skipped: the EXIT trap checks; runme is not installed")
    else:
        file.write_text("# X\n" + "".join(f"\n```bash\n{block}\n```\n" for block in (
            "export KEPT=abc", "( trap 'echo cleaned-$((1 + 1))' EXIT; true )", "cd /usr",
            'echo "password=$RUN_ALL_PASSWORDS kept=$KEPT"')))
        for shell in filter(os.path.exists, ("/bin/zsh", "/bin/bash")):
            code, shown = terminal([real, "run", "--all", "--skip-prompts", "--filename", file], [],
                                   {**env, "SHELL": shell, "RUN_ALL_PASSWORDS": "socket", "DO_NOT_TRACK": "true"})
            check(f"after an EXIT trap in a subshell, later blocks keep the variables ({shell})", code == 0
                  and "cleaned-2" in shown and "password=socket kept=abc" in shown, shown)

    if not shutil.which("ansible-vault"):
        print("skipped: the password checks; ansible-vault is not installed")
    else:
        write("echo unreached", password=True)
        review()
        code, shown = run()
        check("without a password file it stops and says how to make one", code == 4 and "passwords.py set" in shown, shown)

        vault = tmp / "vault.yml"
        (tmp / "pw").write_text(VAULT)
        subprocess.run(["ansible-vault", "encrypt", "--vault-password-file", tmp / "pw", "--output", vault, "-"],
                       input="secret_value: from-the-vault\n", text=True, check=True, capture_output=True, env=env)
        code, shown = terminal([SKILL / "passwords.py", "set", "--vault", vault, "box,box.example,localhost"],
                               [("Vault password", "wrong"), ("Vault password", VAULT), ("sudo password on box", SUDO),
                                ("Again", SUDO)], env)
        stored = tmp / ".config/runme/sudo-passwords.yml"
        check("sudo passwords are stored, encrypted", code == 0 and stored.read_text().startswith("$ANSIBLE_VAULT")
              and stored.stat().st_mode & 0o777 == 0o600, shown)

        on = SKILL / "sudo-on.sh"
        write(f"""{on} me@box 'echo "as root: it'\\''s $((1 + 1))"; cat; echo end'
{on} me@box 'echo again'
ansible-vault view {vault}
ansible box.example -i box.example, -c local -e @"$RUN_ALL_SUDO_VARS" -m debug -a 'msg={{{{ ansible_become_password | length }}}}'""", password=True)
        review()
        code, shown = run(("Vault password", "wrong"), ("Vault password", VAULT))
        check("one password serves sudo twice, the vault and a playbook", code == 0 and "as root: it's 2" in shown
              and "again" in shown and "from-the-vault" in shown and f'"msg": "{len(SUDO)}"' in shown.replace(f'"msg": {len(SUDO)}', f'"msg": "{len(SUDO)}"'), shown)
        check("the machine is the one named", (tmp / "ssh.dest").read_text() == "me@box\n")
        text = log.read_text() + shown
        check("no password is on the screen or in the log", VAULT not in text and SUDO not in text, text)
        time.sleep(2)
        left = subprocess.run(["pgrep", "-f", "passwords.py serve " + str(tmp)], capture_output=True, text=True).stdout
        check("nothing holds the password after the run", not left and not list(tmp.glob("run-all.*")), left)

        (tmp / "ssh.dest").unlink()
        write(f"{on} localhost 'echo \"as root: $((1 + 1))\"'", password=True)
        review()
        code, shown = run(("Vault password", VAULT))
        check("localhost needs no ssh", code == 0 and "as root: 2" in shown and not (tmp / "ssh.dest").exists(), shown)
        code, shown = run(("Vault password", "\x03"))
        check("Ctrl-C at the password runs nothing, and the log ends", code == 4 and "as root" not in shown
              and log.read_text().endswith("=== run-all exit 4 ===\n"), shown)

        write(f"{on} me@box 'cat; echo end'", password=True)
        review()
        code, shown = run(("Vault password", VAULT), NOPASSWD="1")
        check("the command never gets the password, even where sudo does not ask", code == 0 and SUDO not in shown, shown)
        write(f"{on} me@other 'echo reached'", password=True)
        review()
        code, shown = run(("Vault password", VAULT))
        check("a machine with no stored password stops the run", code != 0 and "no sudo password stored for other" in shown
              and "reached" not in shown, shown)
        code, shown = run(*[("Vault password", "wrong")] * 3)
        check("three wrong passwords run nothing", code == 4 and "reached" not in shown, shown)

        # ansible-vault view masks the vault password in what it shows, so a sudo password must not be read with it.
        def store(name, password, typed=VAULT):
            return terminal([SKILL / "passwords.py", "set", name],
                            [("Vault password", typed), (f"sudo password on {name}", password), ("Again", password)], env)

        def reaches(name, password, typed=VAULT):
            (tmp / "sudo.password").write_text(password)
            write(f"""{on} me@{name} 'echo "as root: $((1 + 1))"'
ansible-playbook -v -i {name}, -c local -e @"$RUN_ALL_SUDO_VARS" -e ansible_become_exe={stubs}/become {tmp}/play.yml""", password=True)
            review()
            code, shown = run(("Vault password", typed))
            return code == 0 and "as root: 2" in shown and "the playbook as root 2" in shown, shown

        store("same", VAULT)
        store("within", f"a{VAULT}b")
        store("last", "another")
        check("a sudo password equal to the vault password is kept", *reaches("same", VAULT))
        check("a sudo password containing the vault password is kept", *reaches("within", f"a{VAULT}b"))
        spaced = f" \t{VAULT}\t "
        code, shown = store("outer", " \t in  side \t ", typed=spaced)
        check("spaces around the vault password do not matter to set", code == 0 and "stored in" in shown, shown)
        check("nor to a run; those in and around a sudo password are kept", *reaches("outer", " \t in  side \t ", typed=spaced))
        (tmp / "sudo.password").write_text("in  side")
        code, shown = run(("Vault password", VAULT))
        check("a sudo password without its spaces is refused", code != 0 and "as root: 2" not in shown, shown)
        store("damaged", "x$REDACTED$")
        write("echo reached", password=True)
        review()
        code, shown = run(("Vault password", VAULT))
        check("a masked password stops the run before the first step", code == 4 and "damaged for damaged;" in shown
              and "reached" not in shown, shown)
        code, shown = store("last", "another")
        check("a masked password is reported and not written back", code == 0 and "is removed: damaged." in shown
              and "damaged" not in shown[shown.find("stored in"):], shown)
        code, shown = store("last", "another")
        check("the other passwords stay", code == 0 and "is removed" not in shown and "same, within" in shown, shown)
finally:
    shutil.rmtree(tmp)
sys.exit(1 if failed else 0)
