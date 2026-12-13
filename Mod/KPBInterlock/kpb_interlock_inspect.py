"""V0.8.1 inspect actual Body tips without changing modelling coordinates."""
import itertools
import FreeCAD as App
from kpb_interlock_enclosure import KEYS,NAMES,MODES,box,norm,assembly
from kpb_interlock_geometry import TOL,bounds
from kpb_interlock_universal import EnclosureFeature,EnclosureConfig

def config_for(obj):
    if isinstance(getattr(obj,"Proxy",None),EnclosureConfig):return obj
    if obj.isDerivedFrom("PartDesign::Body"):
        hits=[f.Parameters for f in obj.Group if isinstance(getattr(f,"Proxy",None),EnclosureFeature)]
        if len(hits)==1:return hits[0]
    if isinstance(getattr(obj,"Proxy",None),EnclosureFeature):return obj.Parameters
    raise ValueError("Select an enclosure parameter object or one generated enclosure panel Body.")

def members(c):
    n=5 if str(c.Mode)==MODES[2] else 6
    found={}
    for b in c.Document.Objects:
        if not b.isDerivedFrom("PartDesign::Body"):continue
        for f in b.Group:
            if isinstance(getattr(f,"Proxy",None),EnclosureFeature) and f.Parameters==c:
                i=int(f.PanelIndex)
                if i in found:raise ValueError("Duplicate panel index.")
                found[i]=(b,f)
    if set(found)!=set(range(n)):raise ValueError("Missing or unexpected generated panel.")
    return [found[i] for i in range(n)]

def inspect(c,recompute=True):
    if recompute:c.Document.recompute()
    pairs=members(c); problems=[]; changed=[]; overlaps=[]; actual=[]
    if any(x in c.State for x in ("Invalid","Error")):raise ValueError("Enclosure parameter recompute failed.")
    if c.Source is None or any(x in c.Source.State for x in ("Invalid","Error")):raise ValueError("Source invalid.")
    for i,(b,f) in enumerate(pairs):
        if not b.getGlobalPlacement().isIdentity() or b.getParentGeoFeatureGroup() is not None:
            raise ValueError(NAMES[i]+" panel moved or nested: restore assembled identity placement.")
        if not b.Tip:raise ValueError(NAMES[i]+" has no tip.")
        for obj in [b,f,b.Tip]+list(b.Group):
            if any(x in obj.State for x in ("Invalid","Error")):raise ValueError(NAMES[i]+": invalid feature "+obj.Label)
        for s in (f.Shape,b.Tip.Shape):
            if s.isNull() or not s.isValid() or len(s.Solids)!=1:raise ValueError(NAMES[i]+": invalid or disconnected solid.")
        actual.append(b.Tip.Shape.copy())
    t=c.Wall.Value; m=c.MinFeature.Value; clearance=c.Clearance.Value
    inward=c.InwardClearance.Value if "InwardClearance" in c.PropertiesList else clearance
    guard=t+m+max(clearance,inward)
    r=bounds(c.Source.Shape)
    for i,((b,f),s) in enumerate(zip(pairs,actual)):
        # Protect material within edge bands on either transverse axis. Conservative:
        # any addition or removal in this zone requires engineering review.
        base=f.Shape
        zone=None
        for j,k in enumerate(KEYS[:len(pairs)]):
            axis,sign=k
            if axis==KEYS[i][0]:continue
            rr=list(r); lo,hi=rr[axis]
            rr[axis]=(lo,min(hi,lo+guard)) if sign<0 else (max(lo,hi-guard),hi)
            for a in range(3):
                if a!=axis:rr[a]=(r[a][0]-guard,r[a][1]+guard)
            q=box(rr);zone=q if zone is None else zone.fuse(q)
        before=base.common(zone); after=s.common(zone)
        removed=before.cut(after).Volume; added=after.cut(before).Volume
        if removed>TOL or added>TOL:changed.append((NAMES[i],removed,added))
    for i,j in itertools.combinations(range(len(actual)),2):
        v=actual[i].common(actual[j]).Volume
        if v>TOL:overlaps.append((NAMES[i],NAMES[j],v))
    keys=KEYS[:len(actual)]
    order=None if overlaps else assembly(dict(zip(keys,actual)),keys,t,max(clearance,inward),c.Source.Shape)
    if overlaps:problems.append("Assembled panel collision.")
    elif not order:problems.append("No sampled normal-insertion sequence.")
    if changed:problems.append("Protected seam material changed; review joint geometry.")
    return {"parts":actual,"bodies":[p[0] for p in pairs],"overlaps":overlaps,"changed":changed,
            "order":[NAMES[KEYS.index(k)] for k in order] if order else [],"problems":problems}
def report(info):
    lines=["PASS: sampled assembly and protected seams unchanged." if not info["problems"] else "REVIEW REQUIRED"]
    lines.extend(info["problems"])
    for a,b,v in info["overlaps"]:lines.append("%s / %s: %.4f mm3 interference"%(a,b,v))
    for a,r,v in info["changed"]:lines.append("%s seam band: %.4f mm3 removed, %.4f mm3 added"%(a,r,v))
    if info["order"]:lines.append("Sampled insertion: "+" -> ".join(info["order"]))
    lines.append("Checks current Body tips, not original features. Sampled translations are not continuous proof; seam bands are conservative.")
    return "\n".join(lines)

if App.GuiUp:
    import os
    import FreeCADGui as Gui
    from PySide import QtWidgets
    from kpb_interlock_gui import Preview
    class InspectDialog(QtWidgets.QDialog):
        def __init__(self,c):
            super().__init__(Gui.getMainWindow());self.c=c;self.preview=Preview()
            self.info=inspect(c);self.saved=[(b,b.Visibility) for b in self.info["bodies"]]
            self.setWindowTitle("KPB 0.8.2 - Inspect current panel tips")
            lay=QtWidgets.QVBoxLayout(self)
            self.status=QtWidgets.QPlainTextEdit(report(self.info));self.status.setReadOnly(True);lay.addWidget(self.status)
            self.spread=QtWidgets.QDoubleSpinBox();self.spread.setRange(0,500);self.spread.setValue(10);self.spread.setSuffix(" mm")
            form=QtWidgets.QFormLayout();form.addRow("Exploded offset",self.spread);lay.addLayout(form)
            self.explode_button=QtWidgets.QPushButton("Explode current tips");self.explode_button.clicked.connect(self.explode);lay.addWidget(self.explode_button)
            self.restore_button=QtWidgets.QPushButton("Restore visibility");self.restore_button.clicked.connect(self.restore);lay.addWidget(self.restore_button)
            self.close_button=QtWidgets.QPushButton("Close");self.close_button.clicked.connect(self.reject);lay.addWidget(self.close_button)
            for x in (self.explode_button,self.restore_button,self.close_button):x.setAutoDefault(False)
            self.finished.connect(self.cleanup)
            self.spread.valueChanged.connect(lambda *_:self.explode() if self.preview.root.getNumChildren() else None)
        def restore(self,*args):
            self.preview.clear()
            for b,vis in self.saved:b.Visibility=vis
        def explode(self,*args):
            self.restore()
            try:
                for b,_ in self.saved:b.Visibility=False
                colors=[(.25,.65,.9),(.95,.65,.22),(.3,.8,.45),(.72,.48,.8),(.8,.7,.3),(.4,.75,.75)]
                for i,s in enumerate(self.info["parts"]):self.preview.mesh(s,colors[i],norm(KEYS[i])*self.spread.value())
            except Exception as e:self.restore();self.status.appendPlainText(str(e))
        def cleanup(self,*args):self.restore();self.preview.close()
    class InspectCommand:
        def GetResources(self):
            return {"Pixmap":os.path.join(os.path.dirname(__file__),"inspect.svg"),"MenuText":"Inspect enclosure joints","ToolTip":"Validate and explode current editable panel tips"}
        def selected(self):
            objects=Gui.Selection.getSelection()
            if len(objects)!=1:raise ValueError("Select one generated panel or enclosure parameters.")
            return config_for(objects[0])
        def IsActive(self):
            try:self.selected();return True
            except Exception:return False
        def Activated(self):
            try:
                from kpb_interlock_tasks import show
                dialog=InspectDialog(self.selected());show(dialog,restore=dialog.restore)
            except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB enclosure inspection",str(e))
