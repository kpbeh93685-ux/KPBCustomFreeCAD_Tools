"""Native Tasks host; one transient preview, no separate visible window."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets,QtCore
from kpb_mesh_core import source_stamp,same_stamp
active=None

def idle():return active is None and not Gui.Control.activeDialog()

class PreviewCache:
    def __init__(self):self.entry=None
    def clear(self):self.entry=None
    def calculate(self,source,names,settings,compute):
        stamp=source_stamp(source);key=(tuple(names),settings())
        if self.entry is not None:
            old,oldkey,result=self.entry
            if key==oldkey and same_stamp(old,stamp):return result
        self.entry=None
        result=compute()
        if not same_stamp(stamp,source_stamp(source)):raise ValueError("Source changed during calculation; retry.")
        self.entry=(stamp,(tuple(names),settings()),result)
        return result
    def prepared(self,source,names,result):
        if self.entry is None:raise ValueError("No validated mesh calculation.")
        stamp,key,_=self.entry
        if tuple(names)!=key[0] or not same_stamp(stamp,source_stamp(source)):raise ValueError("Source changed after preview; retry.")
        return stamp,tuple(names),result

class TaskPanel:
    def __init__(self,dialog):
        self.dialog=dialog;self.doc_name=dialog.source.Document.Name;self.closed=False
        self.form=QtWidgets.QWidget()
        self.form.setWindowTitle(dialog.windowTitle());self.form.setLayout(dialog.layout())
        for b in self.form.findChildren(QtWidgets.QDialogButtonBox):b.hide()
        self.form.destroyed.connect(self.widget_destroyed);dialog._task=self
    def getStandardButtons(self):return 0x00400400
    def isAllowedAlterView(self):return True
    def isAllowedAlterSelection(self):return True
    def isAllowedAlterDocument(self):return False
    def cleanup(self):
        global active
        if self.closed:return
        self.closed=True;dlg=self.dialog;self.dialog=None
        if active is self:active=None
        if dlg is not None:
            try:dlg.cleanup()
            finally:
                dlg._task=None;dlg.deleteLater()
    def widget_destroyed(self,*args):
        try:self.cleanup()
        except Exception:pass
    def accept(self):
        if self.closed:return True
        dlg=self.dialog
        try:
            if App.ActiveDocument is None or App.ActiveDocument.Name!=self.doc_name:raise ValueError("Return to the source document.")
            if not dlg.create():return False
            self.cleanup();return True
        except Exception as e:
            dlg.status.setText(str(e));return False
    def reject(self):self.cleanup();return True
    def source_invalidated(self):QtCore.QTimer.singleShot(0,self.close_invalid)
    def close_invalid(self):
        if self.closed:return
        if active is self:
            self.reject()
            if Gui.Control.activeDialog():Gui.Control.closeDialog()

def show(dialog):
    global active
    if not idle():
        dialog.cleanup();dialog.deleteLater();raise ValueError("Finish the active FreeCAD task first.")
    panel=TaskPanel(dialog);active=panel
    try:Gui.Control.showDialog(panel)
    except Exception:
        panel.cleanup();raise
    return panel
