"""Portable smoke test: python3 tests/platform_smoke.py /path/to/bin/oyster."""
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import tempfile


def exercise(binary, home):
    socket = "oy-" + secrets.token_hex(8)
    env = dict(HOME=str(home), OYSTER_SOCKET=socket, LANG="C.UTF-8",
               TERM="xterm-256color", SHELL="/bin/bash",
               PATH=str(binary.parent) + ":" + os.environ["PATH"])

    def invoke(*args, stdin=None):
        proc = subprocess.run(args, env=env, cwd=home, input=stdin,
                              timeout=60, text=True, capture_output=True)
        assert not proc.returncode, (args, proc.stderr)
        return proc.stdout.strip()

    def oy(*args, **kw):
        return invoke(binary, *args, **kw)

    print(platform.system(), platform.machine(), "native", flush=True)
    config = home / ".config/oyster/init.lua"
    config.parent.mkdir(parents=True)
    config.write_text("return {prompt=function(ctx) return 'shell '..ctx.profile end}")
    assert oy("check") == "shell oyster"
    assert "42" in oy("repl", stdin="6*7\n.exit\n")
    try:
        oy("start")
        oy("right", "python")
        oy("switch", "bash")
        rows = oy("sessions")
        assert " bash " in rows and " python " in rows, rows
        oy("save", "trial")
        oy("restore", "trial")
        assert len(oy("sessions").splitlines()) == 4
        config.write_text("return {")
        assert oy("prompt") == "shell bash"
        oy("quit")
    finally:
        subprocess.run(["oyster-mux", socket, "main", "quit"], env=env,
                       stderr=subprocess.DEVNULL, timeout=10)
    print("PASS prompt, o++ REPL, profiles, splits, layout restore, config recovery, quit")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(sys.argv[1]).resolve(), Path(temp))
