#!/usr/bin/python3
"""Install WSLRoute for the current unprivileged WSL Bash user."""
import argparse
import datetime
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

HOME = Path.home()
SOURCE = Path(__file__).resolve().parent
RC = HOME / ".bashrc"
APP = HOME / ".local/share/wslroute"
LINK = HOME / ".local/bin/wslroute"
STATE = HOME / ".local/state/wslroute"
FILES = ("manage.py", "wslroute", "probe.py", "hook.bash", "route.bash")
OLD = b'''# >>> Aurora WSL proxy check for VS Code terminals >>>
if [ "${TERM_PROGRAM-}" = vscode ] && [ -r "$HOME/.config/aurora-wsl/clear-inactive-proxy.sh" ]; then
    . "$HOME/.config/aurora-wsl/clear-inactive-proxy.sh"
fi
# <<< Aurora WSL proxy check for VS Code terminals <<<

# >>> Aurora WSL CLI routing >>>
if [ -r "$HOME/.config/aurora-wsl/cli.bash" ]; then
    . "$HOME/.config/aurora-wsl/cli.bash"
fi
# <<< Aurora WSL CLI routing <<<
'''
BLOCK = b'''# >>> wslroute >>>
if [[ -n ${BASH_VERSION-} && -r "$HOME/.local/share/wslroute/hook.bash" ]]; then
    . "$HOME/.local/share/wslroute/hook.bash" "$(trap -p DEBUG)"
fi
# <<< wslroute <<<
'''


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def present(path):
    return os.path.lexists(path)


def check_shell(data):
    # Parse only, never execute the user's profile during installation.
    subprocess.run(["/bin/bash", "--noprofile", "--norc", "-n"], input=data,
                   env={"PATH": "/usr/bin:/bin"}, check=True)


def validate_paths():
    require(os.geteuid() != 0, "Use your regular WSL account without sudo.")
    require("microsoft" in os.uname().release.lower(), "This installer targets WSL.")
    require(HOME.is_absolute() and HOME.is_dir(), "Missing user home directory.")
    for path in (HOME / ".local", APP.parent, LINK.parent, STATE.parent, STATE):
        if present(path):
            st = path.lstat()
            require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
                    and not st.st_mode & 0o022, f"Check ownership or permissions of {path}")
    st = RC.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1,
            "Refusing to replace linked or unowned .bashrc. Use manual setup instead.")


def replace_profile(before, after):
    check_shell(after)
    with tempfile.NamedTemporaryFile(prefix=".wslroute-", dir=HOME, delete=False) as f:
        temp = Path(f.name)
        f.write(after)
        os.fchmod(f.fileno(), stat.S_IMODE(RC.stat().st_mode))
    try:
        require(not RC.is_symlink() and RC.read_bytes() == before,
                ".bashrc changed during the operation. Retry after checking it.")
        os.replace(temp, RC)
    finally:
        temp.unlink(missing_ok=True)


def install(dry):
    before = RC.read_bytes()
    if before.count(BLOCK) == 1:
        require(LINK.is_symlink() and LINK.readlink() == APP / "wslroute" and
                all((APP / n).is_file() and (APP / n).read_bytes() == (SOURCE / n).read_bytes()
                    for n in FILES), "Different installation found. Uninstall it before upgrading.")
        print("Already installed. No changes.")
        return
    require(not present(LINK) and not present(APP), "Installation path already exists.")
    require(b"alias wslroute=" not in before and b"wslroute()" not in before and
            b"function wslroute" not in before, "Existing wslroute function or alias found.")
    require(b"# >>> wslroute" not in before and b"# <<< wslroute" not in before,
            "Unrecognized WSLRoute hook. Left unchanged.")
    migrated = before.count(OLD) == 1
    rest = before.replace(OLD, b"", 1) if migrated else before
    require(b"Aurora WSL CLI routing" not in rest and b"Aurora WSL proxy check" not in rest
            and b"aurora-wsl/cli.bash" not in rest, "Existing routing block was edited. Left unchanged.")
    separator = b"" if before.endswith(b"\n") else b"\n"
    after = before.replace(OLD, BLOCK, 1) if migrated else before + separator + BLOCK
    check_shell(after)
    for n in ("route.bash", "hook.bash", "wslroute"):
        check_shell((SOURCE / n).read_bytes())
    subprocess.run(["/usr/bin/python3", "-IS", str(SOURCE / "probe.py"), "check-config"],
                   check=True)
    print("Plan:", "replace the two known Aurora blocks" if migrated else "append the Bash hook",
          "and install", LINK)
    if dry:
        print("Dry run. No files changed.")
        return
    for path in (LINK.parent, APP.parent, STATE):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup = STATE / ("bashrc-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    with backup.open("xb") as output:
        os.fchmod(output.fileno(), 0o600)
        output.write(before)
    print("Backup:", backup)
    created = []
    APP.mkdir(mode=0o700)
    try:
        contents = {n: (SOURCE / n).read_bytes() for n in FILES}
        contents["install.json"] = json.dumps({"migration": migrated,
                                               "newline": bool(separator)}).encode()
        for n, data in contents.items():
            dst = APP / n
            with dst.open("xb") as out:
                created.append(dst)
                os.fchmod(out.fileno(), 0o700 if n == "wslroute" else 0o600)
                out.write(data)
        LINK.symlink_to(APP / "wslroute")
        created.append(LINK)
        replace_profile(before, after)
    except Exception:
        for file in reversed(created):
            file.unlink(missing_ok=True)
        APP.rmdir()
        raise
    print("Installed. Open a new interactive WSL Bash terminal.")


def uninstall(dry):
    before = RC.read_bytes()
    if not present(APP) and not present(LINK) and BLOCK not in before:
        print("Already absent. No changes.")
        return
    require(APP.is_dir() and not APP.is_symlink() and APP.stat().st_uid == os.getuid()
            and LINK.is_symlink() and LINK.readlink() == APP / "wslroute",
            "Unexpected install paths. Refusing to remove them.")
    require(before.count(BLOCK) == 1, "The managed Bash block changed. Left unchanged.")
    names = (*FILES, "install.json")
    require({f.name for f in APP.iterdir()} == set(names)
            and all((APP / n).is_file() and not (APP / n).is_symlink() for n in names),
            "Unexpected files in the install directory. Left unchanged.")
    state = json.loads((APP / "install.json").read_text())
    if state["migration"]:
        after = before.replace(BLOCK, OLD, 1)
    else:
        target = (b"\n" if state["newline"] and before.endswith(BLOCK) else b"") + BLOCK
        require(target in before, "Missing block separator.")
        after = before.replace(target, b"", 1)
    check_shell(after)
    if dry:
        print("Would remove the WSLRoute hook and installed files. Backups remain.")
        return
    replace_profile(before, after)
    LINK.unlink()
    for n in names:
        (APP / n).unlink()
    APP.rmdir()
    print("Uninstalled. Open a new WSL terminal. Profile backups were retained.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        validate_paths()
        (install if args.action == "install" else uninstall)(args.dry_run)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"WSLRoute: {exc}")
