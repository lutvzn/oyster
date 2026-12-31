"""Clipboard, mouse, search, tab names, bells, links and automatic layouts."""
import base64
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import tempfile
import time

from terminal_test import attached, mux_command, shutdown

binary = Path(__file__).resolve().parents[1] / "bin/oyster"


def run(*args):
    return subprocess.run(args, env=env, cwd=home, capture_output=True, text=True,
                          timeout=10, check=True).stdout


def oyster(*args):
    return run(binary, *args)


def mux(*args):
    return run(*mux_command(env, *args))


def until(probe, label):
    deadline = time.monotonic() + 6
    while not (value := probe()):
        assert time.monotonic() < deadline, label
        time.sleep(.03)
    return value


def screen(text):
    until(lambda: text in mux("capture"), text)


def focused():
    return mux("stats").split()[1]


def osc52(text):
    return re.escape(b"\x1b]52;c;" + base64.b64encode(text) + b"\x07")


def search_and_copy(tty):
    tty.command(b"clear; echo hit-one; echo hit-two; seq 60; echo hit-$((2+1))", b"hit-3")
    with attached(str(binary), env) as other:
        other.expect(b"hit-3")
        # The newest match is still on screen; backspace edits the query.
        tty.send(b"\x07[/hitx\x7f-\r")
        tty.expect(b"n/N older")
        tty.send(b"Vy")
        tty.expect(osc52(b"hit-3"), raw=True)
        for keys, line in [(b"nVy", b"hit-two"), (b"nnVy", b"hit-one"), (b"nnNVy", b"hit-two")]:
            tty.send(b"\x07[/hit-\r" + keys)
            tty.expect(osc52(line), raw=True)
        tty.send(b"\x07[/hit-\rN")
        tty.expect(b"No newer match")
        tty.send(b"/absent\r")
        tty.expect(b"No match")
        tty.send(b"q")
        tty.expect(rb"\d\d:\d\d")  # The clock returns once copy mode ends.
        other.command(b"echo other-$((4+4))", b"other-8")
        assert b"\x1b]52" not in other.pending
    # Programs in panes still cannot write the clipboard.
    tty.send(b"printf '\\033]52;c;SGk=\\007'; echo child-$((4+5))\r")
    tty.expect(b"child-9")
    assert b"]52;c;SGk=\x07" not in tty.pending
    print("PASS system clipboard, older/newer search, client and program isolation")


def mouse(tty):
    left = focused()
    oyster("right", "bash")
    until(lambda: focused() != left, "split")
    right = focused()
    screen("$")
    tty.send(b"\x1b[<0;5;5M\x1b[<0;5;5m")
    until(lambda: focused() == left, "click left")
    # A report split between reads must not leak into the shell.
    tty.send(b"\x1b[<0;9")
    time.sleep(.01)
    tty.send(b"0;5M\x1b[<0;90;5m")
    until(lambda: focused() == right, "click right")
    tty.command(b"seq 200; echo end-$((5+5))", b"end-10")
    tty.send(b"\x1b[<64;90;5M" * 5)
    until(lambda: "end-10" not in mux("capture"), "wheel up")
    assert "<" not in mux("capture")
    tty.send(b"#")
    screen("end-10")  # Typing returns to the live screen.
    tty.send(b"\x15")
    # Full-screen programs without mouse support receive arrow keys.
    tty.send(b"python3 -c 'import os,tty; tty.setraw(0); "
             b"print(\"\\033[?1049h\"+\"alt\",11,sep=\"-\",flush=True); "
             b"got=b\"\".join(os.read(0,1) for _ in range(9)); "
             b"print(\"\\033[?1049l\"+got.hex(),flush=True)'\r")
    tty.expect(b"alt-11")
    tty.send(b"\x1b[<65;90;5M")
    tty.expect((b"\x1b[B" * 3).hex().encode())
    mux("close", right)
    print("PASS click focus, wheel scroll, split reports, arrow fallback")


def tabs(tty):
    first = focused()
    tty.send(b"\x07,log s\x1b[A\x7fserver\r")
    until(lambda: "\tlog server\n" in mux("panes"), "rename")
    tty.expect(b" log server ")
    # A pasted newline must neither submit the name nor reach the shell.
    tty.send(b"\x07,\x1b[200~pas\rted\x1b[201~\r")
    until(lambda: "\tpasted\n" in mux("panes"), "pasted name")
    oyster("rename", "build", "logs")
    oyster("open", "bash")
    until(lambda: focused() != first, "new tab")
    screen("$")
    tty.send(b"")
    mux("write", first, "printf '\\a'\r")
    tty.expect(b" build logs! ")
    tty.expect(b"\x07", raw=True)
    mux("focus", first)
    tty.expect(b" build logs  bash ")
    assert "build logs" in mux("panes")
    tty.send(b"printf '\\033]8;;https://example.com/a\\033\\\\link\\033]8;;\\033\\\\-%s\\n' $((6+6))\r")
    tty.expect(b"link-12")
    tty.expect(re.escape(b"\x1b]8;;https://example.com/a\x1b\\link\x1b]8;;\x1b\\"), raw=True)
    print("PASS tab names, bell markers, clickable links")


def layouts():
    state = home / ".local/state/oyster"
    auto = state / "layout-main.auto"
    project = home / "a b"
    project.mkdir()

    def stop(sig):
        pid = int(mux("stats").split()[0])
        os.kill(pid, sig)
        until(lambda: subprocess.run(mux_command(env, "exists"), env=env,
                                     capture_output=True).returncode, "daemon exit")

    mux("send", "cd 'a b'\r")
    until(lambda: f"{project}\t" in mux("panes"), "cd")
    oyster("right", "python")  # Structural changes save immediately.
    until(lambda: "python" in auto.read_text(), "autosave")
    assert auto.stat().st_mode & 0o777 == 0o600
    shape = [line.split("\t")[1:5:2] + line.split("\t")[4:5] for line in mux("panes").splitlines()]
    for sig in (signal.SIGKILL, signal.SIGTERM):
        stop(sig)
        assert auto.exists()
        oyster("start")
        panes = mux("panes")
        assert [line.split("\t")[1:5:2] + line.split("\t")[4:5] for line in panes.splitlines()] == shape
        assert "\tbuild logs\n" in panes and f"{project}\t" in panes, panes
        assert auto.exists()
    # A file from before tab names still loads.
    (state / "layout-old").write_text(f"4\tbash\t{home}\t1\twindow\t0\t50\n")
    oyster("restore", "old")
    # Broken layouts fall back to a working shell.
    stop(signal.SIGKILL)
    auto.write_text("bogus\n")
    oyster("start")
    assert len(mux("panes").splitlines()) == 1
    # Closing on purpose leaves nothing to recover, by command or by exit.
    oyster("right", "bash")
    oyster("quit")
    until(lambda: not auto.exists(), "quit forgets")
    oyster("start")
    assert len(mux("panes").splitlines()) == 1
    until(auto.exists, "autosave after restart")
    screen("$")
    mux("send", "exit\r")
    until(lambda: not auto.exists(), "exit forgets")
    # Opting out of both features.
    config = home / ".config/oyster"
    config.mkdir(parents=True)
    (config / "init.lua").write_text("return {mouse=false, autosave=false}")
    with attached(str(binary), env) as tty:
        tty.expect(rb"[$#]")
        assert b"\x1b[?1000h" not in tty.pending
    assert not auto.exists()
    long = "w" * 64
    (config / "init.lua").write_text("return {}")
    oyster("-w", long, "start")
    oyster("-w", long, "quit")
    print("PASS automatic layouts after a crash, clean exits, old and broken files, opt-out")


with tempfile.TemporaryDirectory(prefix="oy-daily-") as temp:
    home = Path(temp)
    env = dict(HOME=temp, OYSTER_SOCKET="oy-" + secrets.token_hex(8),
               LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
               PATH=str(binary.parent) + ":" + os.environ["PATH"])
    try:
        with attached(str(binary), env) as terminal:
            terminal.expect(rb"[$#]")
            search_and_copy(terminal)
            mouse(terminal)
            tabs(terminal)
        layouts()
    finally:
        shutdown(env)
