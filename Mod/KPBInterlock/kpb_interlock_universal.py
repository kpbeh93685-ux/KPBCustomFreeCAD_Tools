"""V0.8 native Part Design integration and enclosure dialog."""
import os
import FreeCAD as App
from kpb_interlock_enclosure import enclosure,infer_thickness,MODES,NAMES,KEYS,norm
from kpb_interlock_v07 import solid,validate_parts
def calculate(c):
    return enclosure(c.Source.Shape,c.Wall.Value,c.Pitch.Value,c.Clearance.Value,c.MinFeature.Value,str(c.Mode),c.CornerSetback.Value if "CornerSetback" in c.PropertiesList else 0.,c.InwardClearance.Value if "InwardClearance" in c.PropertiesList else None)
GROUPED_TOP="Two bodies - removable top"
def finished_enclosure_args(t,pitch,clearance,minwall,mode,corner,inward,relief_radius=0.,seam_geometry="Butt",bottom_seam="Butt",top_seam="Butt",convex_treatment="None",convex_radius=.25):
    from kpb_interlock_surface import STYLES
    if mode==MODES[1]:
        raise ValueError("Plain removable top uses the legacy engine. For a feature-preserving removable top use panel grouping in Automatic Interlock.")
    if mode not in (MODES[0],MODES[2],GROUPED_TOP):raise ValueError("Unsupported enclosure mode.")
    if inward is not None and abs(inward-clearance)>1e-7:
        raise ValueError("Feature-preserving enclosure uses shared mating clearance. Match side clearance or use legacy mode.")
    keys=KEYS[:5] if mode==MODES[2] else KEYS
    return ({k:t for k in keys},pitch,clearance,minwall,corner,
            {"preserve_finished":True,"local_wall_envelope":True,"adapt_finished_depth":True,"default":"Finger","relief_radius":relief_radius,"seam_geometry":seam_geometry,"bottom_seam":bottom_seam,"top_seam":top_seam,"convex_treatment":convex_treatment,"convex_radius":convex_radius,"groups":{n:("B" if n=="Top" else "A") for n in NAMES} if mode==GROUPED_TOP else {}})

def infer_panel_thicknesses(source,ts):
    """Measure each broad inward wall plane; the UI thickness is a fallback.
    Local tabs, slots and bosses are not broad enough to set wall thickness."""
    import Part
    from kpb_interlock_geometry import bounds
    from kpb_interlock_surface import wall_envelope
    r=wall_envelope(source);result=dict(ts)
    for k,nominal in ts.items():
        axis,sg=k;extreme=r[axis][0 if sg<0 else 1]
        tang=[j for j in range(3) if j!=axis]
        area=(r[tang[0]][1]-r[tang[0]][0])*(r[tang[1]][1]-r[tang[1]][0])
        candidates=[]
        for f in source.Faces:
            if not isinstance(f.Surface,Part.Plane) or f.normalAt(0,0)[axis]*sg>-.999999:continue
            t=(extreme-f.CenterOfMass[axis])*sg
            if t<.1 or t>=.5*(r[axis][1]-r[axis][0]):continue
            br=bounds(f)
            if f.Area<.4*area or any(br[j][1]-br[j][0]<.7*(r[j][1]-r[j][0]) for j in tang):continue
            candidates.append((f.Area,t))
        if candidates:
            candidates.sort(reverse=True)
            best,t=candidates[0]
            if any(a>=.85*best and abs(v-t)>.02 for a,v in candidates[1:]):
                raise ValueError("Ambiguous broad inner wall planes on "+NAMES[KEYS.index(k)]+". Use Automatic Interlock to select the wall explicitly.")
            result[k]=round(t,8)
    return result

def resolved_enclosure_args(source,*args):
    ts,pitch,c,m,corner,settings=finished_enclosure_args(*args)
    return infer_panel_thicknesses(source,ts),pitch,c,m,corner,settings

def finished_enclosure(source,*args):
    from kpb_interlock_surface import cached_surface_joint
    resolved=resolved_enclosure_args(source,*args)
    parts,info=cached_surface_joint(source,*resolved)
    info["wall_thicknesses"]={NAMES[KEYS.index(k)]:t for k,t in resolved[0].items()}
    return parts,info

def create_finished_enclosure(body,*args):
    from kpb_interlock_surface import create_surface
    return create_surface(body,*resolved_enclosure_args(body.Tip.Shape,*args))

class EnclosureConfig:
    def __init__(self,c):
        self.parts=None
        c.Proxy=self
    def onChanged(self,c,prop):
        if prop in ("Source","Wall","Pitch","Clearance","MinFeature","Mode","CornerSetback","InwardClearance"):self.parts=None
    def execute(self,c):
        self.parts=None
        parts,info=calculate(c)
        c.AssemblyOrder=" -> ".join(info["order"])
        c.EdgeReport="; ".join("%s/%s: %d"%x for x in info["edges"])+"; skipped candidates: "+str(info["skipped"])
        self.parts=parts
    def dumps(self):return None
    def loads(self,state):self.parts=None
class EnclosureFeature:
    def __init__(self,f,c,i):
        f.addProperty("App::PropertyLinkGlobal","Parameters","Universal interlock"); f.Parameters=c
        f.addProperty("App::PropertyInteger","PanelIndex","Universal interlock"); f.PanelIndex=i
        f.setEditorMode("Parameters",1); f.setEditorMode("PanelIndex",1); f.Proxy=self
    def execute(self,f):
        c=f.Parameters
        parts=getattr(c.Proxy,"parts",None)
        if parts is None:parts,_=calculate(c)
        q=parts[f.PanelIndex].Solids[0].copy()
        loc=q.Placement; q.Placement=App.Placement(); q.transformShape(loc.toMatrix(),True,True)
        if not q.Placement.isIdentity():raise ValueError("Panel placement not normalised.")
        f.Shape=solid(q)
    def dumps(self):return None
    def loads(self,state):pass

def create_enclosure(body,t,pitch=15.,clearance=.2,minwall=.8,mode=MODES[0],corner=0.,inward=None):
    if not body.isDerivedFrom("PartDesign::Body") or body.Tip is None or not body.getGlobalPlacement().isIdentity() or body.getParentGeoFeatureGroup() is not None:
        raise ValueError("Select a top-level Part Design Body with identity placement.")
    source=body.Tip
    parts,info=enclosure(source.Shape,t,pitch,clearance,minwall,mode,corner,inward)
    d=body.Document; old=body.Visibility if App.GuiUp else None
    d.openTransaction("KPB enclosure panelisation")
    try:
        c=d.addObject("App::FeaturePython","EnclosureParameters"); c.Label="Universal interlock - enclosure parameters"
        c.addProperty("App::PropertyLinkGlobal","Source","Source"); c.Source=source; c.setEditorMode("Source",1)
        c.addProperty("App::PropertyEnumeration","Mode","Enclosure"); c.Mode=MODES; c.Mode=mode; c.setEditorMode("Mode",1)
        for key,value in (("Wall",t),("Pitch",pitch),("Clearance",clearance),("MinFeature",minwall),("CornerSetback",corner),("InwardClearance",clearance if inward is None else inward)):
            c.addProperty("App::PropertyLength",key,"Enclosure"); setattr(c,key,value)
        for key in ("AssemblyOrder","EdgeReport"):
            c.addProperty("App::PropertyString",key,"Validation"); c.setEditorMode(key,1)
        EnclosureConfig(c)
        output=[]
        for i in range(len(parts)):
            b=d.addObject("PartDesign::Body","Enclosure"+NAMES[i]); b.Label=body.Label+" - "+NAMES[i]+" panel"
            f=b.newObject("PartDesign::FeaturePython","Interlock"+NAMES[i]); f.Label="Interlocking panel"
            EnclosureFeature(f,c,i)
            if App.GuiUp:
                from kpb_interlock_gui import JointView
                JointView(f.ViewObject)
            output.append(f)
        d.recompute()
        if "Invalid" in c.State or "Error" in c.State:raise ValueError("Enclosure parameter recompute failed.")
        for f in output:
            solid(f.Shape)
            if "Invalid" in f.State or "Error" in f.State:raise ValueError("Panel recompute failed.")
        validate_parts(source.Shape,[f.Shape for f in output])
        if App.GuiUp:body.Visibility=False
        d.commitTransaction()
        return c,output,info
    except Exception:
        d.abortTransaction()
        if App.GuiUp:body.Visibility=old
        raise

if App.GuiUp:
    import FreeCADGui as Gui
    from PySide import QtWidgets
    from kpb_interlock_gui import Preview,selected_bodies
    from kpb_interlock_surface import wall_core
    class EnclosureDialog(QtWidgets.QDialog):
        def __init__(self,body):
            super().__init__(Gui.getMainWindow())
            self.body=body; self.preview=Preview(); self.original_visibility=body.Visibility
            self.finished.connect(self.cleanup)
            self.setWindowTitle("KPB Universal Interlock 0.8.8.8 - Enclosure")
            form=QtWidgets.QFormLayout(self)
            form.addRow(QtWidgets.QLabel("Source: "+body.Label))
            self.advanced_button=QtWidgets.QPushButton("Feature-preserving enclosure / unequal walls")
            self.advanced_button.clicked.connect(self.open_advanced);form.addRow(self.advanced_button)
            note=QtWidgets.QLabel("Automatic uniform-thickness orthogonal shell decomposition. Select the feature-preserving engine for finished geometry, or the legacy engine for the original enclosure modes.")
            note.setWordWrap(True); form.addRow(note)
            self.mode=QtWidgets.QComboBox(); self.mode.addItems(MODES+[GROUPED_TOP]); form.addRow("Mode",self.mode)
            self.preserve=QtWidgets.QCheckBox("Preserve holes, fillets, chamfers and attached features")
            self.preserve.setChecked(True);form.addRow(self.preserve)
            self.preserve_note=QtWidgets.QLabel("Feature preservation uses common mating clearance; plain removable top is legacy-only. Two bodies - removable top keeps the other walls fused.")
            self.preserve_note.setWordWrap(True);form.addRow(self.preserve_note)
            from kpb_interlock_mitre import MODES as SEAMS
            self.seam_geometry=QtWidgets.QComboBox();self.seam_geometry.addItems(SEAMS);form.addRow("Vertical corner seams",self.seam_geometry)
            self.seam_geometry.currentTextChanged.connect(self.restore)
            self.bottom_seam=QtWidgets.QComboBox();self.bottom_seam.addItems(SEAMS);form.addRow("Bottom edge seams",self.bottom_seam)
            self.top_seam=QtWidgets.QComboBox();self.top_seam.addItems(SEAMS);form.addRow("Top edge seams",self.top_seam)
            self.bottom_seam.currentTextChanged.connect(self.restore);self.top_seam.currentTextChanged.connect(self.restore)
            self.relief=QtWidgets.QCheckBox("Dogbone corner relief");form.addRow(self.relief)
            self.relief_radius=QtWidgets.QDoubleSpinBox();self.relief_radius.setRange(.1,5.);self.relief_radius.setDecimals(2);self.relief_radius.setSingleStep(.05);self.relief_radius.setValue(.4);self.relief_radius.setSuffix(" mm");self.relief_radius.setEnabled(False)
            form.addRow("Dogbone radius",self.relief_radius)
            self.relief.toggled.connect(self.relief_radius.setEnabled);self.relief.toggled.connect(self.restore);self.relief_radius.valueChanged.connect(self.restore)
            self.convex_treatment=QtWidgets.QComboBox();self.convex_treatment.addItems(["None","Fillet","Chamfer"]);form.addRow("Convex corner compensation",self.convex_treatment)
            self.convex_radius=QtWidgets.QDoubleSpinBox();self.convex_radius.setRange(.05,2.);self.convex_radius.setDecimals(2);self.convex_radius.setSingleStep(.05);self.convex_radius.setValue(.25);self.convex_radius.setSuffix(" mm");self.convex_radius.setEnabled(False)
            form.addRow("Fillet radius / chamfer size",self.convex_radius)
            self.convex_treatment.currentIndexChanged.connect(lambda n:self.convex_radius.setEnabled(n!=0))
            self.convex_treatment.currentIndexChanged.connect(self.restore);self.convex_radius.valueChanged.connect(self.restore)
            def mm(lo,hi,value):
                x=QtWidgets.QDoubleSpinBox(); x.setRange(lo,hi); x.setDecimals(3); x.setValue(value); x.setSuffix(" mm"); return x
            self.wall=mm(.4,100,infer_thickness(wall_core(body.Tip.Shape))); self.pitch=mm(1,1000,15); self.clear=mm(0,5,.2); self.minwall=mm(.1,20,.8)
            for name,w in (("Wall thickness (fallback)",self.wall),("Nominal finger pitch",self.pitch),("Clearance per mating side",self.clear),("Minimum feature",self.minwall)):form.addRow(name,w)
            self.corner=mm(0,100,0); self.inward=mm(0,5,.2)
            self.link_clearance=QtWidgets.QCheckBox("Match side clearance"); self.link_clearance.setChecked(True)
            self.inward.setEnabled(False)
            self.link_clearance.toggled.connect(lambda checked:self.inward.setEnabled(not checked and not self.preserve.isChecked()))
            form.addRow("Extra corner setback",self.corner)
            form.addRow("Inward slot clearance",self.inward); form.addRow(self.link_clearance)
            self.status=QtWidgets.QLabel(""); self.status.setWordWrap(True); form.addRow(self.status)
            self.viewmode=QtWidgets.QComboBox(); self.viewmode.addItems(["Exploded","Assembled","Original"]); form.addRow("Preview mode",self.viewmode)
            self.spread=mm(0,500,10);form.addRow("Exploded offset",self.spread)
            self.preview_button=QtWidgets.QPushButton("Preview panels"); self.preview_button.setAutoDefault(False); self.preview_button.clicked.connect(self.show_preview); form.addRow(self.preview_button)
            self.restore_button=QtWidgets.QPushButton("Restore original view"); self.restore_button.setAutoDefault(False); self.restore_button.clicked.connect(self.restore); form.addRow(self.restore_button)
            buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel); buttons.accepted.connect(self.accept_checked); buttons.rejected.connect(self.reject); form.addRow(buttons)
            self.preserve.toggled.connect(self.engine_changed)
            self.engine_changed()
            for signal in (self.mode.currentTextChanged,self.wall.valueChanged,self.pitch.valueChanged,self.clear.valueChanged,self.minwall.valueChanged,self.corner.valueChanged,self.inward.valueChanged,self.link_clearance.toggled):signal.connect(self.restore)
        def engine_changed(self,*args):
            if self.preserve.isChecked():self.link_clearance.setChecked(True)
            self.link_clearance.setEnabled(not self.preserve.isChecked())
            self.inward.setEnabled(not self.preserve.isChecked() and not self.link_clearance.isChecked())
            self.restore()
        def open_advanced(self,*args):
            from kpb_interlock_tasks import active,show
            from kpb_interlock_surface_gui import SurfaceDialog
            from kpb_interlock_surface import create_surface
            from PySide import QtCore
            if active is None or active.dialog is not self:return
            body=self.body
            active.reject();Gui.Control.closeDialog()
            def launch():
                try:
                    dialog=SurfaceDialog(body)
                    show(dialog,lambda:create_surface(body,*dialog.values()),dialog.restore)
                except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Feature-preserving enclosure",str(e))
            QtCore.QTimer.singleShot(0,launch)
        def values(self):
            return self.wall.value(),self.pitch.value(),self.clear.value(),self.minwall.value(),self.mode.currentText(),self.corner.value(),self.clear.value() if self.link_clearance.isChecked() else self.inward.value()
        def restore(self,*args):
            self.preview.clear(); self.body.Visibility=self.original_visibility; self.status.clear()
        def cleanup(self,*args):
            self.restore(); self.preview.close()
        def calc(self):
            if (self.convex_treatment.currentIndex()!=0 or self.relief.isChecked() or any(x.currentText()!="Butt" for x in (self.seam_geometry,self.bottom_seam,self.top_seam)) or self.mode.currentText()==GROUPED_TOP) and not self.preserve.isChecked():raise ValueError("Dogbone relief and mitres require feature preservation.")
            if self.preserve.isChecked():return finished_enclosure(self.body.Tip.Shape,*self.values(),self.relief_radius.value() if self.relief.isChecked() else 0.,self.seam_geometry.currentText(),self.bottom_seam.currentText(),self.top_seam.currentText(),self.convex_treatment.currentText(),self.convex_radius.value())
            return enclosure(self.body.Tip.Shape,*self.values())
        def commit(self):
            if (self.convex_treatment.currentIndex()!=0 or self.relief.isChecked() or any(x.currentText()!="Butt" for x in (self.seam_geometry,self.bottom_seam,self.top_seam)) or self.mode.currentText()==GROUPED_TOP) and not self.preserve.isChecked():raise ValueError("Dogbone relief and mitres require feature preservation.")
            if self.preserve.isChecked():return create_finished_enclosure(self.body,*self.values(),self.relief_radius.value() if self.relief.isChecked() else 0.,self.seam_geometry.currentText(),self.bottom_seam.currentText(),self.top_seam.currentText(),self.convex_treatment.currentText(),self.convex_radius.value())
            return create_enclosure(self.body,*self.values())
        def show_preview(self,*args):
            self.restore()
            try:
                if self.viewmode.currentText()=="Original":return
                parts,info=self.calc()
                self.body.Visibility=False
                colors=[(.25,.65,.9),(.95,.65,.22),(.3,.8,.45),(.72,.48,.8),(.8,.7,.3),(.4,.75,.75)]
                spread=self.spread.value() if self.viewmode.currentText()=="Exploded" else 0.
                for i,s in enumerate(parts):
                    direction=App.Vector(*info["preview_vectors"][i]) if "preview_vectors" in info else norm(KEYS[i])
                    self.preview.mesh(s,colors[i],direction*spread)
                self.status.setText("%d panels; %d jointed edges; %d fingers; %d skipped candidates. Sampled sequence: %s"%(len(parts),len(info["edges"]),sum(x[2] for x in info["edges"]),info["skipped"]," -> ".join(info["order"])))
                if info.get("wall_thicknesses"):
                    self.status.setText(self.status.text()+"\nMeasured wall thicknesses: "+", ".join("%s %.2f mm"%(k,v) for k,v in info["wall_thicknesses"].items()))
                if info.get("reinforcement",{}).get("protected_bores"):
                    self.status.setText(self.status.text()+"\nInterlocking screw axes (both panels): "+str(len(info["reinforcement"]["protected_bores"])))
                if info.get("reinforcement",{}).get("retained_by_panel"):
                    self.status.setText(self.status.text()+"\nInternal features retained: "+", ".join("%s %.2f mm3"%(k,v) for k,v in info["reinforcement"]["retained_by_panel"].items()))
                if info.get("mitres"):
                    v=info.get("mitre_vertices",{})
                    self.status.setText(self.status.text()+"\n45 degree seams: %d; coordinated vertices: %d; mixed butt transitions: %d."%(len(info["mitres"]),v.get("coordinated",0),v.get("mixed_legacy",0)))
                if info.get("convex_compensation"):self.status.setText(self.status.text()+"\nConvex "+self.convex_treatment.currentText().lower()+": %.2f mm; %d connectors."%(self.convex_radius.value(),sum(len(v) for v in info["convex_compensation"].values())))
                if info.get("dogbones"):self.status.setText(self.status.text()+"\nDogbone relief: %d socket corners."%sum(2*len(v) for v in info["dogbones"].values()))
                if info.get("adjustments"):
                    self.status.setText(self.status.text()+"\nAdaptive depths: "+ "; ".join(k+": "+", ".join("#%d %.2f mm"%(a["position"],a["depth"]) for a in v) for k,v in info["adjustments"].items()))
            except Exception as e:
                self.restore(); self.status.setText("Preview failed: "+str(e))
                if getattr(e,"shape",None) is not None:
                    self.body.Visibility=False
                    self.preview.mesh(e.shape,(.95,.15,.12),App.Vector())
                    self.status.setText(self.status.text()+"\nProblem feature isolated in red. Restore original view to return.")
        def accept_checked(self):
            try:self.calc(); self.accept()
            except Exception as e:self.status.setText(str(e))
    class EnclosureCommand:
        def GetResources(self):
            return {"Pixmap":os.path.join(os.path.dirname(__file__),"enclosure.svg"),"MenuText":"Universal interlock - enclosure","ToolTip":"Decompose a rectangular shell into editable interlocking Part Design panels"}
        def IsActive(self):
            try:selected_bodies(1);return True
            except ValueError:return False
        def Activated(self):
            try:
                body,=selected_bodies(1); dialog=EnclosureDialog(body)
                from kpb_interlock_tasks import show
                show(dialog,dialog.commit,dialog.restore)
            except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Universal Interlock",str(e))
