-- The snapshot lives beside the trusted config, never in a project or the
-- history directory. Each record is a file name and its exact source bytes.
local M = {}
local limit = 1024 * 1024
local header = "Oyster config 1\n"
local function read(path, optional)
  local file, err, code = io.open(path,"rb")
  if not file and optional and code == 2 then return nil end
  assert(file,err)
  local bytes,why = file:read(limit+1)
  file:close()
  assert(not why,why)
  assert(not bytes or #bytes<=limit,"configuration exceeds 1 MiB")
  return bytes or ""
end

function M.current(dir)
  local data = {}
  local size = #header+4
  local function add(name,source)
    local record = string.pack(">s4s4",name,source)
    size = size + #record
    assert(size<=limit,"configuration exceeds 1 MiB")
    data[#data+1]=record
  end
  local init=read(dir.."/init.lua",true)
  if init then add("init.lua",init) end
  for path in pearls(dir.."/pearls"):gmatch("[^%z]+") do
    add(path:sub(#dir+2),read(path))
  end
  return header..string.pack(">I4",size)..table.concat(data)
end

function M.files(data)
  assert(data:sub(1,#header)==header,"invalid snapshot")
  local size,pos=string.unpack(">I4",data,#header+1)
  assert(size==#data,"truncated configuration snapshot")
  return function()
    if pos>#data then return end
    local name,source,next_pos=string.unpack(">s4s4",data,pos)
    assert(name=="init.lua" or name:match("^pearls/[^/]+%.lua$"),"invalid snapshot path")
    pos=next_pos
    return name,source
  end
end

local function private(path,kind)
  if capture("/bin/test","-L",path)~=1 then return false end
  if capture("/bin/test",kind,path)~=0 then return false end
  local rc,mode=capture("/usr/bin/stat","-c","%u %a",path)
  if rc~=0 then rc,mode=capture("/usr/bin/stat","-f","%u %Lp",path) end
  local status,uid=capture("/usr/bin/id","-u")
  local owner,bits=mode:match("^(%d+) (%d+)")
  if rc~=0 or status~=0 or not owner or owner~=uid:match("^%d+") then return false end
  if kind=="-f" then return bits=="600" end
  return tonumber(bits,8) & 0x12 == 0 -- no group or other write bits
end

function M.saved(dir)
  local path=dir.."/.last-good"
  assert(private(dir,"-d") and private(path,"-f"),"no private configuration snapshot")
  return read(path)
end

function M.commit(dir,data)
  local path=dir.."/.last-good"
  if #data==#header+4 and capture("/bin/test","-e",path)~=0 then return end
  assert(private(dir,"-d"),"configuration directory must be user-owned and not writable by others")
  local rc,out=capture("/usr/bin/mktemp",dir.."/.candidate.XXXXXXXX")
  assert(rc==0,"cannot create configuration snapshot")
  local tmp=out:gsub("\n$","")
  local ok,why=pcall(function()
    local f=assert(io.open(tmp,"wb"))
    local wrote,err=f:write(data)
    local closed,msg=f:close()
    assert(wrote and closed,err or msg)
    assert(os.rename(tmp,path))
  end)
  if not ok then os.remove(tmp); error(why) end
end
return M
