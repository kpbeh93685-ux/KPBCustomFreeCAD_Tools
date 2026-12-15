"""Orthogonal equal-wall mitres in all axes; coordinated vertex cells."""
import math,itertools
import FreeCAD as A
import Part
from kpb_interlock_enclosure import box,KEYS,NAMES,norm,clear_path,within
from kpb_interlock_geometry import bounds,TOL
from kpb_interlock_v07 import solid,validate_parts
from kpb_interlock_profiles import edge_id,assembly_directions

MODES=["Butt","Mitre 45 degrees","Concealed mitre"]

def selected(keys,settings):
    mode=settings.get("seam_geometry","Butt")
    if mode not in MODES:raise ValueError("Unknown seam geometry.")
    from kpb_interlock_surface import same_group
    out={}
    for a,b in itertools.combinations(keys,2):
        if a[0]==b[0] or same_group(a,b,settings):continue
        eid=edge_id(a,b)
        default=mode if b[0]!=2 else settings.get("top_seam" if b[1]>0 else "bottom_seam","Butt")
        chosen=settings.get("edges",{}).get(eid,{}).get("seam_geometry",default)
        if chosen not in MODES:raise ValueError("Unknown seam geometry.")
        if chosen!="Butt":
            out[eid]=(a,b,chosen)
    return out

def corner_frame(r,a,b):
    i,j=a[0],b[0];k=3-i-j
    origin=A.Vector();origin[i]=r[i][0 if a[1]<0 else 1];origin[j]=r[j][0 if b[1]<0 else 1]
    n=A.Vector();n[i]=-a[1];n[j]=b[1];n.normalize()
    t=A.Vector();t[i]=-a[1];t[j]=-b[1];t.normalize()
    axial=A.Vector();axial[k]=1.
    def vector(u,v,z):return origin+n*u+t*v+axial*z
    def prism(u0,u1,v0,v1,z0,z1):
        vs=[vector(u,v,z0) for u,v in [(u0,v0),(u1,v0),(u1,v1),(u0,v1),(u0,v0)]]
        return Part.Face(Part.makePolygon(vs)).extrude(axial*(z1-z0))
    return n,t,vector,prism

def corner_zone(r,ts,a,b):
    from kpb_interlock_surface import band,interior
    i,j=a[0],b[0];k=3-i-j
    rr=list(r);rr[i]=band(r,a,ts[a]);rr[j]=band(r,b,ts[b]);rr[k]=interior(r,k,ts)
    return box(rr),rr[k]

def replace_zone(parts,keys,zone,material,allocations):
    old=parts[keys[0]]
    for k in keys[1:]:old=old.fuse(parts[k])
    union=old.common(zone)
    if material.cut(union).Volume>TOL or union.cut(material).Volume>TOL:
        raise ValueError("Corner transition intersects another component or existing clearance.")
    if abs(sum(x.Volume for x in allocations.values())-material.Volume)>max(TOL,material.Volume*1e-8):
        raise ValueError("Corner partition volume mismatch.")
    for a,b in itertools.combinations(allocations.values(),2):
        if a.common(b).Volume>TOL:raise ValueError("Corner partition overlap.")
    for k in keys:
        v=parts[k].cut(zone)
        q=allocations[k]
        if q.Volume>TOL:v=v.fuse(q)
        parts[k]=solid(v.removeSplitter())

def vertex_cells(source,ts,parts,choices,settings):
    from kpb_interlock_surface import band,same_group
    r=bounds(source);report={"coordinated":0,"mixed_legacy":0}
    for ks in itertools.combinations([k for k in KEYS if k in ts],3):
        if len({k[0] for k in ks})!=3:continue
        cross=[(a,b) for a,b in itertools.combinations(ks,2) if not same_group(a,b,settings)]
        if not any(edge_id(a,b) in choices for a,b in cross):continue
        if not all(edge_id(a,b) in choices for a,b in cross):
            report["mixed_legacy"]+=1;continue
        if max(ts[k] for k in ks)-min(ts[k] for k in ks)>1e-6:
            raise ValueError("Coordinated three-way 45 degree mitres require equal corner wall thickness.")
        rr=[band(r,k,ts[k]) for k in ks];zone=box(rr);material=source.common(zone)
        if material.Volume<=TOL:continue
        L=4*max(ts[k] for k in ks);alloc={}
        # Nearest exterior plane wins. All three halfspaces are clipped to
        # the same vertex cell; connector cuts remain outside these cells.
        for a in ks:
            q=material
            for b in ks:
                if a==b:continue
                aa,bb=sorted((a,b),key=KEYS.index);k=3-aa[0]-bb[0]
                _,_,_,prism=corner_frame(r,aa,bb)
                u=(-L,0) if a==aa else (0,L)
                q=q.common(prism(*u,-L,L,*rr[k]))
            alloc[a]=q
        replace_zone(parts,ks,zone,material,alloc);report["coordinated"]+=1
    return report

def raw_mitres(source,ts,parts,choices,settings=None,report=None):
    from kpb_interlock_surface import wall_envelope
    r=wall_envelope(source)
    for eid,(a,b,mode) in choices.items():
        if abs(ts[a]-ts[b])>1e-6:raise ValueError(eid+": 45 degree mitre requires equal adjacent wall thicknesses.")
        zone,z=corner_zone(r,ts,a,b);material=source.common(zone).removeSplitter()
        n,t,vec,prism=corner_frame(r,a,b);L=4*ts[a]
        qa=material.common(prism(-L,0,-L,L,*z));qb=material.cut(qa)
        replace_zone(parts,(a,b),zone,material,{a:qa,b:qb})
    vertex=vertex_cells(source,ts,parts,choices,settings or {})
    if report is not None:report.update(vertex)
    return parts

def generate(source,ts,pitch,c,m,corner,settings,choices):
    from kpb_interlock_surface import surface_joint,wall_core,nominal_shell,group_layout,group_result,same_group,external_additions,reinforcement,attach_internal,final_internal_report,protect_corner_bores
    keys=[k for k in KEYS if k in ts]
    if not settings.get("preserve_finished"):raise ValueError("Mitre requires Preserve finished geometry.")
    grouped=any(len(g)>1 for g in group_layout(keys,settings))
    if min(pitch,m)<=0 or min(c,corner)<0:raise ValueError("Invalid mitre settings.")
    core=wall_core(source) if settings.get("local_wall_envelope") else source
    nominal=nominal_shell(core,ts)
    additions,added,removed=reinforcement(core,nominal,ts,c,settings)
    shell=solid(core.common(nominal).removeSplitter())
    clean=dict(settings);clean.update(seam_geometry="Butt",bottom_seam="Butt",top_seam="Butt",groups={},local_wall_envelope=False)
    skip=set(choices)|{edge_id(a,b) for a,b in itertools.combinations(keys,2) if a[0]!=b[0] and same_group(a,b,settings)}
    clean["edges"]={k:v for k,v in settings.get("edges",{}).items() if k not in skip}
    raw,info=surface_joint(shell,ts,pitch,c,m,corner,clean,_mitre_skip=tuple(skip))
    vertices={}
    parts=raw_mitres(shell,ts,dict(zip(info["keys"],raw)),choices,settings,vertices)
    r=bounds(core);relief=float(settings.get("relief_radius",0.))
    if not math.isfinite(relief) or relief<0:raise ValueError("Invalid dogbone radius.")
    from kpb_interlock_compensation import options,mitre_cuts
    treatment,radius=options(settings)
    mitres={}
    for eid,(a,b,mode) in choices.items():
        spec=settings.get("edges",{}).get(eid,{})
        style=spec.get("style",settings.get("default","Finger"))
        if style!="Finger" or any(x!="Finger" for x in spec.get("pattern",[])):raise ValueError(eid+": mitres currently support Finger only.")
        p=float(spec.get("pitch",pitch));gap=float(spec.get("clearance",c));explicit=float(spec.get("depth",0))
        if not math.isfinite(p+gap+explicit) or p<=0 or min(gap,explicit)<0:raise ValueError("Invalid mitre parameters.")
        zone,z=corner_zone(r,ts,a,b);material=core.common(zone).removeSplitter()
        n,t,vec,prism=corner_frame(r,a,b);L=4*ts[a]
        start,end=z[0]+m+gap+corner+relief,z[1]-m-gap-corner-relief;span=end-start
        count=int(spec.get("count",max(1,min(50,round(span/p)))))
        if not 1<=count<=50 or span/count<2*m+2*gap+2*relief:raise ValueError(eid+": insufficient connector spacing.")
        step=span/count;width=min(step*.5,step-2*gap-2*relief-m)
        if width<m:raise ValueError(eid+": insufficient finger width.")
        if mode=="Concealed mitre" and radius:raise ValueError("Concealed mitre with convex compensation is not yet supported.")
        if mode=="Concealed mitre" and relief:raise ValueError("Concealed mitre with dogbone relief is not yet supported.")
        rows=[]
        # Check an m-square path across the root plus independent backing.
        for j in range(count):
            mid=start+(j+.5)*step;lo,hi=mid-width/2,mid+width/2
            maxd=ts[a]/math.sqrt(2)-gap-relief
            ds=[explicit] if explicit else [maxd-(maxd-m)*i/12 for i in range(13)] if maxd>=m else []
            chosen=None
            for d in ds:
                if d<m or d>maxd+1e-7:continue
                if radius and (d-radius<m-TOL or width-2*radius<m-TOL or step-width-2*gap-2*max(radius,relief)<m-TOL):continue
                for s0 in [ts[a]*math.sqrt(2)*i/32 for i in range(33)]:
                    s1=s0+m
                    root=prism(-m,d,s0,s1,mid-m/2,mid+m/2)
                    if not within(material,root):continue
                    back=prism(d+gap+relief,d+gap+relief+m,s0,s1,mid-m/2,mid+m/2)
                    if not within(parts[b],back):continue
                    if mode=="Concealed mitre":
                        # Socket permits either adjacent outward wall translation.
                        # Require a conservative continuous skin around the whole cutter.
                        sv0=s0-d-gap;sv1=s1+d+gap
                        reserve=prism(-.01,d+gap+m,sv0-m,sv1+m,lo-gap,hi+gap)
                        if not within(material,reserve):continue
                        tab=prism(0,d,s0,s1,lo,hi)
                        cutter=prism(0,d+gap,sv0,sv1,lo-gap,hi+gap)
                    else:
                        tab=material.common(prism(0,d,-L,L,lo,hi))
                        cutter=prism(0,d+gap,-L,L,lo-gap,hi+gap)
                        if relief:
                            for zz in (lo-gap,hi+gap):
                                centre=vec(d+gap,-L,zz)
                                cutter=cutter.fuse(Part.makeCylinder(relief,2*L,centre,t))
                    if radius:
                        trim,shoulder=mitre_cuts(n,t,vec,L,3-a[0]-b[0],d,lo,hi,gap,radius,treatment)
                        tab=tab.cut(trim).removeSplitter()
                        cutter=cutter.fuse(shoulder)
                    cut=parts[b].common(cutter).common(zone)
                    if tab.Volume<=TOL or tab.cut(parts[b]).Volume>TOL or tab.cut(cut).Volume>TOL:continue
                    try:pa=solid(parts[a].fuse(tab).removeSplitter());pb=solid(parts[b].cut(cut).removeSplitter())
                    except ValueError:continue
                    if not within(pa,root) or not within(pb,back):continue
                    chosen=pa,pb,d;break
                if chosen:break
            if not chosen:raise ValueError(eid+": connector "+str(j+1)+" has no supported mitre root/backing. Increase wall thickness or reduce clearance/relief.")
            parts[a],parts[b],d=chosen;rows.append({"position":j+1,"depth":d,"shift":0.,"profile":"Finger"})
        info["edges"].append((NAMES[KEYS.index(a)],NAMES[KEYS.index(b)],count));info["profiles"][eid]=["Finger"]*count
        info["adjustments"][eid]=rows;mitres[eid]={"geometry":mode,"angle_deg":45,"connectors":count,"depths":[x["depth"] for x in rows]}
        if radius:info.setdefault("convex_compensation",{})[eid]=[{"position":j+1,"mode":treatment,"size":radius} for j in range(count)]
        if relief:info["dogbones"][eid]=[{"position":j+1,"radius":relief,"corners":2} for j in range(count)]
    out=[attach_internal(parts[k],additions[k],k) if k in additions else parts[k] for k in keys]
    out,records=protect_corner_bores(core,nominal,out,keys,ts,c,m,settings,pitch,corner)
    validate_parts(core,out)
    info["reinforcement"]=final_internal_report(core,nominal,out,keys,additions,added,removed,records)
    info["mitres"]=mitres;info["mitre_vertices"]=vertices
    if grouped:return group_result(source,out,info,ts,c,settings,external_core=core)
    out,reports=external_additions(source,core,out,keys)
    info["external_features"]=reports
    parts=dict(zip(keys,out));validate_parts(source,out)
    edges=[(a,b) for a,b in itertools.combinations(keys,2) if edge_id(a,b) in info["profiles"]]
    motion=assembly_directions(parts,keys,max(ts.values()),max([c]+[float(v.get("clearance",c)) for v in settings.get("edges",{}).values()]),source,edges)
    if not motion:raise ValueError("No sampled straight-line assembly for complete mitred enclosure.")
    info["order"]=[NAMES[KEYS.index(a)] for a,d in motion]
    info["directions"]=["fixed" if j==0 else ("+" if d[1]>0 else "-")+"XYZ"[d[0]] for j,(a,d) in enumerate(motion)]
    info["mitres"]=mitres
    return out,info
