"""Spatial perception, controlled mesh cleanup, assembly and restricted physical calculations."""
import math
import numpy as np,trimesh
from ark_quality import req,arr,number
from ark_production import organic,topology

def open_mesh(m):
    req(isinstance(m,trimesh.Trimesh) and 0<len(m.faces)<=2000000 and len(m.vertices)>0 and np.isfinite(m.vertices).all(),'bounded finite triangle mesh');return m

def mesh_perception(m,rays=None,plane=None):
    m=open_mesh(m);r={'pass':True,'vertices':len(m.vertices),'triangles':len(m.faces),'bounds':m.bounds.tolist(),'extents':m.extents.tolist(),'area':float(m.area),'watertight':bool(m.is_watertight),'components':len(m.split(only_watertight=False)),'winding_consistent':bool(m.is_winding_consistent)}
    if rays is not None:
        x=arr(rays);req(x.ndim==2 and x.shape[1]==6 and 0<len(x)<=5000,'ray shape/budget')
        d=x[:,3:];norm=np.linalg.norm(d,axis=1);req(np.all(norm>1e-10),'zero ray');d=d/norm[:,None]
        # Open3D BVH acceleration, first intersection only.
        import open3d as o3d
        mesh=o3d.t.geometry.TriangleMesh(o3d.core.Tensor(np.asarray(m.vertices,np.float32)),o3d.core.Tensor(np.asarray(m.faces,np.uint32)))
        scene=o3d.t.geometry.RaycastingScene();scene.add_triangles(mesh);hits=scene.cast_rays(o3d.core.Tensor(np.c_[x[:,:3],d].astype(np.float32)))
        r['rays']=[{'index':i,'hit':bool(np.isfinite(t)),'distance':float(t) if np.isfinite(t) else None,'point':(x[i,:3]+t*d[i]).tolist() if np.isfinite(t) else None,'normal':hits['primitive_normals'].numpy()[i].tolist() if np.isfinite(t) else None} for i,t in enumerate(hits['t_hit'].numpy())]
    if plane is not None:
        o=arr(plane['origin'],(3,));n=arr(plane['normal'],(3,));req(np.linalg.norm(n)>1e-10,'zero normal')
        lines=trimesh.intersections.mesh_plane(m,n/np.linalg.norm(n),o)
        r['section']={'segments':len(lines),'length':float(np.linalg.norm(lines[:,1]-lines[:,0],axis=1).sum()) if len(lines) else 0,'sample_segments':lines[:500].tolist(),'truncated':len(lines)>500}
    r['scope']='triangle geometry in mesh coordinates, no semantic recognition';return r

def mesh_repair(m,merge_tolerance=1e-6):
    m=open_mesh(m);n=m.copy();tol=number(merge_tolerance,1e-10,.01);before={'faces':len(n.faces),'vertices':len(n.vertices),'watertight':bool(n.is_watertight)}
    # Decimal-grid weld, not distance-exact weld; no hole fill or non-manifold deletion.
    n.merge_vertices(digits_vertex=max(2,int(math.ceil(-math.log10(tol)))))
    n.update_faces(n.nondegenerate_faces(height=tol));n.update_faces(n.unique_faces());n.remove_unreferenced_vertices();n.fix_normals(multibody=True)
    req(len(n.faces)>0,'repair removed all faces')
    r={'pass':bool(n.is_winding_consistent and (not before['watertight'] or n.is_watertight)),'before':before,'after':{'faces':len(n.faces),'vertices':len(n.vertices),'watertight':bool(n.is_watertight)},'scope':'decimal-grid weld, duplicate/degenerate removal, normal repair; no automatic hole filling or UV/rig preservation'}
    return n,r

def decimate(m,target_faces,max_relative_p95=.02,samples=3000):
    import open3d as o3d
    m=open_mesh(m);req(type(target_faces) is int and 4<=target_faces<len(m.faces),'target faces');tol=number(max_relative_p95,.00001,1);req(type(samples) is int and 100<=samples<=10000,'sample budget')
    a=o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.array(m.vertices)),o3d.utility.Vector3iVector(np.array(m.faces,np.int32)))
    b=a.simplify_quadric_decimation(target_faces);n=trimesh.Trimesh(np.asarray(b.vertices),np.asarray(b.triangles),process=False)
    req(len(n.faces)>0,'empty decimation');rng=np.random.default_rng(42)
    # Trimesh sampling and nearest-surface checks in both directions.
    x,_=trimesh.sample.sample_surface(m,samples,seed=42);y,_=trimesh.sample.sample_surface(n,samples,seed=43)
    da=trimesh.proximity.closest_point(n,x)[1];db=trimesh.proximity.closest_point(m,y)[1];scale=float(np.linalg.norm(m.extents));req(scale>0,'zero extent')
    p95=max(float(np.percentile(da,95)),float(np.percentile(db,95)))/scale
    passed=len(n.faces)<=target_faces and p95<=tol and (not m.is_watertight or n.is_watertight) and n.is_winding_consistent
    return n,{'pass':bool(passed),'before':len(m.faces),'after':len(n.faces),'relative_p95':p95,'limit':tol,'watertight':bool(n.is_watertight),'scope':'quadric triangle decimation, sampled bidirectional surface distance; no quad loops, UV or skinning transfer'}

def mass_properties(m,density):
    m=open_mesh(m);d=number(density,.00001,1e8);req(m.is_volume,'closed consistently outward oriented volume required')
    p=m.mass_properties
    return {'pass':True,'mass_kg':float(p.volume*d),'volume_m3':float(p.volume),'center_m':p.center_mass.tolist(),'inertia_kg_m2':(p.inertia*d).tolist(),'scope':'uniform solid density, coordinates in meters; hollow/composite bodies require component models'}

def swept_aabb(a_lo,a_hi,a_delta,b_lo,b_hi,b_delta):
    a,b,c,d=[arr(x,(3,)) for x in (a_lo,a_hi,b_lo,b_hi)];v=arr(a_delta,(3,))-arr(b_delta,(3,))
    req(np.all(a<=b) and np.all(c<=d),'invalid bounds');entry=0.;exit=1.
    for i in range(3):
        if abs(v[i])<1e-14:
            if b[i]<c[i] or d[i]<a[i]:return {'pass':True,'hit':False,'entry':None,'exit':None,'scope':'linear translating AABBs'}
            continue
        t0=(c[i]-b[i])/v[i];t1=(d[i]-a[i])/v[i];entry=max(entry,min(t0,t1));exit=min(exit,max(t0,t1))
        if entry>exit:return {'pass':True,'hit':False,'entry':None,'exit':None,'scope':'linear translating AABBs'}
    return {'pass':True,'hit':True,'entry':float(entry),'exit':float(exit),'scope':'exact for translating axis-aligned boxes; broadphase only for meshes, no rotations'}

def ring_mesh(outer,inner,z0,z1):
    # Four rings with explicit through-hole, quads triangulated.
    n=len(outer);req(n==len(inner) and n>=12,'ring size')
    v=np.vstack([np.c_[outer,np.full(n,z0)],np.c_[outer,np.full(n,z1)],np.c_[inner,np.full(n,z1)],np.c_[inner,np.full(n,z0)]])
    faces=[]
    for j in range(4):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=((j+1)%4)*n+(i+1)%n;d=((j+1)%4)*n+i
            faces.extend([(a,b,c),(a,c,d)])
    m=trimesh.Trimesh(v,faces,process=True);m.fix_normals();req(m.is_volume,'ring invalid');return m

def gear_mesh(teeth,module,width,bore_radius):
    req(type(teeth) is int and 8<=teeth<=160,'teeth budget');mod=number(module,.0001,.1);w=number(width,.0001,1);pitch=teeth*mod/2
    root=pitch-1.25*mod;tip=pitch+mod;br=number(bore_radius,.00001,root*.9)
    # Trapezoidal visual teeth, not a certified involute profile or load-bearing CAD.
    angles=[];rs=[]
    for i in range(teeth):
        for off,r in [(0,root),(.18,root),(.33,tip),(.67,tip),(.82,root)]:
            angles.append(2*math.pi*(i+off)/teeth);rs.append(r)
    t=np.asarray(angles);xy=np.c_[np.cos(t),np.sin(t)];return ring_mesh(xy*np.array(rs)[:,None],xy*br,-w/2,w/2)

def cylinder_assembly(length,outer_radius,rod_radius,stroke):
    l=number(length,.001,20);r=number(outer_radius,.001,2);rr=number(rod_radius,.0001,r*.8);s=number(stroke,0,l*.95)
    t=np.arange(64)*math.tau/64;xy=np.c_[np.cos(t),np.sin(t)]
    barrel=ring_mesh(xy*r,xy*(r*.85),0,l)
    rod=trimesh.creation.cylinder(radius=rr,height=l,sections=64);rod.apply_translation([0,0,l/2+s])
    cap=ring_mesh(xy*r,xy*(rr*1.03),l,l+r*.2)
    return {'barrel':barrel,'rod':rod,'cap':cap}

def anatomy_mesh(segments,step):
    req(isinstance(segments,list) and 1<=len(segments)<=100,'anatomy segments')
    # Existing smooth capsule union uses endpoints 'a','b','radius'; verify against actual signature.
    capsules=[{'a':arr(s['start'],(3,)).tolist(),'b':arr(s['end'],(3,)).tolist(),'radius':number(s['radius'],.001,2)} for s in segments]
    return organic(capsules,step=number(step,.005,.1),smooth=.02)

def surface_reconstruct(points,normals,depth=6):
    import open3d as o3d
    p=arr(points);n=arr(normals);req(p.shape==n.shape and p.ndim==2 and p.shape[1]==3 and 100<=len(p)<=200000,'oriented cloud shape/budget')
    norm=np.linalg.norm(n,axis=1);req(np.all(norm>1e-8),'zero normal');req(type(depth) is int and 4<=depth<=8,'Poisson depth budget')
    cloud=o3d.geometry.PointCloud(o3d.utility.Vector3dVector(p));cloud.normals=o3d.utility.Vector3dVector(n/norm[:,None])
    mesh,dens=o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(cloud,depth=depth,n_threads=2)
    m=trimesh.Trimesh(np.asarray(mesh.vertices),np.asarray(mesh.triangles),process=True);m.fix_normals()
    req(len(m.faces)>0 and np.isfinite(m.vertices).all(),'invalid reconstructed surface')
    return m,{'pass':bool(m.is_volume),'triangles':len(m.faces),'watertight':bool(m.is_watertight),'scope':'Poisson surface from explicit consistently oriented point cloud; may extrapolate hidden regions, needs independent reference validation'}

def suspension_response(mass,spring_rate,damping,initial_displacement,duration,dt=.01):
    from scipy.integrate import solve_ivp
    m=number(mass,.001,1e7);k=number(spring_rate,.001,1e9);c=number(damping,0,1e8);x=number(initial_displacement,-100,100);t=number(duration,.001,100);step=number(dt,.0001,1);req(t/step<=10000,'sample budget')
    times=np.linspace(0,t,max(2,math.ceil(t/step)+1))
    sol=solve_ivp(lambda _,y:[y[1],(-k*y[0]-c*y[1])/m],[0,t],[x,0],t_eval=times,rtol=1e-8,atol=1e-10)
    req(sol.success,'integration failed')
    energy=.5*m*sol.y[1]**2+.5*k*sol.y[0]**2
    return {'pass':bool(np.max(np.diff(energy))<=max(1e-7,energy[0]*1e-7)),'natural_frequency_hz':math.sqrt(k/m)/(2*math.pi),'damping_ratio':c/(2*math.sqrt(k*m)),'times':sol.t.tolist(),'displacement':sol.y[0].tolist(),'velocity':sol.y[1].tolist(),'initial_energy_j':float(energy[0]),'final_energy_j':float(energy[-1]),'scope':'one-degree-of-freedom linear free vibration about equilibrium; not complete vehicle simulation'}
