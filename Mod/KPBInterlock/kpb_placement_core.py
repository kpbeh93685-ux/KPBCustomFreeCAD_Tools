"""KPB Adaptive Placement Array: native links driven by geometric references."""
import math
import FreeCAD as App
import Part
V=App.Vector
AXES={"+X":V(1,0,0),"-X":V(-1,0,0),"+Y":V(0,1,0),"-Y":V(0,-1,0),"+Z":V(0,0,1),"-Z":V(0,0,-1)}
MODES=["Original","Inward","Outward","Tangent","Face / hole normal","Mate mounting faces"]
MATCH_POSITION="Copy relative to matching feature"
POSITIONS=["XYZ anchor to target","XY target / preserve Z","XZ target / preserve Y","YZ target / preserve X","Relative points","XY target / fixed bottom Z",MATCH_POSITION]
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
    if name.startswith("After:"):
        after=getattr(obj,"After",None)
        if after is None:raise ValueError("Missing feature-range anchor reference.")
        s=world_shape(after,name[6:])
        s.Placement=world(obj).inverse().multiply(s.Placement)
        return s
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
CAPTURE_MODES=["Linked object / Body","Selected feature result","Feature range — added geometry","Feature range — removed geometry"]

def feature_reference(obj,name):
    """Resolve a Body/container subobject path to its actual feature."""
    if "." in name:
        prefix,element=name.rsplit(".",1)
        child=obj.getSubObject(prefix+".",retType=1)
        if child is not None and hasattr(child,"Shape"):
            return child,element
    return obj,name

def body_of(obj):
    if obj.isDerivedFrom("PartDesign::Body"):return obj
    for par in parents(obj):
        if par.isDerivedFrom("PartDesign::Body"):return par
    return None

def feature_result(obj,name=""):
    obj,name=feature_reference(obj,name)
    if obj.isDerivedFrom("PartDesign::Body"):
        tip=obj.Tip
        if tip is None:raise ValueError("The Body has no modelling result.")
        obj=tip
    local_shape(obj,name)
    return obj,name

def range_geometry(before,after,mode,region=0,expected_count=0):
    if before is None or after is None or before==after:
        raise ValueError("Capture two different modelling steps: before and after.")
    body=body_of(after)
    if body is None or body_of(before)!=body:
        raise ValueError("Both feature-range steps must belong to the same Part Design Body.")
    if before not in body.Group or after not in body.Group or body.Group.index(before)>=body.Group.index(after):
        raise ValueError("The before feature must precede the after feature in the Body.")
    if not before.isDerivedFrom("PartDesign::Feature") or not after.isDerivedFrom("PartDesign::Feature"):
        raise ValueError("Select two solid Part Design modelling features, not sketches.")
    frame=world(after)
    shapes=[]
    for obj in (before,after):
        sh=world_shape(obj)
        if not sh.Solids or not sh.isValid():raise ValueError("Both steps need valid solid geometry.")
        sh.Placement=frame.inverse().multiply(sh.Placement);shapes.append(sh)
    a,b=shapes
    if mode==CAPTURE_MODES[2]:result=b.cut(a)
    elif mode==CAPTURE_MODES[3]:result=a.cut(b)
    else:raise ValueError("Unknown feature-range mode.")
    result=result.removeSplitter()
    if result.isNull() or not result.isValid() or not result.Solids or result.Volume<=1e-6:
        raise ValueError("No valid net solid material in this direction. Try the other range mode or different steps.")
    # Wrap in an identity-placement compound so source-local axes stay aligned
    # with the after feature, even when the Body is translated or rotated.
    solids=sorted(result.Solids,key=lambda q:(-round(q.Volume,8),tuple(q.CenterOfMass)))
    if region:
        if expected_count and len(solids)!=expected_count:raise ValueError("Number of regions changed; capture the range again.")
        if not 1<=region<=len(solids):raise ValueError("Selected region no longer exists.")
        solids=[solids[region-1]]
    result=Part.makeCompound(solids)
    result.Placement=frame
    return result

def capture_summary(src):
    sh=local_shape(src)
    b=sh.BoundBox
    return (b.XLength,b.YLength,b.ZLength,sh.Volume,len(sh.Solids))

def range_steps(before,after):
    """List actual BaseFeature ancestry, excluding the starting feature."""
    steps=[];seen=set();node=after
    while node is not None and node!=before:
        if node.Name in seen:return None
        seen.add(node.Name);steps.append(node.Label)
        node=getattr(node,"BaseFeature",None)
    return list(reversed(steps)) if node==before else None

def clip_range(shape,frame,centre,size):
    if min(size.x,size.y,size.z)<=0:raise ValueError("Limit size must be positive in all three directions.")
    local=shape.copy();local.Placement=frame.inverse().multiply(local.Placement)
    box=Part.makeBox(size.x,size.y,size.z,centre-size*0.5)
    result=local.common(box).removeSplitter()
    if not result.Solids or not result.isValid() or result.Volume<=1e-6:
        raise ValueError("The size limit excludes all captured material.")
    result=Part.makeCompound(result.Solids);result.Placement=frame
    return result

def local_feature(obj,name,direction="Auto",picked=None):
    """Find a local changed solid by matching a selected face/edge to feature history.
    Prefer the latest primary operation with its subsequent dress-ups. Never
    guess a region from mere contact along an unrelated large plate face.
    """
    after,name=feature_result(obj,name)
    if not name or not after.isDerivedFrom("PartDesign::Feature"):
        raise ValueError("Click a small face or edge on the feature you want to copy, not the whole object.")
    ref=world_shape(after,name)
    if ref.ShapeType not in ("Face","Edge","Vertex"):raise ValueError("Choose a face, edge or vertex on the local feature.")
    # Only use a genuine point on the selected geometry (programmatic selections
    # may report an arbitrary zero vector). Surface matching works without it.
    hit=None
    if picked is not None:
        try:
            v=Part.Vertex(picked)
            if v.distToShape(ref)[0]<1e-4:hit=v
        except Exception:pass
    node=after;primary=None;candidates=[];seen=set()
    dressups=("PartDesign::Chamfer","PartDesign::Fillet","PartDesign::Draft")
    additive=("PartDesign::Pad","PartDesign::AdditiveLoft","PartDesign::AdditivePipe","PartDesign::Revolution","PartDesign::AdditiveHelix")
    subtractive=("PartDesign::Pocket","PartDesign::Hole","PartDesign::Groove","PartDesign::SubtractiveLoft","PartDesign::SubtractivePipe","PartDesign::SubtractiveHelix")
    for _ in range(12):
        if node is None or node.Name in seen:break
        seen.add(node.Name)
        before=getattr(node,"BaseFeature",None)
        if before is None:break
        if node.TypeId not in dressups:
            modes=([CAPTURE_MODES[3]] if node.TypeId in subtractive else [CAPTURE_MODES[2]] if node.TypeId in additive else CAPTURE_MODES[2:])
            if primary is None:primary=(before,modes)
            candidates.append((before,modes))
        node=before
    # A dress-up on the initial base solid may have no earlier primary step.
    # Fall back to the direct preceding solid for removal only.
    if not candidates and getattr(after,"BaseFeature",None) is not None:
        candidates=[(after.BaseFeature,[CAPTURE_MODES[3]])]
    if not candidates:raise ValueError("No earlier solid feature was found. Copy the entire shape, or use manual added/removed material.")
    wanted=CAPTURE_MODES[2] if direction=="Added" else CAPTURE_MODES[3] if direction=="Removed" else None
    for before,modes in candidates:
        matches=[]
        for mode in modes:
            if wanted and mode!=wanted:continue
            try:
                preview=RangePreview(before,after,mode)
                solids=preview.regions()
            except Exception:continue
            for i,solid in enumerate(solids,1):
                if ref.distToShape(solid)[0]>1e-5:continue
                if ref.ShapeType=="Face":
                    ratio=ref.common(solid).Area/max(ref.Area,1e-12)
                elif ref.ShapeType=="Edge":
                    ratio=ref.common(solid).Length/max(ref.Length,1e-12)
                else:ratio=1.
                # Shared face/edge area, not simple touching. For a pick
                # near a rim, allow point contact on a small selected face,
                # but never use a large unrelated plate face as the seed.
                if ratio<0.5:continue
                distance=hit.distToShape(solid)[0] if hit is not None else 0.
                if hit is not None and distance>1e-4:continue
                matches.append((ratio,preview,i,len(solids)))
        if not matches:continue
        matches.sort(key=lambda x:x[0],reverse=True)
        if len(matches)>1:
            raise ValueError("More than one piece matches. Click a face inside one piece, or choose Added/Removed explicitly.")
        _,preview,i,count=matches[0]
        preview.Region=i if count>1 else 0
        preview.RegionCount=count if count>1 else 0
        return preview
    raise ValueError("No local changed material matches this selection. Click an inner pocket wall, chamfer face or short feature edge, not the large plate face. For mixed changes use manual capture.")

class RangePreview:
    """Transient source adapter; no document objects until Apply."""
    def __init__(self,before,after,mode):
        self.Before=before;self.After=after;self.RangeMode=mode
        self.Document=after.Document;self.Name="KPBRangePreview"
        self.Label=("Added" if mode==CAPTURE_MODES[2] else "Removed")+" geometry: "+before.Label+" → "+after.Label
        self._cached=None;self._inputs=None;self.Region=0;self.RegionCount=0;self.LimitEnabled=False;self.LimitCentre=V();self.LimitSize=V()
    @property
    def Placement(self):return world(self.After)
    @property
    def Shape(self):
        # Reuse the expensive Boolean across all preview instances. Invalidate
        # when either input shape or its accumulated placement changes.
        inputs=[(o.Shape,str(world(o))) for o in (self.Before,self.After)]
        if self._inputs is None or any(not a[0].isSame(b[0]) or a[1]!=b[1] for a,b in zip(inputs,self._inputs)):
            self._cached=range_geometry(self.Before,self.After,self.RangeMode)
            self._inputs=inputs
        full=self._cached.copy()
        if self.Region:
            solids=sorted(full.Solids,key=lambda q:(-round(q.Volume,8),tuple(self.Placement.inverse().multVec(q.CenterOfMass))))
            if len(solids)!=self.RegionCount or self.Region>len(solids):raise ValueError("Number of regions changed; capture the range again.")
            q=solids[self.Region-1].copy()
            q.Placement=self.Placement.inverse().multiply(q.Placement)
            full=Part.makeCompound([q]);full.Placement=self.Placement
        if self.LimitEnabled:full=clip_range(full,self.Placement,self.LimitCentre,self.LimitSize)
        return full
    def regions(self):
        self.Shape
        return sorted(self._cached.Solids,key=lambda q:(-round(q.Volume,8),tuple(self.Placement.inverse().multVec(q.CenterOfMass))))
    def getSubObject(self,name):return self.Shape.getElement(name)

class RangeSource:
    def __init__(self,obj,preview):
        obj.addProperty("App::PropertyLinkGlobal","Before","Feature Range","Solid result before the range")
        obj.addProperty("App::PropertyLinkGlobal","After","Feature Range","Solid result after the range")
        obj.addProperty("App::PropertyEnumeration","RangeMode","Feature Range")
        obj.RangeMode=CAPTURE_MODES[2:];obj.RangeMode=preview.RangeMode
        obj.Before=preview.Before;obj.After=preview.After
        obj.addProperty("App::PropertyLinkListGlobal","RangeContainers","Feature Range","Ancestor placements")
        obj.RangeContainers=list(dict.fromkeys(parents(obj.Before)+parents(obj.After)))
        obj.addProperty("App::PropertyString","RangeStatus","Feature Range")
        obj.setEditorMode("RangeStatus",1);obj.setEditorMode("RangeContainers",2)
        obj.addProperty("App::PropertyInteger","Region","Feature Range","0 = all; otherwise rank by volume then centre")
        obj.addProperty("App::PropertyInteger","RegionCount","Feature Range","Expected number of connected solids")
        obj.Region=preview.Region;obj.RegionCount=preview.RegionCount
        obj.setEditorMode("RegionCount",1)
        obj.addProperty("App::PropertyBool","LimitEnabled","Feature Range","Limit extraction to a local box")
        obj.addProperty("App::PropertyVector","LimitCentre","Feature Range","Local box centre")
        obj.addProperty("App::PropertyVector","LimitSize","Feature Range","Local box dimensions")
        obj.LimitEnabled=preview.LimitEnabled;obj.LimitCentre=preview.LimitCentre;obj.LimitSize=preview.LimitSize
        obj.Proxy=self
        self.execute(obj)
    def execute(self,obj):
        try:
            result=range_geometry(obj.Before,obj.After,str(obj.RangeMode),getattr(obj,"Region",0),getattr(obj,"RegionCount",0))
            frame=result.Placement
            if getattr(obj,"LimitEnabled",False):result=clip_range(result,frame,obj.LimitCentre,obj.LimitSize)
            obj.Shape=result
            obj.Placement=frame
            obj.RangeStatus="Current — net geometry extracted"
        except Exception as e:
            obj.Shape=Part.Shape()
            obj.RangeStatus="Invalid — "+str(e)
            raise RuntimeError(obj.RangeStatus)
    def dumps(self):return None
    def loads(self,state):return None

def reference_for_source(src,obj,name):
    if not name:raise ValueError("Select a face, edge or vertex.")
    obj,name=feature_reference(obj,name)
    if hasattr(src,"After"):
        after=src.After
        if obj==after or (obj.isDerivedFrom("PartDesign::Body") and obj.Tip==after):
            return "After:"+name
        if obj==src:return name
        raise ValueError("Select mounting geometry on the captured after feature.")
    if obj==src:return name
    if obj.isDerivedFrom("PartDesign::Body") and obj.Tip==src:return name
    if src.isDerivedFrom("PartDesign::Body") and src.Tip==obj:return name
    raise ValueError("Select mounting geometry on the captured source or its active Body tip.")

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
def matching_reference(first):
    if not first or not first[0] or not first[1] or first[3]:
        raise ValueError("Capture the original matching face, edge or vertex first.")
    p,sh=target(*first)
    if sh.ShapeType not in ("Face","Edge","Vertex"):
        raise ValueError("Choose a face, edge or vertex on the original matching feature.")
    return p,sh

def validate_matching(first,t):
    p,a=matching_reference(first);q,b=target(*t)
    if first==t or (q-p).Length<1e-6:
        raise ValueError("The original matching reference is not a destination. Select a different feature.")
    if t[3] or a.ShapeType!=b.ShapeType:
        raise ValueError("Select the same kind of geometry as the original reference.")
    if a.ShapeType=="Vertex":return
    # Only accept congruent geometry under translation. This catches wrong
    # faces, flipped faces, and rotated asymmetric faces rather than guessing.
    shifted=a.copy();shifted.translate(q-p)
    if a.ShapeType=="Face":
        if abs(a.Area-b.Area)>max(1e-5,a.Area*1e-5):
            raise ValueError("Target face differs in size from the original reference.")
        if isinstance(a.Surface,Part.Plane) and isinstance(b.Surface,Part.Plane) and normal(a).dot(normal(b))<1-1e-6:
            raise ValueError("Target face points in a different direction. Matching mode requires the same orientation.")
        measure=a.Area;common=shifted.common(b).Area
    else:
        measure=a.Length
        if abs(a.Length-b.Length)>max(1e-5,a.Length*1e-5):
            raise ValueError("Target edge differs in size from the original reference.")
        common=shifted.common(b).Length
    if abs(common-measure)>max(1e-5,measure*1e-5):
        raise ValueError("Target geometry does not match by translation. Select an equivalent feature with the same orientation.")

def placement_anchor(src,name,kind,position,first=None):
    if position==MATCH_POSITION:
        p,_=matching_reference(first)
        return world(src).inverse().multVec(p)
    return anchor(src,name,kind)

def calculate(src,anchor_name,anchor_kind,tgt,tgt_name,idx,count,mode,axis,upright,angle,offset,ref=None,refname="",boundary=None,boundname="",manual=None,tilt=None,position=POSITIONS[0],first=None,elevation=0.,adjust=None):
    a=placement_anchor(src,anchor_name,anchor_kind,position,first)
    if position==MATCH_POSITION:
        if mode!="Original":raise ValueError("Matching placement uses Original orientation. Choose another position mode for automatic rotation.")
        validate_matching(first,(tgt,tgt_name,idx,count))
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
    elif position not in (POSITIONS[0],POSITIONS[5],MATCH_POSITION):raise ValueError("Unknown placement mode: "+position)
    # Per-instance world-axis orientation override or correction.
    adjust=adjust or {}
    if adjust.get("override") is not None:r=adjust["override"]
    extra=adjust.get("rotation",V())
    for ax,ang in ((V(1,0,0),extra.x),(V(0,1,0),extra.y),(V(0,0,1),extra.z)):
        r=App.Rotation(ax,ang).multiply(r)
    # Fixed bottom refers to the *rotated* geometry, not its unrotated bounding box.
    if position==POSITIONS[5]:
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
    drv.PositionMode=POSITIONS;drv.PositionMode=position;drv.BottomElevation=elevation
    drv.FirstTarget,drv.FirstElement,drv.FirstIndex,drv.FirstCount=first if position in ("Relative points",MATCH_POSITION) else (None,"",0,0)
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
OUTPUT_MODES=["Copy only","Join to object","Cut from object"]
def receiver_shape(receiver):
    if receiver is None:raise ValueError("Select the object to join or cut.")
    s=world_shape(receiver)
    if not s.isValid() or len(s.Solids)!=1:raise ValueError("Choose one valid solid receiving object.")
    return s

def overlap(base,sh):
    if sh.isNull() or not sh.isValid() or not sh.Solids:raise ValueError("Each copy must contain valid solid material.")
    if not base.BoundBox.intersect(sh.BoundBox):return "none"
    vol=base.common(sh).Volume
    tol=max(1e-6,sh.Volume*1e-7)
    if vol<=tol:return "none"
    if sh.Volume-vol<=tol:return "full"
    return "partial"

def placed_shapes(src,poses,adjustments):
    base=local_shape(src)
    out=[]
    for pose,adj in zip(poses,adjustments):
        if adj.get("excluded",False):continue
        sh=base.copy();sh.Placement=pose.multiply(sh.Placement)
        out.append(sh)
    return out

def combine(receiver,copies,mode):
    base=receiver_shape(receiver)
    if not copies:return base
    if mode==OUTPUT_MODES[2]:
        missed=[i+1 for i,sh in enumerate(copies) if overlap(base,sh)=="none"]
        if missed:raise ValueError("Cut misses the object at active copy number(s): "+", ".join(map(str,missed)))
        result=base.cut(copies).removeSplitter()
        if result.Volume>=base.Volume-1e-6:raise ValueError("Cut removes no material.")
    elif mode==OUTPUT_MODES[1]:
        # A face-touching join may have zero overlap, but a final single solid
        # is required; this also rejects floating or edge-only copies.
        result=base.fuse(copies).removeSplitter()
        if result.Volume<=base.Volume+1e-6:raise ValueError("Join adds no material.")
    else:raise ValueError("Unknown output operation.")
    if result.isNull() or not result.isValid() or len(result.Solids)!=1:
        raise ValueError("Result must be one valid connected solid; check copy positions.")
    return result

def array_output(group):
    return next((o for o in group.Group if isinstance(getattr(o,"Proxy",None),ArrayOutput)),None)

class ArrayOutput:
    def __init__(self,obj,receiver,drivers,operation):
        obj.addProperty("App::PropertyLinkGlobal","Receiver","Array Output","Original object to join or cut")
        obj.addProperty("App::PropertyLinkListGlobal","Drivers","Array Output","Placement settings for all copies")
        obj.addProperty("App::PropertyLinkListGlobal","ReceiverContainers","Array Output","Parent placements")
        obj.addProperty("App::PropertyEnumeration","Operation","Array Output")
        obj.addProperty("App::PropertyString","Status","Array Output")
        obj.Operation=OUTPUT_MODES[1:];obj.Operation=operation
        obj.Receiver=receiver;obj.Drivers=drivers;obj.ReceiverContainers=parents(receiver)
        obj.setEditorMode("Status",1);obj.setEditorMode("Drivers",1);obj.setEditorMode("ReceiverContainers",2)
        obj.Proxy=self
    def execute(self,obj):
        try:
            drivers=obj.Drivers
            if not drivers or any(d.Status!="OK" for d in drivers):raise ValueError("One or more placement references are invalid.")
            src=drivers[0].Source
            if src is None or any(d.Source!=src for d in drivers):raise ValueError("Array sources do not match.")
            copies=placed_shapes(src,[d.Result for d in drivers],[get_adjust(d) for d in drivers])
            result=combine(obj.Receiver,copies,str(obj.Operation))
            frame=result.Placement
            obj.Shape=result;obj.Placement=frame
            obj.Status="Current — %d active copies"%len(copies)
        except Exception as e:
            obj.Shape=Part.Shape()
            obj.Status="Invalid — "+str(e)
            raise RuntimeError(obj.Status)
    def dumps(self):return None
    def loads(self,state):return None

def create(doc,src,anchor_name,anchor_kind,targets,mode="Original",axis="+X",upright=True,angle=0.,offset=None,centre=(None,""),boundary=(None,""),hide=True,tilt=None,position=POSITIONS[0],elevation=0.,adjustments=None,existing=None,output=OUTPUT_MODES[0],receiver=None,matching=None,freeze_matching=False):
    if offset is None:offset=V()
    if tilt is None:tilt=V()
    if not targets or len(targets)>300:raise ValueError("Choose 1–300 targets.")
    adjustments=adjustments if adjustments is not None else [{} for _ in targets]
    if len(adjustments)!=len(targets):raise ValueError("Instance settings do not match targets.")
    first=matching if position==MATCH_POSITION else targets[0]
    if position==MATCH_POSITION:
        if not first or first[0].Document!=doc:raise ValueError("Capture the original matching feature in this document.")
        matching_reference(first)
    poses=[calculate(src,anchor_name,anchor_kind,*t,mode,axis,upright,angle,offset,*centre,*boundary,manual=adj.get("manual"),tilt=tilt,position=position,first=first,elevation=elevation,adjust=adj) for t,adj in zip(targets,adjustments)]
    result_obj=array_output(existing) if existing else None
    if output not in OUTPUT_MODES:raise ValueError("Unknown output mode.")
    if existing and (bool(result_obj)!=(output!=OUTPUT_MODES[0]) or (result_obj and (str(result_obj.Operation)!=output or result_obj.Receiver!=receiver))):
        raise ValueError("The output type and receiving object cannot be changed when editing an existing array.")
    if output!=OUTPUT_MODES[0]:
        if receiver is None or receiver.Document!=doc:raise ValueError("Select a receiving object in this document.")
        if receiver==src:raise ValueError("Select a different receiving object, or use a feature range.")
        if existing and (receiver==result_obj or existing in receiver.OutListRecursive):raise ValueError("Circular output reference.")
        combine(receiver,placed_shapes(src,poses,adjustments),output)
    pairs=array_pairs(existing) if existing else []
    if existing and len(pairs)!=len(targets):raise ValueError("Editing an existing array does not support adding/removing targets; exclude or restore instead.")
    doc.openTransaction("Edit Adaptive Placement Array" if existing else "Adaptive Placement Array")
    try:
        if isinstance(src,RangePreview):
            preview=src
            src=doc.addObject("Part::FeaturePython","KPBFeatureRange")
            src.Label=preview.Label
            RangeSource(src,preview)
            if App.GuiUp:src.Visibility=False
        group=existing or doc.addObject("App::DocumentObjectGroup","AdaptivePlacementArray")
        if not existing:group.Label="Adaptive Placement Array - "+src.Label
        if freeze_matching and position==MATCH_POSITION and not existing:
            # Explicitly selected snapshot: preserve reference geometry only,
            # without depending on a live binder's potentially changing faces.
            refs=[first]+list(targets)
            shapes=[target(*t)[1].copy() for t in refs]
            kind=shapes[0].ShapeType
            snap=doc.addObject("Part::Feature","KPBMatchingReferences")
            snap.Label="Fixed matching references - "+src.Label
            snap.Shape=Part.makeCompound(shapes)
            snap.addProperty("App::PropertyStringList","OriginalReferences","Matching","Reference labels at capture; not live links")
            snap.OriginalReferences=[t[0].Label+" / "+t[1] for t in refs]
            snap.setEditorMode("OriginalReferences",1)
            saved=[(snap,kind+str(i+1),0,0) for i in range(len(refs))]
            for old,new in zip(refs,saved):
                if (target(*old)[0]-target(*new)[0]).Length>1e-6:
                    raise ValueError("Unable to preserve reference positions; no array created.")
            first=saved[0];targets=saved[1:]
            group.addObject(snap)
            if App.GuiUp:snap.Visibility=False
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
        if output!=OUTPUT_MODES[0]:
            if result_obj is None:
                result_obj=doc.addObject("Part::FeaturePython","KPBArrayOutput")
                result_obj.Label=("Array Cut" if output==OUTPUT_MODES[2] else "Array Join")+" - "+receiver.Label
                ArrayOutput(result_obj,receiver,drivers,output)
                group.addObject(result_obj)
            result_obj.touch();doc.recompute()
            if not result_obj.Status.startswith("Current") or result_obj.Shape.isNull():raise ValueError(result_obj.Status)
        if App.GuiUp:
            for link,adj in zip(links,adjustments):link.Visibility=output==OUTPUT_MODES[0] and not adj.get("excluded",False)
            src.Visibility=not hide and src!=receiver
            if result_obj is not None:
                receiver.Visibility=False;result_obj.Visibility=True
                if isinstance(getattr(src,"Proxy",None),RangeSource):src.Visibility=False
        doc.commitTransaction()
        return group,links
    except Exception:
        doc.abortTransaction()
        raise
