// Render approval evidence as inert React nodes. No HTML renderer, image loads,
// deep links or executable markup; expose link destinations instead of hiding them.
function briefNode(t,i){
 const kids=(ts=t.tokens)=>ts?.map(briefNode)??t.text??'', p={key:i};
 switch(t.type){
 case 'space':return null;
 case 'text':case 'escape':return t.tokens?h('span',p,kids()):t.text;
 case 'paragraph':return h('p',p,kids());
 case 'heading':return h('h'+Math.min(6,t.depth+3),p,kids());
 case 'strong':case 'em':case 'del':case 'blockquote':return h(t.type,p,kids());
 case 'br':case 'hr':return h(t.type,p);
 case 'codespan':return h('code',p,t.text);
 case 'code':return h('pre',p,h('code',null,t.text));
 case 'list':return h(t.ordered?'ol':'ul',{...p,start:t.ordered?t.start:undefined},t.items.map(briefNode));
 case 'list_item':return h('li',p,t.task?(t.checked?'☑ ':'☐ '):null,kids());
 case 'table':{const row=(cells,tag,n)=>h('tr',{key:n},cells.map((cell,k)=>h(tag,{key:k},kids(cell.tokens))));return h('div',{...p,className:'pb-table'},h('table',null,h('thead',null,row(t.header,'th',0)),h('tbody',null,t.rows.map((r,k)=>row(r,'td',k)))));}
 case 'link':case 'image':return h('span',p,t.type==='link'?kids():t.text,' (',t.href,')');
 default:return t.raw??t.text??'';
 }
}
function briefMarkdown(text){try{return pcMarkdown.lexer(text,{gfm:true}).map(briefNode);}catch{return h('p',{style:{whiteSpace:'pre-wrap'}},text);}}
function briefFields(card){
 const lines=String(card.body??'').replace(/\r\n?/g,'\n').split('\n');
 if(lines[0]===`## ${card.aid} — ${card.title}`)lines.shift();
 const fields=[{name:'',lines:[]}];let fence=null;
 for(const line of lines){const delim=/^\s{0,3}(`{3,}|~{3,})/.exec(line)?.[1];
  if(delim){if(!fence)fence=delim;else if(delim[0]===fence[0]&&delim.length>=fence.length&&line.trim()===delim)fence=null;}
  const m=!fence&&/^- \*\*(What|Why|Risk|Asked):\*\*[ \t]*(.*)$/.exec(line);
  if(m)fields.push({name:m[1],lines:[m[2]]});else fields.at(-1).lines.push(line);
 }
 return fields.filter(f=>f.name||f.lines.join('\n').trim());
}
function ApprovalBrief({card,children}){
 const names={What:'Requested decision',Why:'Evidence',Risk:'Risk',Asked:'Requested at'};
 const status=card.state==='open'?'Needs approval':card.state==='consumed'?(card.action==='approve'?'Approved':card.action==='deny'?'Denied':'Outcome unverified'):label(card.state);
 const candidates=candidateRows(card.cands);
 return h('article',{className:'pb-sheet'},
  h('header',{className:'pb-header'},h('div',{className:'pb-byline'},h('span',null,card.project),h('span',{className:'pb-id'},card.aid),h('span',{className:'pb-status'},status)),h('h3',null,card.title)),
  h('div',{className:'pb-body'},briefFields(card).map((f,i)=>h('section',{key:i,className:'pb-field','data-field':f.name},f.name&&h('h4',null,names[f.name]),h('div',{className:'pb-prose'},briefMarkdown(f.lines.join('\n')))))),
  candidates.length>0&&h('section',{className:'pb-candidates'},h('h4',null,'Candidate scope'),candidates.map(([j,sha])=>h('div',{key:j},h('code',null,j),h('code',null,sha||'No candidate recorded')))),
  h('details',{className:'pb-source'},h('summary',null,'View original Markdown'),h('pre',null,card.body)),
  children&&h('div',{className:'pb-footer'},children));
}
