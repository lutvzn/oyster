local function clean(s)
  return tostring(s):gsub("%c", "")
end

local defaults = {
  prefix = "C-g", default = "bash", sync = false, transient = false,
  mouse = true, autosave = true,
  integrations = true, history = false, venv = false, scrollback = 10000, max_panes = 64,
  profiles = {
    {name="bash", argv={"bash","-i"}},
    {name="python", argv={"python3","-q"}},
    {name="node", argv={"node"}},
    {name="lua", argv={executable,"repl"}},
    {name="zsh", argv={"zsh","-i"}},
    {name="fish", argv={"fish","-i"}},
  },
  projects = {},
  theme = {accent="#53c5ae", muted="#939bb4", bg="#191b27", fg="#e1def5", error="#f08090"},
  status = function(ctx)
    return " oyster · " .. ctx.workspace .. " "
  end,
  prompt = function(ctx)
    if ctx.profile == "oyster" then return "oyster › " end
    if ctx.profile == "python" then return {{text=">>> ",style="accent"}} end
    if ctx.profile == "node" then return {{text="> ",style="accent"}} end
    local branch = ctx.branch ~= "" and ("  "..ctx.branch) or ""
    local time = ctx.duration >= 1000 and ("  "..ctx.duration.."ms") or ""
    return {
      {text=ctx.cwd, style="accent"}, {text=branch..time, style="muted"},
      {text=ctx.status == 0 and " $ " or (" ["..ctx.status.."] $ "), style=ctx.status == 0 and "fg" or "error"}
    }
  end
}

return function(api, dir, files)
  local c = defaults
  local env=setmetatable({oyster=api},{__index=_G})
  env._G=env
  local function apply(t)
    for k,v in pairs(t or {}) do
      if k == "theme" then
        for key,color in pairs(v) do c.theme[key] = color end
      else c[k] = v end
    end
  end
  for name,source in files do
    local chunk=assert(load(source,"@"..dir.."/"..name,"t",env))
    if name=="init.lua" then apply(chunk()) else chunk() end
  end
  c.prefix = c.prefix:gsub("^Ctrl%-","C-"):lower():gsub("^c%-","C-")
  assert(c.prefix:match("^C%-%a$"), "prefix must be Ctrl-letter")
  for _,color in pairs(c.theme) do assert(color:match("^#%x%x%x%x%x%x$"),"expected #rrggbb") end
  assert(math.type(c.scrollback)=="integer" and c.scrollback>=0 and c.scrollback<=1000000,"invalid scrollback")
  assert(math.type(c.max_panes)=="integer" and c.max_panes>=1 and c.max_panes<=128,"invalid pane limit")
  for _,k in ipairs({"mouse","autosave","integrations","history","sync","transient","venv"}) do
    assert(type(c[k])=="boolean",k.." must be boolean")
  end
  c.byname = {}
  for i,p in ipairs(c.profiles) do
    assert(api.valid(p.name) and not c.byname[p.name], "invalid or duplicate profile")
    assert(type(p.argv)=="table" and #p.argv>0, "missing argv")
    assert(not p.adapter or type(p.adapter)=="function","invalid profile adapter")
    for _,v in ipairs(p.argv) do assert(type(v)=="string" and not v:find("%z"),"bad argument") end
    c.byname[p.name] = p
  end
  assert(c.byname[c.default], "missing default profile")
  assert(type(c.prompt)=="function" and type(c.status)=="function","expected prompt and status functions")
  for _,name in pairs(c.projects) do assert(c.byname[name],"unknown project profile") end
  c.label = clean(c.status{workspace=api.session})
  return c
end
