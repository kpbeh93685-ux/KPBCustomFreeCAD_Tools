"""KPB Adaptive Mesh: native planar perforation geometry."""
import math
import json
import FreeCAD as App
import Part

V=App.Vector
EPS=1e-6
PATTERNS=["Honeycomb","Square","Diamond","Circular","Triangular","Slotted"]
CENTRES=["Area centroid","Bounding box centre","User-defined"]
MODES=["Perforate source","Separate panel","Fill frame (fused)","Fill frame (separate)"]
FRAME_MODES=MODES[2:]
TREATMENTS=["Trim cells","Complete cells only"]
PHASES=["Cell centre","Offset pattern"]

def unit(v):
    if v.Length<EPS: raise ValueError("Zero-length direction.")
    return v/v.Length

def planar(face):
    if not isinstance(face.Surface,Part.Plane):
        raise ValueError("The selected face or closed loop must be planar.")
    return unit(face.normalAt(0,0))

def is_edge(s):
    return s.ShapeType=="Edge"

def make_boundary(edges):
    groups=Part.sortEdges(edges)
    if len(groups)!=1: raise ValueError("Select one continuous closed outer loop.")
    wire=Part.Wire(groups[0])
    if not wire.isClosed(): raise ValueError("Boundary edges do not form a closed loop.")
    f=Part.Face(wire)
    planar(f)
    if not f.isValid() or f.Area<EPS: raise ValueError("Invalid or self-intersecting boundary.")
    return f

def thickness_edge(face,edge):
    if not is_edge(edge) or len(edge.Vertexes)!=2: raise ValueError("Thickness must be a straight edge.")
    a,b=[v.Point for v in edge.Vertexes]
    vec=b-a
    n=planar(face)
    if abs(edge.Length-vec.Length)>EPS or abs(abs(unit(vec).dot(n))-1)>1e-6:
        raise ValueError("Thickness edge must be perpendicular to the boundary plane.")
    da=face.distToShape(Part.Vertex(a))[0]
    db=face.distToShape(Part.Vertex(b))[0]
    if min(da,db)>1e-5: raise ValueError("Thickness edge must start or end on the selected boundary face.")
    return unit(vec if da<db else -vec),edge.Length

def auto_depth(face,shape):
    n=planar(face)
    origin=face.CenterOfMass
    candidates=[]
    for f in shape.Faces:
        if not isinstance(f.Surface,Part.Plane): continue
        if planar(f).dot(n)>-0.999999: continue
        depth=(origin-f.CenterOfMass).dot(n)
        if depth<=1e-5: continue
        other=f.copy();other.translate(n*depth)
        try:
            if other.common(face).Area>=.85*face.Area: candidates.append(depth)
        except Exception: pass
    if candidates: return min(candidates)
    return 0.

def resolve(shapes,source=None):
    faces=[s for s in shapes if s.ShapeType=="Face"]
    edges=[s for s in shapes if is_edge(s)]
    points=[s.Point for s in shapes if s.ShapeType=="Vertex"]
    if len(points)>1 or len(faces)>1 or len(faces)+len(edges)+len(points)!=len(shapes):
        raise ValueError("Select one planar face or closed loop, optionally one thickness edge and one centre vertex.")
    if faces:
        f=faces[0]
        n=planar(f)
        if len(edges)>1: raise ValueError("With a face, select at most one thickness edge.")
        direction,depth=thickness_edge(f,edges[0]) if edges else (-n,auto_depth(f,source) if source is not None else 0.)
    else:
        if not edges: raise ValueError("Select a planar face or closed boundary edges.")
        try:
            f=make_boundary(edges)
        except Exception:
            candidates=[]
            for i,e in enumerate(edges):
                try:
                    candidate=make_boundary(edges[:i]+edges[i+1:])
                    d,t=thickness_edge(candidate,e)
                    candidates.append((candidate,d,t))
                except Exception: pass
            if len(candidates)!=1: raise ValueError("Select a single planar closed loop plus one perpendicular thickness edge.")
            f,direction,depth=candidates[0]
        else:
            n=planar(f)
            direction=-n
            depth=0.
            if source is not None:
                # Recover the original face and its holes when the loop is its outer wire.
                matches=[q for q in source.Faces if isinstance(q.Surface,Part.Plane) and abs(q.OuterWire.Length-f.OuterWire.Length)<1e-5 and q.OuterWire.distToShape(f.OuterWire)[0]<EPS and abs(Part.Face(q.OuterWire).common(f).Area-f.Area)<1e-5]
                if len(matches)==1:
                    f=matches[0]; direction=-planar(f);depth=auto_depth(f,source)
        if source is not None and depth>0:
            # Match exact outer boundary, including pre-existing internal holes.
            for q in source.Faces:
                if not isinstance(q.Surface,Part.Plane): continue
                try:
                    outer=Part.Face(q.OuterWire)
                    if abs(outer.Area-f.Area)<1e-5 and abs(outer.common(f).Area-f.Area)<1e-5:
                        f=q;break
                except Exception: pass
    if points and abs((points[0]-f.CenterOfMass).dot(planar(f)))>1e-5:
        raise ValueError("Centre vertex must lie in the boundary plane.")
    return f,direction,depth,points[0] if points else None

def same_region(a,b):
    try:
        return abs(a.Area-b.Area)<max(1e-5,a.Area*1e-7) and abs(a.common(b).Area-a.Area)<max(1e-5,a.Area*1e-7)
    except Exception:return False

def inner_regions(face):
    return [Part.Face(w) for w in face.Wires if not w.isSame(face.OuterWire)]

def ranked_openings(face):
    return sorted(inner_regions(face),key=lambda q:(-q.Area,q.CenterOfMass.x,q.CenterOfMass.y,q.CenterOfMass.z))

def face_openings(shapes,source):
    if not any(q.ShapeType=="Face" for q in shapes):return []
    faces=[q for q in shapes if q.ShapeType=="Face"]
    if len(faces)!=1:raise ValueError("Select one planar face.")
    planar(faces[0]);return ranked_openings(faces[0])

def opening_reference(shapes,source,opening_index=0):
    """Use an inner loop rather than the surrounding planar material face."""
    f,d,t,point=resolve(shapes,source)
    selected_faces=[q for q in shapes if q.ShapeType=="Face"]
    if selected_faces:
        holes=ranked_openings(f)
        if not holes:
            raise ValueError("Frame fill needs a planar face with an inner opening, or select the edges of the opening.")
        if not 0<=opening_index<len(holes):
            raise ValueError("Selected opening no longer exists. Recheck the source face and target opening.")
        hole=holes[opening_index]
        # All other loops (screw bores etc.) are excluded by construction.
        # If the whole frame face did not have an obvious opposite face,
        # infer depth from the selected opening alone.
        if t<=EPS:
            n=planar(f)
            for other in source.Faces:
                if not isinstance(other.Surface,Part.Plane) or planar(other).dot(n)>-.999999:continue
                depth=(f.CenterOfMass-other.CenterOfMass).dot(n)
                if depth<=EPS:continue
                for h in inner_regions(other):
                    h.translate(n*depth)
                    if same_region(h,hole):t=depth if t<=EPS else min(t,depth)
        return hole,d,t,point
    # Match the chosen closed loop to a hole in a source face.
    matches=[]
    for q in source.Faces:
        if not isinstance(q.Surface,Part.Plane):continue
        for hole in inner_regions(q):
            if same_region(hole,f):matches.append((q,hole))
    if matches:
        q,hole=matches[0]
        if t<=EPS:
            d=-planar(q);t=auto_depth(q,source)
            if t<=EPS:
                for other in source.Faces:
                    if not isinstance(other.Surface,Part.Plane) or planar(other).dot(planar(q))>-.999999:continue
                    depth=(q.CenterOfMass-other.CenterOfMass).dot(planar(q))
                    if depth<=EPS:continue
                    for h in inner_regions(other):
                        h.translate(planar(q)*depth)
                        if same_region(h,hole):t=depth if t<=EPS else min(t,depth)
        return hole,d,t,point
    # Nonstandard frame or a selected opening without a matching annular face:
    # explicit thickness remains possible; the actual solid/contact checks below decide.
    return f,d,t,point

def resolve_mode(shapes,source,mode,opening_index=0):
    return opening_reference(shapes,source,opening_index) if mode in FRAME_MODES else resolve(shapes,source)

def likely_frame(shapes,source):
    try:
        f,_,_,_=resolve(shapes,source)
        if any(q.ShapeType=="Face" for q in shapes):
            holes=ranked_openings(f)
            # Auto-fill only a dominant void. A plate with small bores is not a frame.
            return bool(holes and holes[0].Area>0.5*f.Area and (len(holes)==1 or holes[0].Area>4*holes[1].Area))
        for q in source.Faces:
            if isinstance(q.Surface,Part.Plane) and any(same_region(h,f) for h in inner_regions(q)):
                return True
    except Exception:pass
    return False

def polygon(points):
    return Part.Face(Part.makePolygon(points+[points[0]]))

def frame(face,border):
    if border<EPS: return face
    try: inner=face.makeOffset2D(-border,0,False)
    except Exception as e: raise ValueError("Perimeter offset failed; reduce the frame width or use complete cells.") from e
    if inner.isNull() or not inner.Faces or not inner.isValid() or inner.Area>=face.Area-EPS:
        raise ValueError("Perimeter is too large for the selected boundary.")
    if abs(inner.common(face).Area-inner.Area)>max(EPS,inner.Area*1e-7):
        raise ValueError("Offset escaped the boundary; reduce the frame width.")
    return inner

def geometry(face,direction,depth,source=None,pattern="Honeycomb",opening=8.,wall=1.2,border=2.,angle=0.,centre="Area centroid",phase="Cell centre",treatment="Trim cells",minimum=1.,mode="Perforate source",point=None,reverse=False):
    if min(depth,opening,wall)<=EPS or min(border,minimum)<0: raise ValueError("Opening, wall and thickness must be positive; frame and minimum fragment cannot be negative.")
    if pattern not in PATTERNS or centre not in CENTRES or phase not in PHASES or treatment not in TREATMENTS or mode not in MODES: raise ValueError("Unknown mesh setting.")
    if mode in (MODES[0],*FRAME_MODES) and (source is None or not source.Solids): raise ValueError("This mode needs a solid source. Choose Separate panel.")
    n=planar(face)
    direction=unit(direction)
    if reverse: direction=-direction
    if abs(abs(direction.dot(n))-1)>EPS: raise ValueError("Extrusion direction is not normal to the boundary.")
    # Stable in-plane axis from world X, falling back to Y for YZ planes.
    u=V(1,0,0)-n*n.x
    if u.Length<1e-5: u=V(0,1,0)-n*n.y
    u=unit(u);v=unit(n.cross(u))
    centroid=face.CenterOfMass
    rot=App.Rotation(u,v,n,"ZXY")
    base=App.Placement(centroid,rot)
    local=face.copy();local.transformShape(base.inverse().toMatrix(),True)
    bb=local.BoundBox
    if centre==CENTRES[0]: origin=centroid
    elif centre==CENTRES[1]: origin=base.multVec(V((bb.XMin+bb.XMax)/2,(bb.YMin+bb.YMax)/2,0))
    else:
        if point is None: raise ValueError("Select a centre vertex before choosing User-defined centre.")
        origin=point
    a=math.radians(angle+(45 if pattern=="Diamond" else 0))
    ux=u*math.cos(a)+v*math.sin(a);vy=-u*math.sin(a)+v*math.cos(a)
    transform=App.Placement(origin,App.Rotation(ux,vy,n,"ZXY"))
    local=face.copy();local.transformShape(transform.inverse().toMatrix(),True)
    bb=local.BoundBox
    # Offset only for trimmed cells; complete cells use actual distance to all boundaries.
    inner=frame(face,border) if treatment==TREATMENTS[0] else face
    pitch=opening+wall
    dx=dy=pitch
    if pattern=="Honeycomb": dx=math.sqrt(3)*pitch/2
    if pattern=="Circular": dy=math.sqrt(3)*pitch/2
    if pattern=="Triangular": dx=opening+math.sqrt(3)*wall;dy=math.sqrt(3)*dx/2
    if pattern=="Slotted": dy=3*opening+wall
    shift=dx/2 if phase==PHASES[1] else 0.
    imin=math.floor((bb.XMin-shift)/dx)-2;imax=math.ceil((bb.XMax-shift)/dx)+2
    jmin=math.floor(bb.YMin/dy)-2;jmax=math.ceil(bb.YMax/dy)+2
    if (imax-imin+1)*(jmax-jmin+1)*(2 if pattern=="Triangular" else 1)>6000:
        raise ValueError("Pattern would exceed 6000 candidate cells. Increase opening size.")
    def p(x,y): return transform.multVec(V(x,y,0))
    def hole(x,y,flip=False):
        if pattern=="Circular": return Part.Face(Part.Wire([Part.makeCircle(opening/2,p(x,y),n)]))
        if pattern=="Honeycomb":
            r=opening/math.sqrt(3)
            return polygon([p(x+r*math.cos(k*math.pi/3),y+r*math.sin(k*math.pi/3)) for k in range(6)])
        if pattern=="Triangular":
            r=opening/math.sqrt(3)
            return polygon([p(x+r*math.cos(math.pi/2+(math.pi if flip else 0)+k*2*math.pi/3),y+r*math.sin(math.pi/2+(math.pi if flip else 0)+k*2*math.pi/3)) for k in range(3)])
        if pattern=="Slotted":
            r=opening/2; l=opening
            a,b,c,d=p(x-r,y-l),p(x+r,y-l),p(x+r,y+l),p(x-r,y+l)
            return Part.Face(Part.Wire([Part.makeLine(a,d),Part.Arc(d,p(x,y+l+r),c).toShape(),Part.makeLine(c,b),Part.Arc(b,p(x,y-l-r),a).toShape()]))
        r=opening/2
        return polygon([p(x-r,y-r),p(x+r,y-r),p(x+r,y+r),p(x-r,y+r)])
    boundary=Part.makeCompound(face.Wires)
    cutters=[];count=0;area=0.;ib=inner.BoundBox
    for j in range(jmin,jmax+1):
        for i in range(imin,imax+1):
            x=i*dx+shift;y=j*dy
            if pattern=="Honeycomb": y+=(i%2)*dy/2
            if pattern=="Circular": x+=(j%2)*dx/2
            positions=[(x,y,False)]
            if pattern=="Triangular": positions=[(x+(j%2)*dx/2,y,False),(x+(j%2)*dx/2+dx/2,y+dy/3,True)]
            for x,y,flip in positions:
                h=hole(x,y,flip)
                # Planar boxes have zero extent along one axis. Floating-point
                # roundoff on ellipses/rotated planes can defeat exact intersection.
                hb=h.BoundBox
                if any(getattr(hb,a+"Max")<getattr(ib,a+"Min")-1e-5 or getattr(ib,a+"Max")<getattr(hb,a+"Min")-1e-5 for a in ("X","Y","Z")):continue
                clipped=h.common(inner)
                if clipped.isNull() or clipped.Area<EPS: continue
                if treatment==TREATMENTS[1]:
                    if abs(clipped.Area-h.Area)>max(EPS,h.Area*1e-7) or h.distToShape(boundary)[0]<border-EPS: continue
                for piece in clipped.Faces:
                    if minimum>0 and piece.Area<minimum*minimum: continue
                    cut=piece.extrude(direction*(depth+0.02));cut.translate(-direction*.01)
                    cutters.append(cut);area+=piece.Area;count+=1
    if not cutters: raise ValueError("No usable openings fit; reduce cell size or perimeter.")
    panel=face.extrude(direction*depth)
    target=source if mode==MODES[0] else panel
    result=target.cut(Part.makeCompound(cutters)).removeSplitter()
    if result.isNull() or not result.isValid() or not result.Solids:
        raise ValueError("Boolean result is not a valid solid.")
    removed=target.Volume-result.Volume
    if removed<EPS: raise ValueError("No openings created. Check extrusion direction or thickness.")
    added=0.
    if mode in FRAME_MODES:
        # A new mesh fills empty space; never subtract from the original frame.
        overlap=result.common(source).Volume
        if overlap>max(1e-5,result.Volume*1e-7):
            raise ValueError("Mesh overlaps existing frame material. Select the inner opening and check depth/direction.")
        added=result.Volume
        if mode==FRAME_MODES[0]:
            joined=source.fuse(result).removeSplitter()
            if not joined.isValid() or len(joined.Solids)!=len(source.Solids):
                raise ValueError("Mesh does not join the frame into connected solids. Check depth, direction or perimeter.")
            if abs(joined.Volume-source.Volume-added)>max(1e-4,added*1e-6):
                raise ValueError("Frame union failed volume validation.")
            result=joined
        elif len(result.Solids)!=1:
            raise ValueError("Separate insert is disconnected. Increase perimeter or wall width, or use fused frame mode.")
        removed=0.
    elif len(result.Solids)!=len(target.Solids):
        raise ValueError("Pattern disconnects the solid. Increase frame or wall width.")
    return result,{"openings":count,"open_area":area,"percent":100*area/face.Area,"removed":removed,"added":added}

def parent_transform(source):
    # Shape and direct subelements include the object's own placement, not its parent.
    if not hasattr(source,"Placement"):return App.Placement()
    # Ordinary Body/Part containment; no deprecated getGlobalPlacement call.
    # Linked-instance paths are not supported by the selection contract.
    result=App.Placement()
    parent=source.getParentGeoFeatureGroup()
    while parent is not None:
        result=parent.Placement.multiply(result)
        parent=parent.getParentGeoFeatureGroup()
    return result

def world_shape(source,shape):
    result=shape.copy()
    result.transformShape(parent_transform(source).toMatrix(),True)
    return result

def source_shape(source):
    if not hasattr(source,"Shape"):raise ValueError("Select a solid or face-bearing object, not its enclosing group.")
    return world_shape(source,source.Shape)

def reference_shapes(source,names):
    result=[]
    for name in names:
        q=source.getSubObject(name)
        if q is None or not hasattr(q,"isNull") or q.isNull():
            raise ValueError("Reference %s is missing; reselect the source boundary."%name)
        result.append(world_shape(source,q))
    return result

def source_stamp(source):
    return (source.Document.Name,source.Name,source.Shape,parent_transform(source))

def same_stamp(a,b):
    return a is not None and b is not None and a[:2]==b[:2] and a[3]==b[3] and a[2].isEqual(b[2])

def take_prepared(proxy,source,names):
    prepared=getattr(proxy,"_prepared",None);proxy._prepared=None
    if prepared is not None:
        stamp,refs,result=prepared
        if tuple(names)==refs and same_stamp(stamp,source_stamp(source)):
            return result
    return None

def get_refs(obj):
    source,names=obj.References
    if source is None or not names: raise ValueError("Missing source selection.")
    return source,reference_shapes(source,names)

def report(stats,mode):
    volume=("%.1f mm3 added"%stats["added"]) if mode in FRAME_MODES else ("%.1f mm3 removed from %s"%(stats["removed"],"source" if mode==MODES[0] else "new blank"))
    return "%d openings | %.1f%% nominal open area | %s"%(stats["openings"],stats["percent"],volume)

def reference_signature(source,shapes,region):
    transform=parent_transform(source).multiply(source.Placement).inverse()
    def xyz(v):return [v.x,v.y,v.z]
    def descriptor(q):return xyz(transform.multVec(q.CenterOfMass))+[q.Area,q.OuterWire.Length]
    data={"kind":shapes[0].ShapeType if len(shapes)==1 else "Multiple","region":descriptor(region)}
    if data["kind"]=="Face":
        q=shapes[0]
        data["face"]=descriptor(q)
        data["normal"]=xyz(transform.Rotation.multVec(planar(q)))
    return data

def exact_face_recovery(source,solid,obj,previous):
    # Only recover a unique, geometrically equivalent planar face. Never guess
    # a different face merely because its numbered index is nearby.
    matches=[]
    for q in solid.Faces:
        if not isinstance(q.Surface,Part.Plane):continue
        try:
            sig=reference_signature(source,[q],q)
            if all(abs(a-b)<max(1e-5,abs(a)*1e-7) for a,b in zip(previous["face"],sig["face"])) and all(abs(a-b)<1e-5 for a,b in zip(previous["normal"],sig["normal"])):
                f,d,t,point=resolve_mode([q],solid,str(obj.OutputMode),obj.TargetOpeningIndex)
                matches.append(([q],f,d,t,point))
        except Exception:continue
    if len(matches)!=1:raise ValueError("Reference changed or is ambiguous; use Reassign mesh references.")
    return matches[0]

class MeshFeature:
    def __init__(self,obj,source,names,depth,settings):
        obj.Proxy=self
        obj.addProperty("App::PropertyLinkSub","References","Input");obj.References=(source,names)
        obj.addProperty("App::PropertyLength","Thickness","Input");obj.Thickness=depth
        for name,options in (("Pattern",PATTERNS),("Centre",CENTRES),("Phase",PHASES),("BoundaryTreatment",TREATMENTS),("OutputMode",MODES)):
            obj.addProperty("App::PropertyEnumeration",name,"Mesh");setattr(obj,name,options)
        for name in ("Opening","WallWidth","Perimeter","MinFragment"):
            obj.addProperty("App::PropertyLength",name,"Mesh")
        obj.addProperty("App::PropertyAngle","Rotation","Mesh")
        obj.addProperty("App::PropertyBool","ReverseDirection","Input")
        obj.addProperty("App::PropertyBool","FollowSelectedThickness","Input")
        obj.addProperty("App::PropertyInteger","TargetOpeningIndex","Input","Zero-based opening rank by descending area; all other openings excluded.");obj.TargetOpeningIndex=0
        obj.addProperty("App::PropertyString","Report","Result");obj.setEditorMode("Report",1)
        for k,v in settings.items():setattr(obj,k,v)
        self.add_controls(obj)
    def add_controls(self,obj):
        def prop(kind,name,group,description,default,readonly=False):
            if name not in obj.PropertiesList:
                obj.addProperty(kind,name,group,description)
                setattr(obj,name,default)
            if readonly:obj.setEditorMode(name,1)
        prop("App::PropertyBool","AutoUpdate","Recompute","Disable during source edits; use Rebuild selected mesh to update once.",True)
        prop("App::PropertyString","UpdateStatus","Result","Current, paused or stale. Stale geometry must not be exported.", "Unchecked",True)
        prop("App::PropertyString","LastGoodReport","Result","Statistics of the last successful mesh.",str(obj.Report),True)
        prop("App::PropertyString","ReferenceSignature","Internal","Conservative geometric reference recovery data.","",True)
        prop("App::PropertyPlacement","GeneratedPlacement","Internal","Last generated base placement, used to preserve manual placement.",obj.Placement,True)
        prop("App::PropertyBool","HasGeneratedPlacement","Internal","Whether the placement baseline has been recorded.",not obj.Shape.isNull(),True)
        for name in ("ReferenceSignature","GeneratedPlacement","HasGeneratedPlacement"):
            obj.setEditorMode(name,2)
    def execute(self,obj):
        self.add_controls(obj)
        force=getattr(self,"_force_update",False)
        self._force_update=False
        if not obj.AutoUpdate and not force and not obj.Shape.isNull():
            obj.UpdateStatus="Paused — saved mesh retained; rebuild before export."
            return
        try:
            source,names=obj.References
            if source is None or not names:raise ValueError("Missing source; use Reassign mesh references.")
            solid=source_shape(source)
            if solid.isNull():raise ValueError("Source has no shape yet.")
            previous=json.loads(obj.ReferenceSignature) if obj.ReferenceSignature else None
            recovered=False
            try:
                shapes=reference_shapes(source,names)
                f,d,t,point=resolve_mode(shapes,solid,str(obj.OutputMode),obj.TargetOpeningIndex)
            except Exception:
                if previous is None or len(names)!=1 or previous.get("kind")!="Face":
                    raise
                shapes,f,d,t,point=exact_face_recovery(source,solid,obj,previous)
                recovered=True
            signature=reference_signature(source,shapes,f)
            if previous and previous.get("kind")=="Face" and signature.get("kind")=="Face":
                a,b=previous.get("normal"),signature.get("normal")
                if a and b and sum(x*y for x,y in zip(a,b))<.999:
                    raise ValueError("Reference plane orientation changed; reassign the intended face.")
                # A frame opening is not identified reliably by area rank alone.
                # Stop if the chosen loop changes discontinuously to another hole.
                if str(obj.OutputMode) in FRAME_MODES and previous.get("region"):
                    a,b=previous["region"],signature["region"]
                    distance=math.dist(a[:3],b[:3])
                    if distance>max(1.,.20*math.sqrt(max(a[3],EPS))) or b[3]<.25*a[3] or b[3]>4*a[3]:
                        raise ValueError("Target opening changed substantially; reassign references or opening index explicitly.")
            depth=obj.Thickness.Value
            if obj.FollowSelectedThickness:
                if t<=EPS:raise ValueError("Cannot detect thickness; disable FollowSelectedThickness and set Thickness manually.")
                depth=t
            prepared=take_prepared(self,source,names)
            if prepared is None:
                result,stats=geometry(f,d,depth,solid,str(obj.Pattern),obj.Opening.Value,obj.WallWidth.Value,obj.Perimeter.Value,obj.Rotation.Value,str(obj.Centre),str(obj.Phase),str(obj.BoundaryTreatment),obj.MinFragment.Value,str(obj.OutputMode),point,obj.ReverseDirection)
            else:result,stats=prepared
            # Assignment of a Shape resets Placement in FreeCAD. Preserve any
            # user transform relative to the previously generated geometry.
            delta=obj.Placement.multiply(obj.GeneratedPlacement.inverse()) if obj.HasGeneratedPlacement else App.Placement()
            baseline=result.Placement
            result.Placement=delta.multiply(baseline)
            obj.Shape=result
            obj.GeneratedPlacement=baseline
            obj.HasGeneratedPlacement=True
            if obj.FollowSelectedThickness and abs(obj.Thickness.Value-depth)>EPS:obj.Thickness=depth
            obj.ReferenceSignature=json.dumps(signature)
            obj.LastGoodReport=report(stats,str(obj.OutputMode))
            obj.Report=obj.LastGoodReport
            obj.UpdateStatus=("Current — equivalent face recovered; reassign References to persist." if recovered else "Current — rebuilt successfully.")
        except Exception as e:
            obj.UpdateStatus="STALE — "+str(e)
            obj.Report="STALE — last valid geometry retained. "+str(e)
            if obj.Shape.isNull():
                raise
            # Do not invalidate a valid cached shape during transient source edits.
            # The explicit status remains visible and must be checked before export.
    def onDocumentRestored(self,obj):
        if "TargetOpeningIndex" not in obj.PropertiesList:
            obj.addProperty("App::PropertyInteger","TargetOpeningIndex","Input","Zero-based opening rank by descending area; all other openings excluded.");obj.TargetOpeningIndex=0
        self.add_controls(obj)
    def dumps(self):return None
    def loads(self,state):pass

class MeshView:
    def __init__(self,v):v.Proxy=self
    def attach(self,v):self.Object=v.Object
    def getIcon(self):
        import os
        return os.path.join(os.path.dirname(__file__),"mesh.svg")
    def claimChildren(self):return []
    def dumps(self):return None
    def loads(self,state):pass
