return function(api, c)
  local driver, session = api.driver, api.session
  local function available(name)
    if name:find("/",1,true) then return capture("test","-x",name)==0 end
    return capture("sh","-c",'command -v "$1"',"oyster",name)==0
  end

  local function launch(name,cwd)
    local p = assert(c.byname[name],"unknown profile: "..tostring(name))
    local argv = {table.unpack(p.argv)}
    local env = {"env","OYSTER_BIN="..executable,"OYSTER_HISTORY="..(c.history and api.state.."/history" or ""),
      "OYSTER_TRANSIENT="..(c.transient and "1" or "0"),"OYSTER_PROFILE="..name,
      "OYSTER_WORKSPACE="..session}
    local function set(k,v) env[#env+1] = k.."="..v end
    local path = root.."/integrations/"
    if c.integrations then
      if argv[1]=="bash" and argv[2]=="-i" and
          capture("bash","--norc","-c","(( BASH_VERSINFO[0]*100+BASH_VERSINFO[1]>=501 ))")==0 then
        table.insert(argv,2,path.."bashrc")
        table.insert(argv,2,"--rcfile")
      elseif argv[1]=="zsh" then
        set("OYSTER_ZDOTDIR",os.getenv("ZDOTDIR") or os.getenv("HOME"))
        set("ZDOTDIR",path)
      elseif argv[1]=="fish" then
        set("OYSTER_FISH",path.."fish.fish")
        table.insert(argv,"--init-command")
        table.insert(argv,'source "$OYSTER_FISH"')
      elseif argv[1]=="python3" then
        set("PYTHONSTARTUP",path.."python.py")
        set("PYTHON_BASIC_REPL","1")
      elseif argv[1]=="node" and #argv==1 then
        argv[2]=path.."node.cjs"
      end
    end
    if c.venv and argv[1]=="python3" and available(cwd.."/.venv/bin/python") then
      argv[1]=cwd.."/.venv/bin/python"
      set("VIRTUAL_ENV",cwd.."/.venv")
      set("PATH",cwd.."/.venv/bin:"..os.getenv("PATH"))
    end
    if p.adapter then argv = p.adapter(argv,cwd) end
    assert(type(argv)=="table" and type(argv[1])=="string" and
      not argv[1]:match("^%-") and not argv[1]:find("=",1,true),"invalid executable")
    assert(available(argv[1]),"executable not found: "..argv[1])
    for _,a in ipairs(argv) do env[#env+1]=a end
    return env
  end

  function api.spawn(name,cwd,kind,target)
    if kind~="session" and kind~="float" then
      assert(#api.panes()<c.max_panes,"workspace pane limit reached")
    end
    local id=driver.spawn(kind,name,cwd,target,launch(name,cwd))
    if kind=="float" then return end
    assert(id,"no pane created")
    api.emit("open",name,id)
    return id
  end

  function api.open(name,kind)
    local cwd = (c.sync or kind) and api.cwd() or api.launch_dir
    return api.spawn(name or c.projects[cwd] or c.default,cwd,kind or "window")
  end
  function api.switch(name)
    assert(c.byname[name],"unknown profile: "..tostring(name))
    local id
    for _,pane in ipairs(api.panes()) do
      if pane.profile==name then id=pane.id; break end
    end
    if id then api.focus(id) else id=api.open(name) end
    api.emit("session_switch",name,id)
  end
end
