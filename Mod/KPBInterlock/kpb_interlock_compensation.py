"""Local subtractive rounding of convex mating corners; no concave fillets."""
import math
import FreeCAD as A
import Part
def options(settings):
    mode=settings.get("convex_treatment","None")
    r=float(settings.get("convex_radius",.25))
    if mode not in ("None","Fillet","Chamfer") or not math.isfinite(r) or r<0:
        raise ValueError("Invalid convex corner treatment.")
    if mode!="None" and r<=0:raise ValueError("Corner size must be positive.")
    return mode,r if mode!="None" else 0.
def corner(point,u,v,axis,length,r,mode):
    """u,v point into the solid from the convex vertex; axis is extrusion."""
    a=point; b=a+u*r; c=b+v*r; d=a+v*r
    if mode=="Chamfer":
        return Part.Face(Part.makePolygon([a,b,d,a])).extrude(axis*length)
    square=Part.Face(Part.makePolygon([a,b,c,d,a])).extrude(axis*length)
    return square.cut(Part.makeCylinder(r,length,c,axis)).removeSplitter()
def unit(k,s=1):
    a=A.Vector();a[k]=s;return a
def butt_cuts(i,j,k,si,sj,rr,depth,c,r,mode):
    ib,jb,kb=rr[i],rr[j],rr[k]
    seam=jb[1] if sj<0 else jb[0]
    tip=seam+sj*(depth or (jb[1]-jb[0]))
    lo,hi=kb
    def p(x,y,z):
        q=A.Vector();q[i]=x;q[j]=y;q[k]=z;return q
    tabs=[];shoulders=[]
    for end,sg in ((lo,1),(hi,-1)):
        tabs.append(corner(p(ib[0],tip,end),unit(j,-sj),unit(k,sg),unit(i),ib[1]-ib[0],r,mode))
        # Socket-mouth shoulder faces the donor's concave root. Cut outward
        # from the socket side, not into the narrow root of the donor.
        ext=(ib[0]-c if si>0 else ib[0],ib[1]+c if si<0 else ib[1])
        shoulders.append(corner(p(ext[0],seam,end-sg*c),unit(j,sj),unit(k,-sg),unit(i),ext[1]-ext[0],r,mode))
    return tabs[0].fuse(tabs[1]),shoulders[0].fuse(shoulders[1])
def mitre_cuts(n,t,vec,L,k,d,lo,hi,c,r,mode):
    axis=t;z=unit(k);tabs=[];shoulders=[]
    for end,sg in ((lo,1),(hi,-1)):
        tabs.append(corner(vec(d,-L,end),-n,z*sg,axis,2*L,r,mode))
        shoulders.append(corner(vec(0,-L,end-sg*c),n,z*(-sg),axis,2*L,r,mode))
    return tabs[0].fuse(tabs[1]),shoulders[0].fuse(shoulders[1])
