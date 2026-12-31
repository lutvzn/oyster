"""Black box tests for the control plane. Uses no existing session or dotfiles."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time
from terminal_test import capture, mux_command, send_line, shutdown

binary = Path(__file__).resolve().parents[1] / "bin/oyster"
socket = "oyster-" + secrets.token_hex(12)


def call(*args, check=True, input=None):
    result = subprocess.run(args, env=env, cwd=home, check=False, timeout=15,
                            text=True, input=input, capture_output=True)
    if check and result.returncode:
        raise AssertionError((args, result.stderr, result.stdout))
    return result.stdout if check else result


def oyster(*args, **kw):
    return call(binary, *args, **kw)


def mux(*args):
    return call(*mux_command(env, *args))


def has_secondary():
    return "secondary" in oyster("list").splitlines()


def wait_for(text):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        screen = call(*capture(env))
        if text in screen:
            return
        time.sleep(.04)
    raise AssertionError((text, screen))


def exercise():
    config = home / ".config/oyster"
    pearls = config / "pearls"
    pearls.mkdir(parents=True)
    (pearls / "demo.lua").write_text("""
oyster.command("ping",function() print("pong") end)
oyster.bind("a",function() oyster.switch("python") end)
oyster.on("session_switch",function(s) print("switched "..s.name) end)
""")
    init = config / "init.lua"
    base = """
return {history=true, sync=true, venv=true, prefix='Ctrl-G',
    status=function(ctx) return 'pearl '..ctx.workspace end,
    profiles={{name='bash',argv={'bash','-i'}},
              {name='python',argv={'python3','-q'}},
              {name='broken',argv={'no-such-program-oyster'}},
              {name='lua',argv={executable,'repl'}},
              {name='custom',argv={'bash','--norc','-i'},
               adapter=function(argv,cwd) return argv end}}}
"""
    init.write_text(base)
    assert "pong" in oyster("ping")
    assert "42" in oyster("repl", input="n=21\nn*2\n.exit\n")
    oyster("start")
    wait_for("$")
    assert "pearl main" in mux("label")
    assert oyster("switch", "broken", check=False).returncode != 0
    assert len(oyster("sessions").splitlines()) == 1
    project = home / "space case"
    project.mkdir()
    local_bin = project / ".venv/bin"
    local_bin.mkdir(parents=True)
    (local_bin / "python").symlink_to(shutil.which("python3"))
    call(*send_line(env, "cd 'space case'; echo mark-$((10+4))"))
    wait_for("mark-14")
    assert "switched python" in oyster("key", "a")
    wait_for(">>>")
    assert "python " + str(project) in oyster("sessions")
    call(*send_line(env, "import os; print(os.environ['VIRTUAL_ENV'])"))
    wait_for("space case/.venv")
    oyster("right", "lua")
    wait_for("o++")
    oyster("down", "custom")
    assert len(oyster("sessions").splitlines()) == 4
    oyster("save", "demo")
    layout = home / ".local/state/oyster/layout-demo"
    assert layout.is_file()
    oyster("restore", "demo")
    assert len(oyster("sessions").splitlines()) == 8
    init.write_text(base.replace("history=true", "max_panes=8,history=true"))
    assert oyster("open", "bash", check=False).returncode != 0
    assert len(oyster("sessions").splitlines()) == 8
    assert oyster("save", "../unsafe", check=False).returncode != 0
    layout.write_text("bogus\n")
    assert oyster("restore", "demo", check=False).returncode != 0
    assert len(oyster("sessions").splitlines()) == 8
    init.write_text("return {prefix=123}")
    assert oyster("reload", check=False).returncode != 0
    assert "pearl main" in mux("label")
    init.write_text(base.replace("Ctrl-G", "Ctrl-A"))
    oyster("reload")
    assert mux("prefix").strip() == "C-a"
    oyster("switch","bash")
    assert "mark-" in oyster("history", input="mark\n1\n")
    mux("send", "\x03")
    oyster("-w","secondary","start")
    assert has_secondary()
    assert oyster("-w","second","open","bash",check=False).returncode != 0
    oyster("-w","secondary","quit")
    assert not has_secondary()
    print("PASS plugins, REPL, history, directory sync, virtualenv, splits, snapshots, pane limits, reload, workspace isolation")


with tempfile.TemporaryDirectory(prefix="oyster-") as temp:
    home = Path(temp)
    env = dict(HOME=temp, PATH=str(binary.parent)+":"+os.environ["PATH"],
               LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
               OYSTER_SOCKET=socket)
    try:
        exercise()
    finally:
        shutdown(env)
