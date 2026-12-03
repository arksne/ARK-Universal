"""IPC Tight Inclusion CCD for explicitly supplied linearly moving primitive pairs."""
import numpy as np
from animation import arr
def point_triangle_ccd(point0,triangle0,point1,triangle1,min_distance=0,tmax=1):
 import ipctk
 a=arr(point0,(3,));b=arr(triangle0,(3,3));c=arr(point1,(3,));d=arr(triangle1,(3,3))
 if not np.isfinite([min_distance,tmax]).all() or min_distance<0 or not 0<tmax<=1:raise ValueError('CCD bounds')
 solver=ipctk.TightInclusionCCD()
 hit,toi=solver.point_triangle_ccd(a,*b,c,*d,min_distance,tmax)
 return {'pass':True,'collision':bool(hit),'time_fraction':float(toi) if hit else None,'scope':'conservative point-triangle CCD under linear vertex trajectories'}
def edge_edge_ccd(edge0,other0,edge1,other1,min_distance=0,tmax=1):
 import ipctk
 a,b,c,d=[arr(x,(2,3)) for x in [edge0,other0,edge1,other1]]
 if not np.isfinite([min_distance,tmax]).all() or min_distance<0 or not 0<tmax<=1:raise ValueError('CCD bounds')
 hit,toi=ipctk.TightInclusionCCD().edge_edge_ccd(*a,*b,*c,*d,min_distance,tmax)
 return {'pass':True,'collision':bool(hit),'time_fraction':float(toi) if hit else None,'scope':'conservative edge-edge CCD under linear vertex trajectories'}
