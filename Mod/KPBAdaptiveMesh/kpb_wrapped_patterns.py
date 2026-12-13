"""Shared developed-surface lattice. Dimensions in mm. Polygonal circular/slot outlines."""
import math
PATTERNS=["Honeycomb","Square","Diamond","Circular","Triangular","Slotted"]
HINTS={
"Honeycomb":"Clear distance across opposite flat sides of a hexagonal opening.",
"Square":"Clear side length of a square opening.",
"Diamond":"Clear side length of a square rotated 45°, not its diagonal.",
"Circular":"Nominal hole diameter; wrapped outlines use fine polygonal approximation.",
"Triangular":"Clear side length of alternating equilateral triangular openings.",
"Slotted":"Clear slot width; total length is three times the width. Rounded ends use fine polygonal approximation."
}
def layout(pattern,L,w):
    p=L+w
    if pattern in ("Honeycomb","Circular"):return p*math.sqrt(3)/2,p,2
    if pattern=="Diamond":return p/math.sqrt(2),p*math.sqrt(2),2
    if pattern=="Triangular":
        p=L+math.sqrt(3)*w
        return p,p*math.sqrt(3)/2,1
    if pattern=="Slotted":return p,3*L+w,1
    if pattern=="Square":return p,p,1
    raise ValueError("Unknown pattern.")
def sides(r):
    # Inscribed polygon, target sagitta <= 0.04 mm with cap for CAD performance.
    n=math.ceil(math.pi/math.acos(max(-1,min(1,1-.04/r)))) if r>.04 else 12
    return min(64,max(12,4*math.ceil(n/4)))
def outlines(pattern,L,x,y,i,j,dx,dy,scale):
    if pattern=="Honeycomb":
        r=L/math.sqrt(3);y+=(i%2)*dy/2
        return [[(x+r*scale*math.cos(k*math.pi/3),y+r*math.sin(k*math.pi/3)) for k in range(6)]]
    if pattern=="Circular":
        r=L/2;y+=(i%2)*dy/2;n=sides(r)
        return [[(x+r*scale*math.cos(k*2*math.pi/n),y+r*math.sin(k*2*math.pi/n)) for k in range(n)]]
    if pattern=="Diamond":
        r=L/math.sqrt(2);y+=(i%2)*dy/2
        return [[(x+r*scale,y),(x,y+r),(x-r*scale,y),(x,y-r)]]
    if pattern=="Triangular":
        r=L/math.sqrt(3);x+=(j%2)*dx/2
        return [[(cx+r*scale*math.cos(a+k*2*math.pi/3),cy+r*math.sin(a+k*2*math.pi/3)) for k in range(3)]
                for cx,cy,a in ((x,y,math.pi/2),(x+dx/2,y+dy/3,-math.pi/2))]
    if pattern=="Slotted":
        r=L/2;n=sides(r)//2
        pts=[(x+r*scale*math.cos(k*math.pi/n),y+L+r*math.sin(k*math.pi/n)) for k in range(n+1)]
        pts += [(x+r*scale*math.cos(math.pi+k*math.pi/n),y-L+r*math.sin(math.pi+k*math.pi/n)) for k in range(n+1)]
        return [pts]
    return [[(x+a*L*scale/2,y+b*L/2) for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))]]
