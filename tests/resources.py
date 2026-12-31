"""Bounded Linux resource checks. Run with python3 tests/resources.py."""
import os
from pathlib import Path
import resource
import secrets
import statistics
import subprocess
import tempfile
import time

from terminal_test import mux_command, shutdown


binary = Path(__file__).resolve().parents[1] / "bin/oyster"
socket = "oyster-resources-" + secrets.token_hex(12)


def call(*args):
    return subprocess.run(args, cwd=home, env=env, text=True, capture_output=True,
                          check=True, timeout=10).stdout.strip()


def mux(*args):
    return call(*mux_command(env, *args))


def prompts():
    # Run before any other subprocess: Linux RUSAGE_CHILDREN reports the
    # largest individual child peak in KiB, including pre-exec memory.
    times = []
    for _ in range(20):
        start = time.monotonic()
        text = call(binary, "prompt", "7", "1200", "topic")
        times.append(1000 * (time.monotonic() - start))
        assert "topic" in text and "[7]" in text and "1200ms" in text, text
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    median = statistics.median(times)
    print(f"prompt n={len(times)} peak={peak} KiB median={median:.2f} ms "
          f"max={max(times):.2f} ms")
    assert 0 < peak <= 64 * 1024 and median < 250


def sample(proc):
    status = (proc / "status").read_text().splitlines()
    rss = next(int(line.split()[1]) for line in status if line.startswith("VmRSS:"))
    return rss, len(list((proc / "fd").iterdir()))


def exercise():
    call(binary, "start")
    server, anchor, shell, _ = mux("stats").split()
    proc = Path("/proc") / server
    children = proc / "task" / server / "children"
    idle, loaded = [], []
    for _ in range(12):
        call(binary, "open", "bash")
        _, pane, pid, _ = mux("stats").split()
        assert pane != anchor and pid != shell
        mux("focus", anchor)
        # Produce more than twice the default history in the inactive pane.
        mux("write", pane, "seq 25000; echo done-$((20+3))\r")
        deadline = time.monotonic() + 5
        while "done-23" not in mux("capture", pane):
            assert time.monotonic() < deadline, f"output stalled in {pane}"
            time.sleep(.03)
        lines = int(mux("stats", pane).split()[3])
        assert 8000 <= lines <= 10000, lines
        assert mux("stats").split()[1] == anchor
        loaded.append(sample(proc))
        mux("close", pane)
        deadline = time.monotonic() + 5
        while children.read_text().split() != [shell] or Path("/proc", pid).exists():
            assert time.monotonic() < deadline, (pid, children.read_text())
            time.sleep(.03)
        idle.append(sample(proc))

    # Allow allocator warmup and a transient client descriptor.
    rss, fds = zip(*idle)
    print(f"native pid={server} cycles={len(idle)} history={lines} "
          f"idle RSS KiB={rss} fds={fds} loaded maxima="
          f"{max(r for r, _ in loaded)} KiB/{max(f for _, f in loaded)} fds "
          f"children={children.read_text().strip()}")
    assert max(rss[2:]) <= max(rss[:2]) + 8192
    assert max(fds) <= min(fds) + 1
    assert max(r for r, _ in loaded) <= 64 * 1024


with tempfile.TemporaryDirectory(prefix="oyster-resources-") as home:
    env = dict(HOME=home, PATH=str(binary.parent) + ":" + os.environ["PATH"],
               LANG="C.UTF-8", TERM="xterm-256color", SHELL="/bin/bash",
               OYSTER_SOCKET=socket)
    try:
        prompts()
        exercise()
    finally:
        shutdown(env)
