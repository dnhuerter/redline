'use strict';
const $=i=>document.getElementById(i),M='Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
const p2=n=>String(n).padStart(2,'0'),plural=(n,w)=>n+' '+w+(n==1?'':'s'),esc=s=>String(s).replace(/[&<>"']/g,c=>`&#${c.charCodeAt()};`);
const nice=d=>`${+d.slice(8)} ${M[d.slice(5,7)-1]}`,clock=(s,fine)=>[s/3600|0,(s/60|0)%60,s%60|0].map(p2).join(':')+(fine?'.'+(s%1*10|0):'');
const mins=s=>s<1?'<1 sec':Math.round(s)<60?Math.round(s)+' sec':`${Math.round(s)/60|0}:${p2(Math.round(s)%60)} min`;
const smooth=()=>matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth';
const RATE=100,BLINK=.25;// levels a second; differences shorter than this are not worth showing
let sayTimer;function say(text){$('say').textContent=text;$('say').hidden=false;clearTimeout(sayTimer);sayTimer=setTimeout(()=>$('say').hidden=true,6000)}
async function api(path,data){const r=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'X-Redline':'1','Content-Type':'application/json'},body:JSON.stringify(data)});const out=await r.json();if(!r.ok)throw Error(out.error||'Something went wrong.');return out}
// Every action ends here if it fails, so nothing goes wrong in silence.
const attempt=f=>async(...x)=>{try{return await f(...x)}catch(e){say(e instanceof TypeError?'redline does not answer. Is it still running?':e.message)}};

let episodes=[],episode=null,all=[],versions=[],notes=[],TODAY='';// all: also those still being prepared
let cur=null,base=null,time=0,zoom=null,chosen=-1,day='',sel=null,client=false,ui={id:-1,mode:'',text:''};
let heard=null,spot=null;// an older version that is heard in place of the shown one; where the player stood last
let follow=true,lag,pull=1,playing=false,frame=0,scrubbing=false,armed=false,uploading='';

// ---- where a moment of one version is in another one
const has=(v,s)=>v.segs.some(([a,b])=>s>=a&&s<b);
const position=(v,s)=>{let t=0;for(const [a,b] of v.segs){if(s>=a&&s<b)return t+s-a;t+=b-a}return null};
function source(v,t){for(const [a,b] of v.segs){if(t<b-a)return a+t;t-=b-a}return v.segs.length?v.segs.at(-1)[1]-.01:0}
// Second in this version for a second in the material. What was cut lands on the edit: right after what came before it
// in the version that still had it.
function place(v,s){const there=position(v,s);if(there!==null)return there;
 const from=versions.filter(w=>has(w,s)).sort((a,b)=>Math.abs(a.n-v.n)-Math.abs(b.n-v.n))[0];if(!from)return 0;
 const at=position(from,s),before=[],after=[];let t=0;
 for(const [a,b] of from.segs){for(const [c,d] of v.segs){const lo=Math.max(a,c),hi=Math.min(b,d);if(hi-lo>.01){const x=t+lo-a,y=t+hi-a;if(y<=at+.01)before.push([y,hi]);else if(x>=at-.01)after.push([x,lo])}}t+=b-a}
 if(before.length)return position(v,before.sort((a,b)=>b[0]-a[0])[0][1]-.005)+.005;
 if(after.length)return position(v,after.sort((a,b)=>a[0]-b[0])[0][1]+.001);
 return Math.min(at,v.length)}// nothing in common: the same time is the best guess
const span=(n,v=cur)=>{if(n.version==v.id)return[n.start,n.end??n.start];const a=place(v,n.at);return[a,n.until===null?a:Math.max(a,place(v,n.until))]};
const stretch=([a,b])=>b-a<.5?clock(a):`${clock(a)} – ${clock(b).slice(b<3600?3:0)}`;
function subtract(x,y){let out=x.segs.map(s=>[...s]);for(const [a,b] of y.segs)out=out.flatMap(([c,d])=>b<=c||a>=d?[[c,d]]:[[c,a],[b,d]].filter(([e,f])=>f>e));return out.filter(([a,b])=>b-a>BLINK)}
const total=l=>l.reduce((t,[a,b])=>t+b-a,0),common=(x,y)=>x.segs.some(([a,b])=>y.segs.some(([c,d])=>Math.min(b,d)-Math.max(a,c)>1));
// Only what comparing the audio can tell, never a reason for a cut.
const changes=(v,old)=>!common(v,old)?'No shared audio found':[[subtract(old,v),'cut'],[subtract(v,old),'new']].filter(x=>x[0].length).map(([l,w])=>mins(total(l))+' '+w).join(', ')||'Same length, no cuts';

// The two tracks below each other have an axis of their own, on which every second of both versions has its place: whatever
// can be heard can be seen. It is a row of pieces. Shared ones run in both. In the others each version shows what it has,
// next to each other if a passage was replaced, and the shorter one has a gap. t is a second of the shown version, a one of
// the older version, u one on the axis.
const axes=new WeakMap();
function axis(v,old){let known=axes.get(v);if(!known)axes.set(v,known=new Map());if(known.has(old))return known.get(old);
 const runs=[],pieces=[];let t=0,a=0,u=0;for(const [c,d] of v.segs){let x=0;for(const [e,f] of old.segs){const lo=Math.max(c,e),hi=Math.min(d,f);if(hi-lo>.001)runs.push([t+lo-c,x+lo-e,hi-lo]);x+=f-e}t+=d-c}
 const add=(t1,a1,same)=>{const size=Math.max(t1-t,a1-a);if(size>.0005){pieces.push({u0:u,u1:u+size,t0:t,t1,a0:a,a1,same});u+=size}t=t1;a=a1};t=0;
 if(common(v,old))for(const [t0,a0,size] of runs.sort((x,y)=>x[0]-y[0]))if(a0>=a-.001){add(t0,a0);add(t0+size,a0+size,true)}
 add(v.length,old.length);const out={pieces,length:u};known.set(old,out);return out}
const along=(x,p,from,to)=>p[to]-p[from]>.0005&&x>=p[from]&&x<p[to];
const axisOf=(x,from,to)=>{const {pieces,length}=axis(cur,base),p=pieces.find(p=>along(x,p,from,to));return p?p.u0+x-p[from]:length};
const ofShown=t=>axisOf(t,'t0','t1'),ofOlder=a=>axisOf(a,'a0','a1');
const pieceAt=u=>{const {pieces}=axis(cur,base);return pieces.find(p=>u<p.u1)||pieces.at(-1)};
// null where that version has a gap
const shownAt=u=>{const p=pieceAt(u),t=p.t0+u-p.u0;return t<p.t1?t:null},olderAt=u=>{const p=pieceAt(u),a=p.a0+u-p.u0;return a<p.a1?a:null};
const nearest=u=>{const p=pieceAt(u);return Math.min(p.t0+u-p.u0,p.t1)};
// The part of the axis that belongs to what the waveform above shows, with all that was cut there.
function tracksWindow(){const {pieces,length}=axis(cur,base);if(!zoom)return[0,length];const [a,b]=zoom,p=pieces.find(p=>p.t1>=a),q=pieces.findLast(p=>p.t0<=b);
 return[p.u0+Math.max(0,a-p.t0),q.t1<=b?q.u1:q.u0+b-q.t0]}
const now=()=>spot?.time===time&&spot.u!==undefined?spot.u:ofShown(time);

// ---- loudness
const levels=new Map(),laid=new Map(),NONE=new Float32Array(100);
function loudness(v){const known=levels.get(v.id);if(known)return known;levels.set(v.id,NONE);
 fetch(`/api/versions/${v.id}/levels.bin`).then(r=>{if(!r.ok)throw 0;return r.arrayBuffer()}).then(b=>{levels.set(v.id,Float32Array.from(new Uint16Array(b),x=>x/32768));laid.clear();if(cur)drawWave()}).catch(()=>{levels.delete(v.id);say('The waveform could not be loaded.')});return NONE}
// The loudness of both versions, laid out along their axis.
function bothLoud(){const key=cur.id+'/'+base.id;if(laid.has(key))return laid.get(key);const one=loudness(cur),two=loudness(base);if(one===NONE||two===NONE)return[NONE,NONE];
 const {pieces,length}=axis(cur,base),out=[one,two].map(()=>new Float32Array(Math.ceil(length*RATE)+2));
 for(const p of pieces)[[one,p.t0,p.t1],[two,p.a0,p.a1]].forEach(([l,x,y],i)=>{if(y>x)out[i].set(l.subarray(Math.round(x*RATE),Math.round(y*RATE)).subarray(0,out[i].length-Math.round(p.u0*RATE)),Math.round(p.u0*RATE))});
 laid.set(key,out);return out}

// ---- what is shown
const last=()=>versions.at(-1),visible=()=>client?notes.filter(n=>n.who=='Client'):notes,name=who=>client?{Client:'You',You:'Editor'}[who]||who:who;
const win=()=>zoom||[0,cur.length],isDone=n=>n.fixed>0,share=t=>{const [a,b]=win();return(t-a)/(b-a)*100};
const groups=()=>[['Carried over from earlier versions',visible().filter(n=>n.v<cur.n&&(!n.fixed||n.fixed>cur.n))],['On this version',visible().filter(n=>n.v==cur.n&&n.fixed!=cur.n)],[`Resolved in version ${cur.n}`,visible().filter(n=>n.fixed==cur.n)]].map(([t,l])=>[t,l.sort((a,b)=>span(a)[0]-span(b)[0])]);
const here=()=>groups().flatMap(x=>x[1]),openNow=()=>visible().filter(n=>!isDone(n)&&n.v<=cur.n),noteOf=id=>notes.find(n=>n.id==id);
function drawVersions(){$('vcount').textContent=versions.length?plural(versions.length,'version'):'';const y=$('versions').scrollTop;
 $('versions').innerHTML=`<button id="new">${uploading?esc(uploading):`+ Add version ${all.length+1}`}</button>`+[...all].reverse().map(v=>{
 if(v.state!='ready')return`<div class="ver busy"><b>Version ${v.n}</b><span></span><span class="soft">${nice(v.date)}</span><p class="${v.state=='failed'?'accent':'soft'}">${v.state=='failed'?esc(v.error):v.n>1?'Listening for what changed…':'Getting the audio ready…'}</p></div>`+(v.state=='failed'&&v==all.at(-1)?removal(v):'');
 const l=visible().filter(n=>n.v==v.n),o=l.filter(n=>!isDone(n)).length;
 return`<button class="ver" data-v="${v.n}" aria-pressed="${v==cur}"><b>Version ${v.n}</b><span class="soft">${v==last()?'Latest':''}</span><span class="soft">${nice(v.date)}</span><p>${v.what}</p><p class="soft">${v.kind?esc(v.kind)+' · ':''}${clock(v.length)}</p><span class="dots">${l.slice(0,24).map(n=>`<i class="${isDone(n)?'':'open'}"></i>`).join('')}<span>${l.length?o?`${o} of ${plural(l.length,'note')} open`:`${plural(l.length,'note')}, all resolved`:'No notes yet'}</span></span></button>`+(v==cur&&v==all.at(-1)?removal(v):'')}).join('');$('versions').scrollTop=y}
const removal=v=>{const n=notes.filter(x=>x.version==v.id).length;return`<button class="remove">${armed?`Really remove version ${v.n}${n?` and its ${plural(n,'note')}`:''}?`:'Remove this version'}</button>`};
function drawStory(){const o=openNow(),old=o.filter(n=>n.v<cur.n).length,e=episode,latest=cur==last();
 $('title').textContent=e.title;document.title=`${e.title} · redline`;$('project').textContent=e.project;$('backhome').hidden=!client;
 $('where').textContent=client?'What your client will see':[e.code,e.release&&`Release ${nice(e.release)} ${e.release.slice(0,4)}`,'Internal view'].filter(Boolean).join(' · ');
 if(client)return $('story').innerHTML=`<p>${latest?`Version ${cur.n} is ready for you to hear.`:`You are listening to version ${cur.n}, an older one.`}</p><p class="soft">Click to listen, drag over a passage to comment on it.${latest&&e.due?` Please send your last notes by ${nice(e.due)}.`:''}</p>`;
 $('story').innerHTML=`<p>${o.length?plural(o.length,'note')+(latest?' to go before the release.':` up to here still open today.`):visible().length?'Every note is resolved.':'No notes yet.'}</p><p class="soft">${old&&latest?`${old} of them ${old==1?'comes':'come'} from earlier versions. `:''}${latest?e.due?`Final notes are due on ${nice(e.due)}.`:'':'You are looking at an older version.'}</p>`}
function tile(n){const done=isDone(n),open=ui.id==n.id&&ui.mode;
 return`<div class="note ${done?'done':''} ${n.id==chosen?'on':''}" data-n="${n.id}"><button class="body"><span class="by"><span>${esc(name(n.who))}</span><time>${stretch(span(n))}</time>${n.v!=cur.n?`<span class="from">from version ${n.v}</span>`:''}</span><span class="text">${esc(n.text)}</span></button>`
 +n.replies.map(([who,text])=>`<div class="said"><small>${esc(name(who))}</small>${esc(text)}</div>`).join('')
 +(open=='reply'?`<form class="write"><textarea aria-label="Reply" placeholder="${n.who=='Client'?'Reply, for the client to read':'Reply, stays in the team'}">${esc(ui.text)}</textarea><button>Send</button></form>`:'')
 +`<div class="acts">${done||client?'':`<button data-mode="reply" aria-expanded="${open=='reply'}">Reply</button>`}${client?`<span class="state ${done?'':'accent'}">${done?`Resolved in version ${n.fixed}`:'Open'}</span>`:`<button class="resolve" ${done?'title="Open again"':''}><i></i>${done?n.fixed==cur.n?'Resolved':`Resolved in version ${n.fixed}`:'Resolve'}</button>`}</div></div>`}
function drawNotes(){const o=openNow().length,y=$('notes').scrollTop;$('ncount').innerHTML=o?`<span class="accent">${o} open</span>`:visible().length?'All resolved':'';
 $('notes').innerHTML=groups().filter(x=>x[1].length).map(([t,l])=>`<h4>${t}</h4>`+l.map(tile).join('')).join('')||'<p class="soft">No notes on this version yet.</p>';$('notes').scrollTop=y;
 $('people').innerHTML=[...new Set(['You','Client','Producer','Host',...notes.map(n=>n.who)])].map(w=>`<option value="${esc(w)}">`).join('')}

// ---- waveform. When zoomed in, one window more on each side is drawn, so that moving only has to push the picture.
let drawn=null,redraw=0;
// The dots stay the same elements when everything is drawn again. WebKit ends a pinch when the element below the fingers is
// replaced. For the same reason the pointer never meets the rest of a strip (see .strip in the styles).
function drawPins(list){const box=$('main').querySelector('.pins'),old=new Map([...box.children].map(b=>[+b.dataset.n,b]));
 for(const [n,t,e] of list){let b=old.get(n.id);old.delete(n.id);if(!b){b=document.createElement('button');b.dataset.n=n.id;box.append(b)}
  b.className=`pin ${isDone(n)?'done':''} ${n.id==chosen?'on':''}`;b.style.left=share(t)+'%';b.title=name(n.who)+': '+n.text;b.setAttribute('aria-label',`${name(n.who)} at ${stretch([t,e])}: ${n.text}`)}
 for(const b of old.values())b.remove()}
function drawWave(){cancelAnimationFrame(redraw);redraw=0;const [a,b]=win(),L=cur.length,size=b-a;drawn=[a,b];
 $('tabname').textContent=`Version ${cur.n} · ${clock(L)}`;$('file').textContent=cur.name;$('file').title=cur.name;$('whole').hidden=!zoom;
 const from=zoom?a-size:a,to=zoom?b+size:b,rel=[from/L,to/L],points=zoom?780:260,near=(s,e=s)=>e>=from&&s<=to;
 const marks=here().map(n=>[n,...span(n)]);
 $('main').querySelector('.back').innerHTML=ruler(from,to)+envelope(loudness(cur),points,...rel,!!zoom)+marks.map(([n,t,e])=>e>t&&near(t,e)?`<i class="bar ${isDone(n)?'done':''}" style="left:${share(t)}%;width:${share(e)-share(t)}%"></i>`:'').join('');
 drawPins(marks.filter(([,t])=>near(t)));
 $('compare').hidden=!base;tracked='';
 if(base){$('now').querySelector('small').textContent=`Version ${cur.n}`;$('before').querySelector('small').textContent=`Version ${base.n}`;$('now').title=`Click to hear version ${cur.n}`;$('before').title=`Click to hear version ${base.n}`;$('diff').textContent=changes(cur,base)+(common(cur,base)?' since':' in')}
 drawLine()}
let tracked='';// what the two tracks show
function drawTracks(){const [a,b]=tracksWindow(),key=[a,b].join();if(key==tracked)return;tracked=key;const {pieces,length}=axis(cur,base),wide=$('now').clientWidth,loud=bothLoud(),x=u=>(u-a)/(b-a)*100;
 const box=(from,to,cls,tag='i',more='',text='')=>to-from>BLINK&&to>=a&&from<=b?`<${tag} class="${cls}" ${more} style="left:min(${x(from)}%,calc(100% - 3px));width:${x(to)-x(from)}%">${text&&(Math.min(to,b)-Math.max(from,a))/(b-a)*wide>58?`<span>${text}</span>`:''}</${tag}>`:'';
 [['now','t0','t1','−'],['before','a0','a1','+']].forEach(([id,from,to,sign],i)=>{$(id).querySelector('.strip').innerHTML=envelope(loud[i],260,a/length,b/length)+pieces.filter(p=>!p.same).map(p=>{const end=p.u0+p[to]-p[from],gap=p.u1-end;
  return(i?box(p.u0,end,'old','button',`data-u="${p.u0}" aria-label="Hear ${mins(end-p.u0)} that only version ${base.n} has"`):box(p.u0,end,'new'))+box(end,p.u1,'gap','i','',sign+(gap<1?gap.toFixed(1)+' sec':mins(gap)))}).join('')})}
// Times stand as close as they can be read, small strokes between them.
function ruler(from,to){const [a,b]=win(),wide=$('main').clientWidth/(b-a),L=cur.length,[step,small]=[[.5,.1],[1,.2],[2,.5],[5,1],[10,2],[15,5],[30,10],[60,15],[120,30],[300,60],[600,120]].find(x=>x[0]*wide>84)||[1200,300];let h='';
 for(let k=Math.max(0,Math.ceil(from/small-1e-6));k*small<=Math.min(L,to);k++){const t=k*small,big=Math.abs(t/step-Math.round(t/step))<1e-6;h+=`<i class="${big?'big':''}" style="left:${(share(t)+100)/3}%">${big&&(L-t)*wide>52?clock(t+1e-6,step<1):''}</i>`}return`<div class="ruler">${h}</div>`}
function put(node,range){const x=range?Math.max(0,share(range[0])):0,y=range?Math.min(100,share(range[1])):0;node.hidden=!range||y<=x;node.style.left=x+'%';node.style.width=y-x+'%'}
function drawMark(){const n=noteOf(chosen),marked=!sel&&n&&n.end!==null&&here().includes(n)?span(n):null;put($('main').querySelector('.own'),sel);put($('main').querySelector('.mark'),marked&&marked[1]>marked[0]?marked:null);
 const text=sel?'Passage '+stretch(sel):'Note at '+clock(time);if($('addlabel').textContent!=text)$('addlabel').textContent=text;$('unmark').hidden=!sel}
function drawLine(){const [a,b]=win(),x=share(time),shift=zoom?(drawn[0]-a)/(b-a)*100:0;
 $('main').querySelector('.strip').style.transform=shift?`translateX(${shift}%)`:'';const put=(box,x)=>{const l=box.querySelector('.line');l.hidden=x<0||x>100;l.style.left=`min(${x}%,calc(100% - 1px))`;return l};
 const l=put($('main'),x);l.dataset.t=clock(time,b-a<20);l.classList.toggle('left',x/100*l.parentNode.clientWidth>l.parentNode.clientWidth-90);
 if(base&&!client){drawTracks();const [c,d]=tracksWindow(),u=(now()-c)/(d-c)*100;put($('now'),u);put($('before'),u)}drawMark()}
function show(range){const was=zoom;zoom=range;
 if(redraw)return;if(was&&zoom&&drawn&&Math.abs((zoom[1]-zoom[0])/(drawn[1]-drawn[0])-1)<1e-6&&Math.abs(zoom[0]-drawn[0])<(zoom[1]-zoom[0])*.95)return drawLine();
 redraw=requestAnimationFrame(drawWave)}
// Steps too small to leave the whole view add up, or a slow pinch would never get going.
function zoomAt(f){if(!cur)return;follow=true;lag=undefined;pull=zoom?f:Math.max(1,pull*f);const to=zoomed(zoom,time,pull,cur.length);if(to)pull=1;if(to||zoom)show(to)}

// ---- playing and moving the line
// The line always runs on the shown version. While the older one is heard, its seconds are translated. What was cut is heard
// too: the line in the two tracks runs through it, and the one in the waveform waits at the edit meanwhile.
const toHeard=t=>!heard?t:spot?.time===t&&spot.at!==undefined?spot.at:olderAt(ofShown(t))??pieceAt(ofShown(t)).a1;
function follows(){const at=player.currentTime,u=heard?ofOlder(at):undefined;time=between(0,heard?nearest(u):at,cur.length-.05);spot=heard?{time,at,u}:null}
function reveal(t,turn=true){time=between(0,t,cur.length-.05);if(playing)player.currentTime=toHeard(time);if(turn){follow=true;lag=undefined;const z=paged(zoom,time,cur.length);if(z!==zoom)return show(z)}drawLine()}
function load(){const url=new URL(`/api/versions/${(heard||cur).id}/listen.m4a`,location).href;if(player.src!=url)player.src=url}
function play(on){if(!on){player.pause();return stopped()}if(!cur)return;load();let at=toHeard(time);if(at>=(heard||cur).length-.1){time=0;at=toHeard(0)}player.currentTime=at;follow=true;lag=undefined;
 player.play().catch(e=>{if(e.name!='AbortError')say('This version could not be played.')})}
const lit=()=>{$('wave').classList.toggle('playing',playing&&!heard);$('now').classList.toggle('heard',playing&&!heard);$('before').classList.toggle('heard',playing&&!!heard)};
player.onplay=()=>{playing=true;lit();cancelAnimationFrame(frame);frame=requestAnimationFrame(step)};
// At once, not with the event: that one is lost when another version is loaded right after.
function stopped(){if(!playing)return;playing=false;lit();cancelAnimationFrame(frame);if(cur){if(!player.seeking&&player.readyState)follows();drawLine()}}
player.onpause=player.onended=stopped;
player.onerror=()=>{if(player.src&&player.error)say('This version could not be played.')};
function step(){if(!playing)return;frame=requestAnimationFrame(step);if(player.seeking||scrubbing)return;follows();
 if(zoom&&follow){const next=centred(zoom,time,cur.length,lag);lag=next.lag;show(next.zoom)}else drawLine()}

// Moves the line to a place on the axis of the two tracks, and plays one of the two versions from there.
function track(u){time=between(0,nearest(u),cur.length-.05);spot={time,u};follow=true;lag=undefined;drawLine()}
function listen(older,u=now()){play(false);const at=older?olderAt(u):shownAt(u);track(u);heard=null;
 if(at===null)return say(older?`Version ${base.n} has nothing here, this part is new.`:`Version ${cur.n} has nothing here, this part was cut.`);
 $('say').hidden=true;if(older){heard=base;spot.at=at}play(true)}

// ---- versions
function drawAgainst(){$('against').innerHTML=versions.filter(v=>v.n<cur.n).reverse().map(v=>`<option value="${v.n}" ${v==base?'selected':''}>version ${v.n}</option>`).join('')}
const previous=v=>versions[versions.indexOf(v)-1]||null;
const drawAll=()=>{drawExport();drawVersions();drawStory();drawNotes();drawAgainst();drawWave();drawCalendar();drawSwitch();for(const x of['text','who','addit'])$(x).disabled=client;$('text').placeholder=client?'Your client writes here':sel?'Write a note on this passage':'Write a note, or drag over a passage'};
function showVersion(n,pickDay=true){if(n==cur.n)return;play(false);heard=spot=null;sel=null;armed=false;const s=source(cur,time),keep=zoom&&zoom[1]-zoom[0];cur=versions.find(v=>v.n==n);base=previous(cur);
 time=between(0,place(cur,s),cur.length-.1);// the same words stay under the line
 if(pickDay)day=cur.date;zoom=keep?windowAt(time-keep/2,keep,cur.length):null;load();drawAll();
 $('versions').querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest'});$('notes').scrollTop=0}
function choose(id){const n=noteOf(id);if(!here().includes(n))showVersion(n.v,false);chosen=id;sel=null;drawNotes();reveal(span(n)[0]);drawWave();
 $('notes').querySelector('.on')?.scrollIntoView({block:'nearest',behavior:smooth()})}
// Takes over what the server knows. The place, the zoom and what is being written stay.
function take(data){episode=data.episode;TODAY=data.today;all=data.versions;notes=data.notes;versions=all.filter(v=>v.state=='ready');
 versions.forEach((v,i)=>v.what=i?v.compared||all[v.n-2]?.state=='ready'?changes(v,versions[i-1]):'Not compared':'First version');
 for(const n of notes){const v=versions.find(v=>v.id==n.version);n.at=v?source(v,n.start):n.start;n.until=n.end===null?null:v?source(v,Math.max(n.start,n.end-.02)):n.end}
 const before=cur?.id;cur=versions.find(v=>v.id==before)||last()||null;base=cur&&(versions.find(v=>v.id==base?.id&&v.n<cur.n)||previous(cur));
 if(cur&&cur.id!=before){time=0;zoom=null;day=cur.date;sel=null;heard=spot=null;load()}
 if(!noteOf(chosen))chosen=-1;$('app').hidden=false;$('empty').hidden=true;$('stage').style.visibility=$('right').style.visibility=cur?'':'hidden';
 if(cur)drawAll();else{drawVersions();drawSwitch();$('project').textContent=episode.project;$('where').textContent='';document.title=episode.title+' · redline'}
 clearTimeout(watch);if(all.some(v=>v.state=='preparing'))watch=setTimeout(attempt(look),900)}
let watch=0;
async function look(){const id=episode.id,newest=last()?.id;let data;try{data=await api('episodes/'+id)}catch(e){watch=setTimeout(attempt(look),3000);throw e}if(id!=episode?.id)return;const now=data.versions.findLast(v=>v.state=='ready')?.id;
 // Redrawing would pull the text away from someone who is writing, so only news is taken over.
 if(JSON.stringify(data.versions.map(v=>v.state))==JSON.stringify(all.map(v=>v.state)))return watch=setTimeout(attempt(look),900);
 const arrived=now!=newest&&cur?.id==newest;take(data);if(arrived&&!playing&&!sel&&!$('text').value&&!ui.mode)showVersion(last().n)}
const openEpisode=attempt(async id=>{const data=await api('episodes/'+id);play(false);cur=null;base=null;zoom=null;chosen=-1;ui={id:-1};armed=false;$('text').value='';try{localStorage.setItem('episode',id)}catch{}take(data);$('notes').scrollTop=$('versions').scrollTop=0});
function startEmpty(){play(false);clearTimeout(watch);episode=null;cur=null;all=versions=notes=[];document.title='redline';$('app').hidden=true;$('empty').hidden=false;$('nevermind').hidden=!episodes.length}

// ---- adding files
function upload(file){if(uploading)return say('One file at a time, please.');if(!file)return;const fresh=!episode,q=new URLSearchParams({name:file.name,modified:file.lastModified});if(!fresh)q.set('episode',episode.id);else if(newProject)q.set('project',newProject);
 uploading='Copying…';const show=()=>{if(episode)drawVersions();else $('first').firstChild.data=uploading||'Add version 1'};show();
 const x=new XMLHttpRequest();x.open('POST','/api/versions?'+q);x.setRequestHeader('X-Redline','1');
 x.upload.onprogress=e=>{if(e.lengthComputable){uploading=`Copying… ${Math.round(e.loaded/e.total*100)} %`;show()}};
 x.onload=x.onerror=attempt(async()=>{uploading='';show();let data;try{data=JSON.parse(x.responseText)}catch{}if(x.status!=200)throw Error(data?.error||'The file could not be copied.');
  if(fresh){newProject='';episodes=await api('episodes');await openEpisode(data.episode.id);editDetails()}else if(episode?.id==data.episode.id)take(data)});
 x.send(file)}
let newProject='',depth=0;const isFile=e=>e.dataTransfer?.types.includes('Files');
addEventListener('dragenter',e=>{if(!isFile(e)||client)return;e.preventDefault();depth++;$('drop').textContent=`Drop version ${episode?all.length+1:1}`;$('drop').hidden=false});
addEventListener('dragleave',e=>{if(isFile(e)&&--depth<=0){depth=0;$('drop').hidden=true}});addEventListener('dragover',e=>{if(isFile(e))e.preventDefault()});
addEventListener('drop',e=>{if(!isFile(e))return;e.preventDefault();depth=0;$('drop').hidden=true;if(client)return;if(e.dataTransfer.files.length>1)say('One file at a time, please. The first one is taken.');upload(e.dataTransfer.files[0])});
$('pick').onchange=()=>{upload($('pick').files[0]);$('pick').value=''};$('first').onclick=()=>$('pick').click();$('nevermind').onclick=()=>openEpisode(episodes[0].id);

// ---- episodes
function drawSwitch(){const by={};for(const e of episodes)(by[e.project]??=[]).push(e);
 $('switch').lastElementChild.innerHTML=Object.entries(by).map(([p,l])=>`<h4>${esc(p)}</h4>`+l.map(e=>`<button class="ep" data-e="${e.id}" ${e.id==episode.id?'aria-current="true"':''}><span>${esc([e.code,e.title].filter(Boolean).join(' '))}</span><span>${e.open?e.open+' open':''}</span></button>`).join('')).join('')+'<div class="more"><button data-do="new">New episode</button><button data-do="edit">Edit this one</button></div>'}
$('switch').ontoggle=attempt(async()=>{if($('switch').open){episodes=await api('episodes');drawSwitch()}});
$('switch').lastElementChild.onclick=e=>{const b=e.target.closest('button');if(!b)return;$('switch').open=false;if(b.dataset.e)return openEpisode(+b.dataset.e);if(b.dataset.do=='edit')return editDetails();newProject=episode.project;startEmpty()};
function editDetails(){const f=$('details').querySelector('form');for(const k of['title','project','code','due','release'])f.elements[k].value=episode[k];$('projects').innerHTML=[...new Set(episodes.map(e=>e.project))].map(p=>`<option value="${esc(p)}">`).join('');$('details').showModal();f.elements.title.select()}
$('cancel').onclick=()=>$('details').close();
$('details').querySelector('form').onsubmit=attempt(async e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.target)),out=await api('episodes/'+episode.id,data);$('details').close();episodes=await api('episodes');take(out)});

// ---- calendar
const later=(d,n)=>new Date(+new Date(d+'T00:00Z')+n*864e5).toISOString().slice(0,10);
const due=()=>[[episode.due,'Final notes due'],[episode.release,'Release']].filter(x=>x[0]);
function month(y,m){const first=(new Date(Date.UTC(y,m,1)).getUTCDay()+6)%7,len=new Date(Date.UTC(y,m+1,0)).getUTCDate();let h=[...'MTWTFSS'].map(c=>`<b aria-hidden="true">${c}</b>`).join('');
 for(let i=1;i<=len;i++){const d=`${y}-${p2(m+1)}-${p2(i)}`,vs=versions.filter(v=>v.date==d),v=vs.at(-1),l=notes.filter(n=>n.date==d),e=due().filter(x=>x[0]==d),o=l.filter(n=>!isDone(n)).length,at=i==1?` style="grid-column:${first+1}"`:'',now=d==TODAY?'now':'';
 const label=[nice(d),...vs.map(v=>`version ${v.n} sent`),l.length&&`${plural(l.length,'note')}, ${o} open`,...e.map(x=>x[1])].filter(Boolean).join(', ');
 h+=v||l.length||e.length?`<button data-d="${d}" class="${now} ${e.length?'due':''}" aria-pressed="${d==day}" aria-label="${esc(label)}" title="${esc(label)}"${at}>${v?`<span class="sent">${v.n}</span>`:l.length?`<span class="got ${o?'open':''}"></span>`:'<i></i>'}</button>`:`<span class="${now} ${d>TODAY?'later':''}"${at}><i></i></span>`}
 return`<div class="month" data-m="${y}-${p2(m+1)}"><h2>${M[m]} <span>${y}</span></h2><div class="days">${h}</div></div>`}
// From the first version to the release, at least three months.
let calendarOf='';
function drawCalendar(){const x=$('cal').scrollLeft,key=s=>s.slice(0,4)*12+ +s.slice(5,7)-1,days=[TODAY,...versions.map(v=>v.date),...notes.map(n=>n.date),...due().map(x=>x[0])].map(key);let a=Math.min(...days),b=Math.max(...days);
 a=Math.max(a,key(TODAY)-24);b=Math.min(b,key(TODAY)+24);if(b-a<2&&key(TODAY)-a<1)b=Math.max(b,a+1);if(b-a<2)a=b-2;let h='';for(let k=a;k<=b;k++)h+=month(k/12|0,k%12);$('cal').innerHTML=h;
 if(calendarOf==episode.id+day)$('cal').scrollLeft=x;else{calendarOf=episode.id+day;const now=$('cal').querySelector(`[data-m="${day.slice(0,7)}"]`);$('cal').scrollLeft=now?now.offsetLeft:0}
 const vs=versions.filter(v=>v.date==day),l=notes.filter(n=>n.date==day&&versions.some(v=>v.id==n.version)),on=[...new Set(l.map(n=>n.v))];
 $('day').innerHTML=`<h2>${nice(day)}</h2>${vs.slice(-2).map(v=>`<p>Version ${v.n} sent</p><p>${v.what}</p>`).join('')}${l.length?`<p>${plural(l.length,'note')} on version ${on.join(', ')}</p>`+l.slice(0,3).map(n=>`<button data-n="${n.id}">${esc(n.who)}, ${clock(n.start).slice(n.start<3600?3:0)}</button>`).join(''):''}${due().filter(x=>x[0]==day).map(x=>`<p>${x[1]}</p>`).join('')}<div id="key"><span><i class="sent"></i>Version sent</span><span><i class="got"></i>Notes still open</span><span><i></i>Coming up</span></div>`}

// ---- export
const DAWS={'Logic Pro':'A WAV with the markers inside','Pro Tools':'A WAV and a MIDI file with the markers','Reaper':'A Reaper project','Cubase':'DAWproject','Studio One':'DAWproject','Bitwig':'DAWproject'};
let exp={daw:'Logic Pro',notes:true,passages:true,resolved:false};try{exp.daw=DAWS[localStorage.getItem('daw')]?localStorage.getItem('daw'):exp.daw}catch{}
function drawExport(said=''){const l=here(),o=l.filter(n=>!isDone(n)),count=(l,w)=>plural(l.length,w),box=(k,t)=>`<label class="what"><input type="checkbox" name="${k}" ${exp[k]?'checked':''}>${t}</label>`,regions=exp.daw=='Reaper'?' as regions':' as markers with their end';
 $('export').lastElementChild.innerHTML=`<fieldset><legend>Where do you edit?</legend>${Object.keys(DAWS).map(d=>`<label class="daw"><input type="radio" name="daw" value="${d}" ${d==exp.daw?'checked':''}>${d}</label>`).join('')}</fieldset><fieldset><legend>What goes along with version ${cur.n}?</legend>${box('notes',count(o.filter(n=>n.end===null),'open note')+' as markers')}${box('passages',count(o.filter(n=>n.end!==null),'open passage')+regions)}${box('resolved',count(l.filter(isDone),'resolved note'))}</fieldset><p class="soft" role="status">${said?esc(said):DAWS[exp.daw]+'. Your files stay untouched.'}</p><button class="go">Export version ${cur.n} <span aria-hidden="true">↗</span></button>`}
$('export').onchange=e=>{const t=e.target;exp[t.name]=t.name=='daw'?t.value:t.checked;try{localStorage.setItem('daw',exp.daw)}catch{}drawExport();$('export').querySelector(t.name=='daw'?':checked':`[name=${t.name}]`).focus()};
$('export').onsubmit=async e=>{e.preventDefault();const b=$('export').querySelector('.go');b.disabled=true;const marks=here().filter(n=>isDone(n)?exp.resolved:n.end===null?exp.notes:exp.passages).map(n=>{const [a,b]=span(n);return{start:a,end:n.end!==null&&b>a?b:null,done:isDone(n),text:[`${n.who}: ${n.text}`,...n.replies.map(([w,t])=>`${w}: ${t}`)].join(' / ')}});
 drawExport('Writing…');try{const out=await api(`versions/${cur.id}/export`,{daw:exp.daw,marks});drawExport('Saved in Music › redline. '+out.how)}catch(e){drawExport(e.message)}};

// ---- hands on the page
const timeAt=(e,box)=>{const r=box.getBoundingClientRect(),[a,b]=win();return a+between(0,(e.clientX-r.left)/r.width,1)*(b-a)};
$('versions').onclick=attempt(async e=>{if(e.target.closest('#new'))return $('pick').click();if(e.target.closest('.remove')){if(!armed){armed=true;return drawVersions()}armed=false;play(false);const v=all.at(-1),out=await api(`versions/${v.id}/remove`,{});levels.delete(v.id);if(out.gone){episodes=await api('episodes');return episodes.length?openEpisode(episodes[0].id):startEmpty()}return take(out)}
 const b=e.target.closest('button.ver');if(b)showVersion(+b.dataset.v)});
$('versions').onkeydown=e=>{const way={ArrowDown:-1,ArrowUp:1}[e.key];if(!way||!e.target.matches('button.ver'))return;const next=versions[versions.indexOf(cur)+way];if(next){e.preventDefault();showVersion(next.n);$('versions').querySelector(`[data-v="${next.n}"]`).focus()}};
const tileOf=id=>$('notes').querySelector(`[data-n="${id}"]`);
const send=attempt(async()=>{const id=ui.id,text=ui.text.trim();if(!text||ui.busy)return;ui.busy=true;try{const data=await api(`notes/${id}/replies`,{who:'You',text});ui={id:-1};take(data);tileOf(id)?.querySelector('[data-mode=reply]')?.focus({preventScroll:true})}finally{ui.busy=false}});
$('notes').onclick=attempt(async e=>{const box=e.target.closest('.note'),b=e.target.closest('button');if(!box||!b||b.closest('.write'))return;const n=noteOf(+box.dataset.n),{mode}=b.dataset;
 if(b.matches('.body')){play(false);return choose(n.id)}
 if(mode){ui=ui.id==n.id&&ui.mode==mode?{id:-1}:{id:n.id,mode,text:''};play(false);chosen=n.id;sel=null;drawNotes();reveal(span(n)[0]);drawWave();const t=tileOf(n.id);(t.querySelector('textarea')||t.querySelector(`[data-mode=${mode}]`)).focus({preventScroll:true});return t.scrollIntoView({block:'nearest'})}
 if(!b.matches('.resolve'))return;const data=await api(`notes/${n.id}/fixed`,{fixed:!n.fixed});if(ui.id==n.id)ui={id:-1};take(data);tileOf(n.id)?.querySelector('.resolve').focus({preventScroll:true})});
$('notes').oninput=e=>{ui.text=e.target.value};$('notes').onsubmit=e=>{e.preventDefault();send()};
$('notes').onkeydown=e=>{if(e.key=='Escape'&&ui.mode){const {id,mode}=ui;ui={id:-1};drawNotes();tileOf(id).querySelector(`[data-mode=${mode}]`).focus({preventScroll:true})}else if(e.key=='Enter'&&!e.shiftKey&&!e.isComposing&&e.target.matches('textarea')){e.preventDefault();send()}};
// Dragging marks a passage, and its edge can be heard. Near an edge of the marked one it moves that edge. A click plays from there.
$('main').onpointerdown=e=>{if(e.button||!cur||e.target.closest('#bar'))return;const pin=e.target.closest('.pin');if(pin)return;const m=$('main'),at=timeAt(e,m),near=8/m.clientWidth*(win()[1]-win()[0]),from=sel?Math.abs(at-sel[0])<near?sel[1]:Math.abs(at-sel[1])<near?sel[0]:at:at;let dragged=false;
 m.setPointerCapture(e.pointerId);m.onpointermove=v=>{if(!dragged&&Math.abs(v.clientX-e.clientX)<4)return;if(!dragged){dragged=true;play(false);ui.mode&&(ui={id:-1})}const to=timeAt(v,m);sel=[Math.min(from,to),Math.max(from,to)];time=Math.min(sel[0],cur.length-.05);Scrub.at(cur.id,to<from?to:Math.max(from,to-.12));drawLine()};
 m.onpointerup=m.onpointercancel=v=>{m.onpointermove=m.onpointerup=m.onpointercancel=null;Scrub.stop();m.focus({preventScroll:true});
  if(dragged){if(sel[1]-sel[0]<.05)sel=null;$('text').placeholder='Write a note on this passage';drawLine();if(!client)$('text').focus({preventScroll:true});return}
  if(v.type=='pointercancel')return;if(sel){sel=null;return reveal(at)}if(playing&&!heard)return play(false);play(false);heard=spot=null;reveal(at);play(true)}};
$('main').addEventListener('click',e=>{const pin=e.target.closest('.pin');if(pin){play(false);choose(+pin.dataset.n)}});
// On the time scale and on the two tracks below, dragging moves the line and is heard: scrubbing.
$('bar').onpointerdown=e=>{if(e.button||!cur)return;const el=$('bar'),was=playing;play(false);heard=spot=null;scrubbing=true;sel=null;el.setPointerCapture(e.pointerId);
 const to=v=>{const t=timeAt(v,$('main'));reveal(t,false);Scrub.at(cur.id,t)};to(e);el.onpointermove=to;
 el.onpointerup=el.onpointercancel=()=>{el.onpointermove=el.onpointerup=el.onpointercancel=null;scrubbing=false;Scrub.stop();$('main').focus({preventScroll:true});if(was)play(true)}};
// A click on a track plays its version from there.
for(const id of ['now','before'])$(id).onpointerdown=e=>{if(e.button||!cur||!base)return;const el=$(id),older=id=='before',was=playing;let dragged=false;play(false);scrubbing=true;sel=null;el.setPointerCapture(e.pointerId);
 const at=v=>{const r=el.getBoundingClientRect(),[a,b]=tracksWindow();return a+between(0,(v.clientX-r.left)/r.width,.9999)*(b-a)};
 el.onpointermove=v=>{if(!dragged&&Math.abs(v.clientX-e.clientX)<4)return;dragged=true;const u=at(v),there=older?olderAt(u):shownAt(u);track(u);if(there===null)Scrub.stop();else Scrub.at((older?base:cur).id,there)};
 el.onpointerup=el.onpointercancel=v=>{el.onpointermove=el.onpointerup=el.onpointercancel=null;scrubbing=false;Scrub.stop();$('main').focus({preventScroll:true});
  if(v.type!='pointercancel'&&(!dragged||was))listen(older,at(v))}};
$('before').addEventListener('click',e=>{const b=e.target.closest('[data-u]');if(b&&!e.detail)listen(true,+b.dataset.u)});// with the keyboard
$('unmark').onclick=()=>{sel=null;drawLine();$('text').focus({preventScroll:true})};
new ResizeObserver(()=>{if(cur&&!$('app').hidden)drawWave()}).observe($('main'));
$('against').onchange=e=>{if(heard){play(false);heard=spot=null}base=versions.find(v=>v.n==e.target.value);drawWave()};
$('in').onclick=()=>zoomAt(2);$('out').onclick=()=>zoomAt(.5);$('whole').onclick=()=>show(null);
$('card').onclick=e=>{const go=e.target.closest('[data-go]');if(go)return $('cal').scrollBy({left:go.dataset.go*$('cal').clientWidth,behavior:smooth()});const n=e.target.closest('[data-n]'),b=e.target.closest('[data-d]');if(n){play(false);return choose(+n.dataset.n)}if(!b)return;day=b.dataset.d;const to=versions.findLast(v=>v.date==day)?.n||notes.find(n=>n.date==day)?.v;if(to&&to!=cur.n&&versions.some(v=>v.n==to))showVersion(to,false);else drawCalendar();$('cal').querySelector(`[data-d="${day}"]`).focus({preventScroll:true})};
for(const id of ['main','now','before']){let grip=1;
 $(id).addEventListener('wheel',e=>{if(!cur)return;if(e.ctrlKey){e.preventDefault();return zoomAt(Math.exp(-e.deltaY/100))}
  // The narrow page scrolls up and down itself, and so it does over the two tracks.
  const side=e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY);if(!side&&(id!='main'||innerWidth<=1000))return;e.preventDefault();
  const by=(Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.deltaY)*(e.deltaMode==1?16:1)/$(id).clientWidth;
  if(!zoom){if(!playing)reveal(time+by/4*cur.length);return}// nothing to move, so the line moves
  follow=false;show(windowAt(zoom[0]+by*(zoom[1]-zoom[0]),zoom[1]-zoom[0],cur.length))},{passive:false});
 $(id).addEventListener('gesturestart',e=>{e.preventDefault();grip=1});$(id).addEventListener('gesturechange',e=>{e.preventDefault();zoomAt((e.scale/grip)**2);grip=e.scale})}
$('add').onsubmit=attempt(async e=>{e.preventDefault();const text=$('text').value.trim(),who=$('who').value.trim()||'You';if(client||$('addit').disabled)return;if(!text)return $('text').focus();$('addit').disabled=true;
 try{const data=await api(`versions/${cur.id}/notes`,{start:sel?sel[0]:time,end:sel?sel[1]:null,who,text});sel=null;chosen=data.added;$('text').value='';take(data);$('notes').querySelector('.on')?.scrollIntoView({block:'nearest'})}finally{$('addit').disabled=client}});
$('text').onfocus=()=>{if(playing)play(false)};$('text').onkeydown=e=>{if(e.key=='Escape'){if(sel){sel=null;drawLine()}return $('main').focus({preventScroll:true})}if(e.key=='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('add').requestSubmit()}};
$('who').onkeydown=e=>{if(e.key=='Enter'){e.preventDefault();$('text').focus()}};$('who').onfocus=()=>$('who').select();$('who').onchange=()=>{if(!$('who').value.trim())$('who').value='You'};$('who').value='You';
addEventListener('keydown',e=>{if(!cur||e.target.closest('textarea,select,input,.pop,dialog')||e.metaKey||e.ctrlKey||e.altKey||$('app').hidden)return;const f={'+':1.5,'=':1.5,'-':1/1.5}[e.key];if(f)zoomAt(f);else if(e.key=='0')show(null);else if(e.key==' '&&!e.target.closest('button,summary')){e.preventDefault();play(!playing)}else if(e.target==$('main')&&/^Arrow(Left|Right)$/.test(e.key)){e.preventDefault();const [a,b]=win(),by=(e.key=='ArrowLeft'?-1:1)*(b-a)/50;if(e.shiftKey){sel=[time,between(time,(sel?.[1]??time)+by,cur.length)];if(sel[1]<=time)sel=null;return drawLine()}sel=null;reveal(time+by)}else if(e.key=='Escape'&&sel){sel=null;drawLine()}});
addEventListener('pointerdown',e=>{for(const d of document.querySelectorAll('.pop'))if(!d.contains(e.target))d.open=false;if(armed&&!e.target.closest('.remove')){armed=false;if(episode)drawVersions()}});
document.querySelectorAll('.pop').forEach(d=>d.onkeydown=e=>{if(e.key=='Escape'){d.open=false;d.firstElementChild.focus()}});
function asClient(on){client=on;play(false);heard=spot=null;sel=null;ui={id:-1};$('text').value='';$('app').classList.toggle('client',on);document.querySelectorAll('.pop').forEach(d=>d.open=false);if(on&&!visible().some(n=>n.id==chosen))chosen=-1;drawAll()}
$('asclient').onclick=()=>asClient(true);$('backhome').onclick=()=>asClient(false);
$('shade').onclick=()=>{const r=document.documentElement,now=r.dataset.theme||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light');r.dataset.theme=now=='dark'?'light':'dark';try{localStorage.setItem('theme',r.dataset.theme)}catch{}};
attempt(async()=>{episodes=await api('episodes');let id;try{id=+localStorage.getItem('episode')}catch{}if(!episodes.length)return startEmpty();await openEpisode((episodes.find(e=>e.id==id)||episodes[0]).id)})();
