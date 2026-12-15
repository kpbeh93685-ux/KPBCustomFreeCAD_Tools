"""Experimental cylindrical fabrication. Millimetres; angles in radians internally."""
import math
import FreeCAD as App
import Part
from kpb_wrapped_patterns import PATTERNS,layout,outlines
V=App.Vector
V2=App.Base.Vector2d
TAU=2*math.pi
EPS=1e-5

def tube(face,source):
    c=face.Surface
    if not isinstance(c,Part.Cylinder):raise ValueError("Select an analytic cylindrical side face.")
    u0,u1,z0,z1=face.ParameterRange
    R=c.Radius
    if abs(face.Area-R*(u1-u0)*(z1-z0))>max(EPS,face.Area*1e-6):
        raise ValueError("First cylindrical release requires an untrimmed rectangular surface in angle/height coordinates (no windows or holes).")
    if u1-u0>TAU+EPS or z1-z0<EPS:raise ValueError("Invalid cylindrical face extent.")
    axis=c.Axis
    radii=[]
    for f in source.Faces:
        a=f.Surface
        if not isinstance(a,Part.Cylinder) or a.Radius>=R-EPS:continue
        if abs(abs(a.Axis.dot(axis))-1)>EPS or (a.Center-c.Center).cross(axis).Length>EPS:continue
        radii.append(a.Radius)
    if not radii:raise ValueError("Select the OUTER side of a hollow cylindrical wall; no coaxial inner cylinder found.")
    r=max(radii)
    shell=sector(c,r,R,u0,u1,z0,z1)
    if abs(shell.common(source).Volume-shell.Volume)>max(1e-4,shell.Volume*1e-6):
        raise ValueError("Uniform wall not detected across the chosen surface.")
    return c,r,R,u0,u1,z0,z1,shell

def sector(c,r,R,u0,u1,z0,z1):
    if not (0<r<R and u1>u0 and z1>z0):raise ValueError("Invalid annular sector dimensions.")
    axis=c.Axis
    origin=c.Center+axis*z0
    radial=c.value(u0,0)-c.Center
    rot=App.Rotation(radial,axis.cross(radial),axis,"ZXY")
    deg=min(360.,math.degrees(u1-u0))
    a=Part.makeCylinder(R,z1-z0,V(),V(0,0,1),deg)
    b=Part.makeCylinder(r,z1-z0,V(),V(0,0,1),deg)
    a=a.cut(b)
    a.Placement=App.Placement(origin,rot).multiply(a.Placement)
    return a

def valid(s,n=1):
    if s.isNull() or not s.isValid() or len(s.Solids)!=n:raise ValueError("Result is not a valid connected solid.")
    return s

def curved_wire(c,r,points):
    surf=Part.Cylinder(c);surf.Radius=r
    return Part.Wire([Part.Geom2d.Line2dSegment(V2(*a),V2(*b)).toShape(surf) for a,b in zip(points,points[1:]+points[:1])])

def mesh(face,source,pattern="Honeycomb",opening=8.,wall=1.2,border=2.,seam=0.,mode="Perforate source"):
    if min(opening,wall)<=0 or border<0:raise ValueError("Opening and wall must be positive; rim cannot be negative.")
    c,r,R,u0,u1,z0,z1,shell=tube(face,source)
    # Design dimensions on mid-wall radius. Full circumference uses periodic spacing.
    ref=(r+R)/2; span=(u1-u0)*ref; height=z1-z0
    full=abs(u1-u0-TAU)<EPS
    if not full and abs(seam)>EPS:raise ValueError("Seam angle is only available for a full cylinder.")
    if pattern not in PATTERNS:raise ValueError("Unknown cylindrical pattern.")
    if mode not in ("Perforate source","Separate shell"):raise ValueError("Unsupported cylindrical mode.")
    if full and opening+wall>span/3:raise ValueError("Opening too large for circumference.")
    dx,dy,step=layout(pattern,opening,wall)
    count=0
    scale=1.
    if full:
        cols=max(step,step*int(math.floor(span/dx/step+.5)))
        scale=span/cols/dx
        if abs(scale-1)>.12:raise ValueError("Seam compensation exceeds 12%; choose a different opening size.")
        dx=span/cols
        xlist=[i*dx for i in range(cols)]
    else:
        xlist=[span/2+i*dx for i in range(-math.ceil(span/dx),math.ceil(span/dx)+1)]
    if len(xlist)*(math.ceil(height/dy)+4)>450:raise ValueError("Too many candidate cells (>450). Increase opening size.")
    cutters=[]
    for i,x in enumerate(xlist):
        for j in range(-math.ceil(height/dy),math.ceil(height/dy)+1):
            y=height/2+j*dy
            for pts in outlines(pattern,opening,x,y,i,j,dx,dy,scale):
                if min(p[1] for p in pts)<border+EPS or max(p[1] for p in pts)>height-border-EPS:continue
                if not full and (min(p[0] for p in pts)<border+EPS or max(p[0] for p in pts)>span-border-EPS):continue
                uv=[(u0+s/ref+math.radians(seam),z0+h) for s,h in pts]
                tool=Part.makeLoft([curved_wire(c,r-.03,uv),curved_wire(c,R+.03,uv)],True,True)
                valid(tool);cutters.append(tool);count+=1
    if not cutters:raise ValueError("No complete openings fit. Reduce rim or cell size.")
    target=source if mode=="Perforate source" else shell
    result=valid(target.cut(Part.makeCompound(cutters)).removeSplitter())
    removed=target.Volume-result.Volume
    if removed<EPS:raise ValueError("No material removed.")
    # Refuse unintended changes outside the cylindrical wall.
    if mode=="Perforate source":
        outside=target.cut(shell)
        if outside.Volume-result.common(outside).Volume>max(1e-4,outside.Volume*1e-6):
            raise ValueError("Mesh would remove material beyond the selected cylindrical wall.")
    return result, "%d complete openings | reference radius %.3f mm | circumferential adjustment %+.2f%%"%(count,ref,100*(scale-1))

def interlock(face,source,position=50.,count=8,depth=3.,clearance=.1,minwall=.8):
    c,r,R,u0,u1,z0,z1,shell=tube(face,source)
    if abs(u1-u0-TAU)>EPS:raise ValueError("First annular joint release requires a complete 360° tube.")
    if abs(source.Volume-shell.Volume)>max(1e-4,source.Volume*1e-6):raise ValueError("Select a uniform open tube without extra bosses or end caps.")
    if not 1<=count<=48 or not 0<position<100 or depth<=0 or clearance<0 or minwall<=0:raise ValueError("Invalid joint parameters.")
    ref=(R+r)/2;z=z0+(z1-z0)*position/100
    pitch=TAU/count;w=pitch/2;gap=clearance/ref
    if min(R-r,r*w,r*(pitch-w-2*gap),z-z0,z1-z-depth-clearance)<minwall:
        raise ValueError("Joint leaves insufficient minimum material; reduce depth/count/clearance.")
    a=sector(c,r,R,u0,u1,z0,z)
    b=sector(c,r,R,u0,u1,z,z1)
    tabs=[];slots=[]
    for i in range(count):
        start=u0+(i+.25)*pitch;end=start+w
        tabs.append(sector(c,r,R,start,end,z-.01,z+depth))
        slots.append(sector(c,r-.01,R+.01,start-gap,end+gap,z-.01,z+depth+clearance))
    a=valid(a.fuse(Part.makeCompound(tabs)).removeSplitter())
    b=valid(b.cut(Part.makeCompound(slots)).removeSplitter())
    if a.common(b).Volume>1e-4:raise ValueError("Joint parts overlap.")
    if a.Volume+b.Volume>source.Volume+1e-4:raise ValueError("Joint exceeds source volume.")
    # Axial insertion: move lower half away, then sample return path.
    for i in range(1,9):
        q=a.copy();q.translate(-c.Axis*(depth+clearance+1)*i/8)
        if q.common(b).Volume>1e-4:raise ValueError("Axial insertion path obstructed.")
    return a,b,"%d axial fingers | %.3f mm nominal clearance per flank at mid-wall | axial depth %.3f mm"%(count,clearance,depth)

class CylFeature:
    """Linked solid; a failed rebuild retains last good geometry and flags it stale."""
    def __init__(self,obj,source,name,kind,settings,driver=None):
        obj.Proxy=self
        obj.addProperty("App::PropertyString","Kind","Input");obj.Kind=kind;obj.setEditorMode("Kind",1)
        obj.addProperty("App::PropertyString","Status","Result");obj.setEditorMode("Status",1)
        obj.addProperty("App::PropertyPlacement","GeneratedPlacement","Internal");obj.setEditorMode("GeneratedPlacement",2)
        obj.addProperty("App::PropertyBool","HasGeneratedPlacement","Internal");obj.setEditorMode("HasGeneratedPlacement",2)
        if kind=="Upper":
            obj.addProperty("App::PropertyLink","JointDriver","Input","Change joint settings on the lower section; both parts regenerate together.")
            obj.JointDriver=driver;obj.setEditorMode("JointDriver",1)
            return
        obj.addProperty("App::PropertyLinkSub","Reference","Input");obj.Reference=(source,[name])
        obj.addProperty("App::PropertyBool","AutoUpdate","Input");obj.AutoUpdate=True
        if kind=="Mesh":
            for k in ("Opening","WallWidth","Rim"):obj.addProperty("App::PropertyLength",k,"Mesh")
            obj.addProperty("App::PropertyAngle","SeamAngle","Mesh")
            obj.addProperty("App::PropertyEnumeration","Pattern","Mesh");obj.Pattern=PATTERNS
            obj.addProperty("App::PropertyEnumeration","Operation","Mesh");obj.Operation=["Perforate source","Separate shell"]
        else:
            obj.addProperty("Part::PropertyPartShape","CompanionShape","Internal");obj.setEditorMode("CompanionShape",2)
            obj.addProperty("App::PropertyFloat","SplitPercent","Joint")
            obj.addProperty("App::PropertyInteger","FingerCount","Joint")
            for k in ("Depth","Clearance","MinimumWall"):obj.addProperty("App::PropertyLength",k,"Joint")
        for k,v in settings.items():setattr(obj,k,v)
    def assign_shape(self,obj,shape):
        base=shape.Placement
        delta=obj.Placement.multiply(obj.GeneratedPlacement.inverse()) if obj.HasGeneratedPlacement else App.Placement()
        shape.Placement=delta.multiply(base)
        obj.Shape=shape;obj.GeneratedPlacement=base;obj.HasGeneratedPlacement=True
    def execute(self,obj):
        if obj.Kind=="Upper":
            try:
                driver=obj.JointDriver
                if driver is None or not driver.Status.startswith("Current"):
                    raise ValueError("Lower joint driver is not current.")
                self.assign_shape(obj,driver.CompanionShape.copy());obj.Status=driver.Status
            except Exception as exc:
                obj.Status="STALE — "+str(exc)
                if obj.Shape.isNull():raise
            return
        force=getattr(self,"_force_update",False);self._force_update=False
        if not obj.AutoUpdate and not force and not obj.Shape.isNull():
            obj.Status="PAUSED — cached geometry retained.";return
        try:
            from kpb_mesh_core import source_shape,reference_shapes
            src,names=obj.Reference
            if not src or len(names)!=1:raise ValueError("Missing source face.")
            s=source_shape(src);f=reference_shapes(src,names)[0]
            if obj.Kind=="Mesh":
                from kpb_mesh_core import take_prepared
                prepared=take_prepared(self,src,names)
                if prepared is None:
                    result,report=mesh(f,s,str(obj.Pattern),obj.Opening.Value,obj.WallWidth.Value,obj.Rim.Value,obj.SeamAngle.Value,str(obj.Operation))
                else:result,report=prepared
            else:
                a,b,report=interlock(f,s,obj.SplitPercent,obj.FingerCount,obj.Depth.Value,obj.Clearance.Value,obj.MinimumWall.Value)
                result=a;obj.CompanionShape=b
            self.assign_shape(obj,result);obj.Status="Current — "+report
        except Exception as exc:
            obj.Status="STALE — "+str(exc)
            if obj.Shape.isNull():raise
    def onDocumentRestored(self,obj):
        if obj.Kind=="Mesh":
            old=str(obj.Pattern)
            if list(obj.getEnumerationsOfProperty("Pattern"))!=list(PATTERNS):
                obj.Pattern=PATTERNS
                obj.Pattern=old if old in PATTERNS else "Honeycomb"
    def dumps(self):return None
    def loads(self,state):pass
