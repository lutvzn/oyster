"""End-to-end Linux checks for the native multiplexer."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time

from terminal_test import attached, mux_command, shutdown

root = Path(__file__).resolve().parents[1]
binary = root / "bin/oyster"


def run(*args):
    return subprocess.run(args, env=env, cwd=home, capture_output=True, text=True,
                          timeout=8, check=True).stdout


def mux(*args):
    return run(*mux_command(env, *args))


def wait_for(probe, text):
    deadline = time.monotonic() + 6
    while True:
        value = probe()
        if text in value:
            return value
        assert time.monotonic() < deadline, (text, value[-400:])
        time.sleep(.03)


def screen(text):
    return wait_for(lambda: mux("capture"), text)


def typeahead(tty):
    # Send before Bash can run PROMPT_COMMAND, then during a slow Git lookup.
    tty.send(b"clear; printf '\\e[?1049happ'; sleep .05; "
             b"printf '\\e[?1049l'; echo back-$((60+7)); sleep .004\r")
    tty.expect(b"back-67")
    tty.send(b"echo early >>calls; echo done-$((20+1))\r")
    assert screen("done-21").count("echo early") == 1
    tty.send(b"git() { echo lookup-$((4+5)) >/dev/tty; sleep .1; }\r")
    tty.expect(b"lookup-9")
    tty.send(b"unset -f git; echo slow >>calls; echo done-$((20+2))\r")
    assert screen("done-22").count("echo slow") == 1
    assert (home/"calls").read_text().splitlines() == ["early", "slow"]
    tty.command(b"stty -a | grep -q ' echo ' && echo restored-$((4+8))", b"restored-12")
    print("PASS single echo and execution during alternate-screen exit and slow Bash prompt")


def exercise():
    pearls = home / ".config/oyster/pearls"
    pearls.mkdir(parents=True)
    shutil.copy(root / "examples/pearls/panes.lua", pearls)
    with attached(str(binary), env) as tty:
        screen("$")
        assert "[bash]" in mux("label")
        sock = Path(f"/tmp/oyster-{os.geteuid()}") / env["OYSTER_SOCKET"]
        assert sock.stat().st_mode & 0o777 == 0o700
        assert (sock / "main").is_socket()
        typeahead(tty)
        tty.command("printf '界é-%s\\n' 72".encode(), "界é-72".encode())
        tty.send(b"\x07v")
        wait_for(lambda: mux("label"), "bash  [bash]")
        screen("$")
        tty.command(b"printf 'right-%s\\n' 91", b"right-91")
        tty.send(b"\x07\x1b[D")
        screen("界é-72")
        tty.send(b"\x07j")
        screen("right-91")
        tty.send(b"\x07z")
        tty.command(b"stty size", b"29 110")
        tty.send(b"\x07z")
        tty.command(b"stty size", b"29 55")
        # The right pane starts at column 56, so a click at 60:3 is 5:3.
        tty.send(b"python3 -c 'import os,tty; tty.setraw(0); "
                 b"print(\"\\033[?1000;1006h\"+\"mouse\",17,sep=\"-\",flush=True); "
                 b"print(os.read(0,32).hex()+\"\\033[?1000;1006l\",flush=True)'\r")
        tty.expect(b"mouse-17")
        tty.send(b"\x1b[<0;60;3M")
        tty.expect(b"\x1b[<0;5;3M".hex().encode())
        tty.send(b"\x07\x1b[1;3D")
        tty.command(b"stty size", b"29 60")
        tty.send(b"\x07x")
        tty.expect(b"Close pane")
        tty.send(b"y")
        screen("界é-72")
        tty.send(b"\x1b[200~echo safe\x07d\x1b[201~")
        screen("echo safe")
        tty.send(b"\x03")
        screen("[130]")
        tty.command(b"echo pasted-$((3+6))", b"pasted-9")
        tty.command(b"seq 200; echo done-$((5+3))", b"done-8")
        tty.send(b"\x07[/pasted-9\r")
        tty.expect(b"pasted-9")
        tty.send(b"y")
        tty.send(b"\x07]")
        tty.expect(b"pasted-9")
        tty.send(b"\x03")
        screen("[130]")
        tty.command(b"echo ready-$((3+5))", b"ready-8")
        print("PASS Pearl bar, split, focus, zoom, close, Unicode, paste isolation, scrollback search and copy")
        for app, cmd, marker, leave in [
            ("nvim", b"nvim --clean -i NONE -n", "NVIM", b":qa!\r"),
            ("htop", b"htop", "Help", b"q"),
        ]:
            if not shutil.which(app):
                print("SKIP", app, "missing")
                continue
            tty.send(cmd+b"\r")
            tty.expect(marker.encode())
            screen(marker)
            tty.send(b"\x072")
            tty.expect(b">>>")
            screen(">>>")
            tty.send(b"\x071")
            tty.expect(marker.encode())
            screen(marker)
            tty.send(leave)
            screen("ready-8")
            print("PASS", app, "switch, restore and exit")


with tempfile.TemporaryDirectory(prefix="oy-native-") as temp:
    home = Path(temp)
    env = dict(HOME=temp, OYSTER_SOCKET="oy-"+secrets.token_hex(8),
               LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
               PATH=str(binary.parent)+":"+os.environ["PATH"])
    try:
        exercise()
    finally:
        shutdown(env)
