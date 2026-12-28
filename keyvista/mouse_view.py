"""The diagram and the labelled controls share the same key selection commands."""
from .i18n import tr
import math
from . import bindings as B
from .gestures import SIDE, PRIMARY, WHEEL

def _arc(cx,cy,rx,ry,a,b,n=16):
    for i in range(n+1):
        t=math.radians(a+(b-a)*i/n)
        yield cx+rx*math.cos(t),cy+ry*math.sin(t)

def _outline(d):
    return [*_arc(425,239,92-d,83-d,180,360,38),
            *_arc(425,334,101-d,99-d,0,180,38)]

def _plate(sign):
    # Both caps leave a narrow channel for the wheel.
    return [(425+sign*x,y) for x,y in
            [*(_arc(0,239,86,77,-88,0,18)),(88,270),(83,276),(3,285)]]

def draw(c):
    from . import paint as P
    s=c.s
    def state(key):
        st=s.states.get(key,'empty')
        match=s.index.get(key,{}).get(s.hits_by_key.get(key))
        if match: st=match.state
        dim=not s.in_filter(key,st)
        sel=key==s.key and not s.recording and not dim
        col=P.BRAND if sel else P.ACC[st]
        fill=P.BRAND if sel else P.SHADES[st]
        fg=P.INK if sel else P.FG
        if dim: col,fill,fg=P.EDGE,P.BASE,P.SUB
        return sel,col,fill,fg
    def bind(k,x,y,w,h):
        text=B.title(k,s.preview_mask)+'   ·   '+s.hints.get(k,tr('No binding found'))
        if k not in SIDE: text+=tr('   ·   Read only')
        hot=c.hit(x,y,w,h,('key',k),text)
        if hot and k in SIDE and k!=s.key and not s.recording: c.peek=k
        return hot

    c.text(tr('Side buttons'),28,166,115,16,P.FG)
    c.text(tr('Configurable'),145,166,108,13,P.BRAND,'R')
    c.text(tr('Buttons & wheel'),578,166,153,16,P.FG)
    c.text(tr('Read only'),737,166,105,13,P.MUTED,'R')
    c.shape(_outline(-1),P.rgb('4D596D'))
    c.shape(_outline(1),P.INK)
    c.shape(_outline(5),P.rgb('2A3241'))
    c.shape(_outline(10),P.rgb('252C39'))
    # Palm seam, two primary buttons and a ribbed middle wheel.
    for sign,k,label in ((-1,PRIMARY[0],'L'),(1,PRIMARY[2],'R')):
        x=425+sign*51
        sel,col,fill,fg=state(k)
        hover=bind(k,x-33,180,66,97)
        c.shape(_plate(sign),P.EDGE if hover and not sel else fill)
        c.line(425+sign*3,286,425+sign*84,277,P.INK,3)
        c.text(label,x-17,222,34,18,fg,'C')
        c.rect(x-7,244,14,3,P.INK if sel else col,1.5)
    c.rect(404,181,42,130,P.INK,20)
    sel,col,fill,fg=state(PRIMARY[1])
    hover=bind(PRIMARY[1],406,213,38,66)
    c.rect(410,214,30,64,P.EDGE if hover and not sel else fill,13)
    for i in range(7):
        c.rect(415,227+i*6,20,2,P.INK if sel else col,1)
    for i,k in enumerate(WHEEL[:2]):
        y=199+i*94
        sign=1 if i else -1
        hover=bind(k,406,y-14,38,28)
        sel,col,_,_=state(k)
        col=P.BRAND if hover or sel else P.MUTED
        for dx in (-6,6): c.line(425+dx,y-sign*3,425,y+sign*3,col,2)
    for i in range(3):
        c.line(414+8*i,377,420+8*i,363,P.BRAND if i==1 else P.rgb('4D7E7F'),3)
    for i,k in enumerate(SIDE):
        x=330-min(i,2)*3
        y=236+i*38
        ry=190+60*i
        sel,col,fill,fg=state(k)
        hover=bind(k,28,ry,225,49)
        hover=bind(k,x-11,y-17,25,34) or hover
        guide=P.BRAND if hover or sel else P.rgb('465367')
        if hover and not sel: fill=P.EDGE
        c.line(253,ry+24,272,ry+24,guide)
        c.line(272,ry+24,305,y,guide)
        c.line(305,y,x-7,y,guide)
        c.rect(x-8,y-17,19,34,P.INK,7)
        c.rect(x-6,y-15,15,30,col,6)
        c.rect(28,ry,225,49,fill,8)
        c.rect(38,ry+8,49,33,P.INK,6)
        c.text(B.KEY_NAMES[k],38,ry+24,49,15,P.BRAND if sel else P.FG,'C')
        match=s.index.get(k,{}).get(s.hits_by_key.get(k))
        label=s.mouse_labels.get(k,tr('Unassigned'))
        if match and match.mask!=s.preview_mask: label=B.title(k,match.mask)+'  '+match.label
        c.text(label,98,ry+24,142,14,fg if sel or k in s.hints else P.SUB)

    # Dedicated rows are also usable for devices without a tilt wheel.
    for i,k in enumerate(PRIMARY+WHEEL):
        y=190+i*34
        sel,col,fill,fg=state(k)
        hover=bind(k,578,y,264,31)
        c.rect(578,y,264,31,P.EDGE if hover and not sel else fill,6)
        c.dot(594,y+15,P.INK if sel else col)
        c.text(B.title(k),606,y+15,98,13,fg)
        label=s.mouse_labels.get(k,'—')
        c.text(label,706,y+15,125,12,P.INK if sel else P.MUTED,'R')

    for i,k in enumerate(('LEFT_CTRL','LEFT_SHIFT','LEFT_ALT','OSKEY')):
        P.keycap(c,k,28+74*i,453,68,45)
    c.rect(335,450,507,52,P.PANEL,9)
    c.badge(346,464,82,tr('Test input'))
    if s.sample_label:
        c.text(s.sample_label+'   ·   '+s.sample_result,444,476,385,14,P.BRAND if s.sample else P.FG)
    else:
        c.text(tr('Press a side button to see its ID and gesture'),444,476,387,14,P.MUTED)
