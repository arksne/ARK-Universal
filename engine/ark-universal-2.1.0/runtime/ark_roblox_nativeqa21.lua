local m=workspace:WaitForChild(NAME,10)
if not m then return {pass=false,error="model missing"} end
local motors={};local hinges={};local fx=0
for _,d in ipairs(m:GetDescendants())do
 if d:IsA("Motor6D") then motors[d.Name]=d
 elseif d:IsA("HingeConstraint") then table.insert(hinges,d)
 elseif d:IsA("ParticleEmitter")then fx+=1 end
end
local seq=m.Animations:FindFirstChildWhichIsA("KeyframeSequence")
local testPose=nil;local joint=nil
if seq then
 for _,k in ipairs(seq:GetKeyframes())do
  for _,p in ipairs(k:GetDescendants())do
   if p:IsA("Pose") then
    local _,a=p.CFrame:ToAxisAngle()
    if math.abs(a)>.1 then
     for _,j in pairs(motors)do if j.Part1.Name==p.Name then testPose=p.CFrame;joint=j;break end end
    end
    if joint then break end
   end
  end
  if joint then break end
 end
end
local moved=0
if joint then local before=joint.Part1.CFrame;local rest=joint.C0;joint.C0=rest*testPose;task.wait(.3);local _,a=(before:Inverse()*joint.Part1.CFrame):ToAxisAngle();moved=math.deg(math.abs(a));joint.C0=rest end
task.wait(.8)
local rows={};local ok=#hinges>0
for _,h in ipairs(hinges)do
 local b=h.Attachment1.Parent;local actual=b.AssemblyAngularVelocity:Dot(h.Attachment0.WorldAxis)
 local expected=h.AngularVelocity;local pass=math.abs(actual-expected)<math.max(.8,math.abs(expected)*.2)
 rows[#rows+1]={name=h.Parent.Parent.Name,expected=expected,actual=actual,pass=pass};ok=ok and pass
end
return {pass=ok and moved>5 and fx>0,poseChangeDeg=moved,fx=fx,wheels=rows,scope="one native keyframe applied to Motor6D, actual wheel angular velocity; not full animation playback"}
