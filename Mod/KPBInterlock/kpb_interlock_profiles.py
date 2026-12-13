"""Through-thickness mating profiles for orthogonal wall assemblies."""
import math,itertools
import FreeCAD as App
import Part
from kpb_interlock_enclosure import box, norm, clear_path, KEYS,NAMES
from kpb_interlock_geometry import TOL

STYLES=["Finger","Dovetail","Puzzle piece","T-shaped","Tapered key","Tongue and groove","No joint"]
def edge_id(a,b):
    return NAMES[KEYS.index(a)]+" / "+NAMES[KEYS.index(b)]
def contacts(raw,keys):
    result=[]
    for a,b in itertools.combinations(keys,2):
        if a[0]==b[0]:continue
        axis=b[0];area=0.
        for f in raw[a].Faces:
            if not isinstance(f.Surface,Part.Plane) or abs(f.normalAt(0,0)[axis])<.999999:continue
            for g in raw[b].Faces:
                if not isinstance(g.Surface,Part.Plane) or abs(g.normalAt(0,0)[axis])<.999999:continue
                if abs(f.CenterOfMass[axis]-g.CenterOfMass[axis])<1e-5:area+=f.common(g).Area
        if area>1e-5:result.append((a,b))
    return result

def profile(style,i,j,k,si,sj,ib,jb,mid,width,depth,c,m):
    """Construct matching tab and clearance cutter. Profile lies in j-k plane;
    extrusion through i permits transverse insertion of undercuts."""
    eps=.01
    seam=jb[1] if sj<0 else jb[0]; sign=-1 if sj<0 else 1
    def point(x,y,z):
        v=[0.,0.,0.];v[i]=z;v[j]=seam+sign*x;v[k]=mid+y
        return App.Vector(*v)
    def rect(x0,x1,y0,y1,ia):
        r=[None]*3;r[i]=ia;r[j]=tuple(sorted((seam+sign*x0,seam+sign*x1)));r[k]=(mid+y0,mid+y1)
        return box(r)
    def poly(points,ia):
        vs=[point(x,y,ia[0]) for x,y in points];vs.append(vs[0])
        return Part.Face(Part.makePolygon(vs)).extrude(point(0,0,ia[1])-point(0,0,ia[0]))
    def disk(x,r,ia):
        v=[0.,0.,0.];v[i]=1
        return Part.makeCylinder(r,ia[1]-ia[0],point(x,0,ia[0]),App.Vector(*v))
    ic=(ib[0],ib[1]+c) if si<0 else (ib[0]-c,ib[1])
    w=width/2
    if style in ("Finger","Tongue and groove"):
        neck=width
        tab=rect(-eps,depth,-w,w,ib);cut=rect(0,depth+c,-w-c,w+c,ic)
    elif style=="Dovetail":
        neck=max(m,width*.55);nw=neck/2
        if w-nw<.1 or depth<m:raise ValueError("Dovetail needs wider pitch or depth.")
        slope=(w-nw)/depth;extra=c*math.sqrt(1+slope*slope)
        tab=poly([(-eps,-nw),(0,-nw),(depth,-w),(depth,w),(0,nw),(-eps,nw)],ib)
        cut=poly([(0,-nw-extra),(depth+c,-w-extra-slope*c),(depth+c,w+extra+slope*c),(0,nw+extra)],ic)
    elif style=="T-shaped":
        neck=max(m,width*.48);nw=neck/2
        if w-nw<.1 or depth<2*m:raise ValueError("T-shaped joint needs wider pitch or depth.")
        d=depth*.55
        tab=rect(-eps,depth,-nw,nw,ib).fuse(rect(d,depth,-w,w,ib))
        cut=rect(0,depth+c,-nw-c,nw+c,ic).fuse(rect(max(0,d-c),depth+c,-w-c,w+c,ic))
    elif style=="Tapered key":
        # Straight narrow stem, inclined shoulders, straight wide head.
        # The photograph establishes the silhouette, not precise proportions.
        neck=max(m,width*.48);nw=neck/2
        a=depth*.30;b=depth*.65
        if min(a,depth-b,w-nw)<m-1e-7 or b-a<.1:
            raise ValueError("Tapered key needs greater width or depth for minimum feature.")
        tab=poly([(-eps,-nw),(a,-nw),(b,-w),(depth,-w),(depth,w),(b,w),(a,nw),(-eps,nw)],ib)
        slope=(w-nw)/(b-a)
        # Mitered normal offset of neck, shoulder and head; cap at depth+c.
        shift=(c-c*math.sqrt(1+slope*slope))/slope
        def half(x):return min(w+c,max(nw+c,nw+slope*(x-a)+c*math.sqrt(1+slope*slope)))
        xs=sorted(set([0.,depth+c]+[x for x in (a+shift,b+shift) if 0<x<depth+c]))
        lower=[(x,-half(x)) for x in xs]
        cut=poly(lower+[(x,-y) for x,y in reversed(lower)],ic)
    elif style=="Puzzle piece":
        radius=min(w,depth*.43);neck=max(m,radius*1.15);nw=neck/2
        if radius-nw<.1 or depth<2*m:raise ValueError("Puzzle piece needs wider pitch or depth.")
        centre=depth-radius
        tab=rect(-eps,centre,-nw,nw,ib).fuse(disk(centre,radius,ib))
        cut=rect(0,centre+c,-nw-c,nw+c,ic).fuse(disk(centre,radius+c,ic))
        # Widen the clearance stem to guarantee the cavity covers the tab.
    else:raise ValueError("Unsupported joint profile "+style)
    root=rect(-eps,0,-neck/2,neck/2,ib)
    return tab.removeSplitter(),cut.removeSplitter(),root

def assembly_directions(parts,keys,t,c,source,edges):
    """Sample normal and transverse translations; return order and extraction vectors."""
    bb=source.BoundBox;dist=math.sqrt(bb.XLength**2+bb.YLength**2+bb.ZLength**2)+1
    adjacency={k:set() for k in keys}
    for a,b in edges:adjacency[a].add(b);adjacency[b].add(a)
    cache={};failed=set()
    def ok(a,b,d):
        k=(a,b,d)
        if k not in cache:cache[k]=clear_path(parts[a],[parts[b]],norm(d),dist,t,c)
        return cache[k]
    def search(order,remaining):
        if not remaining:return order
        key=frozenset(remaining)
        if key in failed:return None
        for k in remaining:
            prior=[a for a,d in order]
            if prior and not adjacency[k].intersection(prior):continue
            dirs=[k]+[d for d in KEYS if d!=k]
            for direction in (dirs if prior else [k]):
                if all(ok(k,a,direction) for a in prior):
                    found=search(order+[(k,direction)],[a for a in remaining if a!=k])
                    if found:return found
                    # Remaining set is independent of previous extraction directions.
                    break
        failed.add(key);return None
    return search([],list(keys))
