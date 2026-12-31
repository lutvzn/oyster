-- Copy to ~/.config/oyster/pearls/panes.lua.
oyster.bar(function(ctx)
  local labels={ctx.workspace}
  for _,pane in ipairs(ctx.panes) do
    labels[#labels+1]=pane.focused and "["..pane.profile.."]" or pane.profile
  end
  return table.concat(labels,"  ")
end)

-- Prefix + v starts a second shell beside the current pane.
oyster.bind("v",function() oyster.open("bash","right") end)

-- Prefix + j cycles through panes in the current workspace.
oyster.bind("j",function()
  local panes=oyster.panes()
  for i,pane in ipairs(panes) do
    if pane.focused then
      oyster.focus(panes[i % #panes + 1].id)
      return
    end
  end
end)
