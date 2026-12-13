"""KPB Adaptive Placement Array: native links driven by geometric references."""
import math
import FreeCAD as App
import Part
V=App.Vector
AXES={"+X":V(1,0,0),"-X":V(-1,0,0),"+Y":V(0,1,0),"-Y":V(0,-1,0),"+Z":V(0,0,1),"-Z":V(0,0,-1)}
MODES=["Original","Inward","Outward","Tangent","Face / hole normal","Mate mounting faces"]
POSITIONS=["XYZ anchor to target","XY target / preserve Z","XZ target / preserve Y","YZ target / preserve X","Relative points","XY target / fixed bottom Z"]
def parents(obj):
    result=[]
    while hasattr(obj,"getParentGeoFeatureGroup"):
        obj=obj.getParentGeoFeatureGroup()
        if obj is None: break
        if obj in result: raise ValueError("Cyclic container")
        result.append(obj)
    return result
def world(obj):
    p=App.Placement(obj.Placement)
    for o in parents(obj): p=o.Placement.multiply(p)
    return p
def local_shape(obj,name=""):
    if not hasattr(obj,"Shape") or obj.Shape.isNull(): raise ValueError("Object has no usable shape: "+obj.Label)
    if name:
        s=obj.getSubObject(name)
        if not isinstance(s,Part.Shape) or s.isNull(): raise ValueError("Missing reference: "+name)
    else: s=obj.Shape
    s=s.copy()
    s.Placement=obj.Placement.inverse().multiply(s.Placement)
    return s
def world_shape(obj,name=""):
    s=local_shape(obj,name)
    s.Placement=world(obj).multiply(s.Placement)
    return s
def point(s):
    if s.ShapeType=="Vertex": return s.Point
    if s.ShapeType=="Edge":
        if isinstance(s.Curve,Part.Circle): return s.Curve.Center
        return s.valueAt((s.FirstParameter+s.LastParameter)/2) if isinstance(s.Curve,Part.Line) else s.CenterOfMass
    if s.ShapeType=="Face": return s.CenterOfMass
    b=s.BoundBox
    return b.Center
def anchor(obj,name,kind):
    if kind=="Origin": return V()
    if kind in ("Bounding-box centre","Bottom centre","Top centre"):
        b=local_shape(obj).BoundBox
        if kind=="Bottom centre":return V(b.Center.x,b.Center.y,b.ZMin)
        if kind=="Top centre":return V(b.Center.x,b.Center.y,b.ZMax)
        return b.Center
    if not name: raise ValueError("Select a source anchor subelement.")
    return point(local_shape(obj,name))
def normal(s):
    if s.ShapeType=="Face":
        u0,u1,v0,v1=s.ParameterRange
        return s.normalAt((u0+u1)/2,(v0+v1)/2)
    if s.ShapeType=="Edge" and isinstance(s.Curve,Part.Circle): return s.Curve.Axis
    raise ValueError("Normal alignment requires a face or circular edge.")
def tangent(s,p):
    if s.ShapeType!="Edge": raise ValueError("Tangent alignment requires a path or boundary edge.")
    near=Part.Vertex(p).distToShape(s)[1][0][1]
    t=s.Curve.parameter(near)
    t=max(s.FirstParameter,min(s.LastParameter,t))
    return s.tangentAt(t)
def target(obj,name,idx,count):
    s=world_shape(obj,name)
    if count:
        if s.ShapeType!="Edge": raise ValueError("Path target must be an edge.")
        closed=s.isClosed()
        pts=s.discretize(Number=count+1 if closed else max(2,count))
        if count==1 and not closed: p=s.valueAt((s.FirstParameter+s.LastParameter)/2)
        else: p=pts[idx]
        return p,s
    return point(s),s
def calculate(src,anchor_name,anchor_kind,tgt,tgt_name,idx,count,mode,axis,upright,angle,offset,ref=None,refname="",boundary=None,boundname="",manual=None,tilt=None,position=POSITIONS[0],first=None,elevation=0.,adjust=None):
    a=anchor(src,anchor_name,anchor_kind)
    p,s=target(tgt,tgt_name,idx,count)
    r=world(src).Rotation
    f=r.multVec(AXES[axis])
    direction=None
    if mode in ("Inward","Outward"):
        if ref is None: raise ValueError("Select a reference centre (vertex, edge, face or object).")
        c=point(world_shape(ref,refname))
        direction=c-p
        # A selected boundary makes alignment perpendicular to the edge,
        # rather than radial towards the centre (important on rectangular frames).
        if boundary is not None:
            b=world_shape(boundary,boundname)
            if b.ShapeType!="Edge":
                if not b.Edges: raise ValueError("Reference boundary contains no edges.")
                b=min(b.Edges,key=lambda e:Part.Vertex(p).distToShape(e)[0])
            v=tangent(b,p)
            inward=V(-v.y,v.x,0)
            if inward.Length<1e-8: raise ValueError("Boundary is vertical; cannot infer an XY normal.")
            if inward.dot(direction)<0: inward=-inward
            direction=inward
        if mode=="Outward": direction=-direction
    elif mode=="Tangent":
        b=world_shape(boundary,boundname) if boundary else s
        if b.ShapeType!="Edge":
            edges=b.Edges
            if not edges: raise ValueError("Reference boundary contains no edges.")
            b=min(edges,key=lambda e:Part.Vertex(p).distToShape(e)[0])
        direction=tangent(b,p)
    elif mode=="Face / hole normal": direction=normal(s)
    if mode=="Mate mounting faces":
        if anchor_kind!="Selected geometry" or not anchor_name:
            raise ValueError("Select a planar source mounting face as the anchor.")
        source_face=local_shape(src,anchor_name)
        if source_face.ShapeType!="Face" or not isinstance(source_face.Surface,Part.Plane) or s.ShapeType!="Face" or not isinstance(s.Surface,Part.Plane):
            raise ValueError("Face mating requires planar source and target faces.")
        r=App.Rotation(r.multVec(normal(source_face)),-normal(s)).multiply(r)
    if direction is not None:
        if upright:
            f=V(f.x,f.y,0); direction=V(direction.x,direction.y,0)
            if min(f.Length,direction.Length)<1e-8: raise ValueError("Cannot align in XY: choose another facing axis or disable Keep upright.")
            yaw=math.degrees(math.atan2(f.cross(direction).z,f.dot(direction)))
            r=App.Rotation(V(0,0,1),yaw).multiply(r)
        else:
            if direction.Length<1e-8: raise ValueError("Target orientation is undefined.")
            r=App.Rotation(f,direction).multiply(r)
    # Explicit world-axis corrections about the captured mounting anchor.
    if tilt is not None:
        r=App.Rotation(V(1,0,0),tilt.x).multiply(r)
        r=App.Rotation(V(0,1,0),tilt.y).multiply(r)
    r=App.Rotation(V(0,0,1),angle).multiply(r)
    sourcepoint=world(src).multVec(a)
    if position=="Relative points":
        if first is None:raise ValueError("Relative mode requires a first target.")
        p=sourcepoint+p-target(*first)[0]
    elif position=="XY target / preserve Z":p=V(p.x,p.y,sourcepoint.z)
    elif position=="XZ target / preserve Y":p=V(p.x,sourcepoint.y,p.z)
    elif position=="YZ target / preserve X":p=V(sourcepoint.x,p.y,p.z)
    elif position not in (POSITIONS[0],POSITIONS[-1]):raise ValueError("Unknown placement mode: "+position)
    # Per-instance world-axis orientation override or correction.
    adjust=adjust or {}
    if adjust.get("override") is not None:r=adjust["override"]
    extra=adjust.get("rotation",V())
    for ax,ang in ((V(1,0,0),extra.x),(V(0,1,0),extra.y),(V(0,0,1),extra.z)):
        r=App.Rotation(ax,ang).multiply(r)
    # Fixed bottom refers to the *rotated* geometry, not its unrotated bounding box.
    if position==POSITIONS[-1]:
        shape=local_shape(src)
        final_r=r.multiply(manual.Rotation) if manual is not None else r
        shape.Placement=App.Placement(-final_r.multVec(a),final_r).multiply(shape.Placement)
        p=V(p.x,p.y,elevation-shape.BoundBox.ZMin-(r.multVec(manual.Base).z if manual is not None else 0))
    p=p+offset+adjust.get("offset",V())
    result=App.Placement(p-r.multVec(a),r)
    if manual is not None:
        # Manual is expressed as a local correction about the anchor.
        rr=r.multiply(manual.Rotation)
        result=App.Placement(p+r.multVec(manual.Base)-rr.multVec(a),rr)
    return result
class PlacementDriver:
    def __init__(self,obj):
        obj.Proxy=self
        for typ,name,desc in [
            ("Link","Source","Original linked object"),("String","AnchorElement","Source subelement"),("String","AnchorKind","Anchor interpretation"),
            ("Link","Target","Target object"),("String","TargetElement","Target subelement"),("Integer","PathIndex","Sample index"),("Integer","PathCount","Samples on edge; zero = direct target"),
            ("Enumeration","Orientation","Alignment mode"),("Enumeration","FacingAxis","Source local axis that faces the target direction"),("Bool","KeepUpright","Rotate about world Z only"),
            ("Angle","ExtraRotation","Additional rotation about world Z"),("Vector","ExtraTilt","Additional world X/Y rotation in degrees"),("Vector","WorldOffset","XYZ translation in world coordinates"),
            ("Link","ReferenceCentre","Centre for inward/outward alignment"),("String","CentreElement","Centre subelement"),
            ("Link","Boundary","Reference edge or shape for tangent alignment"),("String","BoundaryElement","Boundary subelement"),
            ("Placement","ManualCorrection","Local translation and rotation about source anchor"),
            ("Placement","Result","Computed link placement"),("String","Status","Latest computation status"),("LinkList","Containers","Ancestor placements")]:
            obj.addProperty("App::Property"+typ,name,"Adaptive Placement",desc)
        obj.Orientation=MODES;obj.FacingAxis=list(AXES);ensure_v3(obj);obj.setEditorMode("Result",1);obj.setEditorMode("Status",1);obj.setEditorMode("Containers",2)
    def execute(self,o):
        try:
            if o.Source is None or o.Target is None: raise ValueError("Source or target was deleted.")
            o.Result=calculate(o.Source,o.AnchorElement,o.AnchorKind,o.Target,o.TargetElement,o.PathIndex,o.PathCount,str(o.Orientation),str(o.FacingAxis),o.KeepUpright,o.ExtraRotation.Value,o.WorldOffset,o.ReferenceCentre,o.CentreElement,o.Boundary,o.BoundaryElement,o.ManualCorrection,getattr(o,"ExtraTilt",V()),getattr(o,"PositionMode",POSITIONS[0]),first_target(o),getattr(o,"BottomElevation",0.).Value if hasattr(o,"BottomElevation") else 0.,get_adjust(o))
            o.Status="OK"
        except Exception as e:
            o.Status=str(e)
            raise RuntimeError("Adaptive Placement: "+str(e))
    def dumps(self): return None
    def loads(self,state): return None

def ensure_v3(o):
    defs=[
        ("Enumeration","PositionMode","How target coordinates determine placement"),
        ("Link","FirstTarget","Reference target for relative point placement"),
        ("String","FirstElement","Reference target subelement"),
        ("Integer","FirstIndex","Reference path sample index"),
        ("Integer","FirstCount","Reference path sample count"),
        ("Distance","BottomElevation","World Z of lowest geometry before offsets"),
        ("Vector","InstanceOffset","Additional world XYZ correction in mm"),
        ("Vector","InstanceRotation","Additional world XYZ correction in degrees"),
        ("Bool","OverrideOrientation","Use explicit world orientation"),
        ("Rotation","AbsoluteOrientation","Explicit world orientation"),
        ("String","InstanceGroup","Named selection group"),
        ("Bool","Excluded","Excluded from visible array; retained for restoration")]
    for typ,name,desc in defs:
        if name not in o.PropertiesList:
            o.addProperty("App::Property"+typ,name,"Adaptive Placement",desc)
            if name=="PositionMode":o.PositionMode=POSITIONS
def first_target(o):
    if getattr(o,"FirstTarget",None):return (o.FirstTarget,o.FirstElement,o.FirstIndex,o.FirstCount)
    return None
def get_adjust(o):
    return dict(offset=getattr(o,"InstanceOffset",V()),rotation=getattr(o,"InstanceRotation",V()),
                override=getattr(o,"AbsoluteOrientation",None) if getattr(o,"OverrideOrientation",False) else None,
                group=getattr(o,"InstanceGroup",""),excluded=getattr(o,"Excluded",False),
                manual=getattr(o,"ManualCorrection",App.Placement()))
def configure(drv,src,anchor_name,anchor_kind,t,mode,axis,upright,angle,offset,centre,boundary,tilt,position,first,elevation,adjust):
    ensure_v3(drv)
    if "ExtraTilt" not in drv.PropertiesList:drv.addProperty("App::PropertyVector","ExtraTilt","Adaptive Placement","Additional world X/Y rotation in degrees")
    drv.Orientation=MODES;drv.Orientation=mode
    drv.Source=src;drv.AnchorElement=anchor_name;drv.AnchorKind=anchor_kind
    drv.Target,drv.TargetElement,drv.PathIndex,drv.PathCount=t
    drv.FacingAxis=axis;drv.KeepUpright=upright;drv.ExtraRotation=angle;drv.WorldOffset=offset;drv.ExtraTilt=tilt
    drv.ReferenceCentre,drv.CentreElement=centre;drv.Boundary,drv.BoundaryElement=boundary
    drv.PositionMode=position;drv.BottomElevation=elevation
    drv.FirstTarget,drv.FirstElement,drv.FirstIndex,drv.FirstCount=first if position=="Relative points" else (None,"",0,0)
    drv.InstanceOffset=adjust.get("offset",V());drv.InstanceRotation=adjust.get("rotation",V())
    drv.OverrideOrientation=adjust.get("override") is not None
    drv.AbsoluteOrientation=adjust.get("override") or App.Rotation()
    drv.InstanceGroup=adjust.get("group","");drv.Excluded=adjust.get("excluded",False)
    drv.ManualCorrection=adjust.get("manual",App.Placement())
    containers=[]
    for ob in (src,t[0],centre[0],boundary[0],first[0] if first else None):
        if ob:
            for par in parents(ob):
                if par not in containers:containers.append(par)
    drv.Containers=containers
def array_pairs(group):
    if not hasattr(group,"Group"):return []
    drivers=[o for o in group.Group if isinstance(getattr(o,"Proxy",None),PlacementDriver)]
    links=[o for o in group.Group if o.TypeId=="App::Link"]
    pairs=[]
    for drv in drivers:
        matches=[l for l in links if any(key=="LinkPlacement" and exp==drv.Name+".Result" for key,exp in l.ExpressionEngine)]
        if len(matches)!=1:return []
        pairs.append((drv,matches[0]))
    return pairs if len(pairs)==len(links) else []
def create(doc,src,anchor_name,anchor_kind,targets,mode="Original",axis="+X",upright=True,angle=0.,offset=None,centre=(None,""),boundary=(None,""),hide=True,tilt=None,position=POSITIONS[0],elevation=0.,adjustments=None,existing=None):
    if offset is None:offset=V()
    if tilt is None:tilt=V()
    if not targets or len(targets)>300:raise ValueError("Choose 1–300 targets.")
    adjustments=adjustments if adjustments is not None else [{} for _ in targets]
    if len(adjustments)!=len(targets):raise ValueError("Instance settings do not match targets.")
    first=targets[0]
    poses=[calculate(src,anchor_name,anchor_kind,*t,mode,axis,upright,angle,offset,*centre,*boundary,manual=adj.get("manual"),tilt=tilt,position=position,first=first,elevation=elevation,adjust=adj) for t,adj in zip(targets,adjustments)]
    pairs=array_pairs(existing) if existing else []
    if existing and len(pairs)!=len(targets):raise ValueError("Editing an existing array does not support adding/removing targets; exclude or restore instead.")
    doc.openTransaction("Edit Adaptive Placement Array" if existing else "Adaptive Placement Array")
    try:
        group=existing or doc.addObject("App::DocumentObjectGroup","AdaptivePlacementArray")
        if not existing:group.Label="Adaptive Placement Array - "+src.Label
        links=[];drivers=[]
        for j,(t,pose,adj) in enumerate(zip(targets,poses,adjustments),1):
            if existing:drv,link=pairs[j-1]
            else:
                drv=doc.addObject("App::FeaturePython","KPBPlacementDriver")
                PlacementDriver(drv);drv.Label="Placement %03d (edit settings here)"%j
                link=doc.addObject("App::Link","KPBPlacementLink");link.Label="%s %03d"%(src.Label,j)
                link.setLink(src);link.LinkTransform=False
                group.addObject(drv);group.addObject(link)
            configure(drv,src,anchor_name,anchor_kind,t,mode,axis,upright,angle,offset,centre,boundary,tilt,position,first,elevation,adj)
            drv.Result=pose
            if not existing:
                link.LinkPlacement=pose;link.setExpression("LinkPlacement",drv.Name+".Result")
            links.append(link);drivers.append(drv)
        doc.recompute()
        if any(not l.LinkedObject for l in links):raise ValueError("Link creation failed.")
        bad=[o for o in drivers if o.Status!="OK"]
        if bad:raise ValueError("Placement computation failed: "+bad[0].Status)
        if App.GuiUp:
            for link,adj in zip(links,adjustments):link.Visibility=not adj.get("excluded",False)
            src.Visibility=not hide
        doc.commitTransaction()
        return group,links
    except Exception:
        doc.abortTransaction()
        raise
