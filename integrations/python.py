def _oyster_install():
    import os
    import re
    import readline
    import subprocess
    import sys

    bridge = ["bash", os.path.join(os.path.dirname(__file__), "common")]

    class Prompt:
        previous = None
        directory = None

        def __str__(self):
            size = readline.get_current_history_length()
            if self.previous is not None and size > self.previous:
                line = readline.get_history_item(size)
                if line and os.getenv("PYTHON_HISTORY") != os.devnull:
                    subprocess.run(bridge + ["history", "python", self.directory],
                                   input=line, text=True)
            self.previous = size
            self.directory = os.getcwd()
            result = subprocess.run(bridge + ["prompt", "0", "0"],
                                    capture_output=True, text=True)
            if result.returncode:
                return ">>> "
            text = result.stdout.rstrip("\n")
            if basic:
                return re.sub(r"\033\[[0-9;:]*m", "\001\\g<0>\002", text)
            return text

    basic = os.getenv("PYTHON_BASIC_REPL") or sys.version_info < (3, 13)
    # Some PyREPL versions require a real string and keep separate history.
    sys.ps1 = Prompt() if basic else str(Prompt())


_oyster_install()
del _oyster_install
