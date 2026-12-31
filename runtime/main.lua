local function module(name) return dofile(root.."/runtime/"..name..".lua") end
local function valid(s) return type(s)=="string" and #s<=64 and s:match("^[%w_][%w_-]*$") end
local home = assert(os.getenv("HOME"),"missing HOME")
local config = (os.getenv("XDG_CONFIG_HOME") or home.."/.config").."/oyster"
assert(config:sub(1,1)=="/","config directory must be absolute")
local state = (os.getenv("XDG_STATE_HOME") or home.."/.local/state").."/oyster"
local socket = os.getenv("OYSTER_SOCKET") or "oyster"
local session = os.getenv("OYSTER_WORKSPACE") or "main"
if arg[1]=="-w" then
  session=assert(arg[2],"workspace required")
  table.remove(arg,1)
  table.remove(arg,1)
end
assert(valid(socket) and socket~="default","use a separate Oyster socket")
local action = arg[1] or "attach"
if action=="--help" then
  print([[oyster [-w NAME] [attach | start | list | sessions | switch PROFILE | open [PROFILE]
  | right | down | float | console | palette | history | repl | reload | check
  | save [NAME] | restore [NAME] | rename [TAB NAME] | detach | quit]
Ctrl-G then 1..9 switches profiles, : opens commands, d detaches, q closes.]])
  return 0
end
local driver=module("native")(socket,session)
session=driver.session
assert(valid(session),"invalid workspace name")
local commands,bindings,hooks,bar
local api = {api_version=1,session=session,state=state,valid=valid,driver=driver,
  panes=driver.panes,focus=driver.focus,cwd=driver.cwd}
oyster = api
function api.bar(fn)
  assert(type(fn)=="function","invalid bar")
  bar=fn
end
function api.command(name,fn)
  assert(valid(name) and type(fn)=="function","invalid command")
  commands[name]=fn
end
function api.bind(key,fn)
  assert((key:match("^[%w_]$") or key:match("^[CM]%-%w$") or key=="Space")
    and type(fn)=="function","invalid binding")
  bindings[key]=fn
end
function api.on(event,fn)
  assert(type(fn)=="function","invalid hook")
  hooks[event]=hooks[event] or {}
  table.insert(hooks[event],fn)
end
function api.emit(event,name,id)
  for _,fn in ipairs(hooks[event] or {}) do fn({name=name,id=id,workspace=session}) end
end
function api.notify(text)
  driver.notify(tostring(text))
end
local function prompt(c,profile)
  local cwd=working_directory
  if cwd==home or cwd:sub(1,#home+1)==home.."/" then cwd="~"..cwd:sub(#home+1) end
  local value=c.prompt{profile=profile,cwd=cwd,status=tonumber(arg[2]) or 0,
    duration=tonumber(arg[3]) or 0,branch=arg[4] or "",workspace=session}
  if type(value)=="string" then return (value:gsub("%c","")) end
  assert(type(value)=="table","invalid prompt")
  local out={}
  for _,part in ipairs(value) do
    assert(type(part)=="table" and type(part.text)=="string","invalid prompt segment")
    local color=c.theme[part.style]
    local text=tostring(part.text):gsub("%c","")
    if color and not os.getenv("NO_COLOR") and os.getenv("TERM")~="dumb" then
      local r,g,b=color:match("#(..)(..)(..)")
      text=string.format("\27[38;2;%d;%d;%dm%s\27[0m",tonumber(r,16),tonumber(g,16),tonumber(b,16),text)
    end
    table.insert(out,text)
  end
  return table.concat(out)
end
local recovery=module("recovery")
local function candidate(read)
  commands,bindings,hooks,bar={},{},{},nil
  local bytes=read(config)
  local c=module("config")(api,config,recovery.files(bytes))
  local text=prompt(c,action=="prompt" and (os.getenv("OYSTER_PROFILE") or "bash") or "oyster")
  if action=="check" or action=="start" or action=="attach" or action=="reload" then
    for _,profile in ipairs(c.profiles) do prompt(c,profile.name) end
  end
  return c,bytes,text
end
local ok,c,bytes,text=pcall(candidate,recovery.current)
if not ok then
  if action=="check" or action=="reload" then error(c) end
  local err=c
  local restored
  restored,c,bytes,text=pcall(candidate,recovery.saved)
  if not restored then
    commands,bindings,hooks,bar={},{},{},nil
    c=module("config")(api,config,function() end)
    text=prompt(c,os.getenv("OYSTER_PROFILE") or "oyster")
  end
  io.stderr:write("oyster: "..tostring(err):gsub("%c"," "):sub(1,512).."; using "..(restored and "last good configuration" or "defaults").."\n")
  io.stderr:flush()
end
local function commit()
  if not ok then return end
  local saved,why=pcall(recovery.commit,config,bytes)
  if not saved then
    io.stderr:write("oyster: configuration active, recovery copy unchanged: "..tostring(why).."\n")
    io.stderr:flush()
  end
end
if action=="prompt" then
  io.write(text)
  io.flush()
  return 0
end
if action=="check" then print(text); return 0 end
assert(state:sub(1,1)=="/" and capture("test","-L",state)==1
  and capture("mkdir","-p","-m","700",state)==0,"invalid state directory")
assert(capture("chmod","700",state)==0,"cannot secure state directory")
api.launch_dir=working_directory
api.profiles=c.byname
api.max_panes=c.max_panes
module("session")(api,c)
driver.install(api,c,bindings,bar)
local function configure()
  api.emit("reload")
  driver.configure(api,c,bindings,bar)
  commit()
end
local function start()
  local notice
  if not driver.exists() then
    notice=c.autosave and driver.recover(api)
    if not driver.exists() then
      api.spawn(c.projects[api.launch_dir] or c.default,api.launch_dir,"session")
    end
    driver.set_dir(api.launch_dir)
  end
  configure()
  if notice then driver.notify(notice) end
end
if action=="start" or action=="attach" then
  start()
  if action=="attach" then return driver.attach() end
  return 0
end
if action=="list" then io.write(driver.list()); io.flush(); return 0 end
if action~="repl" and not commands[action] then
  assert(driver.exists(),"no workspace: "..session)
end
api.launch_dir=driver.get_dir() or api.launch_dir
commands.switch=api.switch
commands.open=function(name) api.open(name) end
for _,kind in ipairs({"right","down","float"}) do commands[kind]=function(name) api.open(name,kind) end end
commands.key=function(key) assert(bindings[key],"unknown binding")() end
commands.reload=configure
commands.sessions=function()
  for _,p in ipairs(api.panes()) do io.write(p.id," ",p.profile," ",p.cwd,"\n") end
end
commands.detach=driver.detach
commands.quit=driver.quit
commands.rename=function(...) driver.rename(table.concat({...}," ")) end
commands.save=function(name) driver.save(api,name or session) end
commands.restore=function(name) driver.restore(api,name or session) end
local function run(line)
  local parts={}
  for word in line:gmatch("%S+") do parts[#parts+1]=word end
  local fn=assert(commands[parts[1]],"unknown command: "..line)
  if parts[1]=="quit" then
    io.write("Close workspace? [y/N] "); io.flush()
    if io.read()~="y" then return end
  end
  fn(table.unpack(parts,2))
end
local function choose(rows,history)
  io.write("Search › "); io.flush()
  local query=io.read()
  if not query then return end
  local choices={}
  for row in search(rows,query):gmatch("[^\n]+") do
    choices[#choices+1]=row
    print(#choices,row:gsub("%c"," "):sub(1,200))
  end
  if #choices==0 then return end
  io.write("Number [1] › "); io.flush()
  local n=io.read()
  local selected=choices[n=="" and 1 or tonumber(n)]
  if not selected then return end
  if history then
    local text=selected:match("^[^\t]+\t[^\t]+\t(.+)$")
    assert(text and not text:find("%c"),"unsafe history entry")
    driver.send(text)
  else run(selected) end
end
commands.history=function()
  assert(c.history,"shared history is disabled")
  assert(capture("test","-L",state.."/history")==1 and capture("test","-f",state.."/history")==0,
         "no regular history file")
  local rc,rows=capture("tail","-n","2000",state.."/history")
  assert(rc==0,"no history yet")
  local reversed={}
  for row in rows:gmatch("[^\n]+") do reversed[#reversed+1]=row end
  local lines={}
  for i=#reversed,1,-1 do lines[#lines+1]=reversed[i] end
  choose(table.concat(lines,"\n"),true)
end
commands.palette=function()
  local names={}
  for k in pairs(commands) do if k~="key" and k~="switch" then names[#names+1]=k end end
  for _,p in ipairs(c.profiles) do names[#names+1]="switch "..p.name end
  table.sort(names)
  choose(table.concat(names,"\n"),false)
end
commands.console=function()
  io.write(prompt(c,"oyster")); io.flush()
  local line=io.read()
  if line and line~="" then run(line) end
end
commands.repl=function()
  while true do
    io.write("o++ › "); io.flush()
    local line=io.read()
    if not line or line==".exit" then break end
    local fn=load("return "..line,"=repl","t") or load(line,"=repl","t")
    if fn then
      local r=table.pack(pcall(fn))
      if r.n>1 then print(table.unpack(r,2,r.n)) end
    else print("syntax error") end
  end
end
assert(commands[action],"unknown command: "..action)(table.unpack(arg,2))
io.flush()
return 0
