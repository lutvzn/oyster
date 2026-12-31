"""Run with python3 tests/terminal_test.py /absolute/path/to/oyster on Linux."""

import argparse
import fcntl
import os
import re
import secrets
import select
import subprocess
import tempfile
import termios
import time
from contextlib import contextmanager


ENTER = b"\x1b[?1049h"
LEAVE = b"\x1b[?1049l"
ESCAPES = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|\].*?(?:\x07|\x1b\\)|[()][A-Z0-9])", re.S)


def controlling_terminal():
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def mux_command(env, *args, workspace="main"):
    return ("oyster-mux", env["OYSTER_SOCKET"], workspace, *args)


def capture(env):
    return mux_command(env, "capture")


def send_line(env, line):
    return mux_command(env, "send", line + "\r")


def shutdown(env):
    result = subprocess.run(mux_command(env, "list"), env=env,
                            capture_output=True, text=True, timeout=5)
    for workspace in result.stdout.splitlines() or ["main"]:
        stats = subprocess.run(mux_command(env, "stats", workspace=workspace),
                               env=env, capture_output=True, text=True, timeout=5)
        subprocess.run(mux_command(env, "quit", workspace=workspace),
                       env=env, capture_output=True, timeout=5)
        # Shells can still write history until the daemon has reaped them.
        deadline = time.monotonic() + 3
        while stats.returncode == 0 and os.path.exists("/proc/" + stats.stdout.split()[0]):
            assert time.monotonic() < deadline, "daemon did not exit"
            time.sleep(.02)


class Terminal:
    def __init__(self, master):
        self.master = master
        self.pending = b""

    def send(self, data):
        self.pending = b""
        while data:
            if not select.select([], [self.master], [], 5)[1]:
                raise TimeoutError("PTY input blocked")
            data = data[os.write(self.master, data):]

    def expect(self, pattern, *, raw=False):
        deadline = time.monotonic() + 10
        while True:
            output = self.pending if raw else ESCAPES.sub(b"", self.pending)
            if re.search(pattern, output):
                return
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.master], [], [], left)[0]:
                raise AssertionError(f"Expected {pattern!r}; received {self.pending[-1500:]!r}")
            self.pending = (self.pending + os.read(self.master, 16384))[-65536:]

    def command(self, line, result):
        # Results must differ from echoed input and previously displayed text.
        self.send(line + b"\r")
        self.expect(re.escape(result))


@contextmanager
def attached(binary, env):
    master, slave = os.openpty()
    try:
        termios.tcsetwinsize(slave, (30, 110))
        original = termios.tcgetattr(slave)
        tty = Terminal(master)
        client = subprocess.Popen(
            [binary], cwd=env["HOME"], env=env, preexec_fn=controlling_terminal,
            stdin=slave, stdout=slave, stderr=slave,
        )
        try:
            tty.expect(re.escape(ENTER), raw=True)
            yield tty
            tty.send(b"\x07d")
            tty.expect(re.escape(LEAVE), raw=True)
            status = client.wait(timeout=5)
            if status != 0:
                raise AssertionError(f"Detach exited with {status}")
            if termios.tcgetattr(slave) != original:
                raise AssertionError("Detach left the outer terminal modes changed")
        finally:
            if client.poll() is None:
                client.kill()
                client.wait(timeout=5)
    finally:
        os.close(master)
        os.close(slave)


def exercise(binary, env):
    with attached(binary, env) as tty:
        tty.expect(rb"[$#]")
        tty.command(b"oyster_var=37; echo bash-$oyster_var", b"bash-37")
        tty.send(b"\x07f")
        tty.expect("┌".encode())
        tty.command(b"echo floating-${oyster_var:-yes}", b"floating-yes")
        tty.send(b"exit\r")
        tty.expect(b"bash-37")
        tty.send(b"\x072")
        tty.expect(rb">>>")
        tty.command(b"answer = 42; print('python', answer, sep='-')", b"python-42")
        tty.send(b"\x073")
        tty.expect(b">")
        tty.command(b"const n = 7; console.log('node-' + n)", b"node-7")
        tty.send(b"\x071")
        tty.expect(b"bash-37")
        tty.command(b"echo back-$oyster_var", b"back-37")

        termios.tcsetwinsize(tty.master, (35, 121))
        tty.command(b"stty size", b"34 121")

        # Wait for the foreground process itself before sending each signal.
        tty.send(
            b"python3 -c 'import signal as s, time, os; "
            b's.signal(s.SIGCONT, lambda *_: os.write(1,b"resumed-"+b"2\\n")); '
            b"""print("ready",1,sep="-"); time.sleep(60)'\r"""
        )
        tty.expect(b"ready-1")
        tty.send(b"\x1a")
        tty.expect(b"Stopped")
        tty.send(b"fg\r")
        tty.expect(b"resumed-2")
        tty.send(b"\x03")
        tty.expect(rb"(?s)KeyboardInterrupt.*?[$#]")
        tty.command(b"echo interrupted-$?", b"interrupted-130")

        # Hold the inner alternate screen open across a profile switch.
        tty.send(b"printf '\\033[?1049h\\033[2J\\033[Halt-%s' 89; read -r; printf '\\033[?1049l'\r")
        tty.expect(b"alt-89")
        tty.send(b"\x072")
        tty.expect(b"python-42")
        tty.command(b"print('back-' + str(answer))", b"back-42")
        tty.send(b"\x071")
        tty.expect(b"alt-89")
        tty.send(b"\r")
        tty.expect(b"interrupted-130")

    with attached(binary, env) as tty:
        tty.expect(b"interrupted-130")
        tty.command(b"echo restored-$oyster_var", b"restored-37")
        with attached(binary, env) as other:
            other.expect(b"restored-37")
            other.command(b"echo shared-$oyster_var", b"shared-37")
            tty.expect(b"shared-37")
        tty.command(b"echo alone-$oyster_var", b"alone-37")
        tty.send(b"\x07:")
        tty.expect("oyster ›".encode())
        tty.send(b"switch python\r")
        # Switching repaints the background before the command popup exits.
        tty.expect(b"back-42")
        deadline = time.monotonic() + 3
        while select.select([tty.master], [], [], .15)[0]:
            assert time.monotonic() < deadline, "popup did not settle"
            os.read(tty.master, 16384)
        tty.command(b"print('restored-' + str(answer))", b"restored-42")
        tty.send(b"\x073")
        tty.expect(b"node-7")
        tty.command(b"console.log('restored-' + n)", b"restored-7")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    args = parser.parse_args()
    if not os.path.isabs(args.binary):
        parser.error("expected an absolute Oyster binary path")
    with tempfile.TemporaryDirectory(prefix="oyster-") as home:
        socket = "oyster-test-" + secrets.token_hex(12)
        env = dict(HOME=home, PATH=os.path.dirname(args.binary)+":"+os.environ["PATH"],
                   TERM="xterm-256color",
                   LANG="C.UTF-8", SHELL="/bin/bash", OYSTER_SOCKET=socket)
        try:
            exercise(args.binary, env)
            print("PASS Bash/Python/Node, floating shell, command popup, resize, job control, alternate screen, multiple clients, reattach, terminal cleanup")
        finally:
            shutdown(env)


if __name__ == "__main__":
    main()
