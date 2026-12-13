"""V0.7 plane-based and coordinated three-component finger joints."""
import math,itertools
import FreeCAD as App
import Part
from kpb_interlock_geometry import solid,bounds,box,seam,covered,make_extended,TOL

def vector(x):
    return App.Vector(*x) if not isinstance(x,App.Vector) else App.Vector(x)

def frame(origin,normal,tangent=None):
    o=vector(origin); n=vector(normal)
    if not all(math.isfinite(v) for v in (*o,*n)) or n.Length<1e-9: raise ValueError("Invalid plane origin or normal.")
    n.normalize()
    t=vector(tangent) if tangent is not None else App.Vector(0,0,1)
    t=t-n*t.dot(n)
    if t.Length<1e-8:
        t=App.Vector(1,0,0)-n*n.x
    if t.Length<1e-8: raise ValueError("Invalid tangent.")
    t.normalize()
    # Local X normal, local Y tangent, local Z right-handed.
    r=App.Rotation(n,t,n.cross(t),"XYZ")
    return App.Placement(o,r)

def plane_points(p1,p2,p3):
    a,b,c=map(vector,(p1,p2,p3))
    t=b-a; n=t.cross(c-a)
    if t.Length<1e-8 or n.Length<1e-8: raise ValueError("Three distinct non-collinear points required.")
    return frame(a,n,t)

def transformed(s,p):
    q=s.copy(); q.Placement=p.multiply(q.Placement); return q

def raw_local(s,p):
    q=transformed(s,p.inverse()); b=bounds(q)
    if not b[0][0]<-TOL or not b[0][1]>TOL: raise ValueError("Plane does not divide source.")
    def half(lo,hi): return box(0,1,2,(lo,hi),(b[1][0]-1,b[1][1]+1),(b[2][0]-1,b[2][1]+1))
    a=solid(q.common(half(b[0][0]-1,0))); c=solid(q.common(half(0,b[0][1]+1)))
    if abs(a.Volume+c.Volume-q.Volume)>max(TOL,q.Volume*1e-8): raise ValueError("Partition volume mismatch.")
    return a,c

def raw_split(s,p):
    return tuple(transformed(q,p) for q in raw_local(s,p))

def fits(s,t):
    return abs(s.common(t).Volume-t.Volume)<=max(TOL,t.Volume*1e-7)

def adaptive_fingers(a,b,count,depth,c,m):
    n,sg,x,u,v,ur,vr,aa,bb=seam(a,b)
    count=int(count); depth=float(depth); c=float(c); m=float(m)
    if not 1<=count<=50 or min(depth,m)<=0 or c<0 or not math.isfinite(depth+c+m): raise ValueError("Invalid finger parameters.")
    span=ur[1]-ur[0]; thick=vr[1]-vr[0]
    if thick<m: raise ValueError("Interface thickness below minimum.")
    eps=.001; margin=.01
    def supported(mid,w):
        l=mid-w/2; h=mid+w/2
        if l-c<ur[0]+margin or h+c>ur[1]-margin: return False
        root=box(n,u,v,(x-sg*eps,x),(l,h),vr)
        backing=box(n,u,v,(x,x+sg*(depth+c+m+margin)),(l-c-margin,h+c+margin),vr)
        return fits(a,root) and fits(b,backing)
    pitch=span/count; mids=[ur[0]+(i+.5)*pitch for i in range(count)]
    if not all(supported(mid,m) for mid in mids):
        # Determine contiguous usable interval for minimum-width fingers.
        low=ur[0]+m/2+c+margin; high=ur[1]-m/2-c-margin
        if high<=low: raise ValueError("Interface too narrow.")
        # Discrete search, then exact BRep support check for every final connector.
        samples=80; runs=[]; run=[]
        for i in range(samples+1):
            q=low+(high-low)*i/samples
            if supported(q,m): run.append(q)
            elif run: runs.append(run); run=[]
        if run: runs.append(run)
        if not runs: raise ValueError("No supported finger centres.")
        best=max(runs,key=lambda r:r[-1]-r[0])
        if count==1: mids=[(best[0]+best[-1])/2]; pitch=span
        else:
            pitch=(best[-1]-best[0])/(count-1)
            mids=[best[0]+i*pitch for i in range(count)]
        if count>1 and pitch<m+2*c+m: raise ValueError("Requested count cannot fit supported region with minimum web.")
    maxw=min(span/count/2,pitch-2*c-m) if count>1 else span/2
    if maxw<m: raise ValueError("Requested count leaves insufficient web.")
    av=a.copy(); bv=b.copy()
    for mid in mids:
        if not supported(mid,m): raise ValueError("Finger centre lacks backing; reduce count or depth.")
        lo=m; hi=maxw
        if supported(mid,hi): lo=hi
        else:
            for _ in range(16):
                q=(lo+hi)/2
                if supported(mid,q): lo=q
                else: hi=q
        l=mid-lo/2; h=mid+lo/2
        tab=box(n,u,v,(x-sg*eps,x+sg*depth),(l,h),vr)
        cut=box(n,u,v,(x-sg*eps,x+sg*(depth+c)),(l-c,h+c),vr)
        av=av.fuse(tab); bv=bv.cut(cut)
    return solid(av.removeSplitter()),solid(bv.removeSplitter())

def validate_parts(source,parts):
    for p in parts:
        solid(p)
        if p.cut(source).Volume>max(TOL,source.Volume*1e-8): raise ValueError("Part protrudes beyond original envelope.")
    for a,b in itertools.combinations(parts,2):
        if a.common(b).Volume>TOL: raise ValueError("Inter-component collision.")
    if sum(q.Volume for q in parts)>source.Volume+TOL: raise ValueError("Output volume exceeds source.")

def plane_joint(s,p,count,depth,c,style,m):
    a,b=raw_local(s,p)
    if style=="Finger": a,b=adaptive_fingers(a,b,count,depth,c,m)
    else: a,b=make_extended(a,b,count,depth,c,style,m)
    out=tuple(transformed(q,p) for q in (a,b))
    validate_parts(s,out)
    if style not in ("Sliding dovetail","Snap hook (experimental)"):
        if not path_clear(out[1],[out[0]],p.Rotation.multVec(App.Vector(1,0,0)),depth+1):
            raise ValueError("Sampled normal insertion obstructed.")
    return out

def path_clear(moving,stationary,direction,distance):
    # Sampled rigid translation, not a continuous swept-volume certificate.
    direction=vector(direction); direction.normalize()
    for i in range(1,25):
        q=moving.copy(); q.translate(direction*(distance*i/24))
        if any(q.common(s).Volume>TOL for s in stationary): return False
    return True

def travel(source):
    b=source.BoundBox
    return math.sqrt(b.XLength**2+b.YLength**2+b.ZLength**2)+5

def three_joint(s,p1,p2,count,depth,c,m):
    # Plane 2 splits the negative half of plane 1. Reject if the second
    # cut redistributes any first-joint tab/socket material across that plane.
    raw_a,raw_b=raw_split(s,p1)
    raw_c,raw_d=raw_split(raw_a,p2)
    a,b=plane_joint(s,p1,count,depth,c,"Finger",m)
    changed=a.cut(raw_a).fuse(raw_a.cut(a))
    if not changed.isNull() and changed.Volume>TOL:
        q=transformed(changed,p2.inverse())
        if q.BoundBox.XMax>TOL: raise ValueError("Second plane intersects or isolates first joint; reposition planes.")
    core,arm=plane_joint(a,p2,count,depth,c,"Finger",m)
    parts=(core,b,arm)
    validate_parts(s,parts)
    n1=p1.Rotation.multVec(App.Vector(1,0,0)); n2=p2.Rotation.multVec(App.Vector(1,0,0))
    dist=travel(s)
    if path_clear(b,[core],n1,dist) and path_clear(arm,[core,b],n2,dist): order="A -> B -> C"
    elif path_clear(arm,[core],n2,dist) and path_clear(b,[core,arm],n1,dist): order="A -> C -> B"
    else: raise ValueError("No sampled assembly sequence with A fixed and B/C translating along plane normals.")
    return parts,order
