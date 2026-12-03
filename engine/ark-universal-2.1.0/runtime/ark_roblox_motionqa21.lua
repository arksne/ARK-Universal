-- Sample actual local motion library on the existing rig, plus saved clip inventory.
local RS=game:GetService("ReplicatedStorage")
local f=RS:FindFirstChild("GhostRider");local player=game.Players.LocalPlayer
local rig=player.Character
if not f or not rig or not f:FindFirstChild("Motion") then return {status="unavailable",pass=false} end
local M=require(f.Motion);local bind=M.bind(rig);for _,v in pairs(bind)do local a=v.joint.Part0:FindFirstChild(v.joint.Name..'RigAttachment');if a then v.base=a.CFrame end end;local results={};local count=0
local function angle(a,b)local _,r=(a:Inverse()*b):ToAxisAngle();return math.deg(math.abs(r))end
for _,name in ipairs(M.names()) do
 local clip=M[name];local steps=math.ceil(clip.duration*30);local maxSpeed=0;local maxLoop=0;local finite=true
 for joint in pairs(bind) do
  local first=M.sample(name,0,joint);local previous=first
  for n=1,steps do
   local current=M.sample(name,n*clip.duration/steps,joint)
   for _,x in ipairs({current:GetComponents()}) do if x~=x or math.abs(x)>1e5 then finite=false end end
   maxSpeed=math.max(maxSpeed,angle(previous,current)*steps/clip.duration);previous=current
  end
  if clip.loop then
   -- Compare end minus epsilon, not wrapped exact endpoint.
   maxLoop=math.max(maxLoop,angle(first,M.sample(name,clip.duration-1e-5,joint)))
  end
 end
 local saved=f.Animations:FindFirstChild(name)
 local good=finite and maxSpeed<=1080 and maxLoop<=2 and saved~=nil
 results[#results+1]={clip=name,pass=good,frames=steps+1,maxAngularSpeed=maxSpeed,loopError=maxLoop,sequence=saved~=nil}
 if good then count+=1 end
end
local n=0;for _ in pairs(bind)do n+=1 end
-- Explicitly evaluate FK from rest joint offsets to actual motorcycle anchor points.
local bike=workspace.PlayerCycles:FindFirstChildWhichIsA("Model")
local contact={}
if bike then
 local matrices={HumanoidRootPart=bike:GetPivot()*CFrame.new(0,bike:GetAttribute("RiderRootY") or 3.95,bike:GetAttribute("RiderRootZ") or .72)}
 for _=1,n do for j,v in pairs(bind)do local a,b=v.joint.Part0.Name,v.joint.Part1.Name;if matrices[a] and not matrices[b]then matrices[b]=matrices[a]*v.base*M.sample("RideIdle",0,j)*v.joint.C1:Inverse() end end end
 local function nearest(name,point)
  local d=math.huge;for _,x in ipairs(bike:GetDescendants())do if x:IsA("BasePart") and x.Name==name then d=math.min(d,(x.Position-point).Magnitude)end end;return d
 end
 for _,side in ipairs({"Left","Right"})do
  local h=matrices[side.."Hand"];local foot=matrices[side.."Foot"]
  if h and foot then contact[side]={handGripStuds=nearest("Ribbed grip",h.Position),footboardStuds=nearest("Footboard",foot.Position)}end
 end
end
local contactPass=contact.Left~=nil and contact.Right~=nil;for _,c in pairs(contact)do if c.handGripStuds>.35 or c.footboardStuds>.35 then contactPass=false end end
return {status="sampled",pass=count==#results and contactPass,clipPass=count==#results,contactPass=contactPass,passed=count,total=#results,motors=n,clips=results,contact=contact,scope="30Hz local clip samples, not full dynamic collision or contact acceptance"}
