"""KPB Interlock V0.8 rectangular enclosure geometry. Lengths in mm."""
import math,itertools
import FreeCAD as App
import Part
from kpb_interlock_v07 import solid,validate_parts,transformed
from kpb_interlock_geometry import TOL,bounds

MODES=["Six panels - all edges","Six panels - plain removable top","Five panels - open top"]
NAMES=["Left","Right","Front","Rear","Bottom","Top"]
# Wall keys: axis, sign; higher axis owns overlaps.
KEYS=[(0,-1),(0,1),(1,-1),(1,1),(2,-1),(2,1)]
def box(r):
    return Part.makeBox(*(b-a for a,b in r),App.Vector(*(a for a,b in r)))
def within(s,q):
    return abs(s.common(q).Volume-q.Volume)<=max(TOL,q.Volume*1e-7)
def norm(k):
    v=[0.,0.,0.]; v[k[0]]=k[1]; return App.Vector(*v)
def band(r,t,k):
    a,b=r[k[0]]
    return (a,a+t) if k[1]<0 else (b-t,b)
def inner(r,t,axis,keys):
    a,b=r[axis]
    return a+(t if (axis,-1) in keys else 0),b-(t if (axis,1) in keys else 0)
def infer_thickness(source):
    # Detect plausible common wall thickness from axis-aligned planar faces.
    r=bounds(source); candidates=[]
    for f in source.Faces:
        if not isinstance(f.Surface,Part.Plane): continue
        n=f.normalAt(0,0); axis=max(range(3),key=lambda i:abs(n[i]))
        if abs(n[axis])<.999999: continue
        c=f.CenterOfMass[axis]
        for edge in r[axis]:
            d=abs(c-edge)
            if .4<=d<min(b-a for a,b in r)/2-TOL: candidates.append(round(d,4))
    if not candidates: return 3.
    return max(set(candidates),key=lambda d:(candidates.count(d),-d))

def panelise(source,t,mode):
    solid(source); r=bounds(source); t=float(t)
    if mode not in MODES or not math.isfinite(t) or t<=0 or 2*t>=min(b-a for a,b in r): raise ValueError("Invalid wall thickness or enclosure dimensions.")
    keys=KEYS[:5] if mode==MODES[2] else KEYS[:]
    cavity=box([inner(r,t,i,keys) for i in range(3)])
    if source.common(cavity).Volume>max(TOL,source.Volume*1e-8):
        raise ValueError("Interior material extends beyond uniform wall slabs. Check wall thickness; internal bosses/solid boxes are not supported.")
    raw={}
    for k in keys:
        ax,_=k; rr=list(r); rr[ax]=band(r,t,k)
        for i in range(ax+1,3): rr[i]=inner(r,t,i,keys)
        try: raw[k]=solid(source.common(box(rr)).removeSplitter())
        except Exception: raise ValueError("Missing or disconnected "+NAMES[KEYS.index(k)]+" wall. Check mode and thickness.")
    if abs(sum(s.Volume for s in raw.values())-source.Volume)>max(TOL,source.Volume*1e-8): raise ValueError("Wall partition does not preserve source volume.")
    return r,keys,raw

def clear_path(moving,others,direction,distance,t,c):
    # Dense near-contact samples plus longer extraction samples; not swept volume proof.
    ds=sorted(set([min(distance,x) for x in (0.001,.025,.1,.25,.5,1.,t/2,t,t+c,t+1)] + [distance*i/16 for i in range(1,17)]))
    for d in ds:
        q=moving.copy(); q.translate(direction*d)
        for s in others:
            if q.BoundBox.intersect(s.BoundBox) and q.common(s).Volume>TOL: return False
    return True

def assembly(parts,keys,t,c,source):
    # Try connected-first ordering, then alternative order. Cache pairwise paths.
    b=source.BoundBox
    for s in parts.values(): b.add(s.BoundBox)
    dist=math.sqrt(b.XLength**2+b.YLength**2+b.ZLength**2)+1
    cache={}
    def ok(k,j):
        key=(k,j)
        if key not in cache: cache[key]=clear_path(parts[k],[parts[j]],norm(k),dist,t,c)
        return cache[key]
    def search(order,remaining):
        if not remaining:return order
        for k in remaining:
            if order and not any(k[0]!=j[0] for j in order):continue
            if all(ok(k,j) for j in order):
                found=search(order+[k],[i for i in remaining if i!=k])
                if found:return found
        return None
    preference=[k for k in [(0,-1),(1,-1),(0,1),(1,1),(2,-1),(2,1)] if k in keys]
    return search([],preference)

def enclosure(source,t,pitch,c,m,mode=MODES[0],corner=0.,inward=None):
    t,pitch,c,m,corner=map(float,(t,pitch,c,m,corner))
    inward=c if inward is None else float(inward)
    if not math.isfinite(corner+inward) or min(corner,inward)<0: raise ValueError('Invalid corner setback or inward clearance.')
    if not math.isfinite(t+pitch+c+m) or min(pitch,m)<=0 or c<0 or t<m: raise ValueError("Invalid pitch, clearance or minimum feature.")
    r,keys,raw=panelise(source,t,mode)
    parts={k:s.copy() for k,s in raw.items()}
    edge_counts=[]; skipped=0; eps=min(.01,t/10)
    protected={k:[] for k in keys}
    for low,owner in itertools.combinations(keys,2):
        i,si=low; j,sj=owner
        if i==j:continue
        if mode==MODES[1] and owner==(2,1):continue
        k=3-i-j
        # Leave all three-way corners under original ownership; reserve minimum web.
        start,end=inner(r,t,k,keys)
        start+=m+c+corner; end-=m+c+corner; span=end-start
        if span<2*m+2*c: raise ValueError("Insufficient usable length at an enclosure edge.")
        count=max(1,min(50,int(round(span/pitch))))
        while count>1 and span/count<2*m+2*c: count-=1
        step=span/count; width=min(step*.5,step-2*c-m)
        if width<m: raise ValueError("Finger width below minimum feature.")
        used=0
        for n in range(count):
            mid=start+(n+.5)*step; lo,hi=mid-width/2,mid+width/2
            rr=list(r); rr[i]=band(r,t,low); rr[j]=band(r,t,owner); rr[k]=(lo,hi)
            tab=box(rr)
            root=list(rr); a,b=rr[j]
            root[j]=(b,b+eps) if sj<0 else (a-eps,a)
            cutter=list(rr); a,b=rr[i]
            cutter[i]=(a,b+inward) if si<0 else (a-inward,b)
            cutter[k]=(lo-c,hi+c)
            cutter=box(cutter)
            # Reserve material on the interior side of the slot and both ends.
            support=list(rr); a,b=rr[i]
            support[i]=(a,b+inward+m) if si<0 else (a-inward-m,b)
            support[k]=(lo-c-m,hi+c+m)
            if not within(raw[low],box(root)) or not within(raw[owner],box(support)):
                skipped+=1;continue
            root_solid=box(root)
            backing=box(support).cut(cutter)
            if not within(parts[low],root_solid) or not within(parts[owner],backing) or not within(parts[owner],cutter):
                skipped+=1;continue
            if any(cutter.common(p).Volume>TOL for p in protected[owner]):
                skipped+=1;continue
            protected[low].append(root_solid)
            protected[owner].append(backing)
            parts[low]=parts[low].fuse(tab)
            parts[owner]=parts[owner].cut(cutter)
            used+=1
        if used==0: raise ValueError("No supported finger on "+NAMES[KEYS.index(low)]+" / "+NAMES[KEYS.index(owner)]+" edge. Adjust pitch or geometry.")
        edge_counts.append((NAMES[KEYS.index(low)],NAMES[KEYS.index(owner)],used))
    parts={k:solid(v.removeSplitter()) for k,v in parts.items()}
    out=[parts[k] for k in keys]; validate_parts(source,out)
    order=assembly(parts,keys,t,max(c,inward),source)
    if not order: raise ValueError("No connected sampled normal-insertion sequence found. Try a removable top or different pitch.")
    return out,{"edges":edge_counts,"skipped":skipped,"order":[NAMES[KEYS.index(k)] for k in order]}
