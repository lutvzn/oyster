"""Check the clock, copy mode and workspace picker through an attached PTY."""
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

from terminal_test import ESCAPES, attached, shutdown


binary = Path(__file__).resolve().parents[1] / "bin/oyster"
POSITION = re.compile(rb"\x1b\[(\d+);(\d+)H")
VISIBLE = b"\x1b[?25h"
UP, DOWN, RIGHT, LEFT = (b"\x1b[" + c for c in (b"A", b"B", b"C", b"D"))


def frame(tty, keys, marker=b"", cursor=None):
    """Read through a visible cursor restore, retaining absolute row writes."""
    if keys:
        tty.send(keys)
    deadline = time.monotonic() + 8
    pos = None
    while time.monotonic() < deadline:
        tty.expect(re.escape(VISIBLE), raw=True)
        data, _, tty.pending = tty.pending.partition(VISIBLE)
        parts = POSITION.split(data)
        rows = [" " * 110 for _ in range(30)]
        for y, x, raw in zip(parts[1::3], parts[2::3], parts[3::3]):
            pos = int(y), int(x)
            text = ESCAPES.sub(b"", raw).decode()
            row, col = int(y) - 1, int(x) - 1
            old = rows[row]
            rows[row] = old[:col] + text + old[col + len(text):]
        if marker in ESCAPES.sub(b"", data) and (cursor is None or pos == cursor):
            return rows, pos
    raise AssertionError((keys, marker, cursor, pos, rows))


def copy_mode(tty):
    # Scroll the target out of sight. Delimit each paste with ! so short,
    # extra and fragmented writes are all observable, including line breaks.
    before = time.time()
    tty.send(
        b"python3 -c 'import sys, tty; tty.setraw(0); "
        b'print("\\033[?2004lxxNEED"+"LEzz\\r\\nabcdef\\r\\n"+"pad\\r\\n"*60+'
        b'"live"+"-83",end="",flush=True); '
        b'[print("\\r\\nreceived",i,b"".join(iter(lambda:sys.stdin.buffer.read(1),'
        b'b"!")).hex(),sep="-",end=";\\r\\n",flush=True) for i in range(3)]\'\r'
    )
    tty.expect(b"live-83")
    rows, _ = frame(tty, b"\x07[", b"Copy:", (29, 8))
    assert rows[28].startswith("live-83"), rows[28]

    def search():
        rows, _ = frame(tty, b"/NEEDLE\r", b"xxNEEDLEzz", (1, 3))
        assert rows[0].startswith("xxNEEDLEzz") and rows[1].startswith("abcdef"), rows[:2]

    def paste(index, expected):
        tty.send(b"\x07]!")
        tty.expect(b"received-%d-" % index + expected.hex().encode() + b";")

    search()
    for key, pos in [(RIGHT, (1, 4)), (DOWN, (2, 4)), (LEFT, (2, 3)), (UP, (1, 3)),
                     (b"l", (1, 4)), (b"j", (2, 4)), (b"h", (2, 3)), (b"k", (1, 3))]:
        frame(tty, key, cursor=pos)
    rows, _ = frame(tty, b" lllll\r", b"live-83", (29, 8))
    clocks = {" " + time.strftime("%H:%M", time.localtime(t))
              for t in (before, time.time())}
    assert rows[-1][104:] in clocks, rows[-1]
    assert rows[-1][98:104] == " bash ", rows[-1]
    paste(0, b"NEEDLE")

    frame(tty, b"\x07[", b"Copy:")
    search()
    frame(tty, b"vll\x1b", b"received-0-")
    paste(1, b"NEEDLE")  # Cancelling must preserve the clipboard.

    frame(tty, b"\x07[", b"Copy:")
    search()
    frame(tty, b"vjy", b"received-1-")
    # The terminal encodes unbracketed newlines as carriage returns.
    paste(2, b"NEEDLEzz\rabc")
    tty.expect(rb"received-2-.*?[$#]")


def workspaces(tty, env):
    tty.command(b"token=74; echo main-$token", b"main-74")
    for name in ("zulu", "dev"):
        subprocess.run([binary, "-w", name, "start"], env=env, cwd=env["HOME"],
                       check=True, capture_output=True, timeout=10)

    def picker(names):
        rows, (y, _) = frame(tty, b"\x07w", b"Workspaces")
        pane_rows = [i for i, row in enumerate(rows[:-1], 1) if "bash" in row]
        assert len(pane_rows) == len(names) and y == pane_rows[0], rows
        text = "\n".join(rows[:-1])
        assert re.findall(r"\b(?:main|dev|zulu)\b", text) == names, rows
        return pane_rows

    main, dev, _ = picker(["main", "dev", "zulu"])
    for key, target in [(DOWN, dev), (UP, main), (b"j", dev), (b"k", main), (b"j", dev)]:
        _, (y, _) = frame(tty, key, b"Workspaces")
        assert y == target, (key, y, target)
    frame(tty, b"\x1b", b"main-74")
    tty.command(b"echo cancelled-$token", b"cancelled-74")
    picker(["main", "dev", "zulu"])
    tty.send(b"j\r")
    tty.expect(rb"[$#]")
    tty.command(b"token=92; echo dev-$token", b"dev-92")
    picker(["dev", "main", "zulu"])
    tty.send(b"j\r")
    tty.expect(b"cancelled-74")
    tty.command(b"echo returned-$token", b"returned-74")

    # Selecting a split within the current workspace must move focus only
    # on Enter. Cross-tab selection must work without moving the client.
    for op in ("right", "open"):
        subprocess.run([binary, op, "bash"], env=env, cwd=env["HOME"],
                       check=True, capture_output=True, timeout=10)
        tty.expect(rb"[$#]")
    tty.command(b"token=35; echo tab-$token", b"tab-35")
    rows, (y, _) = frame(tty, b"\x07w", b"Workspaces")
    windows = [i for i, row in enumerate(rows, 1) if "(window)" in row]
    split = next(i for i, row in enumerate(rows, 1) if "(right)" in row)
    assert windows[0] < split < y == windows[1], rows
    frame(tty, UP, b"Workspaces", (split, 1))
    frame(tty, b"\x1b", b"tab-35")
    frame(tty, b"\x07w", b"Workspaces")
    frame(tty, b"k\r", b" bash ")
    tty.command(b"token=56; echo split-$token", b"split-56")
    frame(tty, b"\x07w", b"Workspaces", (split, 1))
    tty.send(b"k\r")
    tty.command(b"echo original-$token", b"original-74")


with tempfile.TemporaryDirectory(prefix="oy-parity-") as home:
    env = dict(HOME=home, OYSTER_SOCKET="oy-" + secrets.token_hex(8),
               LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
               PATH=str(binary.parent) + ":" + os.environ["PATH"])
    try:
        with attached(str(binary), env) as tty:
            tty.expect(rb"[$#]")
            copy_mode(tty)
            workspaces(tty, env)
        print("PASS status profile and clock, partial and multiline copy, paste, cancellation, workspace/tab/split picker")
    finally:
        shutdown(env)
