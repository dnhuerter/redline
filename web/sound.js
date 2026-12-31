// The sound: one player for the shown version, and short snippets while a line or an edge is dragged, as in Papercut.
const player=new Audio();player.preload='auto';
const Scrub=(()=>{
 const REPEAT=180,MIN_PAUSE=65,SNIPPET=.12,FADE=.006,CUT_OFF=.008,PART=20;// ms, ms, then seconds
 let context,timer=0,spot=null,last=-1e9,playing=null;const parts=new Map();
 // Only the 20 seconds around are fetched, so an hour opens at once.
 function part(version,k){const key=version+':'+k;let p=parts.get(key);
  if(!p){p={};parts.set(key,p);fetch(`/api/versions/${version}/part.wav?from=${k*PART}&to=${(k+1)*PART+1}`).then(r=>{if(!r.ok)throw 0;return r.arrayBuffer()}).then(b=>context.decodeAudioData(b)).then(b=>{p.buffer=b},()=>parts.delete(key));
   while(parts.size>12)parts.delete(parts.keys().next().value)}
  return p.buffer}
 function silence(){if(!playing)return;const {node,gain}=playing,now=context.currentTime;gain.gain.cancelScheduledValues(now);gain.gain.setValueAtTime(gain.gain.value,now);gain.gain.linearRampToValueAtTime(0,now+CUT_OFF);node.stop(now+CUT_OFF+.001);playing=null}
 function tick(){if(!spot||context.state!='running')return;const k=Math.floor(spot.time/PART),buffer=part(spot.version,k),at=performance.now();if(!buffer||at-last<MIN_PAUSE)return;last=at;silence();
  const from=spot.time-k*PART,length=Math.min(SNIPPET,buffer.duration-from),now=context.currentTime;if(length<=.02)return;
  const node=context.createBufferSource(),gain=context.createGain();node.buffer=buffer;node.connect(gain).connect(context.destination);
  gain.gain.setValueAtTime(0,now);gain.gain.linearRampToValueAtTime(1,now+FADE);gain.gain.setValueAtTime(1,now+length-FADE);gain.gain.linearRampToValueAtTime(0,now+length);
  node.onended=()=>gain.disconnect();node.start(now,from,length);playing={node,gain}}
 return{at(version,time){context??=new AudioContext();if(context.state!='running')context.resume();spot={version,time:Math.max(0,time)};timer||=setInterval(tick,REPEAT);tick()},
  stop(){clearInterval(timer);timer=0;spot=null;if(context)silence()},get active(){return!!timer}}
})();
