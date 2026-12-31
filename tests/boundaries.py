"""Exercise argv, history and prompt boundaries with real interactive shells."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

from terminal_test import capture, send_line, shutdown


def run(*args, stdin=None, fail=False):
    result = subprocess.run(args, env=env, cwd=home, input=stdin,
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == int(fail), (args, result)
    return result.stdout


def wait_until(probe, label):
    deadline = time.monotonic() + 6
    while not probe():
        assert time.monotonic() < deadline, label
        time.sleep(.04)


def exercise():
    config = home / ".config/oyster"
    config.mkdir(parents=True)
    init = config / "init.lua"
    history = home / ".local/state/oyster/history"
    args = ["with spaces", "quote'\"", "$HOME", "$(echo expanded)", "end;", "λ"]
    code = ("import json,sys,time; open('received','w').write(json.dumps(sys.argv[1:]));"
            "time.sleep(40)")
    argv = ",".join(json.dumps(s, ensure_ascii=False) for s in [sys.executable, "-c", code, *args])
    settings = """return {history=true, profiles={
        {name='bash',argv={'bash','-i'}},
        {name='zsh',argv={'zsh','-i'}},
        {name='fish',argv={'fish','-i'}},
        {name='args',argv={%s}}},
        prompt=function(ctx) return ctx.profile..'\\27[2J-safe> ' end}""" % argv
    init.write_text(settings.replace("history=true", "history=false"))
    assert "\x1b" not in run(binary, "prompt")
    run(binary, "start")
    run(binary, "history", fail=True)
    assert not history.exists()
    init.write_text(settings)
    run(binary, "reload")
    run(binary, "open", "bash")
    wait_until(lambda: "bash[2J-safe>" in run(*capture(env)), "Bash prompt")
    run(*send_line(env, " echo skip-this-entry"))
    run(*send_line(env, "echo shared-entry"))
    wait_until(lambda: history.exists() and "shared-entry" in history.read_text(), "history")
    assert "skip-this-entry" not in history.read_text()
    assert history.stat().st_mode & 0o777 == 0o600
    assert history.parent.stat().st_mode & 0o777 == 0o700
    history.write_text("bash\t/tmp\tbad\x1b[2J\n")
    run(binary, "history", stdin="\n1\n", fail=True)
    history.unlink()
    history.symlink_to(init)
    run(binary, "history", stdin="\n1\n", fail=True)
    assert init.read_text() == settings
    run(binary, "open", "args")
    received = home / "received"
    wait_until(lambda: received.exists() and received.stat().st_size, "literal arguments")
    assert json.loads(received.read_text()) == args, received.read_text()
    tested = ["bash"]
    for shell in ["zsh", "fish"]:
        if not shutil.which(shell, path=env["PATH"]):
            continue
        run(binary, "switch", shell)
        wait_until(lambda: shell+"[2J-safe>" in run(*capture(env)), shell)
        run(*send_line(env, "echo shell-$OYSTER_PROFILE"))
        wait_until(lambda: "shell-"+shell in run(*capture(env)), shell)
        tested.append(shell)
    print("PASS literal argv, prompt escapes, private/disabled history, symlinks, shells:", *tested)


binary = Path(__file__).resolve().parents[1] / "bin/oyster"
with tempfile.TemporaryDirectory(prefix="oy-test-") as temp:
    home = Path(temp)
    env = dict(HOME=temp, PATH=str(binary.parent)+":"+os.environ["PATH"],
               TERM="xterm-256color", LANG="C.UTF-8", SHELL="/bin/bash",
               OYSTER_SOCKET="oy-"+secrets.token_hex(12))
    if "LD_LIBRARY_PATH" in os.environ:
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    try:
        exercise()
    finally:
        shutdown(env)
