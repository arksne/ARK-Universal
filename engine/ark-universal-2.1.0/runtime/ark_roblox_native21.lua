-- Executed by the ARK dispatcher in an explicitly selected local Studio copy.
local spec=game:GetService("HttpService"):JSONDecode(SPEC_JSON)
local V=Vector3.new;local C=CFrame.new
local function vec(a)return V(a[1],a[2],a[3])end
local model=Instance.new("Model");model.Name=spec.name
local parts={};local motors={};local base={};local children={}
local function part(parent,name,position,size,color,anchored,shape)
 local p=Instance.new("Part");p.Name=name;p.Position=vec(position);p.Size=vec(size);p.Color=Color3.fromRGB(table.unpack(color));p.Anchored=anchored;p.CanCollide=false;p.CanTouch=false;p.CanQuery=false;p.Material=Enum.Material.Metal
 if shape=="cylinder" then p.Shape=Enum.PartType.Cylinder elseif shape=="ball" then p.Shape=Enum.PartType.Ball end
 p.Parent=parent;return p
end
for _,p in ipairs(spec.parts)do parts[p.name]=part(model,p.name,p.position,p.size,p.color,p.name==spec.root,p.shape)end
model.PrimaryPart=parts[spec.root]
for _,q in ipairs(spec.joints)do
 local a,b=parts[q.parent],parts[q.child];local j=Instance.new("Motor6D");j.Name=q.name;j.Part0=a;j.Part1=b;j.C0=a.CFrame:ToObjectSpace(C(vec(q.pivot)));j.C1=b.CFrame:ToObjectSpace(C(vec(q.pivot)));j.Parent=a;motors[q.name]=j;base[q.name]=j.C0
 children[a]=children[a] or {};table.insert(children[a],j)
end
local ctrl=Instance.new("AnimationController");ctrl.Parent=model;Instance.new("Animator",ctrl)
local seqs=Instance.new("Folder",model);seqs.Name="Animations"
local function delta(v)if not v then return CFrame.identity end;return CFrame.Angles(math.rad(v[1]),math.rad(v[2]),math.rad(v[3]))end
for _,clip in ipairs(spec.clips)do
 local seq=Instance.new("KeyframeSequence");seq.Name=clip.name;seq.Loop=clip.loop;seq.Priority=Enum.AnimationPriority.Action
 for _,fr in ipairs(clip.frames)do
  local k=Instance.new("Keyframe",seq);k.Time=fr.time
  local function rec(p,parent,j)local pose=Instance.new("Pose",parent);pose.Name=p.Name;pose.CFrame=j and delta(fr.rot[j.Name]) or CFrame.identity;for _,c in ipairs(children[p] or {})do rec(c.Part1,pose,c)end end
  rec(model.PrimaryPart,k,nil)
 end
 seq.Parent=seqs
end
for _,q in ipairs(spec.fx)do
 local a=Instance.new("Attachment",parts[q.part]);a.Name=q.name;a.Position=vec(q.offset)
 local e=Instance.new("ParticleEmitter",a);e.Name="ARKParticles";e.Texture="rbxasset://textures/particles/sparkles_main.dds";e.Rate=q.rate;e.Lifetime=NumberRange.new(.25,.65);e.Speed=NumberRange.new(1,4);e.Size=NumberSequence.new({NumberSequenceKeypoint.new(0,q.size),NumberSequenceKeypoint.new(1,0)});e.Color=ColorSequence.new(Color3.fromRGB(table.unpack(q.color)));e.LightEmission=1
 local l=Instance.new("PointLight",a);l.Color=Color3.fromRGB(table.unpack(q.color));l.Brightness=q.brightness;l.Range=q.range;l.Shadows=false
end
for _,q in ipairs(spec.wheels)do
 local m=Instance.new("Model",model);m.Name=q.name
 local hub=part(m,"Hub",q.position,{.4,.4,.4},{80,80,80},true)
 local wheel=part(m,"Wheel",q.position,{q.width,q.radius*2,q.radius*2},{65,65,72},false,"cylinder")
 wheel.Massless=false
 local a=Instance.new("Attachment",hub);local b=Instance.new("Attachment",wheel)
 local hinge=Instance.new("HingeConstraint",hub);hinge.Name="ARKWheelMotor";hinge.Attachment0=a;hinge.Attachment1=b;hinge.ActuatorType=Enum.ActuatorType.Motor;hinge.AngularVelocity=q.angular_velocity;hinge.MotorMaxTorque=q.torque;hinge.MotorMaxAcceleration=100
end
model:SetAttribute("ARK_SpecSHA",SPEC_SHA);model.Parent=workspace
local count=0;for _ in pairs(motors)do count+=1 end
return {ok=true,parts=#spec.parts,joints=count,clips=#seqs:GetChildren(),effects=#spec.fx,wheels=#spec.wheels}
