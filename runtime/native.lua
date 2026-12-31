local helper = root.."/bin/oyster-mux"
local max_bytes = 512 * 1024

local function path(api,name)
  assert(type(name)=="string" and #name<=70 and name:match("^[%w_%-][%w_.%-]*$"),
    "invalid workspace name")
  return api.state.."/layout-"..name
end

local function parse(data)
  assert(data and #data<=max_bytes and data:sub(-1)=="\n","invalid pane list")
  local panes,ids,focus={},{},nil
  for line in data:gmatch("([^\n]*)\n") do
    -- Layouts saved before tabs had names end after the ratio.
    local id,profile,cwd,active,kind,parent,ratio,title=(line.."\t"):match(
      "^(%d+)\t([%w_%-]+)\t(/[^%c]*)\t([01])\t(%a+)\t(%d*)\t(%d%d)\t([^%c]*)\t?$")
    ratio=tonumber(ratio)
    assert(id and #id<=20 and not ids[id] and #profile<=64 and #cwd<=4096
      and #parent<=20 and ratio>=10 and ratio<=90 and #panes<128
      and (kind=="window" or kind=="right" or kind=="down" or kind=="float"),
      "invalid pane record")
    assert(#title<=64,"invalid tab name")
    local pane={id=id,profile=profile,cwd=cwd,focused=active=="1",
      kind=kind,parent=parent,ratio=ratio,title=title}
    ids[id]=pane
    panes[#panes+1]=pane
    if pane.focused then
      assert(not focus,"multiple focused panes")
      focus=id
    end
  end
  assert(focus,"missing focused pane")
  return panes,ids,focus
end

-- Replay parents first, even if the daemon lists panes in display order.
local function layout(data)
  local panes,ids,focus=parse(data)
  local ordered,visiting={},{}
  local function visit(p)
    assert(visiting[p.id]~="pending","cyclic pane layout")
    if visiting[p.id] then return end
    visiting[p.id]="pending"
    if p.kind=="right" or p.kind=="down" then
      visit(assert(ids[p.parent],"missing split parent"))
    else
      assert(p.parent=="" or p.parent=="0" or (p.kind=="float" and ids[p.parent]),
        "invalid pane parent")
      if p.kind=="float" and ids[p.parent] then visit(ids[p.parent]) end
    end
    ordered[#ordered+1]=p
    visiting[p.id]="done"
  end
  for _,p in ipairs(panes) do visit(p) end
  return ordered,focus
end

local function sgr(channel,color)
  local r,g,b=color:match("^#(..)(..)(..)$")
  return string.format("%d;2;%d;%d;%d",channel,tonumber(r,16),tonumber(g,16),tonumber(b,16))
end

return function(socket,session)
  if session=="@focused" then session=os.getenv("OYSTER_WORKSPACE") or "main" end
  local driver={session=session}
  local config
  local function request(op,...) return capture(helper,socket,session,op,...) end
  local function mux(op,...)
    local status,out,err=request(op,...)
    assert(status==0,err~="" and err or "oyster-mux failed: "..op)
    return out
  end

  function driver.exists() return request("exists")==0 end
  function driver.list() return mux("list") end
  function driver.attach() return interactive(helper,socket,session,"attach") end
  function driver.detach() mux("detach") end
  function driver.quit() mux("quit") end
  function driver.rename(name,id) mux("rename",name,table.unpack{id}) end
  function driver.notify(text) mux("notify",text) end
  function driver.send(text) mux("send",text) end
  function driver.set_dir() end
  function driver.get_dir()
    local status,dir=request("dir")
    if status==0 and dir~="" then return dir end
  end
  function driver.panes() return (parse(mux("panes"))) end
  function driver.cwd()
    local _,ids,focus=parse(mux("panes"))
    return ids[focus].cwd
  end
  function driver.focus(id)
    assert(type(id)=="string" and id:match("^%d+$"),"invalid pane id")
    mux("focus",id)
  end

  function driver.spawn(kind,name,cwd,target,argv)
    local ratio=50
    -- api.spawn passes this driver's restore target through unchanged.
    local restore=type(target)=="table" and target
    if restore then target,ratio=restore.id,restore.ratio end
    if kind=="split" then kind="right" end
    local id=mux("spawn",kind,name,cwd,target or "",tostring(ratio),
      tostring(config.scrollback),tostring(config.max_panes),table.unpack(argv))
    assert(id:match("^%d+$"),"no pane created")
    if restore then restore.created=id end
    if kind~="float" then return id end
  end

  local function label(api,c,bar)
    if not bar then return c.label end
    local text=bar{workspace=api.session,panes=api.panes()}
    assert(type(text)=="string","invalid bar text")
    return (text:gsub("%c",""))
  end
  function driver.install(api,c,bindings,bar)
    config=c
    -- Query peers from a separate CLI process so two workspace daemons can
    -- open their choosers concurrently without waiting on each other.
    api.command("choices",function()
      local names={session}
      local others={}
      for name in driver.list():gmatch("[^\n]+") do
        if name~=session then others[#others+1]=name end
      end
      table.sort(others)
      for _,name in ipairs(others) do names[#names+1]=name end
      local rows={}
      for _,name in ipairs(names) do
        local rc,data=capture(helper,socket,name,"panes")
        if rc==0 then
          local ok,panes=pcall(parse,data)
          if ok then
            local tabs,order={},{}
            for _,p in ipairs(panes) do
              local tab=tabs[p.parent]
              if not tab then
                tab={id=p.id}
                order[#order+1]=tab
              end
              tabs[p.id]=tab
              tab[#tab+1]=table.concat({name,p.id,tab.id,p.profile,p.kind,
                name==session and p.focused and "1" or "0",p.title~="" and p.title or nil},"\t")
            end
            for _,tab in ipairs(order) do rows[#rows+1]=table.concat(tab,"\n") end
          end
        end
      end
      mux("choices",table.concat(rows,"\n"))
    end)
    api.command("refreshbar",function()
      if bar then mux("bar",label(api,c,bar)) end
    end)
  end
  function driver.configure(api,c,bindings,bar)
    local actions={["%"]="right",['"']="down",c="open",r="reload",f="float",s="save",
      [":"]="console",Space="palette",h="history"}
    for i,p in ipairs(c.profiles) do
      if i<=9 then actions[tostring(i)]="switch "..p.name end
    end
    if bar then actions["refresh"]="refreshbar" end
    if not c.mouse then actions["mouse"]="off" end
    if c.autosave then actions["autosave"]=path(api,session..".auto") end
    for key in pairs(bindings) do actions[key]="key "..key end
    local args={tostring(c.prefix:byte(3)-96),label(api,c,bar),
      sgr(38,c.theme.accent),sgr(48,c.theme.bg),executable}
    for key,action in pairs(actions) do
      args[#args+1]=key
      args[#args+1]=action
    end
    mux("configure",table.unpack(args))
  end

  function driver.save(api,name)
    local file=path(api,name)
    local data=mux("panes")
    layout(data)
    local tmp=api.state.."/.layout-tmp-"..oyster_pid
    local f=assert(io.open(tmp,"wb"))
    local ok,err=f:write(data)
    local closed,why=f:close()
    if ok and closed then ok,err=os.rename(tmp,file) end
    if not ok or not closed then
      os.remove(tmp)
      error(err or why)
    end
  end
  local function replay(api,panes,focus,boot)
    local ids={}
    for i,p in ipairs(panes) do
      local target={id=ids[p.parent],ratio=p.ratio}
      ids[p.id]=api.spawn(p.profile,p.cwd,boot and i==1 and "session" or p.kind,target) or target.created
      if p.title~="" then driver.rename(p.title,ids[p.id]) end
    end
    driver.focus(ids[focus])
  end
  -- The daemon deletes its automatic layout on a normal close, so a leftover
  -- file means a crash or reboot. Move it aside first: a layout that cannot
  -- start must not block the next launch.
  function driver.recover(api)
    local last=session..".last"
    if not os.rename(path(api,session..".auto"),path(api,last)) then return end
    local ok,err=pcall(function()
      local f <close> = assert(io.open(path(api,last),"rb"))
      local panes,focus=layout(f:read(max_bytes+1))
      for _,p in ipairs(panes) do
        if not api.profiles[p.profile] then p.profile=config.default end
        if capture("test","-d",p.cwd)~=0 then p.cwd=api.launch_dir end
      end
      replay(api,panes,focus,true)
    end)
    return ok and " Layout restored after an unexpected stop; programs started fresh "
      or " Layout not fully restored. Retry: oyster restore "..last.." ("..tostring(err):gsub("%c"," "):sub(1,200)..")"
  end
  function driver.restore(api,name)
    local f <close> = assert(io.open(path(api,name),"rb"))
    local panes,focus=layout(f:read(max_bytes+1))
    assert(#api.panes()+#panes<=api.max_panes,"restore exceeds pane limit")
    for _,p in ipairs(panes) do
      assert(api.profiles[p.profile],"unknown profile: "..p.profile)
      assert(capture("test","-d",p.cwd)==0,"missing directory: "..p.cwd)
    end
    replay(api,panes,focus)
  end
  return driver
end
