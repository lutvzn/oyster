"""Run python3 tests/package_test.py against an existing local bundle."""

import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LIB = "oyster/lib/oyster"
LINK = "oyster/bin/oyster"


def extract(destination):
    directories = {"oyster", "oyster/bin", "oyster/lib", LIB, f"{LIB}/bin"}
    files = {
        f"{LIB}/bin/oyster": (ROOT / "bin/oyster", 0o755),
        f"{LIB}/bin/oyster-mux": (ROOT / "bin/oyster-mux", 0o755),
    }
    for name in ("Blood-LICENSE", "O++-LICENSE", "fpfmt-LICENSE"):
        files[f"{LIB}/{name}"] = (ROOT / "licenses" / name, 0o644)
    files[f"{LIB}/LICENSE"] = (ROOT / "LICENSE", 0o644)
    for tree in ("runtime", "integrations", "examples"):
        source = ROOT / tree
        directories.add(f"{LIB}/{tree}")
        for path in source.rglob("*"):
            name = f"{LIB}/{path.relative_to(ROOT)}"
            if path.is_dir():
                directories.add(name)
            else:
                files[name] = (path, path.stat().st_mode & 0o777)
    assert f"{LIB}/integrations/.zshrc" in files

    with tarfile.open(ROOT / "bin/oyster-local.tar.gz", "r:gz") as archive:
        expected = directories | files.keys() | {LINK}
        names = archive.getnames()
        assert len(names) == len(set(names)), "duplicate archive members"
        assert set(names) == expected, set(names) ^ expected
        for member in archive:
            name = member.name
            if name == LINK:
                assert member.issym() and member.linkname == "../lib/oyster/bin/oyster", member
                mode = 0o777
            elif name in directories:
                assert member.isdir(), member
                mode = 0o755
            else:
                assert member.isfile(), member
                source, mode = files[name]
                with archive.extractfile(member) as stream:
                    assert stream.read() == source.read_bytes(), name
            assert member.mode == mode, (name, oct(member.mode), oct(mode))
        archive.extractall(destination, filter="data")


def smoke(home):
    socket = "oyster-" + secrets.token_hex(12)
    env = {
        "HOME": str(home),
        "PATH": str(home / "oyster/bin") + os.pathsep + os.environ["PATH"],
        "OYSTER_SOCKET": socket,
        "TERM": "xterm-256color",
        "LANG": "C.UTF-8",
    }

    def run(*args, check=True):
        return subprocess.run(args, cwd=home, env=env, timeout=15, check=check,
                              stdout=subprocess.PIPE, text=True,
                              stderr=None if check else subprocess.PIPE)

    try:
        help_text = run("oyster", "--help").stdout
        assert "oyster [-w NAME]" in help_text, help_text
        run("oyster", "check")
        run("oyster", "start")
        assert " bash " in run("oyster", "sessions").stdout
        run("oyster", "quit")
        assert "main" not in run("oyster", "list").stdout.splitlines()
    finally:
        run(home / LIB / "bin/oyster-mux", socket, "main", "quit", check=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        home = Path(directory).resolve()
        extract(home)
        smoke(home)
        print("PASS archive contents, modes, relative symlink, extracted CLI and workspace lifecycle")
