// SPDX-License-Identifier: Apache-2.0
// Logical canvas coordinates are shared with the opening flight.
import * as T from 'three';

const serif = '"Songti SC","STSong","Noto Serif CJK SC",serif';
const cream = '#fffbec', gold = '#ffde95', ink = '#071927';
const clamp = (a, l, h) => Math.max(l, Math.min(h,a));
export function project(camera, xyz) {
  const v = new T.Vector3(...xyz).project(camera);
  return [(1 + v.x)*640, 360-v.y*(640/(camera.aspect||16/9)), v.z];
}
function line(c, points, w, color) {
  c.beginPath();
  for (const p of points) c.lineTo(p[0],p[1]);
  c.lineWidth = w;
  c.strokeStyle = color;
  c.stroke();
}
function dot(c,x,y,size,color) {
  c.fillStyle = color;
  c.beginPath();
  c.arc(x,y,size,0,Math.PI*2);
  c.fill();
}
function lettering(c,text,x,y,size,fill=cream) {
  c.font = '700 '+size+'px '+serif;
  c.textAlign = 'center';
  c.textBaseline = 'middle';
  c.strokeStyle = '#0714209c';
  c.lineWidth = Math.max(1.3, size*.084);
  c.shadowBlur = 8;
  c.shadowColor = '#06101cee';
  c.shadowOffsetY = 1;
  c.strokeText(text,x,y);
  c.fillStyle = fill;
  c.fillText(text,x,y);
  c.shadowBlur = c.shadowOffsetY = 0;
}
function compare(a, b, padding) {
  return Math.abs(a.x-b.x) < (a.w+b.w)*.5 + padding && Math.abs(a.y-b.y) < (a.h+b.h)*.5+padding;
}
function cost(candidate,anchor,others,occupied,extra) {
  if (candidate.x-candidate.w/2 < 20 || candidate.x+candidate.w/2>1260 ||
      candidate.y<90-extra || candidate.y>570+extra) return Infinity;
  if (occupied.some(q=>compare(q,candidate,8))) return Infinity;
  const covered = others.some(q=>q!==anchor && compare(q,candidate,8));
  return covered ? 180 : 0;
}
export function callouts(c, candidates, {mobile=false, area=false}={}) {
  const extra=Math.max(0,c.canvas.height/3-360);
  const points = candidates.filter(q=>q.x>7 && q.x<1273 && q.y>35-extra && q.y<635+extra && q.depth>=-1 && q.depth<=1);
  const placed = [];
  c.save();
  c.lineCap = 'round';
  c.lineJoin = 'round';
  for (const q of points) {
    const font = q.size || (area ? (mobile?41:24) : (mobile?42:23)) + (q.primary ? 3 : 0);
    const w=q.name.length*font+8, h=font+8;
    let winner, min=Infinity;
    const locations = area && !q.callout ? [[0,0]] : [];
    const side=q.side ?? (q.x<640 ? -1 : 1);
    for (let y of [-54,-83,56,84,-118,119,31,-31,-155,154]) {
      for (let sign of [side,-side]) {
        for (let dx of [17,56,90,146]) {
          locations.push([sign*(dx+w/2),y]);
        }
      }
    }
    for (const [dx,dy] of locations) {
      const x=q.x+dx,y=q.y+dy, b={x,y,w,h,dx,dy};
      const penalty=cost(b,q,points,placed,extra)+Math.abs(dx)*.6+Math.abs(Math.abs(dy)-54)*.55+(dy>0?13:0)
        +(dx*side<0?12:0)-(dx===0?40:0);
      if (penalty<min) {min=penalty; winner=b;}
    }
    if (!winner) continue;
    placed.push({...winner, key:q.key, label:q.name, anchor:q,font});
  }
  for (const b of placed) {
    const {anchor:q, dx, dy, x, y, w, font, label}=b;
    c.globalAlpha=q.opacity??1;
    if (dx || dy) {
      const vx=x-Math.sign(dx)*w/2, base=y+font*.67;
      const linePath=[[q.x,q.y],[vx,base],[x+Math.sign(dx)*w/2,base]];
      line(c,linePath,3.4,'#081b2c66');
      line(c,linePath,1.35,q.primary?gold:'#f5e7bdde');
      c.shadowColor='#ffb348';
      c.shadowBlur=9;
      dot(c,q.x,q.y,7,gold);
      c.shadowBlur=0;
      dot(c,q.x,q.y,5,ink);
      dot(c,q.x,q.y,3.25,'#fff8d4');
    }
    lettering(c, label,x,y,font,q.primary?gold:cream);
  }
  c.restore();
  return placed;
}

export function streetInk(doc, hits) {
  const {roam, routeStops:stops, live}=doc;
  return function annotate(c, camera, s, v, settings) {
    hits.length=0;
    if (settings.hide || s.role==='match' || v.landed || (settings.film && s.role==='vista')) return;
    const wide=s.role==='overview', route=!s.model && s.station!=null;
    if (!wide && !route) return;
    const reach=v.pose[5]*roam.metresPerUnit;
    const mobile=innerWidth<630;
    const points=[];
    const projectAt=([x,z],y)=>project(camera,[x,y,z]);
    const stop=stops[s.station];
    if (route && s.station && v.point && !v.landed) {
      const p=projectAt(v.point,v.point[2]+.68);
      if (p[2]<=1 && p[2]>=-1) {
        c.save();
        c.lineJoin='round'; c.lineCap='round';
        const trace = stop.path.map(pt=>projectAt(pt,pt[2]+.45));
        const trail = [...trace.slice(0,v.edge+1),p];
        let seg=[];
        for(const a of [...trail,null]){
          if (!a || !a.every(Number.isFinite) || a[2]>1 || a[2]<-1){
            if(seg.length>1){line(c,seg,6,'#341e0e7a');line(c,seg,2.8,'#ffcf77');}
            seg=[];
          } else seg.push(a);
        }
        dot(c,p[0],p[1],9,'#441d0c80');
        dot(c,p[0],p[1],7,'#fab451');
        dot(c,p[0],p[1],3.8,cream);
        c.restore();
      }
    }
    let opacity=wide ? clamp((reach-360)/700,0,1) : clamp((reach-155)/260,0,1);
    if (opacity<.01) return;
    if (!settings.film || !wide || reach>1300) {
      const order=stops.map((_,i)=>i);
      if (route) order.sort((a,b)=>Math.abs(a-s.station)-Math.abs(b-s.station));
      for (const i of order) {
        const item=stops[i];
        if (route && i!==s.station && i!==s.station-1 || settings.film && i>0) continue;
        if(wide && settings.focus && !settings.focus.includes(i))continue;
        const [x,y,depth]=projectAt(item.mapPoint,item.y+1);
        points.push({x,y,depth,w:20,h:20,opacity,name:live.shortNames?.[i]||item.shortLabel||item.label,
          side:i%2===1?-1:1,primary:i===(s.station??0),key:'route-'+i});
      }
    }
    if (wide) {
      for (const [i,item] of (live.places || []).entries()) {
        const [x,y,depth]=projectAt(item.xz,item.y||0);
        if (item.river||item.lake) {
          if(settings.focus && !settings.focus.includes(item.river?'river':'lake')) continue;
          if (x<80||x>1200||y<130||y>(settings.film?540:568)||depth>1||depth<-1) continue;
          if (item.lake && reach>1600) continue;
          if (reach<720 || (settings.film && item.lake)) continue;
          c.save();
          c.globalAlpha = opacity*.93;
          lettering(c,[...item.name].join('　'),x,y,mobile?31:25,'#fff9df');
          c.restore();
        } else if (reach>670 && (!settings.focus||settings.focus.includes("bridge"))) {
          points.push({x,y,depth,w:15,h:16,name:item.name,opacity,side:1,key:'vista-'+(item.view??i)});
        }
      }
    }
    hits.push(...callouts(c,points,{mobile}));
  };
}
