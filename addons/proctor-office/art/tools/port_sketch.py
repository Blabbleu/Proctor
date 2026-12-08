"""One-off: derive art/src/house/office-art.js from the approved sketch.

The sketch (art/sketch/signal-house-v3.html) is the visual source of truth.
This script copies its procedural pixel-art code, applies the plugin's layout
adjustments (walkable aisles, queue capacity) and wraps everything in one IIFE so
nothing leaks into the shared ESM scope of desktop/plugin.js.
"""
import sys
import hashlib
from pathlib import Path

sketch_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'sketch/signal-house-v3.html'
sketch_bytes = sketch_path.read_bytes()
assert hashlib.sha256(sketch_bytes).hexdigest() == '17ce3cb784267dd34f6239e9d5479a914809d541f2f7e36c15fa5e05b013fa2f', 'Unexpected sketch version'
sketch = sketch_bytes.decode().split('\n')
root = Path(__file__).resolve().parents[2]

def lines(a, b):
    return '\n'.join(sketch[a - 1:b])

helpers = lines(101, 202)       # pixel helpers, sprites, characters
floors = lines(203, 248)        # floors, walls, world, put/deskSet
office = lines(249, 361)        # font, office sprites, layout, build()
screens = lines(391, 403)       # sky + animated screens
cat = lines(460, 461)

def sub(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old))
    return text.replace(old, new)

helpers = sub(helpers, "let g;", "let g,G,T=0,tod='day',anim=true;")
# Layout adjustments so every seat has a clear aisle to a doorway.
office = sub(office, "const DOORS=[[140,178],[300,344],[536,580],[812,856]];", "const DOORS=[[110,148],[300,344],[536,580],[812,856]];")
office = sub(office, "wallPut(S.chalk,104,312);", "wallPut(S.chalk,152,312);")
office = sub(office, "[392,420,448].forEach(", "[392,420,448,476,504,532].forEach(")
office = sub(office, "put(S.printer,150,168);", "put(S.printer,156,170);")
office = sub(office, "put(S.desk(44),296,202,{base:230});put(S.flatS,309,192,{base:230.4,scr:[[311,194,14,7,'code']]});",
             "put(S.desk(44),270,202,{base:230});put(S.monBack,282,203,{base:230.4});")
office = sub(office, "put(S.stool,566,158);", "")
office = sub(office, "put(S.plant(),16,500,{base:536});", "put(S.plant(),152,448,{base:484});")
office = sub(office, "put(S.plant(),198,258,{base:294});", "put(S.plant(),888,258,{base:294});")
cat = sub(cat, "pts:[[50,480],[70,534],[30,534],[60,470],[50,480]]", "pts:[[84,500],[84,540],[150,540],[150,500],[84,500]]")

tail = r"""
/* ---------- plugin renderer ---------- */
const players=[{c:7,role:'idle',bx:572,x:572,y:440,dir:'r',pp:1},{c:20,role:'idle',bx:670,x:670,y:440,dir:'l',pp:-1,long:1}];
function bake(){
  build();
  g=world.getContext('2d');
  for(const p of props.slice().sort((a,b)=>a.base-b.base)) g.drawImage(p.img,p.x-1,p.y-1);
}
let baked=false;
function draw(ctx,t,period,animate,dt){
  if(!baked){bake();baked=true}
  G=ctx;T=t;tod=period==='dawn'?'dusk':period;anim=animate;g=G;
  try {
  G.setTransform(1,0,0,1,0,0);G.imageSmoothingEnabled=false;
  G.drawImage(world,0,0);
  for(const w of wins){const[x,y,ww,hh]=w;drawSky(x,y,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y,ww/2-1,hh/2-1);drawSky(x,y+hh/2+1,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y+hh/2+1,ww/2-1,hh/2-1)}
  screens.forEach(drawScreen);
  for(const p of props){p.scr.forEach((sc,i)=>drawScreen(sc,i+p.x));for(const[x,y,ph,c,sz]of p.leds){g=G;const on=!anim||(sz?Math.sin(T*1.6+ph*6)>-.2:Math.sin(T*4+ph*20)>-.1);R(x,y,sz||2,sz||1,on?(c||'#5fe07a'):(sz?'#2a2d36':'#24352a'))}}
  // decorative break-room players and cat (not jobs)
  if(anim)stepCat(dt||0);
  const c=catState;G.drawImage(S.cat[c.nap>0||!anim?2:(((T*8)|0)%2)],Math.round(c.x)-8,Math.round(c.y)-10);
  for(const p of players){if(anim)p.x=p.bx+Math.sin(T*2.6+(p.pp>0?0:Math.PI))*2;const img=charSprite(p,p.dir,0,false,false),x=Math.round(p.x-8),y=Math.round(p.y-img.h);g=G;R(p.x-6,p.y-1,13,3,'rgba(0,0,0,.25)');G.drawImage(img,x-1,y-1);R(p.x+(p.pp>0?6:-9),y+13,4,4,'#c04040');R(p.x+(p.pp>0?7:-8),y+17,2,3,'#7a5236')}
  {const u=anim?(T*1.3)%2:.5,f=u<1?u:2-u,bx=592+f*60,arc=Math.sin(Math.PI*(u%1));g=G;R(bx,424,3,2,'rgba(0,0,0,.3)');R(bx,419-arc*12,2,2,'#ffffff')}
  if(tod!=='day'){
    G.fillStyle=tod==='night'?'rgba(10,16,44,.58)':'rgba(140,70,40,.18)';G.fillRect(0,0,WW,WH);
    G.globalCompositeOperation='lighter';const k=tod==='night'?1:.45;
    const glow=(x,y,r,col)=>{const gr=G.createRadialGradient(x,y,0,x,y,r);gr.addColorStop(0,col);gr.addColorStop(1,'rgba(0,0,0,0)');G.fillStyle=gr;G.fillRect(x-r,y-r,2*r,2*r)};
    for(const p of props)for(const s of p.scr)glow(s[0]+s[2]/2,s[1]+s[3]/2,Math.max(22,s[2]*1.8),`rgba(110,200,215,${.38*k})`);
    for(const s of screens)glow(s[0]+s[2]/2,s[1]+s[3],50,`rgba(90,190,160,${.15*k})`);
    for(const[x,y]of lamps)glow(x,y,34,`rgba(255,196,110,${.5*k})`);
    G.globalCompositeOperation='source-over';
  }
  } finally { G=null; g=null; }
}
return {W:WW,H:WH,draw};
"""

body = '\n'.join([helpers, floors, office, screens, cat, tail])
out = ('// Generated from the approved Signal House sketch by art/tools/port_sketch.py.\n'
       '// Procedural pixel art: the static building is baked once, then screens, LEDs,\n'
       '// sky, decorative ambient figures and lighting are drawn per frame.\n'
       '// Ambient figures and the cat are decoration, not jobs.\n'
       'const OFFICE_ART = (() => {\n' + body + '\n})();\n')
(root / 'art/src/house/office-art.js').write_text(out)
print('wrote', len(out), 'bytes')
