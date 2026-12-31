# Oyster — implementation plan

**Status:** The Linux build uses Oyster's native multiplexer. See [README.md](README.md) for current controls and migration, and [phases 9–15](#native-multiplexer-roadmap) for implementation and validation. The initial design and milestone numbers below are historical.

Oyster is an interactive shell written in [Blood](https://blood-lang.org). It gives Bash, Python, Node.js and other interactive programs a shared, Lua-themed interface. Each program keeps its own live session. The first release targets Linux and displays one session at a time.

## First five minutes

1. Run `oyster`. Bash opens immediately. A slim bottom bar shows `1 bash   2 python   3 node`, with the active name underlined in teal.
2. Run `cd /tmp`, then press `Ctrl-G 2`. Oyster starts `python3 -q`. Enter `answer = 42`.
3. Press `Ctrl-G 3`, run `const n = 7` in Node, then press `Ctrl-G 2`. Evaluating `answer` still returns `42`. Back in Bash, `pwd` still prints `/tmp`.
4. Press `Ctrl-G :` to open the Lua-rendered Oyster prompt in the bottom row: `oyster · bash › `. Type `switch python` or `reload`. Escape cancels.

`Ctrl-G` is a configurable prefix. Press it twice to send a literal `Ctrl-G`. Never interpret pasted text as shortcuts. Outside Oyster controls, the active program owns input, completion, multiline editing, history, interrupts and job control.

## Session model

- A **profile** defines a name and argument vector. Start the default profile eagerly and the rest on first selection. Launch directly, without interpolating a shell command.
- A **session** owns one child, a pseudo-terminal (PTY) and a virtual screen. Start with one session per profile, but use independent session IDs so multiple Bash panes can come later.
- New children inherit Oyster's launch directory and environment. A child's `cd`, exports and variables stay local. Switching changes focus only. Keep draining inactive PTYs into bounded screens so a noisy process cannot block or overwrite the active view.
- On child exit, drain remaining output, reap it and focus the last live session. Exit Oyster when the last child exits. Selecting a stopped profile starts it fresh. A missing executable leaves the current session usable; if startup fails, offer the profile picker.
- `sessions`, `switch NAME`, `reload` and `quit` are the initial Oyster commands. Confirm `quit` when it would close live sessions. No Oyster scripting language or pipeline parser is needed.

## Lua configuration and prompt

Load `$XDG_CONFIG_HOME/oyster/init.lua` (default `~/.config/oyster/init.lua`) using [o++](../oplusplus/), the local Lua implementation in Blood. Ship a working default theme. Proposed user API:

```lua
return {
  default = "bash",
  prefix = "Ctrl-G",
  profiles = {
    { name = "bash",   argv = { "bash", "-i" } },
    { name = "python", argv = { "python3", "-q" } },
    { name = "node",   argv = { "node" } },
  },
  theme = { accent = "#53c5ae", muted = "#8895a7", error = "#ef8079" },
  prompt = function(ctx)
    return {
      { text = "oyster", style = "accent" },
      { text = " · " .. ctx.profile .. " › ", style = "muted" },
    }
  end,
}
```

Blood supplies the active profile, session ID and available columns. Lua returns styled text segments; Blood handles escaping, cell widths, truncation and color fallback. Keep the active underline in monochrome mode. Cache the result until context or configuration changes.

**Prompt ownership:** the shared bar and Oyster command prompt work with every profile. Bash's `PS1`, Python's `>>>` and Node's `>` remain native by default. Add an opt-in Bash hook first for users who want the same Lua theme at the input line. Pass directory and exit status through a dedicated channel, escape prompt metacharacters and preserve existing startup hooks. Evaluate Python and Node adapters separately; never guess prompt boundaries from terminal output.

Embed `~/Projects/oplusplus/lua` (package `opp`) using `opp.Vm.new`, `eval` and `call` with `Native.Off`. Keep callbacks rooted in the VM. Follow `../oplusplus/lua/api_tests.blood`. Treat user Lua as trusted code; never auto-load project scripts. On reload, validate a fresh VM and configuration before swapping. Keep live processes unchanged. Report errors in the bar, retain the last good configuration and provide a built-in prompt if Lua fails.

## Build order and release checks

Start with Blood `0.0.25`, matching the local o++ workspace. Pin compatible dependency revisions after the first build. Use Blood's [pty](https://github.com/anomalyco/blood/tree/v0.0.25/pkg/pty), [vt](https://github.com/anomalyco/blood/tree/v0.0.25/pkg/vt) and [terminal](https://github.com/anomalyco/blood/tree/v0.0.25/pkg/terminal) packages.

| Milestone | Work | Done when |
| --- | --- | --- |
| 0. Verify integration | Build a Blood executable with `pty` FFI enabled and `opp` embedded. Evaluate a Lua prompt and spawn Bash. | An automated smoke test reads the prompt result, exchanges bytes with Bash and reaps it. |
| 1. Single session | Save host terminal state, enter raw mode, relay input and output, propagate resize, handle partial writes and restore the host on exit or error. | Test Ctrl-C, Ctrl-D, `sleep` with Ctrl-Z and `fg`, pasted Unicode, resize, and terminal recovery after a failed spawn. |
| 2. Persistent switching | Feed each PTY into its own `vt` screen. Use `terminal` to render the focused screen and bar. Encode input for that screen's current modes and send terminal replies to the originating PTY. Reserve one row when sizing children. | Automate the three-profile walkthrough. Switch away from a full-screen editor and back, resize while away, and verify background output stays isolated. |
| 3. Theme and controls | Add the Lua API, command prompt, configurable prefix, reload and default palette. | Test invalid config, callback errors, narrow windows, monochrome output, literal prefix and pasted shortcuts. Reload preserves Python variables. |
| 4. First release | Exercise real profiles under a test PTY, document setup and ship example Lua. Prototype the optional Bash prompt hook separately. | `blood check` and `blood test` pass. Repeated switching and child exits leave no orphaned children or broken terminal modes. |

## Native multiplexer roadmap

The transition ran both drivers through the Phase 8 tests before retiring the tmux driver. `runtime/native.lua` implements the driver interface. `mux/` owns sessions, layouts, input and rendering in Blood; `mux/host.c` supplies Linux PTYs, polling, sockets and terminal mode handling.

| Phase | Goal | Completion check |
| --- | --- | --- |
| 9 | Separate backend operations from the CLI and Lua API. Move tmux-specific commands and identifiers behind that interface. | Run the existing suite against tmux through the new interface. |
| 10 | Manage PTYs and child processes directly in Blood. Start with single-pane passthrough. | Verify resize, signals, job control, failed launches, child cleanup and terminal restoration. |
| 11 | Evaluate Blood’s `vt` and `libghostty-vt` for compatibility, integration effort, licensing and footprint. Use the selected emulator for bounded per-pane screens and scrollback. Render changed cells incrementally. | Exercise Neovim, htop and REPLs. Check alternate screens, Unicode widths, terminal replies, keyboard modes, bracketed paste, mouse and clipboard handling. |
| 12 | Add native tabs, splits, floating panes, focus routing and layout save/restore. Keep session lifetime independent of pane visibility. | Resize and restore layouts while background output continues. Verify input reaches only the focused pane. |
| 13 | Move PTYs and screen state into a persistent Blood daemon. Authenticate local clients and isolate named workspaces. | Disconnect all clients, reattach and verify live processes and screens. Test concurrent clients, unauthorized connections and clean shutdown. |
| 14 | Expose pane state, layout controls and events to o++ Lua. Support custom bars, prompts, themes and keybindings. | Build a Pearl that changes a layout and displays the focused pane. Verify reload and error recovery preserve live sessions. |
| 15 | Compare both backends using the Phase 8 suite and interactive application tests. Measure memory, latency, file descriptors and installation size under identical workloads. | Require feature parity and review regressions before switching defaults. Document how to finish existing tmux sessions safely before removing the tmux backend. |

### Phase 15 results

Both [libghostty-vt](https://github.com/ghostty-org/ghostty/blob/main/include/ghostty/vt.h) and [Blood VT](https://github.com/anomalyco/blood/tree/v0.0.25/pkg/vt) are MIT-licensed and support screen state, escape parsing and scrollback. Blood VT provides dirty rows, grapheme access and replies directly in our pinned toolchain. It avoids a second library build and C bindings for each terminal operation. Only the Blood implementation was built and measured.

Linux x86-64 local comparison (separate temporary homes, same applications). Both passed Bash, Python, Node, Zsh, Fish, Neovim and htop switching tests. The former driver and binary were retained in an ignored local baseline archive for comparison.

| Measurement | tmux 3.8a | Native |
| --- | ---: | ---: |
| CLI plus multiplexer executable bytes | 4,846,592 | 4,486,304 |
| Median `switch` wall time, 24 warm Python/Bash switches | 17.58 ms | 8.03 ms |
| Peak sampled daemon RSS, 12 cycles of 25,000 lines | 5,588 KiB | 10,136 KiB |
| Idle daemon descriptors | 7 | 6 |

Native retained more memory after scrollback filled. It stabilized after warmup with one shell remaining. Results are local observations from the initial cutover. Follow-up parity checks cover highlighted multiline selections, the workspace/tab/pane tree and the local status clock. Layout snapshots use a new format. See [migration instructions](README.md#migrating-from-the-tmux-build).
