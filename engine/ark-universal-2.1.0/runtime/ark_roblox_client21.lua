-- Regenerate exact local geometry from the saved numeric package.
local RS=game:GetService("ReplicatedStorage")
local root=RS:WaitForChild("ARKGeometry")
local builder=require(root:WaitForChild("Builder"))
local folder=Instance.new("Folder");folder.Name="ARK_RuntimeGeometry";folder:SetAttribute("Status","building");folder.Parent=workspace
local keep={};local errors={}
for _,data in ipairs(root:GetChildren()) do
 if data:IsA("Folder") then
  local ok,part,mesh=pcall(function()return builder.create(builder.read(data),folder)end)
  if ok then table.insert(keep,mesh) else table.insert(errors,data.Name..": "..tostring(part)) end
 end
end
folder:SetAttribute("Errors",table.concat(errors," | "));folder:SetAttribute("Status",#errors==0 and "ready" or "failed")
folder.Destroying:Connect(function() for _,m in ipairs(keep) do m:Destroy() end end)
print("[ARK] Roblox geometry "..folder:GetAttribute("Status").." ("..#keep.." meshes)")
