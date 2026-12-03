-- ARK Universal 2.1 Roblox numerical geometry adapter.
local AssetService=game:GetService("AssetService")
local HttpService=game:GetService("HttpService")
local B={}
function B.read(folder)
 local chunks=folder:GetChildren();table.sort(chunks,function(a,b)return a.Name<b.Name end)
 local data={};for _,c in ipairs(chunks) do if c:IsA("ModuleScript") then table.insert(data,require(c)) end end
 return HttpService:JSONDecode(table.concat(data))
end
function B.create(d,parent)
 local editable=AssetService:CreateEditableMesh()
 if not editable then error("EditableMesh memory budget unavailable") end
 local ok,res=pcall(function()
  local ids={}
  for i,v in ipairs(d.vertices) do ids[i]=editable:AddVertex(Vector3.new(v[1],v[2],v[3])) end
  for _,f in ipairs(d.triangles) do editable:AddTriangle(ids[f[1]],ids[f[2]],ids[f[3]]) end
  local p=AssetService:CreateMeshPartAsync(Content.fromObject(editable))
  p.Name=d.name;p.Anchored=true;p.CanCollide=false;p.CanTouch=false;p.CanQuery=false
  p.Color=Color3.fromRGB(table.unpack(d.color));p.Material=Enum.Material.SmoothPlastic
  p.CFrame=CFrame.new(table.unpack(d.position));p:SetAttribute("ARK_Vertices",#editable:GetVertices());p:SetAttribute("ARK_Triangles",#editable:GetFaces());p:SetAttribute("ARK_Kind",d.kind)
  p.Parent=parent
  return p
 end)
 if not ok then editable:Destroy();error(res) end
 -- Keep EditableMesh alive for the lifetime of its generated part.
 return res,editable
end
return B
