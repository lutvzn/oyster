"""Validate recovery across separate Oyster processes and a server restart."""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

from terminal_test import shutdown

binary = Path(os.getenv("OYSTER_TEST_BINARY", Path(__file__).resolve().parents[1] / "bin/oyster"))
good = """
return {prefix='Ctrl-A', prompt=function(c) return 'coral '..c.profile end,
        status=function() return 'survived' end}
"""


def run(*args, fail=False, env=None):
    result = subprocess.run([binary, *args], cwd=home, env=env or environment,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == int(fail), (args, result)
    assert "Sanitizer" not in result.stderr, result.stderr
    return result


def exercise():
    config = home / ".config/oyster"
    plugins = config / "pearls"
    plugins.mkdir(parents=True)
    init = config / "init.lua"
    plugin = plugins / "example.lua"
    backup = config / ".last-good"
    init.write_text("return {")
    assert "using defaults" in run("prompt").stderr
    init.write_text(good)
    plugin.write_text('oyster.command("saved",function() print("pearl-ok") end)')
    run("start")
    assert backup.stat().st_mode & 0o777 == 0o600
    original = backup.read_bytes()
    (config / ".candidate.orphan").write_bytes(original[:30])
    for broken in ["return {", "return {prefix=123}", "error('broken')",
                   "return {prompt=function() error('broken') end}",
                   "return {prompt=function(c) assert(c.profile~='bash'); return 'ok' end}",
                   "return {profiles={}}", "x" * (1024 * 1024 + 1)]:
        init.write_text(broken)
        run("check", fail=True)
        run("reload", fail=True)
        assert backup.read_bytes() == original
        result = run("prompt")
        assert result.stdout == "coral bash" and "last good" in result.stderr, result
    init.write_text(good.replace("coral", "bad"))
    plugin.write_text('oyster.command("leak",function() end); error("bad plugin")')
    run("reload", fail=True)
    run("leak", fail=True)
    assert run("saved").stdout.strip() == "pearl-ok"
    run("quit")
    run("start")
    assert run("prompt").stdout == "coral bash"
    assert backup.read_bytes() == original
    plugin.unlink()
    init.write_text(good.replace("coral", "new"))
    run("reload")
    assert backup.read_bytes() != original
    init.write_text("return {")
    assert run("prompt").stdout == "new bash"
    run("saved", fail=True)
    backup.chmod(0o644)
    assert "using defaults" in run("prompt").stderr
    backup.chmod(0o600)
    backup.write_bytes(original[:-1])
    assert "using defaults" in run("prompt").stderr
    backup.unlink()
    outside = home / "outside"
    outside.write_bytes(original)
    outside.chmod(0o600)
    backup.symlink_to(outside)
    assert "using defaults" in run("prompt").stderr
    init.write_text(good)
    run("reload")
    assert outside.read_bytes() == original and not backup.is_symlink()
    run("-w", "../escape", "start", fail=True)
    run("start", fail=True, env=dict(environment, OYSTER_SOCKET="default"))
    run("start", fail=True, env=dict(environment, XDG_STATE_HOME="relative"))
    state = home / "other-state"
    state.mkdir()
    (state / "oyster").symlink_to(home)
    run("start", fail=True, env=dict(environment, XDG_STATE_HOME=str(state)))
    print("PASS last-good config and Pearls, restart, invalid reload, truncated/unsafe backups, path and socket isolation")


with tempfile.TemporaryDirectory(prefix="oyster-") as temp:
    home = Path(temp)
    environment = dict(HOME=temp, PATH=str(binary.parent)+":"+os.environ["PATH"],
                       LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
                       OYSTER_SOCKET="oyster-"+secrets.token_hex(10))
    try:
        exercise()
    finally:
        shutdown(environment)
