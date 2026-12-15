"""Continuous lattice over convex prismatic planar and cylindrical wall strips."""
import math
import FreeCAD as App
import Part
from kpb_wrapped_patterns import PATTERNS,layout,outlines
from kpb_mesh_core import auto_depth, source_shape, reference_shapes, geometry, inner_regions
V=App.Vector
EPS=1e-5

def unit(v):
    if v.Length<EPS:raise ValueError("Degenerate direction.")
    return v/v.Length

def normal(f):
    if not isinstance(f.Surface,Part.Plane):raise ValueError("Multi-surface mode currently requires planar side walls.")
    u0,u1,v0,v1=f.ParameterRange
    return unit(f.normalAt((u0+u1)/2,(v0+v1)/2))

def same(a,b):return (a-b).Length<EPS

def local_depth(face,source):
    n=normal(face);p=face.CenterOfMass
    candidates=[]
    for g in source.Faces:
        if not isinstance(g.Surface,Part.Plane) or normal(g).dot(n)>-.999999:continue
        d=(p-g.CenterOfMass).dot(n)
        if d<=EPS:continue
        q=p-n*d
        if g.distToShape(Part.Vertex(q))[0]>EPS:continue
        probe=min(.001,d/10)
        if source.isInside(q+n*probe,EPS,True) and not source.isInside(q-n*probe,EPS,True):
            candidates.append((d,g))
    return min(candidates,key=lambda x:x[0]) if candidates else (0.,None)

def cylinder_depth(q,source,z):
    """Match inner arc by its endpoint radial directions, not by concentricity."""
    c=q["c"];R=q["R"];h=(q["zhi"]-q["zlo"])/2
    base=c.Center+z*(q["zlo"]-c.Center.dot(z))
    candidates=[]
    for g in source.Faces:
        gs=g.Surface
        if not isinstance(gs,Part.Cylinder) or abs(abs(gs.Axis.dot(z))-1)>EPS:continue
        a,b,v0,v1=g.ParameterRange
        if abs((b-a)-q["w"]/R)>EPS:continue
        m=(a+b)/2
        radial=unit(gs.value(m,0)-gs.Center)
        if g.normalAt(m,(v0+v1)/2).dot(radial)>-.999:continue
        normals=[unit(gs.value(u,0)-gs.Center) for u in (a,b)]
        if not ((normals[0].dot(q["n0"])>1-EPS and normals[1].dot(q["n1"])>1-EPS) or (normals[1].dot(q["n0"])>1-EPS and normals[0].dot(q["n1"])>1-EPS)):continue
        inner_base=gs.Center+z*(q["zlo"]-gs.Center.dot(z))
        shift=inner_base-base
        dr=gs.Radius-R
        off0=shift+q["n0"]*dr;off1=shift+q["n1"]*dr
        d0=-off0.dot(q["n0"]);d1=-off1.dot(q["n1"])
        if min(d0,d1)<=EPS or abs(d0-d1)>EPS:continue
        target=inner_base+z*h+q["n"]*gs.Radius
        if g.distToShape(Part.Vertex(target))[0]>EPS:continue
        probe=min(.001,d0/10)
        if not source.isInside(target+q["n"]*probe,EPS,True) or source.isInside(target-q["n"]*probe,EPS,True):continue
        candidates.append((d0,g,shift,dr,off0,off1))
    if not candidates:return 0.,None
    d,g,shift,dr,off0,off1=min(candidates,key=lambda x:x[0])
    q.update(inner_shift=shift,inner_dr=dr,inner_radius=R+dr,inner_depth=d,inner_left=off0/d,inner_right=off1/d)
    return d,g

def strip(faces,source):
    if not 2<=len(faces)<=20:raise ValueError("Select 2–20 adjacent exterior wall faces.")
    if len(source.Solids)!=1 or not source.isValid():raise ValueError("One valid solid source is required.")
    if any(not isinstance(f.Surface,(Part.Plane,Part.Cylinder)) for f in faces):
        raise ValueError("Select planar walls, planar chamfers and cylindrical corner fillets.")
    # Find a shared edge to infer the longitudinal axis.
    axes=[]
    for i,f in enumerate(faces):
        for g in faces[i+1:]:
            for e in f.Edges:
                for h in g.Edges:
                    if e.isSame(h) or (len(e.Vertexes)==len(h.Vertexes)==2 and abs(e.Length-h.Length)<EPS and e.distToShape(h)[0]<EPS and all(any(same(v.Point,w.Point) for w in h.Vertexes) for v in e.Vertexes)):
                        if len(e.Vertexes)==2:
                            q=e.Vertexes[1].Point-e.Vertexes[0].Point
                            if abs(e.Length-q.Length)<EPS:axes.append(unit(q))
    if not axes:raise ValueError("Selected faces must share an edge.")
    z=axes[0]
    # Deterministic sign, independent of edge orientation.
    if z[max(range(3),key=lambda k:abs(z[k]))]<0:z=-z
    if any(abs(abs(a.dot(z))-1)>EPS for a in axes):
        raise ValueError("Select a prismatic strip: shared edges must be parallel to one common axis.")
    rows=[]
    for f in faces:
        pts=[v.Point for v in f.Vertexes]
        if len(f.Wires)!=1 or len(pts)!=4 or len(f.Edges)!=4:
            raise ValueError("Select untrimmed side faces without holes, including the chamfer or fillet faces.")
        zlo=min(p.dot(z) for p in pts);zhi=max(p.dot(z) for p in pts);h=zhi-zlo
        if isinstance(f.Surface,Part.Plane):
            n=normal(f)
            if abs(n.dot(z))>EPS:raise ValueError("All planar walls must run along the common axis.")
            t=unit(z.cross(n))
            xlo=min(p.dot(t) for p in pts);xhi=max(p.dot(t) for p in pts);w=xhi-xlo
            if min(w,h)<EPS or abs(f.Area-w*h)>max(EPS,f.Area*1e-7):
                raise ValueError("Planar side faces must be rectangular.")
            start=min(pts,key=lambda p:abs(p.dot(z)-zlo)+abs(p.dot(t)-xlo))
            end=start+t*w
            rows.append(dict(f=f,n=n,n0=n,n1=n,t=t,t0=t,t1=t,start=start,end=end,w=w,zlo=zlo,zhi=zhi,kind="plane"))
        else:
            c=f.Surface;u0,u1,v0,v1=f.ParameterRange
            if abs(abs(c.Axis.dot(z))-1)>EPS or not EPS<u1-u0<math.pi-EPS:
                raise ValueError("Corner fillets must be convex cylindrical arcs below 180 degrees along the common axis.")
            R=c.Radius;w=R*(u1-u0)
            if abs(f.Area-w*h)>max(EPS,f.Area*1e-6):raise ValueError("Fillet must be an untrimmed cylindrical strip.")
            nmid=unit(c.value((u0+u1)/2,0)-c.Center)
            if f.normalAt((u0+u1)/2,(v0+v1)/2).dot(nmid)<.999:
                raise ValueError("Concave/inner cylindrical faces are not supported.")
            mid=(u0+u1)/2
            usign=1 if (c.value(mid+1e-5,0)-c.value(mid,0)).dot(z.cross(nmid))>0 else -1
            sign=1 if (c.value(mid,1)-c.value(mid,0)).dot(z)>0 else -1
            ua,ub=(u0,u1) if usign>0 else (u1,u0)
            vb=(zlo-c.Center.dot(z))*sign
            start=c.value(ua,vb);end=c.value(ub,vb)
            n0=unit(c.value(ua,0)-c.Center);n1=unit(c.value(ub,0)-c.Center)
            rows.append(dict(f=f,n=nmid,n0=n0,n1=n1,t0=z.cross(n0),t1=z.cross(n1),start=start,end=end,w=w,zlo=zlo,zhi=zhi,kind="cylinder",c=c,ua=ua,sign=sign,usign=usign,vb=vb,R=R))
    if any(abs(q["zlo"]-rows[0]["zlo"])>EPS or abs(q["zhi"]-rows[0]["zhi"])>EPS for q in rows):
        raise ValueError("Selected walls must have matching axial extents.")
    nxt={};prev={}
    for i,a in enumerate(rows):
        for j,b in enumerate(rows):
            if i!=j and same(a["end"],b["start"]):
                if i in nxt or j in prev:raise ValueError("Ambiguous wall connection.")
                nxt[i]=j;prev[j]=i
                if a["t1"].dot(b["n0"])<-EPS or a["n1"].dot(b["n0"])<-.98:
                    raise ValueError("Concave or nearly folded-back corners are not yet supported.")
    roots=[i for i in range(len(rows)) if i not in prev]
    closed=not roots
    if not closed and len(roots)!=1:raise ValueError("Choose a single connected chain of walls.")
    k=min(range(len(rows)),key=lambda i:tuple(rows[i]["start"])) if closed else roots[0]
    order=[]
    while k not in order:
        order.append(k)
        if k not in nxt:break
        k=nxt[k]
    if len(order)!=len(rows) or (closed and nxt[order[-1]]!=order[0]):raise ValueError("Selected walls do not form one continuous strip.")
    out=[rows[i] for i in order]
    pos=0.
    for i,q in enumerate(out):
        q["x0"]=pos;pos+=q["w"];q["x1"]=pos
        for side,adj in (("left",out[i-1] if i or closed else None),("right",out[(i+1)%len(out)] if i+1<len(out) or closed else None)):
            n=q["n0"] if side=="left" else q["n1"]
            other=(adj["n1"] if side=="left" else adj["n0"]) if adj else n
            if adj and (q["kind"]=="cylinder" or adj["kind"]=="cylinder") and n.dot(other)<1-EPS:
                raise ValueError("Cylindrical transitions must meet their adjacent walls tangentially.")
            q[side]=-(n+other)/(1+n.dot(other))
    depths=[]
    for q in out:
        d,g=local_depth(q["f"],source) if q["kind"]=="plane" else cylinder_depth(q,source,z)
        depths.append(d)
        if g is not None:
            heights=[v.Point.dot(z)-q["zlo"] for v in g.Vertexes]
            q["inner_low"]=min(heights);q["inner_high"]=max(heights)
        else:q["inner_low"]=0.;q["inner_high"]=q["zhi"]-q["zlo"]
    # Match the planar transition boundaries to the real inner fillet tangent
    # points. Their displacement can contain a tangential component.
    for i,q in enumerate(out):
        if q["kind"]!="plane":continue
        for side,adj in (("left",out[i-1] if i or closed else None),("right",out[(i+1)%len(out)] if i+1<len(out) or closed else None)):
            if adj and adj["kind"]=="cylinder" and "inner_depth" in adj:
                q[side]=adj["inner_right" if side=="left" else "inner_left"]
    depth=depths[0] if min(depths)>EPS and max(depths)-min(depths)<EPS else 0.
    return out,z,pos,out[0]["zhi"]-out[0]["zlo"],closed,depth

def clip(points,axis,bound,greater):
    if not points:return []
    out=[]
    def inside(p):return p[axis]>=bound-1e-9 if greater else p[axis]<=bound+1e-9
    a=points[-1]
    for b in points:
        ia,ib=inside(a),inside(b)
        if ia!=ib:
            t=(bound-a[axis])/(b[axis]-a[axis])
            out.append(tuple(a[k]+t*(b[k]-a[k]) for k in (0,1)))
        if ib:out.append(b)
        a=b
    clean=[]
    for p in out:
        if not clean or math.dist(p,clean[-1])>1e-7:clean.append(p)
    if len(clean)>1 and math.dist(clean[0],clean[-1])<1e-7:clean.pop()
    return clean

def rectangle(points,x0,x1,y0,y1):
    for axis,bound,greater in ((0,x0,True),(0,x1,False),(1,y0,True),(1,y1,False)):
        points=clip(points,axis,bound,greater)
    return points

def area(p):
    return abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(p,p[1:]+p[:1])))/2 if len(p)>=3 else 0.

def wire(row,z,pts,depth):
    if row["kind"]=="cylinder":
        c=Part.Cylinder(row["c"])
        fraction=depth/row["inner_depth"]
        c.Center=c.Center+row["inner_shift"]*fraction
        c.Radius=row["R"]+row["inner_dr"]*fraction
        if c.Radius<=EPS:raise ValueError("Fillet radius must exceed wall thickness.")
        uv=[App.Base.Vector2d(row["ua"]+row["usign"]*(x-row["x0"])/row["R"],row["vb"]+row["sign"]*y) for x,y in pts]
        return Part.Wire([Part.Geom2d.Line2dSegment(a,b).toShape(c) for a,b in zip(uv,uv[1:]+uv[:1])])
    vs=[]
    for x,y in pts:
        s=(x-row["x0"])/row["w"]
        offset=row["left"]*(1-s)+row["right"]*s
        vs.append(row["start"]+row["t"]*(x-row["x0"])+z*y+offset*depth)
    return Part.makePolygon(vs+[vs[0]])

def tool(row,z,pts,d0,d1):
    q=Part.makeLoft([wire(row,z,pts,d0),wire(row,z,pts,d1)],True,True)
    if q.isNull() or not q.isValid() or len(q.Solids)!=1:raise ValueError("Invalid mitered cutter.")
    return q

def end_face(rows,z,source,upper):
    """Find the exterior planar cap whose outer wire matches the wall loop."""
    end=rows[0]["zhi" if upper else "zlo"]
    outward=z if upper else -z
    # Verify the cap outer boundary is the boundary of all the selected walls.
    boundary_edges=[]
    for row in rows:
        edges=[e for e in row["f"].Edges if all(abs(v.Point.dot(z)-end)<EPS for v in e.Vertexes)]
        if len(edges)!=1:raise ValueError("Could not identify a single end boundary on every wall.")
        boundary_edges.extend(edges)
    candidates=[]
    for f in source.Faces:
        if not isinstance(f.Surface,Part.Plane) or normal(f).dot(outward)<1-EPS:continue
        if abs(f.CenterOfMass.dot(z)-end)>EPS:continue
        if abs(f.OuterWire.Length-sum(e.Length for e in boundary_edges))>1e-4:continue
        if all(f.OuterWire.common(e).Length>=e.Length-1e-4 for e in boundary_edges):
            candidates.append(f)
    if len(candidates)!=1:raise ValueError("End cap must have one planar face spanning the selected outer perimeter.")
    return candidates[0]

def classify_selection(faces,source):
    """Return side indices, inferred cap flags and strip metadata.
    Do not silently discard unsupported or internal faces.
    """
    try:
        data=strip(faces,source)
        return list(range(len(faces))),False,False,data,False
    except ValueError as original:
        original_message=str(original)
    axes=[]
    for f in faces:
        if isinstance(f.Surface,Part.Plane):a=normal(f)
        elif isinstance(f.Surface,Part.Cylinder):a=unit(f.Surface.Axis)
        else:continue
        if not any(abs(a.dot(q))>1-EPS for q in axes):axes.append(a)
    valid=[]
    for axis in axes:
        ids=[];caps=[];unsupported=False
        for i,f in enumerate(faces):
            if isinstance(f.Surface,Part.Plane):
                dot=abs(normal(f).dot(axis))
                if dot<EPS:ids.append(i)
                elif dot>1-EPS:caps.append(i)
                else:unsupported=True;break
            elif isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Axis.dot(axis))>1-EPS:ids.append(i)
            else:unsupported=True;break
        if unsupported or len(ids)<2 or not 1<=len(caps)<=2:continue
        try:
            data=strip([faces[i] for i in ids],source)
            rows,z,width,height,closed,depth=data
            if not closed or abs(z.dot(axis))<1-EPS:continue
            top=bottom=False
            for i in caps:
                f=faces[i]
                upper=normal(f).dot(z)>0
                match=end_face(rows,z,source,upper)
                # IsSame may fail for copied/global reference shapes.
                if abs(f.Area-match.Area)>max(EPS,match.Area*1e-7) or abs(f.common(match).Area-match.Area)>max(EPS,match.Area*1e-7):
                    raise ValueError("Selected end face is not the exterior cap.")
                if upper:
                    if top:raise ValueError("Duplicate upper cap.")
                    top=True
                else:
                    if bottom:raise ValueError("Duplicate lower cap.")
                    bottom=True
            valid.append((ids,top,bottom,data))
        except ValueError:continue
    if not valid:
        raise ValueError("Cannot classify selected faces into a continuous side-wall loop and planar end caps. Select all exterior side walls and optional exterior top/bottom faces; do not select inside walls or horizontal fillets/chamfers. Details: "+original_message)
    # Prefer the longest viable axis, then the axis closest to global Z.
    valid.sort(key=lambda v:(round(v[3][3],6),abs(v[3][1].z),abs(v[3][1].y)),reverse=True)
    ids,top,bottom,data=valid[0]
    return ids,top,bottom,data,len(valid)>1

def end_cap(rows,z,source,upper,depth,insert_depth):
    """Resolve a flat end of a complete prismatic shell; do not cut lateral walls."""
    outward=z if upper else -z
    f=end_face(rows,z,source,upper);holes=inner_regions(f)
    if holes:
        if len(holes)!=1 or holes[0].Area<=.5*f.Area:raise ValueError("Open end must contain one dominant opening; small bores and mounting-hole exclusions are not yet supported for end caps.")
        region=holes[0]
        thick=insert_depth if insert_depth>EPS else depth
        blank=region.extrude(-outward*thick)
        if blank.common(source).Volume>max(1e-4,blank.Volume*1e-6):
            raise ValueError("End insert overlaps source material; reduce insert thickness or check inner geometry.")
        return region,-outward,thick,"fill"
    # Existing solid end: match the interior floor/lid and use its projection,
    # keeping the original lateral wall perimeter intact.
    matches=[]
    for g in source.Faces:
        if not isinstance(g.Surface,Part.Plane) or normal(g).dot(outward)>-1+EPS:continue
        thick=(f.CenterOfMass-g.CenterOfMass).dot(outward)
        if thick<=EPS or thick>=rows[0]["zhi"]-rows[0]["zlo"]-EPS:continue
        if len(g.Wires)!=1:continue
        region=g.copy();region.translate(outward*thick)
        if region.Area<=EPS or abs(region.common(f).Area-region.Area)>max(EPS,region.Area*1e-6):continue
        blank=region.extrude(-outward*thick)
        if abs(blank.common(source).Volume-blank.Volume)>max(1e-4,blank.Volume*1e-6):continue
        # Probe the inside of the cavity at an interior point.
        point=g.CenterOfMass
        if g.distToShape(Part.Vertex(point))[0]>EPS:continue
        if source.isInside(point-outward*.001,EPS,True):continue
        matches.append((thick,region))
    if not matches:raise ValueError("Cannot identify the interior face of this solid end cap.")
    thick,region=min(matches,key=lambda x:x[0])
    return region,-outward,thick,"perforate"

def generate(faces,source,opening=8.,wall=1.2,rim=2.,depth=3.,rib=0.,pattern="Honeycomb",phase=0.,minimum=.5,follow=True,top=False,bottom=False,cap_rim=2.,cap_thickness=0.,cap_rotation=0.):
    rows,z,width,height,closed,detected=strip(faces,source)
    if follow:
        if detected<=EPS:raise ValueError("Wall thickness could not be inferred uniformly; uncheck automatic depth and enter it.")
        depth=detected
    if any(q["kind"]=="cylinder" for q in rows) and detected<=EPS:
        raise ValueError("Rounded transitions require matching inner fillet arcs and consistent nominal planar wall thickness.")
    if detected>EPS and abs(depth-detected)>EPS:
        raise ValueError("Through-wall mesh needs the actual detected thickness (%.3f mm)."%detected)
    caps=[]
    if top or bottom:
        if not closed:raise ValueError("Select all exterior side walls, including transitions, to enable end caps.")
        if detected<=EPS:raise ValueError("End caps require a detected nominal wall thickness.")
        if cap_rim<=EPS or cap_thickness<0:raise ValueError("Use a positive end-cap rim and nonnegative insert thickness.")
        for enabled,upper in ((top,True),(bottom,False)):
            if enabled:
                cap=end_cap(rows,z,source,upper,depth,cap_thickness)
                caps.append((upper,cap))
        # Reserve material through the entire cap depth to join the side lattice.
        rim=max([rim]+[c[2]+.025 for _,c in caps])
    if min(opening,wall,depth)<=EPS or min(rim,rib,minimum)<0:raise ValueError("Invalid mesh dimensions.")
    if pattern not in PATTERNS:raise ValueError("Unsupported strip pattern.")
    if 2*rim>=height or (not closed and 2*rim>=width):raise ValueError("Rim too wide.")
    if not closed and rim<EPS:raise ValueError("Use a positive end rim on an open strip to protect unselected walls.")
    for q in rows:
        if q["kind"]=="cylinder":
            if q.get("inner_radius",0)<=.03:raise ValueError("Inner fillet radius is too small or not matched.")
        else:
            inner_width=q["w"]+(q["right"]-q["left"]).dot(q["t"])*depth
            if inner_width<=EPS:raise ValueError("Chamfer or wall collapses at the inner surface; uniform offset shell required.")
        if q["w"]<=rib+EPS:raise ValueError("Corner reinforcement exceeds the transition width.")
    # A floor or lid can make the inner wall shorter than its exterior.
    # Protect it even when the requested rim is smaller than its thickness.
    low=max(rim,max(q["inner_low"] for q in rows)+.025)
    high=min(height-rim,min(q["inner_high"] for q in rows)-.025)
    if low>=high:raise ValueError("No common interior wall height remains after preserving floor/lid.")
    # Validate the exact mitered wall volume before any opening generation.
    for q in rows:
        x0,x1=q["x0"],q["x1"]
        # Open strips may have unselected walls at the ends. Validate the actual cut envelope.
        lo=x0+(rim if q is rows[0] and not closed else 0)
        hi=x1-(rim if q is rows[-1] and not closed else 0)
        if hi<=lo:raise ValueError("End rim exceeds wall width.")
        sample=[(lo,low),(hi,low),(hi,high),(lo,high)]
        test=tool(q,z,sample,0,depth)
        missing=test.Volume-source.common(test).Volume
        if missing>max(1e-4,test.Volume*1e-6):raise ValueError("Selected wall is not solid through the requested depth (check thickness, holes or bosses).")
    dx,dy,step=layout(pattern,opening,wall)
    scale=1.
    if closed:
        cols=max(step,step*int(math.floor(width/dx/step+.5)))
        scale=width/(cols*dx)
        if abs(scale-1)>.12:raise ValueError("Closed-loop compensation exceeds 12%; adjust opening size.")
        dx=width/cols
        if opening*scale>=width/3:raise ValueError("Opening too large for loop.")
        phase=(phase%100)/100*dx
        xs=[(i,phase+i*dx) for i in range(-2,cols+2)]
    else:
        phase=(phase%100)/100*dx
        xs=[(i,width/2+phase+i*dx) for i in range(-math.ceil(width/dx)-1,math.ceil(width/dx)+2)]
    if len(xs)*(2*math.ceil(height/dy)+3)>2400:raise ValueError("Too many candidate cells; increase opening size.")
    cutters=[];fragments=0;total=0.;crossings=0
    for i,x in xs:
        for j in range(-math.ceil(height/dy)-1,math.ceil(height/dy)+2):
            y=height/2+j*dy
            for p in outlines(pattern,opening,x,y,i,j,dx,dy,scale):
                cell=rectangle(p,0 if closed else rim,width if closed else width-rim,low,high)
                if area(cell)<max(EPS,minimum**2):continue
                parts=[]
                for k,q in enumerate(rows):
                    left=q["x0"]+(rib/2 if k or closed else 0)
                    right=q["x1"]-(rib/2 if k<len(rows)-1 or closed else 0)
                    if left>=right:raise ValueError("Corner reinforcement too wide.")
                    frag=rectangle(cell,left,right,low,high)
                    a=area(frag)
                    # Keep crossing fragments, even small ones, to preserve continuity.
                    if a<EPS:continue
                    cut=tool(q,z,frag,-.015,depth+.015)
                    parts.append(cut);fragments+=1;total+=a
                if len(parts)>1:crossings+=1
                if parts:cutters.extend(parts)
    if not cutters:raise ValueError("No mesh openings fit.")
    if len(cutters)>800:raise ValueError("Too many cutters (>800); increase opening size.")
    result=source.cut(Part.makeCompound(cutters)).removeSplitter()
    if result.isNull() or not result.isValid() or len(result.Solids)!=1:raise ValueError("Mesh is disconnected or invalid. Increase web or corner rib width.")
    removed=source.Volume-result.Volume
    if removed<EPS:raise ValueError("No material removed.")
    report="%.1f%% nominal open area | %d wall fragments | %d cells crossing internal corners | %+.2f%% loop pitch adjustment | %.1f mm³ removed"%(100*total/(width*height),fragments,crossings if rib<EPS else 0,100*(scale-1),removed)
    for upper,(region,direction,thick,operation) in caps:
        mode="Fill frame (fused)" if operation=="fill" else "Perforate source"
        result,stats=geometry(region,direction,thick,result,pattern,opening,wall,cap_rim,cap_rotation,
                              "Area centroid","Cell centre","Trim cells",minimum,mode)
        if not result.isValid() or len(result.Solids)!=1:raise ValueError("Invalid combined wall and end-cap mesh.")
        report+=" | %s: %s %d openings (%.2f mm depth)"%("Upper" if upper else "Lower",operation,stats["openings"],thick)
    return result,report


class StripFeature:
    def __init__(self,obj,src,names,settings):
        obj.Proxy=self
        obj.addProperty("App::PropertyLinkSub","References","Input");obj.References=(src,names)
        obj.addProperty("App::PropertyBool","FollowThickness","Input");obj.FollowThickness=True
        obj.addProperty("App::PropertyBool","AutoUpdate","Input");obj.AutoUpdate=True
        for k in ("Opening","WallWidth","Rim","Thickness","CornerRib","MinFragment"):
            obj.addProperty("App::PropertyLength",k,"Mesh")
        obj.addProperty("App::PropertyFloat","PhasePercent","Mesh")
        obj.addProperty("App::PropertyEnumeration","Pattern","Mesh");obj.Pattern=PATTERNS
        obj.addProperty("App::PropertyString","Status","Result");obj.setEditorMode("Status",1)
        obj.addProperty("App::PropertyPlacement","GeneratedPlacement","Internal");obj.setEditorMode("GeneratedPlacement",2)
        obj.addProperty("App::PropertyBool","HasGeneratedPlacement","Internal");obj.setEditorMode("HasGeneratedPlacement",2)
        self.add_caps(obj)
        for k,v in settings.items():setattr(obj,k,v)
    def add_caps(self,obj):
        for k in ("IncludeTop","IncludeBottom"):
            if k not in obj.PropertiesList:obj.addProperty("App::PropertyBool",k,"End caps")
        for k,default in (("CapRim",2.),("CapThickness",0.)):
            if k not in obj.PropertiesList:
                obj.addProperty("App::PropertyLength",k,"End caps");setattr(obj,k,default)
        if "CapRotation" not in obj.PropertiesList:obj.addProperty("App::PropertyAngle","CapRotation","End caps")
    def execute(self,obj):
        force=getattr(self,"_force_update",False);self._force_update=False
        if not obj.AutoUpdate and not force and not obj.Shape.isNull():obj.Status="PAUSED — cached geometry retained.";return
        try:
            src,names=obj.References
            if not src or len(names)<2:raise ValueError("Missing wall references.")
            s=source_shape(src);faces=reference_shapes(src,names)
            from kpb_mesh_core import take_prepared
            prepared=take_prepared(self,src,names)
            if prepared is None:
                result,report=generate(faces,s,obj.Opening.Value,obj.WallWidth.Value,obj.Rim.Value,obj.Thickness.Value,obj.CornerRib.Value,str(obj.Pattern),obj.PhasePercent,obj.MinFragment.Value,obj.FollowThickness,obj.IncludeTop,obj.IncludeBottom,obj.CapRim.Value,obj.CapThickness.Value,obj.CapRotation.Value)
            else:result,report=prepared
            base=result.Placement
            delta=obj.Placement.multiply(obj.GeneratedPlacement.inverse()) if obj.HasGeneratedPlacement else App.Placement()
            result.Placement=delta.multiply(base);obj.Shape=result;obj.GeneratedPlacement=base;obj.HasGeneratedPlacement=True
            obj.Status="Current — "+report
        except Exception as e:
            obj.Status="STALE — "+str(e)
            if obj.Shape.isNull():raise
    def onDocumentRestored(self,obj):
        self.add_caps(obj)
        old=str(obj.Pattern)
        if list(obj.getEnumerationsOfProperty("Pattern"))!=list(PATTERNS):
            obj.Pattern=PATTERNS
            obj.Pattern=old if old in PATTERNS else "Honeycomb"
    def dumps(self):return None
    def loads(self,state):pass
