/* Two scenes, one renderer. "field": every line is an agent run. "stack": the five parts of Caveat. */
self.Scene3=(()=>{
if(!self.THREE)return null;const T=THREE,cv=document.createElement('canvas'),calm=matchMedia('(prefers-reduced-motion:reduce)').matches;let rd;
try{rd=new T.WebGLRenderer({canvas:cv,antialias:true,alpha:true,powerPreference:'high-performance'})}catch(e){return null}
rd.shadowMap.enabled=true;rd.shadowMap.type=T.PCFSoftShadowMap;rd.toneMapping=T.ACESFilmicToneMapping;rd.toneMappingExposure=1.12;
const cam=new T.PerspectiveCamera(30,1,.5,120),res={value:new T.Vector2(1,1)};
/* ---- field ---- */
const F=new T.Scene();const NS=innerWidth<700?150:300,SG=170,p=[],ix=[];for(let i=0;i<=SG;i++){p.push(i/SG,-1,0,i/SG,1,0);if(i)ix.push(i*2-2,i*2-1,i*2,i*2-1,i*2+1,i*2)}
const fg=new T.InstancedBufferGeometry();fg.setAttribute('position',new T.Float32BufferAttribute(p,3));fg.setIndex(ix);fg.instanceCount=NS;
const A=new Float32Array(NS*4),rnd=i=>{const s=Math.sin(i*127.1+3.7)*43758.5;return s-Math.floor(s)};for(let i=0;i<NS;i++){const v=i/(NS-1)*2-1;A.set([v,rnd(i),Math.abs(v-.18)<.085?1:0,rnd(i+400)],i*4)}fg.setAttribute('a',new T.InstancedBufferAttribute(A,4));
const fu={t:{value:3},res,px:{value:1},amp:{value:1},split:{value:1},mx:{value:0},fade:{value:1}};
const fm=new T.ShaderMaterial({uniforms:fu,side:2,transparent:true,depthTest:false,depthWrite:false,toneMapped:false,vertexShader:`attribute vec4 a;uniform float t,px,amp,split,mx;uniform vec2 res;varying float vE,vR,vX,vS,vD;
vec3 P(float u){float x=mix(-13.,13.,u),v=a.x;float tw=.42*sin(x*.16+t*.11)+.25*amp;float w=mix(2.1,3.4,smoothstep(-4.,12.,x))*(.55+.45*amp);
 float y=v*w*sin(tw+x*.05)*.62+amp*(.72*sin(x*.27-t*.22+v*.9)+.26*sin(x*.61+t*.17+v*2.6)+.10*sin(x*1.3-t*.3+v*5.));float z=v*w*cos(tw)*1.5+amp*.5*sin(x*.33+t*.13+v);
 float k=a.z*split*smoothstep(-1.2,6.5,x);y-=k*(1.9+a.y*.5);z+=k*(1.3+a.y*.6);y+=mx*.12*sin(x*.4+v*2.);return vec3(x,y,z);}
void main(){float u=position.x;vec3 q=P(u),n=P(min(u+.006,1.001));mat4 m=projectionMatrix*modelViewMatrix;vec4 c=m*vec4(q,1.),d=m*vec4(n,1.);vec2 s=normalize((d.xy/d.w-c.xy/c.w)*res+vec2(1e-6));
 vX=q.x;vS=a.w;vE=position.y;vR=a.z*split*smoothstep(-1.4,.6,q.x);vD=clamp((q.z+5.)/10.,0.,1.);float wd=px*mix(.75,1.25,vD)*(1.+vR*.5);c.xy+=vec2(-s.y,s.x)*position.y*(wd+.6)/res*c.w;gl_Position=c;}`,
fragmentShader:`uniform float t,fade;varying float vE,vR,vX,vS,vD;void main(){float e=1.-smoothstep(.45,1.,abs(vE));float s=fract(vX*.045-t*.05+vS);float p=smoothstep(.86,.985,s)*(1.-smoothstep(.985,1.,s));vec3 g=mix(vec3(.60,.62,.66),vec3(.10,.11,.13),clamp(p*.9+vD*.30,0.,1.));vec3 c=mix(g,vec3(.85,.13,.09),vR);float a=mix(.22+.38*vD+p*.5,.95,vR);a*=smoothstep(-12.5,-6.5,vX)*(1.-smoothstep(9.,12.8,vX));gl_FragColor=vec4(c,a*e*fade);}`});
const lines=new T.Mesh(fg,fm);lines.frustumCulled=false;F.add(lines);
/* ---- stack ---- */
const S=new T.Scene();let built=false;const G=[],dyn=[];
function rr(w,h,r){const s=new T.Shape(),a=w/2,b=h/2;s.moveTo(-a+r,-b);s.lineTo(a-r,-b);s.absarc(a-r,-b+r,r,-Math.PI/2,0);s.lineTo(a,b-r);s.absarc(a-r,b-r,r,0,Math.PI/2);s.lineTo(-a+r,b);s.absarc(-a+r,b-r,r,Math.PI/2,Math.PI);s.lineTo(-a,-b+r);s.absarc(-a+r,-b+r,r,Math.PI,1.5*Math.PI);return s}
const slab=(w,h,d,r,b=.03,holes)=>{const s=rr(w-2*b,h-2*b,r);(holes||[]).forEach(q=>{const c=new T.Path();c.absarc(q[0],q[1],q[2],0,Math.PI*2,true);s.holes.push(c)});const g=new T.ExtrudeGeometry(s,{depth:d-2*b,bevelEnabled:true,bevelSize:b,bevelThickness:b,bevelSegments:4,curveSegments:16});g.rotateX(-Math.PI/2);g.translate(0,b,0);return g};
function build(){built=true;
 {const e=new T.Scene();e.background=new T.Color(.55,.56,.58);const q=(x,y,z,w,h,i)=>{const m=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({color:new T.Color(i,i,i),side:2}));m.position.set(x,y,z);m.lookAt(0,0,0);e.add(m)};q(0,10,0,14,6,5);q(-10,3,4,3,12,4);q(10,3,-3,3,12,2.5);q(0,1,11,14,1.2,3);q(4,2,-10,16,3,.1);const g=new T.PMREMGenerator(rd);S.environment=g.fromScene(e,.03).texture}
 const sun=new T.DirectionalLight(0xffffff,1.7);sun.position.set(-6,16,7);sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);sun.shadow.radius=7;sun.shadow.normalBias=.03;sun.shadow.bias=-.0004;Object.assign(sun.shadow.camera,{left:-9,right:9,top:10,bottom:-9,near:1,far:44});S.add(sun);
 const M=(c,r,o={})=>new T.MeshPhysicalMaterial({color:c,roughness:r,envMapIntensity:.8,...o}),cer=M(0xf0f1f3,.42,{clearcoat:.35,clearcoatRoughness:.35}),alu=M(0xc9ccd1,.32,{metalness:.95}),gra=M(0x1a1c20,.42,{clearcoat:.3}),mid=M(0x8d9299,.4,{metalness:.6}),red=M(0xb30f05,.4,{clearcoat:.5,envMapIntensity:.6});
 const W=7.4,H=4.8,hs=[[-3.25,-1.95,.1],[3.25,-1.95,.1],[-3.25,1.95,.1],[3.25,1.95,.1]];const add=(g,geo,m,x=0,y=0,z=0)=>{const o=new T.Mesh(geo,m);o.position.set(x,y,z);o.castShadow=o.receiveShadow=true;g.add(o);return o};
 const inst=(g,geo,m,L)=>{const o=new T.InstancedMesh(geo,m,L.length),q=new T.Matrix4();L.forEach((l,i)=>o.setMatrixAt(i,q.makeScale(1,l[3]||1,1).setPosition(l[0],l[1],l[2])));o.castShadow=o.receiveShadow=true;g.add(o);return o};
 for(let i=0;i<5;i++){const g=new T.Group();S.add(g);G.push(g);add(g,slab(W,H,.26,.42,.035,hs),cer);add(g,slab(W-.02,H-.02,.05,.41,.01,hs),alu,0,-.05,0);add(g,slab(6,3.9,.03,.2,.01),i==4||i==1?M(0xe3e5e8,.55):M(0xe7e9ec,.55),0,.255,0)}
 const y=.285;
 /* record: saved runs, one bar per step */
 {const L=[];for(let i=0;i<24;i++)for(let j=0;j<12;j++)L.push([-2.7+i*.235,y,-1.6+j*.291,.25+1.5*Math.pow(rnd(i*13+j),2)]);inst(G[0],new T.BoxGeometry(.12,.36,.17).translate(0,.18,0),gra,L)}
 /* replay: lanes with moving carriers */
 for(let j=0;j<7;j++){const z=-1.56+j*.52;add(G[1],slab(5.5,.2,.05,.09,.012),mid,0,y,z);for(let k=0;k<3;k++){const m=add(G[1],slab(.86,.3,.2,.13,.025),k==1?cer:gra,0,y+.03,z);dyn.push({m,j,k})}}
 /* compare: ten runs before, ten after */
 {const C=new T.CylinderGeometry(.17,.17,.2,40).translate(0,.1,0),a=[],b=[],r=[];for(let i=0;i<10;i++){a.push([-2.43+i*.54,y,-1.2]);a.push([-2.43+i*.54,y,-.5]);(i==3?a:b).push([-2.43+i*.54,y,.62]);(i==3?a:r).push([-2.43+i*.54,y,1.32])}inst(G[2],C,gra,a);inst(G[2],new T.TorusGeometry(.15,.022,12,44).rotateX(Math.PI/2).translate(0,.03,0),mid,b);inst(G[2],C,red,r);add(G[2],slab(5.5,.03,.03,.012,.005),mid,0,y,.06)}
 /* decide: how likely is luck */
 {const n=21,L=[],R=[];for(let i=0;i<n;i++){const d=(i-12)/3.6,h=.12+1.7*Math.exp(-d*d/2);(i<5?R:L).push([-2.55+i*.255,y,.9,h])}const B=new T.BoxGeometry(.17,.3,.5).translate(0,.15,0);inst(G[3],B,gra,L);inst(G[3],B,red,R);add(G[3],slab(5.5,.05,.05,.02,.01),mid,0,y,1.35)}
 /* blame: six edits, one cause */
 for(let i=0;i<6;i++){const m=add(G[4],slab(.76,2.7,.42,.12,.035),i==2?red:gra,-2.35+i*.94,y,0);if(i==2)G[4].userData.hit=m;else{(G[4].userData.rest=G[4].userData.rest||[]).push(m)}add(G[4],slab(.4,.04,.02,.015,.004),alu,-2.35+i*.94,y+.42,1)}
 hs.forEach(h=>{const m=add(S,new T.CylinderGeometry(.075,.075,1,24),alu,h[0],0,-h[1]);(S.userData.rods=S.userData.rods||[]).push(m)});
 const fl=new T.Mesh(new T.PlaneGeometry(80,80),new T.ShadowMaterial({opacity:.06}));fl.rotation.x=-Math.PI/2;fl.position.y=-3.4;fl.receiveShadow=true;S.add(fl);const c=document.createElement('canvas');c.width=c.height=256;const x=c.getContext('2d'),gr=x.createRadialGradient(128,128,20,128,128,127);gr.addColorStop(0,'rgba(18,20,26,.42)');gr.addColorStop(.6,'rgba(18,20,26,.13)');gr.addColorStop(1,'rgba(18,20,26,0)');x.fillStyle=gr;x.fillRect(0,0,256,256);const sh=new T.Mesh(new T.PlaneGeometry(12.5,9),new T.MeshBasicMaterial({map:new T.CanvasTexture(c),transparent:true,depthWrite:false}));sh.rotation.x=-Math.PI/2;sh.position.y=-3.38;S.add(sh)}
const st={mode:'field',amp:1,split:1,fade:1,fx:0,fy:0,dist:15,gap:.62,act:-1,az:.62,el:.5,sd:26,ly:0,sx:0,sy:0,roll:0},cur={...st},ga=[0,0,0,0,0];
let host=null,W=0,H=0,time=0,mx=0,my=0,px=0,py=0,seen=true,last=0,raf=0,dpr=2,slow=0;const api={},v=new T.Vector3();
function size(){if(!host)return;W=host.clientWidth;H=host.clientHeight;if(!W||!H)return;const d=Math.min(devicePixelRatio||1,self.__dpr||dpr);rd.setPixelRatio(d);rd.setSize(W,H,false);res.value.set(W*d,H*d);fu.px.value=1.05*d;cam.aspect=W/H}
function step(dt,snap){const q=snap?1:1-Math.exp(-dt*4);for(const k in st)if(typeof st[k]=='number')cur[k]+=(st[k]-cur[k])*q;px+=(mx-px)*q*.6;py+=(my-py)*q*.6;if(!calm)time+=dt;const a=W/H;
 if(st.mode=='field'){fu.t.value=3+time;fu.amp.value=cur.amp;fu.split.value=cur.split;fu.fade.value=cur.fade;fu.mx.value=py;lines.rotation.z=cur.roll;cam.fov=30;cam.position.set(cur.fx+px*.5,2.6+cur.fy-py*.3,cur.dist*(a<.9?1.25:1));cam.lookAt(cur.fx,cur.fy,0);cam.setViewOffset(W,H,-cur.sx*W,-cur.sy*H,W,H);cam.updateProjectionMatrix();rd.render(F,cam);return}
 if(!built)build();const y0=-3.1;let y=y0;G.forEach((g,i)=>{ga[i]+=((st.act==i||st.act==i-1?1:0)-ga[i])*q;if(i)y+=.62+cur.gap*.95+ga[i]*(st.act<0?0:.95);g.position.y=y;const on=st.act==i?1:0;g.userData.s=(g.userData.s||0)+(on-(g.userData.s||0))*q;});
 const h=G[4].userData;h.hit.position.y=.285+(h.s||0)*.75;S.userData.rods.forEach(r=>{r.scale.y=y-y0+.5;r.position.y=(y+y0)/2+.15});
 dyn.forEach(d=>{const u=((time*(.05+d.j*.004)+d.k/3+d.j*.13)%1);d.m.position.x=-2.6+u*5.2;d.m.scale.setScalar(Math.min(1,Math.min(u,1-u)*14+.001))});
 const az=cur.az+px*.07,el=cur.el-py*.04,D=cur.sd*(a<.8?1.5:a<1.2?1.2:1);cam.fov=20;cam.position.set(Math.sin(az)*Math.cos(el)*D,cur.ly+Math.sin(el)*D,Math.cos(az)*Math.cos(el)*D);cam.lookAt(0,cur.ly,0);cam.setViewOffset(W,H,-cur.sx*W,-cur.sy*H,W,H);cam.updateProjectionMatrix();rd.render(S,cam)}
function loop(t){raf=requestAnimationFrame(loop);const dt=Math.min(.05,(t-last)/1000||.016);last=t;if(!host||!seen||document.hidden||self.__still)return;step(dt,calm);slow=dt>.03?slow+1:Math.max(0,slow-1);if(slow>40&&dpr>1){dpr=dpr>1.4?1.25:1;slow=0;size()}api.after&&api.after()}
const vis=new IntersectionObserver(e=>seen=e[e.length-1].isIntersecting),ro=new ResizeObserver(()=>{size();if(calm)step(0,true)});
addEventListener('pointermove',e=>{if(e.pointerType!='touch'&&!calm){mx=e.clientX/innerWidth*2-1;my=e.clientY/innerHeight*2-1}},{passive:true});
return Object.assign(api,{st,cur,step,G,mount(h){if(host==h)return;if(host)ro.unobserve(host);host=h;h.prepend(cv);vis.disconnect();vis.observe(h);ro.observe(h);size();if(!raf)raf=requestAnimationFrame(loop)},unmount(){host=null},project(i,x,yy,z){v.set(x,yy,z);G[i].localToWorld(v);v.project(cam);return[(v.x*.5+.5)*W,(-v.y*.5+.5)*H]}})})();
