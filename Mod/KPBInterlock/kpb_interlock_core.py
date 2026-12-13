"""KPB Interlock 0.1: planar butt seams, mm, aligned top-level bodies."""
import FreeCAD as App
import Part
from kpb_interlock_geometry import make_extended, split_pair, angled_split, STYLES
TOL=1e-5

def solid(s):
    if s.isNull() or not s.isValid() or len(s.Solids)!=1:
        raise ValueError("Each input and output must be one valid solid.")
    return s

def bounds(s):
    b=s.BoundBox
    return [(b.XMin,b.XMax),(b.YMin,b.YMax),(b.ZMin,b.ZMax)]

def seam(a,b):
    solid(a); solid(b)
    aa,bb=bounds(a),bounds(b)
    if a.common(b).Volume>TOL: raise ValueError("Bodies overlap before joining.")
    hits=[]
    for n in range(3):
        for sign in (1,-1):
            x=aa[n][1 if sign==1 else 0]
            if abs(x-bb[n][0 if sign==1 else 1])>TOL: continue
            ts=[i for i in range(3) if i!=n]
            if any(abs(aa[i][j]-bb[i][j])>TOL for i in ts for j in (0,1)): continue
            u=max(ts,key=lambda i:aa[i][1]-aa[i][0])
            v=next(i for i in ts if i!=u)
            hits.append((n,sign,x,u,v,aa))
    if len(hits)!=1: raise ValueError("Select two aligned bodies with one matching rectangular butt seam.")
    return hits[0]

def box(n,u,v,nn,uu,vv):
    lo=[0.]*3; hi=[0.]*3
    for i,r in ((n,nn),(u,uu),(v,vv)): lo[i],hi[i]=sorted(r)
    return Part.makeBox(*(hi[i]-lo[i] for i in range(3)),App.Vector(*lo))

def make_pair(a,b,count,depth,clearance):
    n,sign,x,u,v,aa=seam(a,b)
    count=int(count); depth=float(depth); clearance=float(clearance)
    if not 1<=count<=50 or not 0<depth or not 0<=clearance: raise ValueError("Invalid parameters.")
    low,high=aa[u]; pitch=(high-low)/count; width=pitch/2
    if 2*clearance>=pitch-width: raise ValueError("Clearance leaves no separating web.")
    if depth+clearance>=bounds(b)[n][1]-bounds(b)[n][0]-TOL: raise ValueError("Depth exceeds receiver thickness.")
    eps=min(0.001,depth/10,(aa[n][1]-aa[n][0])/10)
    av=a.copy(); bv=b.copy()
    for i in range(count):
        l=low+(i+0.25)*pitch; h=l+width
        root=box(n,u,v,(x-sign*eps,x),(l,h),aa[v])
        tab=box(n,u,v,(x-sign*eps,x+sign*depth),(l,h),aa[v])
        cutter=box(n,u,v,(x-sign*eps,x+sign*(depth+clearance)),(l-clearance,h+clearance),aa[v])
        inside=box(n,u,v,(x,x+sign*(depth+clearance)),(l-clearance,h+clearance),aa[v])
        for s,t in ((a,root),(b,inside)):
            if abs(s.common(t).Volume-t.Volume)>max(TOL,t.Volume*1e-7):
                raise ValueError("Joint intersects an opening or unsupported surface.")
        av=av.fuse(tab)
        bv=bv.cut(cutter)
    av=solid(av.removeSplitter()); bv=solid(bv.removeSplitter())
    if av.common(bv).Volume>TOL: raise ValueError("Joint collision.")
    return av,bv

class JointFeature:
    def __init__(self,obj,config,side):
        obj.addProperty("App::PropertyLinkGlobal","JointParameters","Interlock")
        obj.JointParameters=config
        obj.addProperty("App::PropertyString","Side","Interlock")
        obj.Side=side
        obj.setEditorMode("Side",1); obj.setEditorMode("JointParameters",1)
        obj.Proxy=self
    def execute(self,obj):
        c=obj.JointParameters
        a,b=config_shapes(c)
        obj.Shape=a if obj.Side=="A" else b
    def dumps(self): return None
    def loads(self,state): pass

def create(body_a,body_b,count=5,depth=3.,clearance=0.2,style=None,minwall=.8,faces=None):
    if body_a==body_b or body_a.Document!=body_b.Document: raise ValueError("Select two distinct bodies in one document.")
    d=body_a.Document
    for body in (body_a,body_b):
        if not body.isDerivedFrom("PartDesign::Body") or body.Tip is None: raise ValueError("Select two Part Design bodies with solid tips.")
        if not body.getGlobalPlacement().isIdentity(): raise ValueError("Prototype requires identity Body placement; place geometry inside each body instead.")
        if body.getParentGeoFeatureGroup() is not None: raise ValueError("Prototype supports top-level bodies only.")
    a,b=body_a.Tip,body_b.Tip
    if style is None: make_pair(a.Shape,b.Shape,count,depth,clearance)
    else: make_extended(a.Shape,b.Shape,count,depth,clearance,style,minwall,faces)
    d.openTransaction("KPB Interlocking joint")
    try:
        c=d.addObject("App::FeaturePython","InterlockParameters")
        c.Label="Interlock parameters"
        for key,s in (("SourceA",a),("SourceB",b)):
            c.addProperty("App::PropertyLinkGlobal",key,"Sources")
            setattr(c,key,s); c.setEditorMode(key,1)
        for typ,key,val in (("App::PropertyInteger","Count",count),("App::PropertyLength","Depth",depth),("App::PropertyLength","Clearance",clearance)):
            c.addProperty(typ,key,"Joint"); setattr(c,key,val)
        if style is not None: add_style(c,style,minwall)
        if faces:
            c.addProperty("App::PropertyIntegerList","MatingFaces","Sources"); c.MatingFaces=list(faces); c.setEditorMode("MatingFaces",1)
        out=[]
        for body,side,base in ((body_a,"A",a),(body_b,"B",b)):
            f=body.newObject("PartDesign::FeaturePython","Interlock"+side)
            f.Label="Interlock "+("tabs" if side=="A" else "slots")
            JointFeature(f,c,side)
            if App.GuiUp:
                # Native Part Design view provider, no custom Coin geometry.
                from kpb_interlock_gui import JointView
                JointView(f.ViewObject)
                base.Visibility=False
            out.append(f)
        d.recompute()
        for f in out:
            solid(f.Shape)
            if "Invalid" in f.State or "Error" in f.State: raise ValueError("Feature recompute failed.")
        d.commitTransaction()
        return c,*out
    except Exception:
        d.abortTransaction()
        if App.GuiUp:
            a.Visibility=True; b.Visibility=True
        raise

def add_style(c,style,minwall):
    c.addProperty("App::PropertyEnumeration","Style","Joint")
    c.Style=STYLES; c.Style=style
    c.addProperty("App::PropertyLength","MinFeature","Joint")
    c.MinFeature=minwall

def config_shapes(c):
    if "SplitSource" in c.PropertiesList:
        return angled_split(c.SplitSource.Shape,["X","Y","Z"].index(str(c.Axis)),c.Position/100,c.Count,c.Depth.Value,c.Clearance.Value,str(c.Style),c.MinFeature.Value,c.CutAngle.Value if "CutAngle" in c.PropertiesList else 0.0)
    if "Style" in c.PropertiesList:
        return make_extended(c.SourceA.Shape,c.SourceB.Shape,c.Count,c.Depth.Value,c.Clearance.Value,str(c.Style),c.MinFeature.Value, list(c.MatingFaces) if "MatingFaces" in c.PropertiesList else None)
    return make_pair(c.SourceA.Shape,c.SourceB.Shape,c.Count,c.Depth.Value,c.Clearance.Value)

def create_split(body,axis=0,position=50,count=5,depth=3.,clearance=.2,style="Finger",minwall=.8,angle=0.0):
    if not body.isDerivedFrom("PartDesign::Body") or body.Tip is None or not body.getGlobalPlacement().isIdentity() or body.getParentGeoFeatureGroup() is not None:
        raise ValueError("Select a top-level Part Design body with identity placement and a solid tip.")
    if style=="Corner finger": raise ValueError("Corner joints are for two existing panels.")
    d=body.Document
    source=body.Tip
    angled_split(source.Shape,axis,position/100,count,depth,clearance,style,minwall,angle)
    d.openTransaction("KPB Split and interlock")
    try:
        c=d.addObject("App::FeaturePython","InterlockParameters")
        c.Label="Split interlock parameters"
        c.addProperty("App::PropertyLinkGlobal","SplitSource","Sources")
        c.SplitSource=source; c.setEditorMode("SplitSource",1)
        c.addProperty("App::PropertyEnumeration","Axis","Split")
        c.Axis=["X","Y","Z"]; c.Axis=["X","Y","Z"][axis]
        c.addProperty("App::PropertyFloat","Position","Split"); c.Position=position
        c.addProperty("App::PropertyAngle","CutAngle","Split"); c.CutAngle=angle
        for typ,key,val in (("App::PropertyInteger","Count",count),("App::PropertyLength","Depth",depth),("App::PropertyLength","Clearance",clearance)):
            c.addProperty(typ,key,"Joint"); setattr(c,key,val)
        add_style(c,style,minwall)
        out=[]
        for side in ("A","B"):
            z=d.addObject("PartDesign::Body","Split"+side)
            z.Label=body.Label+" - split "+side
            f=z.newObject("PartDesign::FeaturePython","Interlock"+side)
            JointFeature(f,c,side)
            if App.GuiUp:
                from kpb_interlock_gui import JointView
                JointView(f.ViewObject)
            out.append(f)
        d.recompute()
        for f in out:
            solid(f.Shape)
            if "Invalid" in f.State or "Error" in f.State: raise ValueError("Split recompute failed.")
        if App.GuiUp: body.Visibility=False
        d.commitTransaction()
        return c,*out
    except Exception:
        d.abortTransaction()
        raise
