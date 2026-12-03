"""Reusable authored semantic feature templates; explicit anchors, no automatic recognition."""
import math
from ark_quality import req,number
def radial(rings,segments,hex_rings=()):
    req(type(segments) is int and 12<=segments<=192 and segments%6==0,'segments multiple of 6')
    v=[];f=[]
    for j,(r,z) in enumerate(rings):
        for i in range(segments):
            t=math.tau*i/segments
            rr=r*math.cos(math.pi/6)/math.cos((t+math.pi/6)%(math.pi/3)-math.pi/6) if j in hex_rings else r
            v.append((rr*math.cos(t),rr*math.sin(t),z))
    for j in range(len(rings)-1):
        for i in range(segments):
            f.append((j*segments+i,j*segments+(i+1)%segments,(j+1)*segments+(i+1)%segments,(j+1)*segments+i))
    f.extend([tuple(reversed(range(segments))),tuple(range((len(rings)-1)*segments,len(rings)*segments))])
    return v,f
def bolt(radius,length,head_radius,head_height,segments=24):
    r=number(radius,.0001,10);l=number(length,.0001,100);h=number(head_radius,r*1.1,r*5);z=number(head_height,.0001,10)
    return radial([(r,-l),(r,0),(h*.90,0),(h,z*.12),(h,z*.87),(h*.90,z)],segments,{2,3,4,5})
def rivet(radius,length,head_radius,head_height,segments=24):
    r=number(radius,.0001,10);l=number(length,.0001,100);h=number(head_radius,r*1.1,r*5);z=number(head_height,.0001,10)
    return radial([(r,-l),(r,0),(h,0),(h*.96,z*.22),(h*.78,z*.65),(h*.35,z)],segments)
def washer(inner_radius,outer_radius,thickness,segments=48):
    a=number(inner_radius,.0001,10);b=number(outer_radius,a*1.05,20);h=number(thickness,.0001,10)
    req(type(segments) is int and 12<=segments<=192,'segments')
    v=[];f=[]
    for r,z in [(a,0),(b,0),(b,h),(a,h)]:
        v.extend([(r*math.cos(math.tau*i/segments),r*math.sin(math.tau*i/segments),z) for i in range(segments)])
    for j in range(4):
        for i in range(segments):f.append((j*segments+i,j*segments+(i+1)%segments,((j+1)%4)*segments+(i+1)%segments,((j+1)%4)*segments+i))
    return v,f
TEMPLATES={'bolt':bolt,'rivet':rivet,'washer':washer}
