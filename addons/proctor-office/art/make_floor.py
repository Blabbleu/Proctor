"""Draw the original Signal House tileset at native pixel resolution (Pillow, build only)."""
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
rng = Random(431)
im = Image.new('RGBA',(384,222)); d = ImageDraw.Draw(im)
K='#222832'; EDGE='#353847'; LIGHT='#f6d29b'; TEAL='#79cbc1'; PINK='#dc8a88'
wood=['#a97651','#bb855b','#b28056','#aa7954','#b78660']; books=['#bd6666','#5d9c99','#c9a16b','#8389a4','#8f667f','#9fa57c']
def box(x,y,w,h,c):
    if w>0 and h>0:d.rectangle((x,y,x+w-1,y+h-1),fill=c)
def line(x,y,X,Y,c,w=1):d.line((x,y,X,Y),fill=c,width=w)
def oval(x,y,w,h,c):d.ellipse((x,y,x+w-1,y+h-1),fill=c)
def poly(p,c):d.polygon(p,fill=c)
def speck(x,y,w,h,count,colors):
    for _ in range(count):box(rng.randrange(x,x+w),rng.randrange(y,y+h),rng.choice([1,1,2]),1,rng.choice(colors))
def frame(x,y,w,h,c,fill):box(x,y,w,h,c);box(x+1,y+1,w-2,h-2,fill)
def rim(x,y,w,h,c,hi,lo):box(x,y,w,h,K);box(x+1,y+1,w-2,h-3,c);box(x+1,y+1,w-2,1,hi);box(x+1,y+h-3,w-2,2,lo)
def plant(x,y,size=1):
    # terracotta planter, irregular overlapping leaves in three depths
    oval(x-7,y-1,16,4,'#44424a');poly([(x-5,y-6),(x+5,y-6),(x+3,y),(x-3,y)],'#825847');box(x-5,y-7,11,3,'#c18a60');box(x-4,y-7,8,1,'#e6bc87');line(x,y-7,x,y-16,'#4f7151')
    for dx,dy in [(-6,-14),(4,-17),(-1,-20),(6,-12),(-4,-10),(0,-13)]:
        a=x+dx;b=y+dy;poly([(x,y-8),(a-2,b+2),(a-2,b-2),(a+1,b-1),(a+3,b+2)],'#446854');line(a-1,b-1,a+1,b+1,'#80ae78');box(a-2,b-2,2,1,'#b1c387')
def planks(x,y,w,h):
    box(x,y,w,h,'#94694e');
    for j,Y in enumerate(range(y,y+h,6)):
        for X in range(x-30+(j%2)*16,x+w,33):
            a=max(x,X);b=min(x+w,X+32); box(a,Y,b-a,min(5,y+h-Y),rng.choice(wood));
            if b-a>8:box(a+3,Y+2,min(b-a-5,rng.randrange(3,12)),1,'#bc8b64')
def tiles(x,y,w,h,colors):
    box(x,y,w,h,colors[0]);
    for j,Y in enumerate(range(y,y+h,9)):
        for i,X in enumerate(range(x,x+w,13)):
            box(X+1,Y+1,min(12,x+w-X-1),min(8,y+h-Y-1),colors[1+(i+j)%2]);box(X+1,Y+1,2,1,colors[3])
def rug(x,y,w,h,c,edge,stitch):
    box(x+1,y+2,w,h,'#514852');frame(x,y,w,h,edge,c);d.rectangle((x+2,y+2,x+w-3,y+h-3),outline=stitch)
    for X in range(x+4,x+w-4,5):box(X,y+3,2,1,edge);box(X+2,y+h-4,1,1,edge)
def shelf(x,y,w):
    frame(x,y,w,14,'#40343c','#634a41');box(x+1,y+1,w-2,1,'#bc9368');
    for Y in [y+3,y+9]:
        for X in range(x+3,x+w-4,3):
            ht=rng.randint(3,5);box(X,Y+4-ht,2,ht,rng.choice(books));box(X,Y+4-ht,1,1,'#e8c998')
        box(x+1,Y+4,w-2,1,'#b58a5e')
def window(x,y,w,h):
    frame(x,y,w,h,K,'#555c77');box(x+2,y+2,w-4,h-4,'#83849d');box(x+2,y+h//2,w-4,h//2-2,'#da9d91');oval(x+w-15,y+4,7,7,'#f6c591');
    for X in range(x+2,x+w-4,4):
        H=rng.randint(2,6);box(X,y+h-2-H,3,H,'#575e79');box(X+1,y+h-2-H+1,1,1,'#dfbd92')
    for X in range(x+10,x+w-4,12):box(X,y+1,2,h-3,'#414858')
    box(x-1,y+h-1,w+2,2,'#a39a95')
def sofa(x,y,w,col='#a75861'):
    oval(x,y+10,w+2,6,'#5c4547');rim(x,y,w,14,col,'#dc9290','#673e49');box(x+3,y+5,w-6,5,'#bf7477');box(x+4,y+5,w-8,1,'#e2a198');box(x+w//2,y+5,1,5,'#9d5864');box(x,y+4,3,8,'#8f505b');box(x+w-3,y+4,3,8,'#8f505b');box(x+3,y+13,2,2,K);box(x+w-5,y+13,2,2,K)
def mug(x,y):box(x,y,3,3,'#efe4c6');box(x+3,y,1,2,'#e0ccab');box(x,y,2,1,'#704850')
def monitor(x,y,k):
    box(x+5,y+9,3,3,'#515663');box(x+3,y+12,8,1,'#4e4e5a');rim(x,y,15,10,'#ccd1c0','#e5dbc2','#727c7b');frame(x+2,y+1,11,6,'#514e57','#2d4754');
    if k==0:
        for a,b,w in [(3,2,5),(4,4,6),(3,5,3)]:box(x+a,y+b,w,1,TEAL)
    elif k==1:box(x+3,y+2,3,4,'#e6c693');box(x+7,y+2,4,1,'#bfaabd');box(x+7,y+4,3,1,'#bfaabd')
    elif k==2:line(x+3,y+4,x+5,y+4,TEAL);line(x+5,y+4,x+7,y+2,TEAL);line(x+7,y+2,x+9,y+5,TEAL);line(x+9,y+5,x+11,y+3,TEAL)
    else:box(x+3,y+2,8,1,'#e2a96e');box(x+3,y+4,5,1,'#a9c3a5')
    box(x+12,y+8,1,1,TEAL)
def desk(cx,cy,k):
    x=cx-19;y=cy-13
    box(x+2,y+8,38,16,'#675c57' if k<2 else '#4f5b65');box(x+2,y+12,3,11,'#51434a');box(x+33,y+12,3,11,'#51434a');rim(x,y+4,39,14,['#c69768','#be946e','#9baaaa','#a98e77'][k],'#e0bd90' if k!=2 else '#c6cfbd','#866955' if k!=2 else '#697e80');monitor(cx-9,y,k);box(cx-6,cy+1,12,3,'#e0cfaa');box(cx-5,cy+2,9,1,'#938c85');box(cx+8,cy+1,2,3,'#ebe0bd');
    if k in (0,3):mug(x+3,y+8)
    else:box(x+3,y+8,5,4,'#dac99e');line(x+3,y+9,x+6,y+9,'#998b80')
    oval(cx-7,cy+10,17,6,'#514d57');box(cx-1,cy+11,3,4,K);box(cx-5,cy+14,11,1,K);rim(cx-6,cy+6,14,7,'#637c7c','#98a49a','#435361')
def rack(x,y):
    rim(x,y,13,22,'#49586a','#a4aaa9','#323d4c');
    for Y in range(y+3,y+17,4):box(x+2,Y,9,3,'#293742');box(x+3,Y+1,4,1,'#647688');box(x+9,Y+1,1,1,rng.choice([TEAL,LIGHT,PINK]))
def lamp(x,y):box(x-2,y,4,2,'#a78360');box(x-1,y+2,2,3,'#725e51');box(x-4,y+5,8,2,'#e8c18c');box(x-3,y+7,6,1,'#ffe3a2')
def wall(x,y,w):
    frame(x,y,w,24,K,'#59616a');box(x+1,y+1,w-2,2,'#8d8c8c');box(x+1,y+4,w-2,13,'#606974');
    for X in range(x+2,x+w-2,12):box(X,y+5,1,11,'#66717b');
    box(x+1,y+18,w-2,3,'#806d66');box(x+1,y+21,w-2,2,'#514851')
# The podium & continuous base; central gallery passes both cross corridors.
box(6,7,374,213,'#242a34');box(3,3,376,214,'#333947');box(5,5,372,209,'#707577');box(7,7,368,205,'#494950');planks(8,7,366,204)
for x,y,num in [(8,7,0),(235,7,1),(8,114,2),(235,114,3)]:
    if num==1:tiles(x,y,139,91,['#7d846e','#90947d','#969882','#abb293'])
    if num==2:tiles(x,y,139,96,['#667f85','#849999','#899d9b','#a3b2a8'])
    if num==3:planks(x,y,139,96)
    wall(x,y,139)
    if num==0:shelf(x+5,y+4,36);window(x+53,y+3,42,14);frame(x+106,y+5,23,11,'#574d4a','#a68764');box(x+110,y+7,6,6,'#dac4a1');box(x+118,y+8,5,4,'#ba7777')
    if num==1:shelf(x+4,y+3,49);shelf(x+80,y+3,54);frame(x+59,y+4,15,12,'#c2a577','#675d72');poly([(x+61,y+13),(x+65,y+7),(x+68,y+11),(x+71,y+8),(x+72,y+13)],'#ad9d87')
    if num==2:rack(x+5,y+2);rack(x+19,y+2);window(x+51,y+3,39,14);frame(x+101,y+4,30,12,K,'#3d5360');line(x+104,y+12,x+111,y+7,TEAL);line(x+111,y+7,x+116,y+11,TEAL);line(x+116,y+11,x+126,y+6,TEAL)
    if num==3:frame(x+6,y+3,43,15,'#4c4445','#b39b7a');
    if num==3:
        for X,Y in [(10,6),(21,8),(30,5),(39,9)]:box(x+X,y+Y,5,5,'#e4cba5');box(x+X+1,y+Y,1,1,PINK)
        window(x+72,y+3,38,13);oval(x+119,y+4,10,10,K);oval(x+120,y+5,8,8,'#ead7ac');line(x+124,y+7,x+124,y+9,'#5f6269');line(x+124,y+9,x+126,y+9,'#5f6269')
    # Distinct woven floors and trim. Workstations placed symmetrically enough to read in miniature.
    rug(x+18,y+39,103,38,['#8c6655','#77758a','#6a8388','#987c62'][num],['#b39672','#a89ab0','#9eb0a5','#c5a17b'][num],['#aa886a','#938698','#829e9a','#b59372'][num]);
    for cx in [x+40,x+98]:desk(cx,y+50,num)
    plant(x+8,y+85);lamp(x+135,y+3)
# Walls have real walk-through gaps into the central gallery.
for X in (147,231):
    for y,ht in [(7,44),(78,24),(114,44),(186,25)]:rim(X,y,5,ht,'#717579','#b4aaa0','#4a474c')
for x in [8,235]:
    box(x,100,139,4,'#4b454c');box(x,100,139,1,'#a7917e');box(x,105,139,2,'#b38c69');
# Atrium picture window, hanging vines, library lamp and lounge furniture.
wall(152,7,79);window(157,8,69,15);plant(158,45);plant(226,45);
rug(161,52,62,39,'#9d6365','#d0a17e','#c38f78');sofa(175,42,34);rim(180,66,25,10,'#be946a','#edc697','#8c6d59');box(186,67,6,4,'#69918d');box(187,67,4,1,'#b4cbb2');mug(198,68)
for X in [161,212]:rim(X,61,10,15,'#a45e69','#dd9990','#764e59');box(X+2,66,6,6,'#c57c7c')
# Gallery runner with diamond weave and threshold arrows.
rug(177,99,30,96,'#476d70','#bbac87','#7f9a87');
for Y in range(106,192,11):
    for z in range(3):box(191-z,Y+z,2*z+1,1,'#91a792');box(191-z,Y+5-z,2*z+1,1,'#91a792')
# Coffee bar, espresso machine and standing light by the hall.
rim(156,138,15,26,'#ae805f','#d2ab78','#7d5f52');rim(157,137,12,11,'#b6bfac','#e1d8ba','#687c76');box(160,140,7,5,K);mug(161,143);mug(160,155);shelf(211,142,17);plant(218,185)
# Drawers, equipment and sample stands at the ends of the rooms.
for X,Y in [(16,90),(327,87),(27,199),(324,200)]:
    rim(X,Y-8,29,11,'#987958','#d0aa78','#765b50');box(X+2,Y-4,25,1,'#725d52');box(X+12,Y-6,5,1,LIGHT);box(X+12,Y-2,5,1,LIGHT)
for X in [58,64,70]:box(X,194,4,8,'#778d91');box(X+1,192,2,4,'#c6d8c5');box(X+1,198,2,3,rng.choice([TEAL,PINK,LIGHT]));
shelf(343,79,21);rug(170,202,43,7,'#847465','#ab9271','#9b886c');
# Small architectural details: front fascia, threshold, wall bolts.
box(6,211,372,4,'#58616b');box(6,211,372,1,'#a39b8c');box(6,215,372,2,'#393e46');box(177,211,30,3,'#ad9477');box(174,214,36,3,'#84786e');box(171,217,42,2,'#66636a')
for X in [9,143,237,372]:box(X,213,2,1,'#939799')
# Built-ins give each department a different silhouette, not just a different floor.
# The maker bench: pegboard, hanging tools, a spool and brass task light.
frame(12,33,23,12,'#68524b','#b79570');
for X in range(14,34,3):
    for Y in range(35,43,3):box(X,Y,1,1,'#826d58')
for X,Y in [(16,35),(21,37),(27,35)]:box(X,Y,2,5,'#657277');box(X,Y,3,2,'#d5c8a3');box(X,Y+4,2,2,'#9d6255')
rim(114,78,22,7,'#af8967','#e4c395','#806453');box(117,74,6,4,TEAL);box(116,73,8,1,'#ada594');box(116,78,8,1,K);line(130,77,133,68,'#685547');poly([(130,67),(134,67),(137,70),(128,70)],'#e3b875');box(129,70,7,1,'#ffdb96')
# A globe and open field notes in the archive.
oval(240,34,11,3,'#59665c');box(244,31,3,4,'#917251');oval(239,22,12,11,'#475f68');oval(240,22,9,9,'#78a8ad');poly([(241,23),(245,23),(246,25),(244,26),(243,29),(241,27)],'#b4b981');line(248,22,251,30,'#c5ab79');line(251,30,247,33,'#c5ab79');
rim(253,81,24,8,'#aa805d','#d7b98a','#80624f');box(256,79,8,4,'#ebe1bb');box(264,79,7,4,'#d9c9a6');box(263,80,1,4,'#9b8b79');line(257,81,261,81,'#b0a18b');box(273,77,2,6,'#92744f');oval(269,74,9,4,'#527d64');box(270,77,7,1,'#b6bb86')
# Oscilloscope on a wheeled instrument trolley. Twin rack banks above it.
rim(116,187,18,11,'#687f82','#bac1ab','#526163');box(118,191,9,5,'#2c4753');line(119,194,122,192,TEAL);line(122,192,124,194,TEAL);box(130,191,2,2,'#d8a66f');box(117,198,3,2,K);box(130,198,3,2,K)
# Dispatch desk mail pigeonholes, packed boxes, labels and strapping.
for X,Y,w in [(241,201,13),(255,202,12),(244,194,10)]:rim(X,Y-6,w,8,'#b08a5c','#d4ac7c','#916b4f');box(X+w//2,Y-5,2,6,'#d8bb89');box(X+2,Y-2,3,2,'#e5d3ab')
# The office cat sleeps in the gallery, not counted as an agent.
oval(214,113,11,4,'#856c5e');oval(215,109,8,5,'#cc9b69');box(214,108,4,4,'#deaf78');box(214,106,1,3,'#d4a375');box(217,107,1,2,'#bd8c65');line(220,112,223,111,'#976849');box(215,110,2,1,'#6b5452')
im.save(HERE/'signal-house.png', optimize=True)
