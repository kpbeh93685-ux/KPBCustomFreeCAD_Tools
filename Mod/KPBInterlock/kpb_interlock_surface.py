"""V0.8.3 surface-driven orthogonal wall partition; source geometry preserved."""
import itertools,math,json
import FreeCAD as App
import Part
from kpb_interlock_enclosure import box,norm,within,KEYS,NAMES,assembly
from kpb_interlock_geometry import bounds,TOL
from kpb_interlock_v07 import solid,validate_parts
from kpb_interlock_profiles import STYLES,contacts,edge_id,profile,assembly_directions

def wall_envelope(source):
    """Infer broad orthogonal exterior wall planes, ignoring localized extensions.
    Deliberately conservative: ambiguous protrusions must be rejected downstream."""
    r=bounds(source);result=list(r)
    for a in range(3):
        tang=[j for j in range(3) if j!=a]
        for sg in (-1,1):
            # An open-box rim may have little area but still span the whole
            # wall envelope. Never shrink a side with such an extreme face.
            extreme=r[a][0 if sg<0 else 1]
            if any(isinstance(f.Surface,Part.Plane)
                   and f.normalAt(0,0)[a]*sg>.999999
                   and abs(f.CenterOfMass[a]-extreme)<1e-5
                   and all(bounds(f)[j][1]-bounds(f)[j][0]>=.8*(r[j][1]-r[j][0]) for j in tang)
                   for f in source.Faces):continue
            candidates=[]
            for f in source.Faces:
                if not isinstance(f.Surface,Part.Plane) or f.normalAt(0,0)[a]*sg<.999999:continue
                bb=bounds(f)
                if any(bb[j][1]-bb[j][0]<.8*(r[j][1]-r[j][0]) for j in tang):continue
                footprint=(bb[tang[0]][1]-bb[tang[0]][0])*(bb[tang[1]][1]-bb[tang[1]][0])
                if f.Area<.45*footprint:continue
                candidates.append(f.CenterOfMass[a])
            if candidates:
                x=min(candidates) if sg<0 else max(candidates)
                # Only remove local protrusions, not an entire slender wall.
                # An inner face on an L-section can resemble a broad outer face.
                if abs(x-extreme)>1e-5:
                    rr=list(r);rr[a]=tuple(sorted((x,extreme)))
                    extra=source.common(box(rr))
                    if any(any(bounds(q)[j][1]-bounds(q)[j][0]>=.8*(r[j][1]-r[j][0]) for j in tang) for q in extra.Solids):
                        continue
                lo,hi=result[a];result[a]=(x,hi) if sg<0 else (lo,x)
    if any(b-a<.001 for a,b in result):raise ValueError("Ambiguous nominal wall envelope.")
    return result

def wall_core(source):
    r=wall_envelope(source)
    if r==bounds(source):return source
    return solid(source.common(box(r)).removeSplitter())

def external_additions(source,core,parts,keys):
    """Attach each external connected solid to exactly one finished panel."""
    extra=source.cut(core).removeSplitter()
    reports={}
    if extra.Volume<=TOL:return parts,reports
    parts=list(parts)
    for feature in extra.Solids:
        owners=[]
        for i,q in enumerate(parts):
            # Disjoint solids meet only over a face, not a vertex or line.
            area=sum(f.common(g).Area for f in feature.Faces for g in q.Faces
                     if f.BoundBox.intersect(g.BoundBox))
            if area>1e-5:owners.append(i)
        if len(owners)!=1:raise ValueError("External feature has no unique panel attachment; select a different decomposition.")
        i=owners[0];parts[i]=solid(parts[i].fuse(feature).removeSplitter())
        name=NAMES[KEYS.index(keys[i])]
        reports[name]=reports.get(name,0.)+feature.Volume
    validate_parts(source,parts)
    if abs(sum(reports.values())-extra.Volume)>max(TOL,extra.Volume*1e-8):
        raise ValueError("External feature allocation volume mismatch.")
    return parts,reports

def infer_wall(source,face,local=False):
    if not isinstance(face,Part.Face) or not isinstance(face.Surface,Part.Plane):
        raise ValueError("Choose a flat wall face.")
    n=face.normalAt(0,0); a=max(range(3),key=lambda j:abs(n[j]))
    if abs(n[a])<.999999:raise ValueError("This pilot supports axis-aligned wall faces.")
    r=wall_envelope(source) if local else bounds(source); lo,hi=r[a]; x=face.CenterOfMass[a]; sign=1 if n[a]>0 else -1
    if x<lo-1e-5 or x>hi+1e-5:raise ValueError("Select the structural wall, not its attached protrusion.")
    if abs(x-(hi if sign>0 else lo))<1e-5:
        # Exterior face: opposing interior faces whose projected footprint overlaps.
        k=(a,sign); cand=[]
        for f in source.Faces:
            if not isinstance(f.Surface,Part.Plane):continue
            fn=f.normalAt(0,0)
            if fn[a]*sign>-.999999:continue
            t=(x-f.CenterOfMass[a])*sign
            if not .1<t<hi-lo-1e-5:continue
            q=f.copy();v=[0.,0.,0.];v[a]=x-f.CenterOfMass[a];q.translate(App.Vector(*v))
            if q.common(face).Area>max(1e-5,.001*min(q.Area,face.Area)):cand.append(t)
        if not cand:raise ValueError("No opposing wall face found; select the inner wall face instead.")
        return k,min(cand)
    # Interior face: its normal points away from wall, into the cavity.
    k=(a,-sign);t=x-lo if sign>0 else hi-x
    if t<.1 or t>=hi-lo-1e-5:raise ValueError("Cannot infer wall thickness from face.")
    return k,t

def band(r,k,t):
    a,b=r[k[0]]
    return (a,a+t) if k[1]<0 else (b-t,b)
def interior(r,axis,ts):
    lo,hi=r[axis]
    return lo+ts.get((axis,-1),0),hi-ts.get((axis,1),0)
def partition(source,ts):
    solid(source);r=bounds(source);keys=[k for k in KEYS if k in ts]
    if len(keys)<2:raise ValueError("Select at least two distinct wall faces.")
    if any(not math.isfinite(t) or t<=0 for t in ts.values()):raise ValueError("Invalid wall thickness.")
    if any(interior(r,a,ts)[1]-interior(r,a,ts)[0]<.001 for a in range(3)):
        raise ValueError("Opposite wall slabs overlap or cover the entire dimension.")
    raw={}
    for k in keys:
        a=k[0];rr=list(r);rr[a]=band(r,k,ts[k])
        for j in range(a+1,3):rr[j]=interior(r,j,ts)
        try:raw[k]=solid(source.common(box(rr)).removeSplitter())
        except Exception:raise ValueError("Selected "+NAMES[KEYS.index(k)]+" wall is missing or disconnected.")
    if abs(sum(q.Volume for q in raw.values())-source.Volume)>max(TOL,source.Volume*1e-8):
        raise ValueError("Selected walls do not cover the solid. Add remaining panel faces or correct thickness.")
    return r,keys,raw

def perforated_finger(source,receiver,tab,cut,root,support,rr,k,m):
    """Permit only fully enclosed circular bores parallel to a rectangular finger seam.
    Missing nominal material must be explained by those exact source voids.
    """
    holes=[]; records=[]
    for f in source.Faces:
        surf=f.Surface
        if not isinstance(surf,Part.Cylinder) or abs(surf.Axis[k])<.999999:continue
        radius=surf.Radius; center=surf.Center
        bb=f.BoundBox; a=(bb.XMin,bb.YMin,bb.ZMin)[k]; b=(bb.XMax,bb.YMax,bb.ZMax)[k]
        # The cylindrical wall must span the entire connector.
        if a>rr[k][0]+1e-6 or b<rr[k][1]-1e-6:continue
        v=[center.x,center.y,center.z];v[k]=a
        axis=[0.,0.,0.];axis[k]=1.
        bore=Part.makeCylinder(radius,b-a,App.Vector(*v),App.Vector(*axis))
        if tab.common(bore).Volume<=TOL:continue
        if source.common(bore).Volume>TOL:continue
        ligament=min(min(center[j]-rr[j][0],rr[j][1]-center[j])-radius for j in range(3) if j!=k)
        if ligament<m-1e-6:raise ValueError("Bore leaves insufficient ligament around finger (%.3f mm; minimum %.3f mm)."%(ligament,m))
        if any(bore.common(h).Volume>TOL for h in holes):continue
        holes.append(bore);records.append({"diameter":2*radius,"ligament":ligament})
    if not holes:raise ValueError("No supported enclosed cylindrical bore through this finger.")
    # Multiple bores must have a minimum wall between them.
    for a,b in itertools.combinations(holes,2):
        if a.distToShape(b)[0]<m-1e-6:raise ValueError("Insufficient material between bores.")
    void=holes[0]
    for h in holes[1:]:void=void.fuse(h)
    for q,domain in ((tab,source),(cut,receiver),(support,receiver)):
        if q.cut(domain).cut(void).Volume>TOL:
            raise ValueError("Additional opening or missing backing is not an enclosed bore.")
    newtab=solid(tab.common(source).removeSplitter())
    newcut=cut.common(receiver).removeSplitter()
    newsupport=support.common(receiver).removeSplitter()
    if newcut.Volume<=TOL or newsupport.Volume<=TOL:raise ValueError("Perforated joint has insufficient socket or backing.")
    if root.common(source).Volume<root.Volume-TOL:raise ValueError("Bore cuts the connector root.")
    return newtab,newcut,root,newsupport,records

def nominal_shell(source,ts):
    solid(source);r=bounds(source)
    if len(ts)<2 or any(k not in KEYS or not math.isfinite(t) or t<=0 for k,t in ts.items()):
        raise ValueError("Select at least two valid wall faces.")
    if any(interior(r,a,ts)[1]-interior(r,a,ts)[0]<.001 for a in range(3)):
        raise ValueError("Opposite wall slabs overlap.")
    outer=box(r);cavity=box([interior(r,a,ts) for a in range(3)])
    return solid(outer.cut(cavity).removeSplitter())

def transition_walls(source,face,local=False):
    """Only an actual shared boundary with planar inner wall faces is a reference."""
    if not isinstance(face,Part.Face):raise ValueError("Select a wall or internal transition face.")
    found={}
    for f in source.Faces:
        if not isinstance(f.Surface,Part.Plane) or f.isSame(face):continue
        if not any(a.isSame(b) for a in f.Edges for b in face.Edges):continue
        try:k,t=infer_wall(source,f,local)
        except ValueError:continue
        if f.normalAt(0,0)[k[0]]*k[1]>-.999999:continue
        found[k]=t
    if len(found)!=2 or len({k[0] for k in found})!=2:
        raise ValueError("Select a flat inner wall or a transition directly adjoining two flat inner walls.")
    return found

def infer_walls(source,face,local=False):
    try:k,t=infer_wall(source,face,local);return {k:t}
    except ValueError:return transition_walls(source,face,local)

def reinforcement(source,nominal,ts,c,settings):
    """Partition only cavity additions near two orthogonal walls.
    Signed distances are measured from the inner planes; bisector gaps
    are physical normal clearances. Large ribs/bosses are not inferred."""
    extra=source.cut(nominal).removeSplitter()
    if extra.Volume<=TOL:return {},0.,0.
    r=bounds(source);keys=[k for k in KEYS if k in ts]
    planes={k:band(r,k,ts[k])[1 if k[1]<0 else 0] for k in keys}
    allowed=None
    for a,b in itertools.combinations(keys,2):
        if a[0]==b[0]:continue
        rr=[interior(r,j,ts) for j in range(3)]
        for k in (a,b):
            lo,hi=rr[k[0]];d=min(ts[a],ts[b])*.5
            rr[k[0]]=(lo,min(hi,lo+d)) if k[1]<0 else (max(lo,hi-d),hi)
        q=box(rr);allowed=q if allowed is None else allowed.fuse(q)
    if allowed is None or extra.cut(allowed).Volume>TOL:
        raise ValueError("Additional material extends beyond supported internal corner zones. Select remaining walls or use a separate decomposition.")
    def halfspace(a,b,gap):
        # Clip a rectangle in two coordinates to distance(a)<=distance(b)-gap.
        i,j=a[0],b[0]
        def dist(k,x):return -k[1]*(x-planes[k])
        if i==j:
            lo,hi=r[i];mid=(planes[a]+planes[b])/2
            rr=list(r);rr[i]=(lo,mid-gap/2) if a[1]<0 else (mid+gap/2,hi)
            return box(rr)
        k=3-i-j;lo,hi=r[i];l,h=r[j]
        poly=[(lo,l),(hi,l),(hi,h),(lo,h)]
        def value(p):return dist(a,p[0])-dist(b,p[1])+gap
        pts=[]
        for u,v in zip(poly,poly[1:]+poly[:1]):
            x,y=value(u),value(v)
            if x<=0:pts.append(u)
            if (x<0<y) or (y<0<x):
                f=x/(x-y);pts.append(tuple(u[t]+f*(v[t]-u[t]) for t in range(2)))
        if len(pts)<3:return None
        vs=[]
        for x,y in pts:
            p=[0.]*3;p[i]=x;p[j]=y;p[k]=r[k][0];vs.append(App.Vector(*p))
        vs.append(vs[0]);v=[0.]*3;v[k]=r[k][1]-r[k][0]
        return Part.Face(Part.makePolygon(vs)).extrude(App.Vector(*v))
    additions={}
    overrides=settings.get("edges",{})
    for a in keys:
        q=extra.copy()
        for b in keys:
            if a==b:continue
            aa,bb=sorted((a,b),key=KEYS.index)
            clearance=0. if same_group(a,b,settings) else float(overrides.get(edge_id(aa,bb),{}).get("clearance",c))
            if not math.isfinite(clearance) or clearance<0:raise ValueError("Invalid seam clearance.")
            wedge=halfspace(a,b,clearance/math.sqrt(2) if a[0]!=b[0] else clearance)
            if wedge is None:q=None;break
            q=q.common(wedge)
            if q.Volume<=TOL:q=None;break
        if q is not None:additions[a]=q.removeSplitter()
    allocated=sum(q.Volume for q in additions.values())
    if allocated<=TOL:raise ValueError("Corner clearance removes all reinforcement.")
    return additions,extra.Volume,extra.Volume-allocated

def group_layout(keys,settings):
    assignment=settings.get("groups",{})
    names=[NAMES[KEYS.index(k)] for k in keys]
    if set(assignment)-set(names):raise ValueError("Group assignment refers to an unselected wall.")
    groups={}
    for k,name in zip(keys,names):
        g=assignment.get(name,"wall:"+name)
        if not isinstance(g,str) or not g:raise ValueError("Invalid body group.")
        groups.setdefault(g,[]).append(k)
    return list(groups.values())

def same_group(a,b,settings):
    g=settings.get("groups",{})
    return g.get(NAMES[KEYS.index(a)],"wall:"+str(a))==g.get(NAMES[KEYS.index(b)],"wall:"+str(b))

def merge_groups(raw,layout):
    parts=[]
    for ks in layout:
        q=raw[ks[0]]
        for k in ks[1:]:q=q.fuse(raw[k])
        try:parts.append(solid(q.removeSplitter()))
        except ValueError:raise ValueError("Walls assigned to one body must form a connected solid.")
    return parts

def group_names(layout):
    return [NAMES[KEYS.index(ks[0])] if len(ks)==1 else "Group "+str(i+1)+" ("+", ".join(NAMES[KEYS.index(k)] for k in ks)+")" for i,ks in enumerate(layout)]

def group_result(source,parts,info,ts,c,settings,external_core=None):
    from kpb_interlock_enclosure import clear_path
    keys=info["keys"];layout=group_layout(keys,settings);reps=[ks[0] for ks in layout]
    names=group_names(layout);parts=merge_groups(dict(zip(keys,parts)),layout)
    if external_core is not None:
        parts,report=external_additions(source,external_core,parts,reps)
        info["external_features"]={names[reps.index(next(k for k in reps if NAMES[KEYS.index(k)]==n))]:v for n,v in report.items()}
    validate_parts(source,parts)
    # Group graph, with only cross-group connectors.
    owner={k:ks[0] for ks in layout for k in ks}
    edges=list({(owner[a],owner[b]) for a,b in itertools.combinations(keys,2) if edge_id(a,b) in info["profiles"] and owner[a]!=owner[b]})
    if len(layout)<2:raise ValueError("Assign at least two separate body groups.")
    gap=max([c]+[float(v.get("clearance",c)) for v in settings.get("edges",{}).values()])
    if len(layout)==2 and sorted(map(len,layout))[0]==1 and max(map(len,layout))>1:
        # Explicit removable-wall case: the compound enclosure is fixed.
        fixed=next(i for i,ks in enumerate(layout) if len(ks)>1);moving=1-fixed
        if not edges:raise ValueError("No connector between the removable wall and enclosure.")
        bb=source.BoundBox;dist=math.sqrt(bb.XLength**2+bb.YLength**2+bb.ZLength**2)+1
        direction=reps[moving]
        if not clear_path(parts[moving],[parts[fixed]],norm(direction),dist,max(ts.values()),gap):
            raise ValueError("Removable panel cannot withdraw along its outward normal. Change joint profiles or grouping.")
        motion=[(reps[fixed],reps[fixed]),(reps[moving],direction)]
    else:
        motion=assembly_directions(dict(zip(reps,parts)),reps,max(ts.values()),gap,source,edges)
        if not motion:raise ValueError("No sampled assembly path for complete body groups.")
    info["wall_keys"]=keys;info["keys"]=reps;info["groups"]=[[NAMES[KEYS.index(k)] for k in ks] for ks in layout];info["labels"]=names
    info["order"]=[names[reps.index(k)] for k,d in motion]
    info["directions"]=["fixed" if n==0 else ("+" if d[1]>0 else "-")+"XYZ"[d[0]] for n,(k,d) in enumerate(motion)]
    info["preview_vectors"]=[(0.,0.,0.) if k==motion[0][0] else tuple(norm(dict(motion)[k])) for k in reps]
    return parts,info

def finished_partition(source,ts,c=.2,settings=None):
    settings=settings or {};core=wall_core(source) if settings.get("local_wall_envelope") else source
    nominal=nominal_shell(core,ts);r,keys,raw=partition(nominal,ts)
    adds,_,_=reinforcement(core,nominal,ts,c,settings)
    out={}
    for k in keys:
        q=raw[k].common(core)
        if k in adds:q=q.fuse(adds[k])
        out[k]=solid(q.removeSplitter())
    from kpb_interlock_mitre import selected,raw_mitres
    choices=selected(keys,settings)
    if choices:out=raw_mitres(core,ts,out,choices,settings)
    layout=group_layout(keys,settings)
    if any(len(ks)>1 for ks in layout):
        pp=merge_groups(out,layout);keys=[ks[0] for ks in layout];out=dict(zip(keys,pp))
    if settings.get("local_wall_envelope"):
        pp,_=external_additions(source,core,[out[k] for k in keys],keys);out=dict(zip(keys,pp))
    return r,keys,out

def witness_prism(domain,rr,axis,m):
    """Conservative sufficient screen: one straight m by m material path.
    This is not an exact minimum thickness or mechanical strength calculation."""
    other=[j for j in range(3) if j!=axis]
    choices=[]
    for j in other:
        lo,hi=rr[j]
        if hi-lo<m-1e-7:return False
        span=max(0.,hi-lo-m)
        choices.append([lo+span*f for f in (.5,.25,.75,0.,1.,.125,.375,.625,.875)])
    for a,b in itertools.product(*choices):
        r=list(rr);r[other[0]]=(a,a+m);r[other[1]]=(b,b+m)
        q=box(r)
        if within(domain,q):return True
    return False

def screen_finished(source,tab,cut,root,support,donor,receiver,i,j,k,m,kind,rr):
    # Retain the earlier nominal axial-bore ligament rejection for rectangular
    # fingers, even if transverse bores split their cylindrical surface.
    if kind=="Finger":
        for face in source.Faces:
            cyl=face.Surface
            if not isinstance(cyl,Part.Cylinder) or abs(cyl.Axis[k])<.999999:continue
            u0,u1,v0,v1=face.ParameterRange
            u,v=(u0+u1)/2,(v0+v1)/2
            radial=face.valueAt(u,v)-cyl.Center
            radial=radial-cyl.Axis*radial.dot(cyl.Axis)
            if face.normalAt(u,v).dot(radial)>=0:continue # convex fillet
            bb=face.BoundBox
            if (bb.XMax,bb.YMax,bb.ZMax)[k]<rr[k][0] or (bb.XMin,bb.YMin,bb.ZMin)[k]>rr[k][1]:continue
            if not all(rr[a][0]<cyl.Center[a]<rr[a][1] for a in (i,j)):continue
            ligament=min(min(cyl.Center[a]-rr[a][0],rr[a][1]-cyl.Center[a])-cyl.Radius for a in (i,j))
            if ligament<m-1e-6:raise ValueError("Nominal bore ligament below minimum feature (%.3f mm)."%ligament)
    actual=solid(tab.common(source).removeSplitter())
    transfer=actual.common(receiver)
    if transfer.Volume<=TOL:raise ValueError("Finished geometry removes the connector.")
    if actual.cut(donor.fuse(receiver)).Volume>TOL:raise ValueError("Connector conflicts with another panel.")
    combined=solid(donor.fuse(actual).removeSplitter())
    actual_cut=cut.common(receiver).removeSplitter()
    if transfer.cut(cut).Volume>TOL:raise ValueError("Nominal socket cannot contain connector.")
    solid(receiver.cut(actual_cut).removeSplitter())
    # Straight load-path witness across the root and into the entire connector.
    bb=actual.BoundBox; rb=root.BoundBox
    tr=[(bb.XMin,bb.XMax),(bb.YMin,bb.YMax),(bb.ZMin,bb.ZMax)]
    rt=[(rb.XMin,rb.XMax),(rb.YMin,rb.YMax),(rb.ZMin,rb.ZMax)]
    rr=list(tr)
    rr[j]=(min(tr[j][0],rt[j][0]),max(tr[j][1],rt[j][1]))
    for a in (i,k):rr[a]=(max(tr[a][0],rt[a][0]),min(tr[a][1],rt[a][1]))
    if not witness_prism(combined,rr,j,m):
        raise ValueError("No continuous minimum-feature material path through connector/root.")
    backing=support.common(receiver).removeSplitter()
    if backing.Volume<TOL:raise ValueError("Finished geometry removes socket backing.")
    # At least one m-cube in the actual socket backing; the nominal support
    # region was already reserved. Not a full local wall-thickness certificate.
    bb=backing.BoundBox
    rr=[(bb.XMin,bb.XMax),(bb.YMin,bb.YMax),(bb.ZMin,bb.ZMax)]
    if any(b-a<m-1e-7 for a,b in rr):raise ValueError("Insufficient socket backing.")
    found=False
    for f in (0.,.25,.5,.75,1.):
        r=list(rr);lo,hi=r[j];a=lo+(hi-lo-m)*f;r[j]=(a,a+m)
        if witness_prism(backing,r,j,m):found=True;break
    if not found:raise ValueError("No minimum-feature block in socket backing.")
    return actual,actual_cut,{"retained_volume_fraction":actual.Volume/tab.Volume,"screen_mm":m}

def surface_joint(source,ts,pitch=15.,c=.2,m=.8,corner=0.,settings=None,_finished=None,_defer_groups=False,_mitre_skip=()):
    settings=settings or {}
    if _finished is None and not _mitre_skip:
        from kpb_interlock_mitre import selected,generate
        choices=selected([k for k in KEYS if k in ts],settings)
        if choices:return generate(source,ts,pitch,c,m,corner,settings,choices)
    from kpb_interlock_compensation import options,butt_cuts
    treatment,radius=options(settings)
    if radius and _finished is None and not settings.get("preserve_finished"):
        raise ValueError("Convex corner compensation requires Preserve finished geometry.")
    relief=float(settings.get("relief_radius",0.))
    if not math.isfinite(relief) or relief<0:raise ValueError("Invalid dogbone radius.")
    if relief and _finished is None and not settings.get("preserve_finished"):
        raise ValueError("Dogbone relief requires Preserve finished geometry.")
    layout=group_layout([k for k in KEYS if k in ts],settings)
    grouped=any(len(ks)>1 for ks in layout)
    if grouped and _finished is None and not settings.get("preserve_finished"):
        raise ValueError("Panel grouping requires Preserve finished geometry.")
    if grouped and len(layout)<2:raise ValueError("Assign at least two separate body groups.")
    if (settings or {}).get("preserve_finished",False) and settings.get("local_wall_envelope") and _finished is None:
        core=wall_core(source);clean=dict(settings);clean["local_wall_envelope"]=False
        parts,info=surface_joint(core,ts,pitch,c,m,corner,clean,_defer_groups=grouped,_mitre_skip=_mitre_skip)
        if grouped:return group_result(source,parts,info,ts,c,settings,external_core=core)
        parts,reports=external_additions(source,core,parts,info["keys"])
        if reports and not _mitre_skip:
            keys=info["keys"];edges=[(a,b) for a,b in itertools.combinations(keys,2) if edge_id(a,b) in info["profiles"]]
            motion=assembly_directions(dict(zip(keys,parts)),keys,max(ts.values()),max([c]+[float(v.get("clearance",c)) for v in settings.get("edges",{}).values()]),source,edges)
            if not motion:raise ValueError("An attached external feature blocks the sampled assembly path.")
            info["order"]=[NAMES[KEYS.index(a)] for a,d in motion]
            info["directions"]=["fixed" if n==0 else ("+" if d[1]>0 else "-")+"XYZ"[d[0]] for n,(a,d) in enumerate(motion)]
        info["external_features"]=reports
        return parts,info
    if (settings or {}).get("preserve_finished",False) and _finished is None:
        nominal=nominal_shell(source,ts)
        additions,added,gap=reinforcement(source,nominal,ts,c,settings)
        clean=dict(settings);clean["preserve_finished"]=False;clean["preserve_bores"]=False;clean["adaptive"]=False
        parts,info=surface_joint(nominal,ts,pitch,c,m,corner,clean,_finished=solid(source.common(nominal).removeSplitter()),_mitre_skip=_mitre_skip)
        if additions:
            keys=info["keys"]
            parts=[solid(q.fuse(additions[k]).removeSplitter()) if k in additions else q for k,q in zip(keys,parts)]
            validate_parts(source,parts)
            edges=[(a,b) for a,b in itertools.combinations(keys,2) if edge_id(a,b) in info["profiles"]]
            if not grouped and not _mitre_skip:
                motion=assembly_directions(dict(zip(keys,parts)),keys,max(ts.values()),max([c]+[float(v.get("clearance",c)) for v in settings.get("edges",{}).values()]),source,edges)
                if not motion:raise ValueError("Internal reinforcement blocks the sampled assembly path.")
                info["order"]=[NAMES[KEYS.index(a)] for a,d in motion]
                info["directions"]=["fixed" if n==0 else ("+" if d[1]>0 else "-")+"XYZ"[d[0]] for n,(a,d) in enumerate(motion)]
        info["reinforcement"]={"source_mm3":added,"clearance_mm3":gap}
        if grouped and not _defer_groups:return group_result(source,parts,info,ts,c,settings)
        return parts,info
    pitch,c,m,corner=map(float,(pitch,c,m,corner))
    if not math.isfinite(pitch+c+m+corner) or min(pitch,m)<=0 or min(c,corner)<0:raise ValueError("Invalid joint settings.")
    if min(ts.values())<m:raise ValueError("Wall thickness below minimum feature.")
    r,keys,raw=partition(source,ts);parts={k:v.copy() for k,v in raw.items()}
    reports=[];skips=0;protected={k:[] for k in keys}
    settings=settings or {}; default=settings.get("default","Finger"); overrides=settings.get("edges",{})
    if default not in STYLES:raise ValueError("Unknown global joint profile.")
    edge_list=contacts(raw,keys);valid_ids={edge_id(a,b) for a,b in edge_list}
    if set(overrides)-valid_ids:raise ValueError("Joint settings refer to missing seams.")
    actual_edges=[]; details={}; adjustments={}; omitted={}; hybrid=False; global_c=c
    adaptive=bool(settings.get("adaptive",False))
    preserve=bool(settings.get("preserve_bores",False))
    perforations={}; feature_reports={}; relief_reports={}; compensation_reports={}
    actual_parts=({k:solid(v.common(_finished).removeSplitter()) for k,v in raw.items()} if _finished is not None else None)
    for low,owner in edge_list:
        if same_group(low,owner,settings):continue
        i,si=low;j,sj=owner;k=3-i-j;eps=min(.01,ts[low]/10,ts[owner]/10)
        eid=edge_id(low,owner)
        if eid in _mitre_skip:continue
        spec=overrides.get(eid,{})
        style=spec.get("style",default);p=float(spec.get("pitch",pitch));c=float(spec.get("clearance",global_c))
        depth=float(spec.get("depth",0));pattern=spec.get("pattern",[])
        if style not in STYLES or any(x not in STYLES for x in pattern):raise ValueError(eid+": unknown profile.")
        if not math.isfinite(p+c+depth) or p<=0 or min(c,depth)<0:raise ValueError(eid+": invalid settings.")
        if style=="No joint" and not pattern:continue
        start,end=interior(r,k,ts);start+=m+c+corner;end-=m+c+corner;span=end-start
        if span<2*m+2*c:raise ValueError(eid+": insufficient edge length.")
        count=int(spec.get("count",1 if style=="Tongue and groove" and not pattern else max(1,min(50,round(span/p)))))
        if not 1<=count<=50:raise ValueError(eid+chr(58)+chr(32)+chr(49)+chr(32)+chr(116)+chr(111)+chr(32)+chr(53)+chr(48))
        while count>1 and span/count<2*m+2*c:
            if "count" in spec:raise ValueError(eid+": requested count leaves insufficient web.")
            count-=1
        step=span/count;width=min(step*.5,step-2*c-m)
        if style=="Tongue and groove" and not pattern and count==1:width=span-2*c-m
        if width<m:raise ValueError(eid+": finger width below minimum.")
        used=0;styles=[];adjustments[eid]=[];omitted[eid]=[];perforations[eid]=[]
        for n in range(count):
            kind=pattern[n%len(pattern)] if pattern else style
            if kind=="No joint":continue
            centre=start+(n+.5)*step
            def candidate(mid,candidate_depth):
                lo,hi=mid-width/2,mid+width/2
                rr=list(r);rr[i]=band(r,low,ts[low]);rr[j]=band(r,owner,ts[owner]);rr[k]=(lo,hi)
                if kind=="Finger" and candidate_depth==0:
                    tab=box(rr)
                    root=list(rr);a,b=rr[j];root[j]=(b,b+eps) if sj<0 else (a-eps,a);root=box(root)
                    cut=list(rr);a,b=rr[i];cut[i]=(a,b+c) if si<0 else (a-c,b);cut[k]=(lo-c,hi+c);cut=box(cut)
                    support=list(rr);a,b=rr[i];support[i]=(a,b+c+m) if si<0 else (a-c-m,b);support[k]=(lo-c-m,hi+c+m);support=box(support).cut(cut)
                else:
                    maxdepth=ts[owner]-c-m
                    d=candidate_depth if candidate_depth>0 else min(maxdepth,max(2*m,width if kind!="Tongue and groove" else ts[owner]*.6))
                    if d>maxdepth+TOL or d<m:raise ValueError(eid+": profile depth leaves insufficient backing.")
                    try:tab,cut,root=profile(kind,i,j,k,si,sj,rr[i],rr[j],mid,width,d,c,m)
                    except ValueError as ex:raise ValueError(eid+": "+str(ex))
                    # Profile envelope backing, conservatively reserve entire bounding prism.
                    bb=cut.BoundBox; support=[(bb.XMin,bb.XMax),(bb.YMin,bb.YMax),(bb.ZMin,bb.ZMax)]
                    a,b=support[i];support[i]=(a,b+m) if si<0 else (a-m,b)
                    a,b=support[k];support[k]=(a-m,b+m)
                    a,b=support[j];support[j]=(a-m,b) if sj<0 else (a,b+m)
                    support=box(support).cut(cut)
                    # Only the intentional root may extend beyond the original receiver.
                    if tab.cut(parts[owner].fuse(parts[low])).Volume>TOL:raise ValueError("profile exceeds source material")
                if relief:
                    if kind!="Finger":raise ValueError("Dogbone relief currently supports rectangular fingers only.")
                    if step-width-2*c-2*relief<m-TOL:
                        raise ValueError("Dogbone radius leaves insufficient web between sockets.")
                    # Through finger: socket concavities are in i-k plane.
                    # Blind finger: socket concavities are in j-k plane.
                    axis=j if candidate_depth==0 else i
                    inward=i if candidate_depth==0 else j
                    sg=si if candidate_depth==0 else sj
                    br=bounds(cut);end=br[inward][1 if candidate_depth==0 and sg<0 or candidate_depth!=0 and sg>0 else 0]
                    # Both penetration directions point inward for through slots,
                    # outward for blind slots.
                    axisvec=[0.]*3;axisvec[axis]=1.
                    relief_cut=cut
                    for v in br[k]:
                        pos=[0.]*3;pos[axis]=br[axis][0];pos[inward]=end;pos[k]=v
                        relief_cut=relief_cut.fuse(Part.makeCylinder(relief,br[axis][1]-br[axis][0],App.Vector(*pos),App.Vector(*axisvec)))
                    cut=relief_cut.removeSplitter()
                    # Reserve minimum nominal material beyond the expanded cutter.
                    sr=bounds(cut)
                    for a in (i,j,k):
                        l,h=sr[a]
                        if a==k:sr[a]=(l-m,h+m)
                        elif a==i:sr[a]=(l,h+m) if si<0 else (l-m,h)
                        elif candidate_depth!=0:sr[a]=(l-m,h) if sj<0 else (l,h+m)
                    support=box(sr).cut(cut)
                if radius:
                    if kind!="Finger":raise ValueError("Convex compensation currently supports rectangular fingers only.")
                    d=candidate_depth or ts[owner]
                    if d-radius<m-TOL or width-2*radius<m-TOL or step-width-2*c-2*max(radius,relief)<m-TOL:
                        raise ValueError("Corner size leaves insufficient nominal connector or web.")
                    trim,shoulder=butt_cuts(i,j,k,si,sj,rr,candidate_depth,c,radius,treatment)
                    # Trim the nominal male tip; expand only the receiving
                    # shoulder, leaving the nominal mating faces unchanged.
                    tab=solid(tab.cut(trim).removeSplitter())
                    # The relief at the mouth can straddle a free edge.
                    shoulder=shoulder.common(parts[owner])
                    cut=cut.fuse(shoulder).removeSplitter()
                    support=support.cut(shoulder).removeSplitter()
                bore_records=[]
                if preserve and kind=="Finger" and candidate_depth==0 and tab.cut(source).Volume>TOL:
                    tab,cut,root,support,bore_records=perforated_finger(source,raw[owner],tab,cut,root,support,rr,k,m)
                if not within(parts[low],root) or not within(parts[owner],cut) or not within(parts[owner],support) or any(cut.common(q).Volume>TOL for q in protected[owner]):
                    raise ValueError("insufficient backing or conflicting joint")
                # Never fill an existing opening, including on legacy full-depth fingers.
                if tab.cut(source).Volume>TOL:raise ValueError("connector intersects a source opening")
                if actual_parts is not None and settings.get("adapt_finished_depth") and kind=="Finger" and depth==0:
                    screen_finished(_finished,tab,cut,root,support,actual_parts[low],actual_parts[owner],i,j,k,m,kind,rr)
                return tab,cut,root,support,bore_records
            chosen=None;reason=""
            allow=adaptive and depth==0 and not preserve
            try:chosen=candidate(centre,depth);actual_depth=depth;actual_mid=centre
            except ValueError as ex:reason=str(ex)
            if chosen is None and actual_parts is not None and settings.get("adapt_finished_depth") and kind=="Finger" and depth==0:
                # Maintain the specified root and backing screens. Try the
                # deepest supported blind finger before shorter alternatives.
                maxd=ts[owner]-c-m-relief
                if maxd>=m:
                    for d in [maxd-(maxd-m)*n/12 for n in range(13)]:
                        try:chosen=candidate(centre,d);actual_depth=d;actual_mid=centre;break
                        except ValueError as ex:reason=str(ex)
            if chosen is None and allow:
                # Try local redistribution within the original connector cell, then
                # decreasing depth. Reserve clearance and minimum web between cells.
                room=max(0.,(step-width)/2-c-m/2)
                offsets=[0.] if room<.01 else [0.,room*.5,-room*.5,room,-room]
                maxd=ts[owner]-c-m
                preferred=min(maxd,max(2*m,width if kind!="Tongue and groove" else ts[owner]*.6))
                min_d=m if kind in ("Finger","Tongue and groove") else 2*m
                depths=[]
                if preferred>=min_d:
                    # Bounded depth search, highest candidates first; no monotonicity assumption.
                    depths=[preferred-(preferred-min_d)*i/12 for i in range(13)]
                trials=[(0.,off) for off in offsets[1:]]+[(d,off) for d in depths for off in offsets]
                for d,off in trials:
                    try:chosen=candidate(centre+off,d);actual_depth=d;actual_mid=centre+off;break
                    except ValueError as ex:reason=str(ex)
            if chosen is None:
                # Explicit depth/count/pattern assignments must not silently lose connectors.
                if preserve or spec or default!="Finger":raise ValueError(eid+": "+kind+" connector "+str(n+1)+" cannot fit ("+reason+"). Adjust depth, count, or profile.")
                skips+=1;omitted[eid].append(n+1);continue
            tab,cut,root,support,bore_records=chosen
            if bore_records:perforations[eid].append({"position":n+1,"depth":ts[owner],"bores":bore_records})
            if actual_depth!=depth or abs(actual_mid-centre)>1e-8:
                adjustments[eid].append({"position":n+1,"profile":kind,"depth":actual_depth or ts[owner],"shift":actual_mid-centre})
            if relief:
                relief_reports.setdefault(eid,[]).append({"position":n+1,"radius":relief,"corners":2})
            if radius:compensation_reports.setdefault(eid,[]).append({"position":n+1,"mode":treatment,"size":radius})
            if kind!="Finger" or actual_depth>0 or radius:hybrid=True
            if actual_parts is not None:
                rr=list(r);rr[i]=band(r,low,ts[low]);rr[j]=band(r,owner,ts[owner]);rr[k]=(actual_mid-width/2,actual_mid+width/2)
                try:
                    atab,acut,record=screen_finished(_finished,tab,cut,root,support,actual_parts[low],actual_parts[owner],i,j,k,m,kind,rr)
                except ValueError as ex:raise ValueError(eid+": connector "+str(n+1)+": "+str(ex))

                if record["retained_volume_fraction"]<1.-1e-7:
                    record["position"]=n+1;record["profile"]=kind
                    feature_reports.setdefault(eid,[]).append(record)
            parts[low]=parts[low].fuse(tab);parts[owner]=parts[owner].cut(cut)
            if actual_parts is not None:
                for key in (low,owner):actual_parts[key]=solid(parts[key].common(_finished).removeSplitter())
            protected[low].append(root);protected[owner].append(support);used+=1;styles.append(kind)
        if used==0:raise ValueError(eid+": no supported connectors. Existing openings or minimum backing obstruct this seam; try a smaller depth or different profile.")
        actual_edges.append((low,owner));details[eid]=styles
        reports.append((NAMES[KEYS.index(low)],NAMES[KEYS.index(owner)],used))
    # Require connected joint graph, not just disconnected panels.
    names=[NAMES[KEYS.index(k)] for k in keys];reached={names[0]}
    for _ in keys:
        for a,b,n in reports:
            if a in reached or b in reached:reached.update((a,b))
    if not grouped and not _mitre_skip and set(names)!=reached:raise ValueError("Selected walls do not form a connected joint graph.")
    parts={k:solid(v.removeSplitter()) for k,v in parts.items()};out=[parts[k] for k in keys]
    validate_parts(source,out)
    if grouped or _mitre_skip:
        order=[];directions=[] # complete-group motion checked after fusing
    elif hybrid or overrides or default!="Finger":
        motion=assembly_directions(parts,keys,max(ts.values()),max([global_c]+[float(v.get("clearance",global_c)) for v in overrides.values()]),source,actual_edges)
        if not motion:raise ValueError("No sampled straight-line assembly sequence found for these profiles. Change the conflicting joint types.")
        order=[a for a,d in motion];directions=["fixed" if n==0 else ("+" if d[1]>0 else "-")+"XYZ"[d[0]] for n,(a,d) in enumerate(motion)]
    else:
        order=assembly(parts,keys,max(ts.values()),global_c,source)
        if not order:raise ValueError("No sampled normal-insertion sequence found.")
        directions=["fixed" if n==0 else ("+" if k[1]>0 else "-")+"XYZ"[k[0]] for n,k in enumerate(order)]
    if actual_parts is not None:
        expected=[solid(q.common(_finished).removeSplitter()) for q in out]
        out=[actual_parts[k] for k in keys]
        for a,b in zip(out,expected):
            if a.cut(b).Volume>TOL or b.cut(a).Volume>TOL:raise ValueError("Finished partition differs from nominal clipping.")
        validate_parts(_finished,out)
    return out,{"keys":keys,"edges":reports,"skipped":skips,"order":[NAMES[KEYS.index(k)] for k in order],"directions":directions,"profiles":details,"adjustments":{k:v for k,v in adjustments.items() if v},"omitted":{k:v for k,v in omitted.items() if v},"perforations":{k:v for k,v in perforations.items() if v},"feature_clipping":feature_reports,"reinforcement":{},"dogbones":relief_reports,"convex_compensation":compensation_reports}

def decode_settings(c):
    return json.loads(c.JointSettings) if "JointSettings" in c.PropertiesList and c.JointSettings else {}
def decode(c):
    return {KEYS[int(i)]:float(v) for i,v in zip(c.WallIndices,c.WallThicknesses)}
class SurfaceConfig:
    def __init__(self,c):self.parts=None;c.Proxy=self
    def onChanged(self,c,p):
        if p in ("Source","WallIndices","WallThicknesses","Pitch","Clearance","MinFeature","CornerSetback","JointSettings"):self.parts=None
    def execute(self,c):
        self.parts=None
        parts,info=surface_joint(c.Source.Shape,decode(c),c.Pitch.Value,c.Clearance.Value,c.MinFeature.Value,c.CornerSetback.Value,decode_settings(c))
        if "ComponentGroups" in c.PropertiesList and c.ComponentGroups:
            expected=info.get("groups",[[NAMES[KEYS.index(k)]] for k in info["keys"]])
            if json.loads(c.ComponentGroups)!=expected:raise ValueError("Body grouping is fixed after creation; recreate the assembly to change it.")
        self.parts=parts
        c.AssemblyOrder=" -> ".join(info["order"])
        if "ExtractionDirections" in c.PropertiesList:c.ExtractionDirections="; ".join(a+": "+b for a,b in zip(info["order"],info["directions"]))
        c.EdgeReport="; ".join("%s/%s: %d"%x for x in info["edges"])+"; skipped: "+str(info["skipped"])
        if "AdaptiveReport" in c.PropertiesList:c.AdaptiveReport=json.dumps(info["adjustments"],sort_keys=True)
        if "PerforationReport" in c.PropertiesList:c.PerforationReport=json.dumps(info["perforations"],sort_keys=True)
        if "FeatureReport" in c.PropertiesList:c.FeatureReport=json.dumps(info["feature_clipping"],sort_keys=True)
        if "ReinforcementReport" in c.PropertiesList:c.ReinforcementReport=json.dumps(info["reinforcement"],sort_keys=True)
        if "ExternalFeatureReport" in c.PropertiesList:c.ExternalFeatureReport=json.dumps(info.get("external_features",{}),sort_keys=True)
        if "DogboneReport" in c.PropertiesList:c.DogboneReport=json.dumps(info.get("dogbones",{}),sort_keys=True)
        if "MitreReport" in c.PropertiesList:c.MitreReport=json.dumps(info.get("mitres",{}),sort_keys=True)
        if "CompensationReport" in c.PropertiesList:c.CompensationReport=json.dumps(info.get("convex_compensation",{}),sort_keys=True)
    def dumps(self):return None
    def loads(self,state):self.parts=None
class SurfaceFeature:
    def __init__(self,f,c,i):
        f.addProperty("App::PropertyLinkGlobal","Parameters","Surface interlock");f.Parameters=c
        f.addProperty("App::PropertyInteger","PanelIndex","Surface interlock");f.PanelIndex=i
        f.setEditorMode("Parameters",1);f.setEditorMode("PanelIndex",1);f.Proxy=self
    def execute(self,f):
        c=f.Parameters
        parts=getattr(c.Proxy,"parts",None)
        if parts is None:c.Proxy.execute(c);parts=c.Proxy.parts
        q=parts[f.PanelIndex].Solids[0].copy();loc=q.Placement;q.Placement=App.Placement()
        q.transformShape(loc.toMatrix(),True,True);f.Shape=solid(q)
    def dumps(self):return None
    def loads(self,state):pass
def create_surface(body,ts,pitch=15.,c=.2,m=.8,corner=0.,settings=None):
    if not body.isDerivedFrom("PartDesign::Body") or body.Tip is None or not body.getGlobalPlacement().isIdentity() or body.getParentGeoFeatureGroup() is not None:raise ValueError("Select a top-level Body with identity placement.")
    src=body.Tip;parts,info=surface_joint(src.Shape,ts,pitch,c,m,corner,settings)
    d=body.Document;old=body.Visibility if App.GuiUp else None;d.openTransaction("KPB surface interlock")
    try:
        config=d.addObject("App::FeaturePython","SurfaceParameters");config.Label="Surface interlock parameters"
        config.addProperty("App::PropertyLinkGlobal","Source","Source");config.Source=src;config.setEditorMode("Source",1)
        config.addProperty("App::PropertyIntegerList","WallIndices","Walls");config.WallIndices=[KEYS.index(k) for k in info.get("wall_keys",info["keys"])];config.setEditorMode("WallIndices",1)
        config.addProperty("App::PropertyFloatList","WallThicknesses","Walls");config.WallThicknesses=[ts[k] for k in info.get("wall_keys",info["keys"])]
        for key,value in (("Pitch",pitch),("Clearance",c),("MinFeature",m),("CornerSetback",corner)):
            config.addProperty("App::PropertyLength",key,"Joint");setattr(config,key,value)
        config.addProperty("App::PropertyString","JointSettings","Joint");config.JointSettings=json.dumps(settings or {},sort_keys=True)
        for key in ("AssemblyOrder","EdgeReport","ExtractionDirections","AdaptiveReport","PerforationReport","FeatureReport","ReinforcementReport","ExternalFeatureReport","DogboneReport","MitreReport","CompensationReport"):
            config.addProperty("App::PropertyString",key,"Validation");config.setEditorMode(key,1)
        config.addProperty("App::PropertyString","ComponentGroups","Walls");config.ComponentGroups=json.dumps(info.get("groups",[[NAMES[KEYS.index(k)]] for k in info["keys"]]));config.setEditorMode("ComponentGroups",1)
        SurfaceConfig(config);out=[]
        for n,k in enumerate(info["keys"]):
            name=NAMES[KEYS.index(k)];b=d.addObject("PartDesign::Body","Surface"+name);b.Label=body.Label+" - "+info.get("labels",[NAMES[KEYS.index(z)]+" panel" for z in info["keys"]])[n]
            f=b.newObject("PartDesign::FeaturePython","SurfaceJoint"+name);SurfaceFeature(f,config,n)
            if App.GuiUp:
                from kpb_interlock_gui import JointView
                JointView(f.ViewObject)
            out.append(f)
        d.recompute()
        if any(x in config.State for x in ("Invalid","Error")):raise ValueError("Parameter recompute failed.")
        validate_parts(src.Shape,[f.Shape for f in out])
        if App.GuiUp:body.Visibility=False
        d.commitTransaction();return config,out,info
    except Exception:
        d.abortTransaction()
        if App.GuiUp:body.Visibility=old
        raise
