-- Copy to ~/.config/oyster/init.lua. All fields are optional.
return {
  default = "bash",
  prefix = "Ctrl-G",
  integrations = true,
  history = false, -- opt in to sharing plaintext commands
  venv = false,    -- enable only for trusted projects
  sync = true,     -- new profiles inherit the focused pane directory
  transient = true,
  scrollback = 10000,
  mouse = true,    -- click to focus, wheel to scroll
  autosave = true, -- restore the layout after a crash or reboot
  theme = { accent = "#53c5ae", muted = "#939bb4", bg = "#191b27",
            fg = "#e1def5", error = "#f08090" },
  profiles = {
    {name="bash", argv={"bash","-i"}},
    {name="python", argv={"python3","-q"}},
    {name="node", argv={"node"}},
    {name="lua", argv={executable,"repl"}},
    {name="zsh", argv={"zsh","-i"}},
    {name="fish", argv={"fish","-i"}},
    {name="ssh", argv={"ssh","devbox"}},
    {name="container", argv={"podman","exec","-it","dev","sh"}},
    {name="shell", argv={"sh"}, adapter=function(argv, cwd)
      if cwd == os.getenv("HOME") then return {"bash","-i"} end
      return argv
    end},
  },
  projects = { [os.getenv("HOME").."/Projects/web"] = "node" },
  status = function(ctx) return " ◉ "..ctx.workspace.." " end,
  prompt = function(ctx)
    local branch = ctx.branch ~= "" and (" · "..ctx.branch) or ""
    return {
      {text=ctx.profile.." ", style="accent"},
      {text=ctx.cwd..branch, style="muted"},
      {text=ctx.status == 0 and " › " or " ✗ ", style=ctx.status == 0 and "fg" or "error"}
    }
  end
}
