"""Optional differential test: use tmux as an independent outer terminal."""
import curses
import os
import re
from pathlib import Path
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from terminal_test import shutdown


def paint(win):
    curses.init_pair(1, 202, 24)
    step = 0
    while True:
        h, w = win.getmaxyx()
        win.erase()
        win.box()
        win.addstr(1, 2, "界 é café ▂▄▆█", curses.color_pair(1) | curses.A_BOLD)
        win.addstr(2, 2, "selected", curses.A_REVERSE | curses.A_UNDERLINE)
        for i in range(4, h-2):
            win.addstr(i, 2, f"item {i+step:03} " + "."*(w-14))
        win.addstr(h-2, 2, f"frame {step} {w}x{h}")
        win.move(3, 7)
        win.refresh()
        key = win.getch()
        if key == ord("q"):
            return
        if key == curses.KEY_DOWN:
            step += 1


def ansi():
    print("\033[?1049h\033[2J\033[H\033[?25l", end="")
    print("\033[38;2;19;97;219;48;2;24;32;48;3;9mRGB\033[0m")
    print("\033(0lqqqk\033(B")
    print("👩‍💻|🇯🇵|👍🏽|界|é|END")
    print("\033[5;10r\033[10;1H", end="")
    for i in range(500):
        print(f"scroll {i}")
    print("\033[r\033[12;1Habcdef\033[3D\033[2P\033[2@XY")
    print("\033[13;1H" + "A"*80 + "wrap")
    print("\033[16;1Hprogress 100%\rshort\033[K")
    input("\033[17;1Hfinished")
    print("\033[?25h\033[?1049l", end="")


def compare(home):
    root = Path(__file__).resolve().parents[1]
    tmux = shutil.which("tmux") or root/"references/tmux"
    env = dict(HOME=home, PATH=str(root/"bin")+":"+os.environ["PATH"],
               LANG="C.UTF-8", SHELL="/bin/bash", TERM="xterm-256color", NCURSES_NO_UTF8_ACS="1",
               OYSTER_SOCKET="render-"+secrets.token_hex(8))

    def run(*args, check=True):
        return subprocess.run([tmux, "-f", "/dev/null", "-S", home+"/outer", *args],
                              env=env, cwd=home, check=check, timeout=5,
                              stdout=subprocess.PIPE, text=True).stdout

    def send(target, text):
        run("send-keys", "-t", target, "-l", text)

    def screen(target, marker, styled=False):
        deadline = time.monotonic()+5
        while True:
            rows = run("capture-pane", "-t", target, "-pe" if styled else "-p").splitlines()
            if any(marker in row for row in rows):
                # capture-pane stores DEC graphics as source characters.
                if target == "direct" and marker == "finished":
                    assert rows[1] == ("\x0elqqqk\x0f" if styled else "lqqqk")
                    rows[1] = "┌───┐"
                if styled:
                    # SGR 37 and 38;5;7, for example, name the same color.
                    rows = [re.sub(r"\033\[([34])([0-7])m", "\033[" + r"\g<1>8;5;\2m", row)
                            for row in rows]
                return rows[:-1] if target == "nested" else rows
            assert time.monotonic() < deadline, (target, marker, rows)
            time.sleep(.03)

    failures = []

    def check(marker):
        for styled in (False, True):
            expected, actual = [screen(t, marker, styled) for t in targets]
            if expected != actual:
                for i, (a, b) in enumerate(zip(expected, actual), 1):
                    if a != b:
                        failures.append((marker, i, a, b))
                assert len(expected) == len(actual)
                break
        cursors = [run("display-message", "-pt", t, "#{cursor_x},#{cursor_y},#{cursor_flag}")
                   for t in targets]
        if cursors[0] != cursors[1]:
            failures.append((marker, "cursor", *cursors))
        print("CHECK", marker)

    targets = ("direct", "nested")
    prompt = "$" if os.geteuid() else "#"
    try:
        for t in targets:
            run("new-session", "-d", "-s", t, "-x", "80", "-y",
                "25" if t == "nested" else "24",
                "exec oyster" if t == "nested" else "exec env TERM=xterm-256color bash --norc")
            screen(t, prompt)
            send(t, shlex.join([sys.executable, str(Path(__file__).resolve()), "paint"])+"\r")
        check("frame 0 80x24")
        for t in targets:
            run("send-keys", "-t", t, "Down")
        check("frame 1 80x24")
        send("nested", "\x072")
        screen("nested", ">>>")
        send("nested", "\x071")
        check("frame 1 80x24")
        send("nested", "\x07f")
        screen("nested", prompt)
        send("nested", "exit\r")
        screen("nested", "item 011")
        check("frame 1 80x24")
        for w, h in [(43, 15), (80, 24)]:
            for t in targets:
                run("resize-window", "-t", t, "-x", str(w), "-y", str(h+(t == "nested")))
            check(f"frame 1 {w}x{h}")
        for t in targets:
            send(t, "q")
            screen(t, prompt)
            send(t, shlex.join([sys.executable, str(Path(__file__).resolve()), "ansi"])+"\r")
        check("finished")
        for t in targets:
            send(t, "\r")
            assert not any("finished" in row for row in screen(t, prompt))
        assert not failures, failures[-10:]
        print("PASS direct and nested text, styles, cursor and alternate screen")
    finally:
        shutdown(env)
        run("kill-server", check=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["paint"]:
        curses.wrapper(paint)
    elif sys.argv[1:] == ["ansi"]:
        ansi()
    else:
        with tempfile.TemporaryDirectory() as home:
            compare(home)
