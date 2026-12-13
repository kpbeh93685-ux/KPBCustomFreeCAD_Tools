"""Extended joint geometry. All coordinates in mm, axis-aligned top-level bodies."""
import FreeCAD as App
import Part, math
TOL=1e-5
STYLES=["Finger","Corner finger","Sliding dovetail","Tongue and groove","Snap hook (experimental)"]
def solid(s):
    if s.isNull() or not s.isValid() or len(s.Solids)!=1:
        raise ValueError("One valid solid is required per body.")
    return s
def bounds(s):
    b=s.BoundBox
    return [(b.XMin,b.XMax),(b.YMin,b.YMax),(b.ZMin,b.ZMax)]
def box(n,u,v,nn,uu,vv):
    lo=[0.]*3; hi=[0.]*3
    for i,r in ((n,nn),(u,uu),(v,vv)): lo[i],hi[i]=sorted(r)
    return Part.makeBox(*(hi[i]-lo[i] for i in range(3)),App.Vector(*lo))
def seam(a,b,matching=False,faces=None):
    """Determine a unique rectangular contact from actual opposed planar faces.
    Matching refers to the contact, not the bounding boxes of whole bodies.
    """
    solid(a); solid(b)
    if a.common(b).Volume>TOL: raise ValueError("Input bodies overlap.")
    aa,bb=bounds(a),bounds(b)
    fa=a.Faces; fb=b.Faces
    if faces:
        if len(faces)!=2 or not 1<=faces[0]<=len(fa) or not 1<=faces[1]<=len(fb):
            raise ValueError("Selected face no longer exists.")
        fa=[fa[faces[0]-1]]; fb=[fb[faces[1]-1]]
    hits=[]
    for f in fa:
        if not isinstance(f.Surface,Part.Plane): continue
        uv=f.ParameterRange; normal=f.normalAt((uv[0]+uv[1])/2,(uv[2]+uv[3])/2)
        n=max(range(3),key=lambda k:abs(normal[k]))
        if abs(abs(normal[n])-1)>1e-8: continue
        sg=1 if normal[n]>0 else -1
        x=f.CenterOfMass[n]
        for g in fb:
            if not isinstance(g.Surface,Part.Plane): continue
            if abs(g.CenterOfMass[n]-x)>TOL: continue
            uv=g.ParameterRange; other=g.normalAt((uv[0]+uv[1])/2,(uv[2]+uv[3])/2)
            if normal.dot(other)>-1+1e-8: continue
            common=f.common(g)
            for contact in common.Faces:
                if contact.Area<=TOL: continue
                rb=bounds(contact); ts=[k for k in range(3) if k!=n]
                u=max(ts,key=lambda k:rb[k][1]-rb[k][0]); v=next(k for k in ts if k!=u)
                ur,vr=rb[u],rb[v]
                area=(ur[1]-ur[0])*(vr[1]-vr[0])
                if area<=TOL or abs(contact.Area-area)>max(TOL,area*1e-7):
                    raise ValueError("Contact must be a single axis-aligned rectangular region without holes.")
                hits.append((n,sg,x,u,v,ur,vr,aa,bb))
    if len(hits)!=1: raise ValueError("Require one rectangular planar mating region; select two faces if multiple regions exist.")
    return hits[0]
def covered(s,t):
    if abs(s.common(t).Volume-t.Volume)>max(TOL,t.Volume*1e-7):
        raise ValueError("Joint crosses an opening or unsupported material.")
def prism(n,u,v,x,sign,points,vr):
    vs=[]
    for q,w in points:
        p=[0.]*3; p[n]=x+sign*q; p[u]=w; p[v]=vr[0]; vs.append(App.Vector(*p))
    direction=[0.]*3; direction[v]=vr[1]-vr[0]
    return Part.Face(Part.makePolygon(vs+[vs[0]])).extrude(App.Vector(*direction))
def moved(s,axis,delta):
    q=s.copy(); v=[0.]*3; v[axis]=delta; q.translate(App.Vector(*v)); return q
def check_motion(a,b,axis,delta):
    # Discrete collision samples; not a continuous swept-volume proof.
    for i in range(1,25):
        if moved(a,axis,delta*i/24).common(b).Volume>TOL:
            raise ValueError("Sampled rigid assembly path obstructed.")
def make_extended(a,b,count,depth,clearance,style,minwall=.8,faces=None):
    n,sg,x,u,v,ur,vr,aa,bb=seam(a,b,style in ("Finger","Sliding dovetail","Tongue and groove","Snap hook (experimental)"),faces)
    depth=float(depth); c=float(clearance); count=int(count); m=float(minwall)
    if style not in STYLES or not 1<=count<=50 or not math.isfinite(depth+c+m) or depth<=0 or c<0 or m<=0:
        raise ValueError("Invalid joint parameters.")
    span=ur[1]-ur[0]; thick=vr[1]-vr[0]; receiver=(bb[n][1]-x) if sg==1 else (x-bb[n][0])
    if thick<m: raise ValueError("Contact thickness below minimum feature size.")
    if depth>receiver+TOL: raise ValueError("Tab depth exceeds receiver thickness.")
    through=style=="Corner finger" and abs(depth-receiver)<TOL
    if not through and receiver-depth-c<m: raise ValueError("Receiver back wall below minimum; corner permits exact through joint.")
    eps=min(.001,depth/10,(x-aa[n][0] if sg==1 else aa[n][1]-x)/10)
    av=a.copy(); bv=b.copy(); pitch=span/count
    if style=="Tongue and groove":
        count=1; pitch=span
    if style=="Snap hook (experimental)":
        if thick<4*m or depth<8*m: raise ValueError("Snap hook needs thicker material and a longer beam.")
    for i in range(count):
        mid=ur[0]+(i+.5)*pitch
        w=pitch/2
        if style=="Tongue and groove": w=span-2*(m+c)
        if style=="Sliding dovetail": w=pitch*.40
        if w<m or pitch-w-2*c<m: raise ValueError("Tab or remaining web below minimum.")
        if style=="Finger":
            # For mitres and tapering profiles, retain the requested depth and
            # back wall, narrowing individual fingers symmetrically if necessary.
            def fits(width):
                lo=mid-width/2; hi=mid+width/2
                root_test=box(n,u,v,(x-sg*eps,x),(lo,hi),vr)
                support=box(n,u,v,(x,x+sg*(depth+c+m+.01)),(lo-c-.01,hi+c+.01),vr)
                try:
                    covered(a,root_test); covered(b,support)
                    return True
                except ValueError:
                    return False
            if not fits(w):
                if not fits(m):
                    raise ValueError("Insufficient material for a finger at this position. Reduce tab depth/count or move the cut.")
                lo=m; hi=w
                for step in range(16):
                    trial=(lo+hi)/2
                    if fits(trial): lo=trial
                    else: hi=trial
                w=lo
        l=mid-w/2; h=mid+w/2
        t=vr; cutv=vr
        if style=="Tongue and groove":
            t=(vr[0]+thick/3,vr[1]-thick/3)
            cutv=(t[0]-c,t[1]+c)
            if min(t[1]-t[0],cutv[0]-vr[0],vr[1]-cutv[1])<m: raise ValueError("Tongue or groove sidewall below minimum.")
        root=box(n,u,v,(x-sg*eps,x),(l,h),t)
        end=depth+c
        if style=="Sliding dovetail":
            flare=min(depth*.35,pitch*.12)
            if flare<=c or pitch-w-2*flare-2*c<m: raise ValueError("Dovetail shoulder or web too small.")
            tab=prism(n,u,v,x,sg,[(-eps,l),(-eps,h),(0,h),(depth,h+flare),(depth,l-flare),(0,l)],t)
            cutter=prism(n,u,v,x,sg,[(-eps,l-c),(-eps,h+c),(0,h+c),(end,h+flare+c),(end,l-flare-c),(0,l-c)],t)
            # Keep the cutter wider than the tab at all depths, including the end-clearance extension.
            if tab.common(cutter).Volume<tab.Volume-TOL: raise ValueError("Dovetail cavity too small; increase clearance.")
        elif style=="Snap hook (experimental)":
            beam=max(m,thick*.24); hook=max(.35,m*.45); lift=hook+c
            if 1.5*beam*lift/(depth*.75)**2>.025: raise ValueError("Nominal beam strain exceeds 2.5% screening threshold; increase depth.")
            base=vr[0]+m+c+lift; top=base+beam
            if top+hook+c+m>vr[1]: raise ValueError("Insufficient hook pocket wall.")
            t=(base,top)
            root=box(n,u,v,(x-sg*eps,x),(l,h),t)
            beamshape=box(n,u,v,(x-sg*eps,x+sg*depth),(l,h),t)
            # Ramp along insertion direction, abrupt rear shoulder for retention.
            barb=prism(n,v,u,x,sg,[(depth*.70,top),(depth*.70,top+hook),(depth,top)],(l,h))
            tab=beamshape.fuse(barb)
            channel=box(n,u,v,(x-sg*eps,x+sg*end),(l-c,h+c),(base-lift-c,top+c))
            pocket=box(n,u,v,(x+sg*(depth*.70-c),x+sg*end),(l-c,h+c),(top-c,top+hook+c))
            cutter=channel.fuse(pocket)
        else:
            tab=box(n,u,v,(x-sg*eps,x+sg*depth),(l,h),t)
            cutter=box(n,u,v,(x-sg*eps,x+sg*end),(l-c,h+c),cutv)
        covered(a,root)
        # Restrict support check to receiver side and depth, permitting designed through-slot.
        slab=box(n,u,v,(x,x+sg*min(end,receiver)),(bb[u][0],bb[u][1]),(bb[v][0],bb[v][1]))
        inside=cutter.common(slab)
        covered(b,inside)
        if not through:
            # Verify local material behind the actual connector, not just global extent.
            cb=bounds(inside)
            back=box(n,u,v,(x+sg*end,x+sg*(end+m)),cb[u],cb[v])
            covered(b,back)
        if tab.cut(a.fuse(b)).Volume>TOL: raise ValueError("Connector protrudes outside receiver envelope.")
        av=av.fuse(tab); bv=bv.cut(cutter)
    av=solid(av.removeSplitter()); bv=solid(bv.removeSplitter())
    if av.common(bv).Volume>TOL: raise ValueError("Final joint collision.")
    if style=="Sliding dovetail":
        # At least one end must be accessible; test both directions.
        dist=max(aa[v][1]-bb[v][0],bb[v][1]-aa[v][0])+1
        for direction in (-1,1):
            try: check_motion(av,bv,v,dist*direction); break
            except ValueError: pass
        else: raise ValueError("No unobstructed sampled dovetail sliding direction.")
    elif style!="Snap hook (experimental)":
        check_motion(av,bv,n,-sg*(depth+1))
    return av,bv
def split_pair(s,axis,fraction,count,depth,clearance,style,minwall):
    solid(s); axis=int(axis); fraction=float(fraction)
    if axis not in (0,1,2) or not .05<=fraction<=.95: raise ValueError("Split position must be 5 to 95 percent.")
    b=bounds(s); u,v=[i for i in range(3) if i!=axis]
    l,h=b[axis]; cut=l+fraction*(h-l)
    a=solid(s.common(box(axis,u,v,(l-1,cut),(b[u][0]-1,b[u][1]+1),(b[v][0]-1,b[v][1]+1))))
    r=solid(s.common(box(axis,u,v,(cut,h+1),(b[u][0]-1,b[u][1]+1),(b[v][0]-1,b[v][1]+1))))
    return make_extended(a,r,count,depth,clearance,style,minwall)

def oriented(s,angle):
    r=App.Rotation(App.Vector(0,0,1),float(angle))
    q=s.copy()
    q.Placement=App.Placement(App.Vector(),r.inverted()).multiply(q.Placement)
    return q,r

def angled_split(s,axis,fraction,count,depth,clearance,style,minwall,angle=0.0):
    if not math.isfinite(float(angle)): raise ValueError("Invalid cut angle.")
    if abs(angle)<1e-10:
        return split_pair(s,axis,fraction,count,depth,clearance,style,minwall)
    if axis==2: raise ValueError("In-plane rotation does not change a Z-normal split.")
    q,r=oriented(s,angle)
    a,b=split_pair(q,axis,fraction,count,depth,clearance,style,minwall)
    for part in (a,b):
        part.Placement=App.Placement(App.Vector(),r).multiply(part.Placement)
    return solid(a),solid(b)
