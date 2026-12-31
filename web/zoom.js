// The rules for zooming and moving the waveform and for drawing it. The same as in takemap (macos/web/app.js) and
// Papercut (src/recordings/zoom.ts), so all three feel alike. Pure functions, a window is [from, to] in seconds or null for all.
const SHORTEST=2,between=(low,value,high)=>Math.max(low,Math.min(high,value));
const windowAt=(from,size,length)=>{size=Math.max(SHORTEST,size);if(size>=length*.995)return null;from=between(0,from,length-size);return[from,from+size]};
// Zooming aims at the line, wherever the pointer is: closer up it moves to the middle, also after scrolling away.
function zoomed(zoom,now,factor,length){const [a,b]=zoom||[0,length],size=Math.max(SHORTEST,(b-a)/factor),share=between(.02,(now-a)/(b-a),.98);
 return windowAt(now-size*(.5+(share-.5)/Math.max(1,factor)),size,length)}
// Turns the page if the line is not in the window.
const paged=(zoom,now,length)=>!zoom||now>=zoom[0]&&now<=zoom[1]?zoom:windowAt(now-(zoom[1]-zoom[0])*.1,zoom[1]-zoom[0],length);
// One frame while it plays: the line glides to the middle and the waveform runs below it. `lag` is the way left.
function centred(zoom,now,length,lag){const size=zoom[1]-zoom[0],target=between(0,now-size/2,length-size);
 const left=lag===undefined?zoom[0]-target:Math.abs(lag)<size/1000?0:lag*.85;return{zoom:windowAt(target+left,size,length),lag:left}}
// One smooth shape for the loudness between two shares of the recording. Slices and scale belong to the recording, not to
// the moment shown, so the shape stays the same while it moves.
const tops=new WeakMap();
function envelope(levels,points,from=0,to=1,wide=false){const step=(to-from)*levels.length/points;
 const mean=k=>{const a=Math.floor(k*step+1e-6),b=Math.min(levels.length,Math.max(a+1,Math.floor((k+1)*step+1e-6)));let sum=0;for(let i=Math.max(0,a);i<b;i++)sum+=levels[i];return a>=0&&b>a?sum/(b-a):0};
 let known=tops.get(levels);
 if(!known||Math.abs(known.step/step-1)>1e-6){const count=Math.max(1,Math.floor(levels.length/step)),jump=Math.max(1,Math.floor(count/2000)),some=[];
  for(let k=0;k<count;k+=jump)some.push(mean(k));
  // The floor keeps an empty recording from blowing up its noise.
  known={step,top:Math.max(some.sort((a,b)=>a-b)[Math.floor((some.length-1)*.98)],.01)};tops.set(levels,known)}
 // Averages over seconds of leveled speech are a solid block, so they are cubed. Single words differ enough as they are.
 const power=1+2*Math.min(1,step/200),first=from*levels.length/step,line=[];
 for(let k=Math.floor(first)-1;k<=first+points+1;k++)line.push([+(k+.5-first).toFixed(3),Math.max(.7,Math.min(1,mean(k)/known.top)**power*44)]);
 const edge=(list,sign)=>list.map(([x,h],i)=>{const [nx,nh]=list[i+1]||[x,h],y=v=>(50+sign*v).toFixed(1);return`Q${x} ${y(h)} ${((x+nx)/2).toFixed(3)} ${y((h+nh)/2)}`}).join('');
 return`<svg class="env ${wide?'wide':''}" viewBox="0 0 ${points} 100" preserveAspectRatio="none" aria-hidden="true"><path d="M${line[0][0]} 50${edge(line,-1)}L${line.at(-1)[0]} 50${edge([...line].reverse(),1)}Z"/></svg>`}
