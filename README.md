# Oyster

An interactive shell for keeping Bash, Python, Node and other programs running side by side. Oyster embeds o++ for Lua configuration, commands and prompts. Its native Blood multiplexer (`oyster-mux`) runs one daemon per workspace, with Blood VT screens and a Linux C host for PTYs, polling, terminal modes and Unix sockets. No tmux installation is required.

## Run locally

From an ordinary terminal in this checkout:

```sh
./bin/oyster check
./bin/oyster
```

Type `Ctrl-G` then `2`, set `answer = 42`, switch to Node with `Ctrl-G 3`, and return with `Ctrl-G 2`. Try `answer`. `Ctrl-G d` detaches; running Oyster again reconnects. `Ctrl-G q` asks before destroying the workspace. `exit` or EOF exits the current program. Closing the terminal leaves programs running.

### Build

Use Linux, Blood 0.0.28, Clang, Git, Bash 5.1+ and GNU coreutils. Install the shells/interpreters you want to use. Tests require Python 3.11+ and Node; Neovim, htop, Fish and Zsh are exercised when present.

Run `make build`, or `make build BLOOD=/path/to/blood` for another Blood binary. Blood fetches two dependencies, pinned by commit and content hash in `package.lock`: the o++ interpreter from its [GitHub release tag](https://github.com/oplusplus/oplusplus/releases), and the `vt` terminal emulator from Blood's own release. Later builds work offline. `caps` in `src/package.blood` lists the host access granted to o++.

To upgrade o++, change its `tag` in `src/package.blood`, run `blood pkg lock`, and refresh `licenses/` if its license files changed. Also run `blood pkg lock` after editing `caps`. To try unreleased o++ code, temporarily replace `tag: "..."` with `branch: "..."` or `rev: "FULL_SHA"`.

`make container` uses the local `localhost/opp-release` Clang image and the installed Blood toolchain. `make check`, `make test` or `make container-test` run development checks. `make integration` exercises a built binary under temporary homes and private sockets. `make stage DESTDIR=/some/empty/directory PREFIX=/usr` stages a local installation with runtime files and a symlink. Keep both executables in `bin` with `runtime` and `integrations` alongside that directory.

`make bundle` creates a local tar archive for the build host's OS and CPU. It excludes external interpreters. The multiplexer currently requires Linux (`/proc`, `SO_PEERCRED`, `accept4`).

### Migrating from the tmux build

Old sessions stay on their original server. Before replacing an older installation, run `tmux -L "${OYSTER_SOCKET:-oyster}" list-sessions`, then `tmux -L "${OYSTER_SOCKET:-oyster}" attach -t main` for each workspace (substitute its name). Use the same tmux version as before. Save work and exit each shell when ready. Do not kill the server if jobs are still running. The native daemon cannot adopt those processes or read tmux layout snapshots. Back up `$XDG_STATE_HOME/oyster/layout-*` (default `~/.local/state/oyster/`) before reusing snapshot names. Recreate the layout and save it with `Ctrl-G s`.

## Controls

Press the prefix (`Ctrl-G` by default), release, then:

| Key | Action |
| --- | --- |
| `1` through `6` | Bash, Python, Node, o++ REPL, Zsh, Fish. First use starts the profile. |
| `Ctrl-G` | Send a literal prefix |
| `:` / `Space` / `h` | Oyster command prompt / fuzzy command palette / shared history |
| `c` / `p` / `n` / `w` | New tab / previous / next / workspace tree |
| `%` / `"` / `f` | Split right / split below / floating shell |
| Arrows / Alt-arrows / `z` | Focus / resize / zoom pane |
| `[` / `]` | Enter copy mode / paste the workspace buffer |
| `,` | Name the current tab. Submit an empty name to clear it. |
| `s` / `r` | Save current layout / reload configuration |
| `x` / `d` / `q` | Close pane with confirmation / detach client / close workspace with confirmation |

In copy mode, move with arrows or `h j k l`. Page with Page Up/Down or `Ctrl-B`/`Ctrl-F`, jump to the top or bottom with `g`/`G`, and search with `/` then Enter. Search covers the visible screen and scrollback, is case-sensitive, and starts with the nearest match above the cursor; `n` moves to older matches and `N` to newer ones. Start a highlighted selection with Space or `v` (`V` for whole lines). Move to the other end, then press Enter or `y` to copy. Without a selection this copies the cursor line. `q` or Esc cancels.

Copying also sets the system clipboard of the client that copied, using OSC 52. Your terminal must allow it. Selections over 96,000 bytes stay in the workspace buffer, and Oyster says so.

Click a pane to focus it and use the wheel to scroll it; typing returns to the live screen. Programs that request the mouse receive it, and other full-screen programs get arrow keys from the wheel. To select text with the terminal itself, hold Shift while dragging (Option in some macOS terminals), or set `mouse=false`. OSC 8 links are passed through; many terminals open them with Ctrl-click, some also needing Shift while the mouse is on.

`Ctrl-G w` lists workspaces, tabs and panes for this socket. Browse with arrows or `j`/`k`; Enter selects a pane, Esc cancels. Switching workspaces moves only the requesting client. The status bar lists tabs by name, or by the program in their first pane. `!` marks a tab whose hidden pane rang the bell, until you view it; try `make; printf '\a'`. The bell also reaches your terminal. The right side shows the focused profile and local 24-hour time, including while idle.

Palette and history accept a subsequence then a result number. History inserts text into the focused pane without pressing Enter. Use only at an empty shell prompt. The command popup accepts whitespace-separated names, e.g. `right python`, `switch node`, `save coding`, `restore coding`, `rename api server`. Ctrl-D cancels input.

## Workspaces

```sh
./bin/oyster -w dev start            # detached
./bin/oyster -w dev right python
./bin/oyster -w dev sessions
./bin/oyster -w dev save example
./bin/oyster -w dev                  # attach from one or more terminals
./bin/oyster list
./bin/oyster -w dev quit             # immediate; terminates programs
./bin/oyster -w dev start
./bin/oyster -w dev restore example
```

Clients share focus and the most recently reported terminal size. Live sessions keep process state across detach. Saved layouts recreate tabs, splits, ratios, focus, profiles and directories; shell variables, scrollback and jobs require a live daemon.

The layout is also saved automatically when panes open or tabs are renamed, and otherwise within a minute of a change. After a crash or reboot, the next launch restores it with fresh programs. Closing a workspace yourself, or exiting its last program, discards the automatic layout. If recovery fails, Oyster opens the default program and keeps the layout for `restore NAME.last`. Set `autosave=false` to turn this off.

Restore adds tabs and can leave partial results if an executable fails. Limit: 128 panes, 512 KiB per snapshot. Defaults: 64 panes, 10,000 scrollback lines per new pane. Closing the last pane stops its daemon. Socket directories under `/tmp/oyster-UID/` are private; both peers check the connecting UID. Programs can use the workspace copy buffer through Oyster controls. Only your own copies reach the system clipboard. Child OSC 52 requests are discarded to protect the system clipboard.

## Configuration and Pearls

See [init.lua](examples/init.lua) and [dev.lua](examples/pearls/dev.lua). Load order is `$XDG_CONFIG_HOME/oyster/init.lua`, then regular `.lua` files in `pearls/` in filename order (default `~/.config/oyster`). The returned table overrides defaults; `theme` merges, `profiles` replaces. Project mappings use exact absolute paths. `sync` starts newly opened profiles in the focused directory; existing processes retain their own directories. Splits always inherit the current directory. Set `venv=true` to use `.venv/bin/python` in the starting directory for trusted projects. SSH and container entries use the local `ssh` and `podman` clients with your own host and container names.

The Mother of Pearl theme uses UTF-8 and RGB colors. `NO_COLOR` disables prompt colors. Prompt callbacks receive `profile`, `cwd`, `branch`, `status`, `duration` (ms) and `workspace`. Return text or an array of `{text=...,style=...}`. Status callbacks receive `workspace` and return the left label. The bar underlines the current tab. [Adapter notes](integrations/README.md) cover startup files, transient prompts, and history limits. Set `integrations=false` to use native programs unmodified.

### Lua API

`oyster.api_version` is `1`. These functions and callback arguments form the public API. Other globals and fields are implementation details.

| API | Behavior |
| --- | --- |
| `oyster.command(name, fn)` | Register a command receiving individual string arguments. Built-ins take precedence. |
| `oyster.bind(key, fn)` | Register a key after the prefix. |
| `oyster.on(event, fn)` | Listen to `open`, `session_switch` or `reload`. Profile events include `name`, `id` and `workspace`. |
| `oyster.open(profile, kind)` | Start another instance; kind defaults to `window`, or `right`, `down`, `float`. |
| `oyster.switch(profile)` | Focus the first matching pane, starting it if absent. |
| `oyster.panes()` / `oyster.focus(id)` | List `id`, `profile`, `cwd`, `focused`, `kind`, `parent` and `ratio` per pane / select a live pane. |
| `oyster.bar(fn)` | Return a label from `{workspace, panes}` on configuration and focus changes. [Example Pearl](examples/pearls/panes.lua) adds a split and pane cycling. |
| `oyster.cwd()` / `oyster.notify(text)` | Query the focused directory / display a message. |
| `profile.adapter(argv, cwd)` | Return an argument vector for a custom runtime. |

Each command and prompt evaluates trusted Lua in a fresh o++ VM. Register callbacks at load time; use session operations inside callbacks. `oyster repl` keeps one VM alive until `.exit` or EOF. Reload applies bindings and styling without restarting running children. Workspace key tables are shared across the server.

### Configuration recovery

`oyster check` validates the current files, including a prompt call for every profile. Successful startup, attachment and reload atomically save `init.lua` and regular Pearl sources together in `.last-good` beside `init.lua` (mode 0600, 1 MiB total). Keep this directory user-owned and non-writable by others. Treat the snapshot as private executable source and exclude it from synced dotfiles. It doesn't capture external files read by Lua or undo a script's side effects.

Invalid edits cause `check` and `reload` to fail. Other commands and prompts warn and recover the saved configuration, even after a restart. If the snapshot is absent, unsafe or invalid, Oyster uses built-in defaults. Fix the files and reload to replace the snapshot. Deleting `init.lua` and the plugins is a valid reset to defaults.

### Local validation

`make validate` uses the current binaries for PTY, workspace, recovery, history privacy, application, resource and package tests on Linux. The bundle stays local. `python3 tests/platform_smoke.py /absolute/path/to/bin/oyster` checks a separate installation with Bash and Python. To instrument the multiplexer, build `blood build mux.main --asan --opt 1 -o bin/oyster-mux` in a separate checkout and run `make integration`.

Optional: `python3 tests/render_compare.py` compares ncurses and ANSI output directly and through Oyster, including styles, cursor state, resizing and overlays. It uses `tmux` on PATH or `references/tmux` as the outer terminal for both runs.

### Trust and privacy

Configuration, plugins and the REPL can execute programs as you. Only use trusted files and projects; local virtual environments run project code. No automatic project Lua loading. Keep the installation and XDG directories private. `history=true` enables an additional plaintext command log at `$XDG_STATE_HOME/oyster/history` (default `~/.local/state/oyster/history`). Search reads the last 2,000 lines. Delete the file to clear it; native histories are separate. Avoid entering secrets. Settings passed through the environment, including history and transient mode, apply to newly launched processes. Use a unique `OYSTER_SOCKET` for isolated testing.

## License

[MIT](LICENSE). The licenses of O++, Blood and fpfmt are in [`licenses/`](licenses).
