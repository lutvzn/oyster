# Interactive adapters

Example launches from Bash on Linux. Use absolute paths and a private,
user-owned history directory. All adapters use Bash for the shared helper.

```bash
dir=/absolute/path/to/integrations
export OYSTER_BIN=/absolute/path/to/oyster OYSTER_TRANSIENT=1
install -d -m 700 ~/.local/state/oyster
export OYSTER_HISTORY="$HOME/.local/state/oyster/history"

bash --rcfile "$dir/bashrc" -i
OYSTER_ZDOTDIR="${ZDOTDIR:-$HOME}" ZDOTDIR="$dir" zsh -i
fish --init-command "source \"$dir/fish.fish\"" -i
PYTHON_BASIC_REPL=1 PYTHONSTARTUP="$dir/python.py" python3 -q
node "$dir/node.cjs"
```

Bash 5.1+ sources `~/.bashrc` and preserves existing prompt hooks. Keep
`promptvars` enabled. Zsh sources the original `.zshrc`. Fish loads its
normal configuration first. Set `OYSTER_TRANSIENT=0` to disable Oyster's
compact prompt after submission. Bash and Zsh redraw short single-line
entries; Fish uses native transient prompts where supported.

`$OYSTER_BIN prompt STATUS ELAPSED_MS BRANCH` should print prompt text with
raw ANSI colors. The branch is empty outside Git or on a detached HEAD.
Python and Node pass zero for status and elapsed time. Python's newer
PyREPL gets a static prompt without shared history unless launched in
basic mode as above.

Unset `OYSTER_HISTORY` to disable shared history. Each accepted entry is
appended as `profile<TAB>cwd<TAB>command` (mode 0600); tabs and line breaks
in fields become spaces. Leading whitespace skips sharing. Native history
remains separate. Bash and Zsh need a configured `HISTFILE`; Fish private
mode and disabled Node history skip sharing. Python and Fish record at
the next prompt, so a terminating command may be absent. The file is
plaintext: avoid entering secrets and clear it separately from native history.
