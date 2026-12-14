import {generate,material} from "./graph-model.js";
import {getImage,imageKey} from "./asset-store.js";
const vertex=`#version 300 es
precision highp float;
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
uniform vec2 orbit;
uniform float zoom;
out vec2 usl_vary_0;
out vec4 usl_vary_1;
out vec3 usl_vary_2;
out vec3 usl_vary_3;
out vec3 studioNormal;
void main(){
 float cy=cos(orbit.x),sy=sin(orbit.x),cx=cos(orbit.y),sx=sin(orbit.y);
 mat3 yaw=mat3(cy,0.,-sy, 0.,1.,0., sy,0.,cy);
 mat3 pitch=mat3(1.,0.,0., 0.,cx,sx, 0.,-sx,cx);
 mat3 rot=pitch*yaw;
 vec3 p=rot*position;
 studioNormal=rot*normal;
 usl_vary_0=uv;usl_vary_1=vec4(1.0);usl_vary_2=studioNormal;usl_vary_3=p;
 float w=3.8-p.z;
 gl_Position=vec4(p.xy*zoom*2.6,-p.z*.25,w);
}`;
function geometry(name){
 const data=[],put=(p,n,uv)=>data.push(...p,...n,...uv);
 if(name==="Sphere"){
 const point=(u,v)=>{const a=u*2*Math.PI,b=v*Math.PI;return [Math.cos(a)*Math.sin(b),Math.cos(b),Math.sin(a)*Math.sin(b)]};
 for(let y=0;y<32;y++)for(let x=0;x<48;x++){const a=x/48,b=(x+1)/48,c=y/32,d=(y+1)/32;for(const [u,v] of [[a,c],[a,d],[b,d],[a,c],[b,d],[b,c]]){const p=point(u,v);put(p,p,[u,1-v])}}
 }else{
 const quad=(corners,n)=>{const uv=[[0,0],[1,0],[1,1],[0,1]];for(const i of [0,1,2,0,2,3])put(corners[i],n,uv[i])};
 if(name==="Plane"||name==="Quad")quad([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],[0,0,1]);
 else{const a=.76;for(const [n,u,v] of [[[0,0,1],[1,0,0],[0,1,0]],[[0,0,-1],[-1,0,0],[0,1,0]],[[1,0,0],[0,0,-1],[0,1,0]],[[-1,0,0],[0,0,1],[0,1,0]],[[0,1,0],[1,0,0],[0,0,-1]],[[0,-1,0],[1,0,0],[0,0,1]]])quad([[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,y])=>n.map((z,i)=>a*(z+x*u[i]+y*v[i]))),n)}
 }
 return new Float32Array(data);
}

const meshCache=new Map();
export async function meshData(name){
 if(!["Torus","Suzanne"].includes(name))return geometry(name);
 if(!meshCache.has(name))meshCache.set(name,(async()=>{
  const response=await fetch("./builtin/preview/"+name.toLowerCase()+".obj");
  if(!response.ok)throw Error("Could not load "+name+" mesh");
  const positions=[],normals=[],uvs=[],data=[];
  for(const line of (await response.text()).split(/\r?\n/)){
   const p=line.trim().split(/\s+/),tag=p.shift();
   if(tag==="v")positions.push(p.slice(0,3).map(Number));
   else if(tag==="vn")normals.push(p.slice(0,3).map(Number));
   else if(tag==="vt")uvs.push(p.slice(0,2).map(Number));
   else if(tag==="f"){
    const refs=p.map(v=>v.split("/").map(Number));
    const get=(arr,i)=>arr[i<0?arr.length+i:i-1];
    for(let i=1;i+1<refs.length;i++)for(const [v,t,n] of [refs[0],refs[i],refs[i+1]]){const pos=get(positions,v),normal=get(normals,n),uv=get(uvs,t);if(!pos||!normal||!uv)throw Error("Incomplete preview mesh");data.push(...pos,...normal,...uv)}
   }
  }
  if(!data.length)throw Error("Empty preview mesh");
  let extent=0;for(let i=0;i<data.length;i+=8)extent=Math.max(extent,Math.abs(data[i]),Math.abs(data[i+1]),Math.abs(data[i+2]));
  if(extent>0)for(let i=0;i<data.length;i+=8){data[i]/=extent;data[i+1]/=extent;data[i+2]/=extent}
  return new Float32Array(data)
 })());
 try{return await meshCache.get(name)}catch(e){meshCache.delete(name);throw e}
}
function loadImage(data){return new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(Error("Could not decode image"));img.src=data})}
const clone=x=>JSON.parse(JSON.stringify(x));
export function createPreview(canvas,status,mesh,lit,reset,config={}){
 let gl;try{gl=canvas.getContext("webgl2",{alpha:false,antialias:true,preserveDrawingBuffer:true})}catch{}
 const message=(text,error=false)=>{status.textContent=text;status.classList.toggle("error",error)};
 if(!gl){message("WebGL 2 is unavailable on this device",true);return {update(){},pause(){}}}
 let current=null,latest=null,count=0,yaw=.35,pitch=.2,zoom=1,drag=null,meshRequest=0,frame=0,start=performance.now();
 let workerReady=false,workerUnavailable=false,serial=0,queued=null,queuedKey="",scheduled=null,assetSerial=0,paused=false;
 const worker=new Worker("./compiler-worker.js");
 const vao=gl.createVertexArray(),buffer=gl.createBuffer();gl.bindVertexArray(vao);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
 for(const [i,size,offset] of [[0,3,0],[1,3,12],[2,2,24]]){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,size,gl.FLOAT,false,32,offset)}
 async function loadMesh(){
  const ticket=++meshRequest,name=mesh.value;
  try{const data=await meshData(name);if(ticket!==meshRequest)return;gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);count=data.length/8;draw()}
  catch(e){if(ticket===meshRequest)message(e.message,true)}
 }
 function shader(kind,source){const s=gl.createShader(kind);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){const msg=gl.getShaderInfoLog(s);gl.deleteShader(s);throw Error(msg)}return s}
 function build(source){
  let vs,fs,p;try{
   vs=shader(gl.VERTEX_SHADER,config.flat?`#version 300 es
precision highp float;
layout(location=0) in vec3 position;
layout(location=2) in vec2 uv;
out vec2 usl_vary_0;out vec4 usl_vary_1;out vec3 usl_vary_2;out vec3 usl_vary_3;out vec3 studioNormal;
void main(){gl_Position=vec4(position.xy,0.,1.);usl_vary_0=uv;usl_vary_1=vec4(1.);usl_vary_2=vec3(0.,0.,1.);usl_vary_3=position;studioNormal=usl_vary_2;}`:vertex);
   if(!/void main\(\)\s*\{/.test(source)||!source.includes("usl_target_0"))throw Error("Preview needs a fragment output at TARGET_0");
   fs=shader(gl.FRAGMENT_SHADER,source.replace(/void main\(\)\s*\{/,"void usl_material_main() {")+"\nin vec3 studioNormal; uniform bool studioLit;\nvoid main(){usl_material_main(); if(studioLit){float light=.24+.76*max(0.,dot(normalize(studioNormal),normalize(vec3(-.5,.8,1.))));usl_target_0.rgb*=light;}}");
   p=gl.createProgram();gl.attachShader(p,vs);gl.attachShader(p,fs);gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));return p
  }catch(e){if(p)gl.deleteProgram(p);throw e}finally{if(vs)gl.deleteShader(vs);if(fs)gl.deleteShader(fs)}
 }
 function release(state){if(!state)return;for(const b of state.textures||[])gl.deleteTexture(b.texture);if(state.program)gl.deleteProgram(state.program)}
 async function textures(program,m){
  const required=[];
  for(let i=0;i<gl.getProgramParameter(program,gl.ACTIVE_UNIFORMS);i++){
   const u=gl.getActiveUniform(program,i),match=/^usl_tex_(\d+)_(\d+)$/.exec(u.name);
   if(match){const image=m.images[Number(match[1])-1];if(!image)throw Error("No image mapped to texture binding "+match[1]);required.push({name:u.name,image})}
  }
  if(required.length>gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS))throw Error("Material exceeds available GPU texture units");
  const result=[];try{
   for(const [unit,{name,image}] of required.entries()){
    const data=await getImage(imageKey(image));if(!data)throw Error("Missing image pixels: "+image.id+" — relink the image");
    const img=await loadImage(data),texture=gl.createTexture();result.push({unit,name,texture});
    gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,texture);gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D,0,image.color_space==="srgb"?gl.SRGB8_ALPHA8:gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,img);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.REPEAT);gl.generateMipmap(gl.TEXTURE_2D);
    if(gl.getError()!==gl.NO_ERROR)throw Error("GPU rejected texture "+image.id);
   }return result
  }catch(e){for(const b of result)gl.deleteTexture(b.texture);throw e}
 }
 function uniform(name){return gl.getUniformLocation(current.program,name)}
 function draw(){
  if(frame){cancelAnimationFrame(frame);frame=0}
  gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.075,.095,.13,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  if(!current||!count)return;
  gl.enable(gl.DEPTH_TEST);gl.useProgram(current.program);gl.bindVertexArray(vao);
  gl.uniform2f(uniform("orbit"),yaw,pitch);gl.uniform1f(uniform("zoom"),zoom);
  gl.uniform1i(uniform("studioLit"),lit.checked&&current.material.meta?.domain!=="pbr"?1:0);
  gl.uniform4f(uniform("u_MaterialScene.u_eye"),0,0,3.8,1);
  for(const item of current.material.inputs){if(item.type==="texture2D")continue;let value=item.semantic==="time"&&current.animate?(performance.now()-start)/1000:item.value;
   const a=Array.isArray(value)?value.slice():[value];while(a.length<4)a.push(0);
   const loc=uniform("u_MaterialInputs.u_p_"+item.id);if(loc===null)continue;
   if(item.type==="int")gl.uniform4iv(loc,new Int32Array(a));else if(item.type==="uint")gl.uniform4uiv(loc,new Uint32Array(a));else gl.uniform4fv(loc,new Float32Array(a))
  }
  for(const b of current.textures){gl.activeTexture(gl.TEXTURE0+b.unit);gl.bindTexture(gl.TEXTURE_2D,b.texture);gl.uniform1i(uniform(b.name),b.unit)}
  gl.drawArrays(gl.TRIANGLES,0,count);config.onDraw?.(canvas);
  if(!paused&&current.animate&&current.material.inputs.some(i=>i.semantic==="time")&&(config.flat||canvas.offsetParent!==null))frame=requestAnimationFrame(draw);
 }
 function assetKey(m){return JSON.stringify(m.images.map(i=>[i.id,i.path,i.color_space]))}
 async function updateAssets(force=false){
  if(!current||!latest||current.key!==latest.key)return;const ticket=++assetSerial,state=current,next=latest.material;
  if(force||state.assetKey!==assetKey(next)){
   try{const loaded=await textures(state.program,next);if(ticket!==assetSerial||current!==state){for(const b of loaded)gl.deleteTexture(b.texture);return}for(const b of state.textures)gl.deleteTexture(b.texture);state.textures=loaded;state.assetKey=assetKey(next)}catch(e){if(ticket===assetSerial)message("Preview: "+e.message+" (last successful preview retained)",true);return}
  }
  if(current!==state||latest.key!==state.key)return;state.material=clone(latest.material);state.animate=latest.animate;draw();message("Compiled USL preview ready")
 }
 async function install(data,job){
  let program=null,loaded=[];
  try{
   program=build(data.output);const next=latest?.key===job.key?latest:job;loaded=await textures(program,next.material);
   if(serial!==job.id||latest?.key!==job.key){release({program,textures:loaded});return}
   ++assetSerial;const previous=current;current={program,textures:loaded,key:job.key,material:clone(next.material),assetKey:assetKey(next.material),animate:next.animate};program=null;loaded=[];release(previous);queuedKey="";draw();message("Compiled USL preview ready")
  }catch(e){release({program,textures:loaded});if(serial===job.id){queuedKey="";message("Preview: "+e.message+" (last successful preview retained)",true)}}
 }
 function queue(){
  if(!latest)return;
  if(workerUnavailable){message("Compiler unavailable — build the native WASM compiler for GPU preview",true);return}
  if(!workerReady)return;
  if(current?.key===latest.key){if(queuedKey&&queuedKey!==latest.key){++serial;queued=null;queuedKey="";clearTimeout(scheduled)}updateAssets(latest.force);return}
  if(queuedKey===latest.key)return;
  clearTimeout(scheduled);const job={...latest,id:++serial};queued=job;queuedKey=job.key;message("Compiling USL preview…");
  scheduled=setTimeout(()=>worker.postMessage({id:job.id,files:job.files,entry:job.entry,stage:1,limit:32,target:"glsl",allowDeprecated:false}),90)
 }
 worker.onmessage=({data})=>{
  if(data.kind==="ready"){workerReady=true;queue()}
  else if(data.kind==="fatal"){workerUnavailable=true;message("Compiler unavailable — "+data.error,true)}
  else if(data.kind==="result"&&queued&&data.id===queued.id){const job=queued;queued=null;if(data.error){queuedKey="";}if(data.error){message("Preview: "+data.error+" (last successful preview retained)",true);return}install(data,job)}
 };
 worker.onerror=e=>{workerUnavailable=true;message("Compiler unavailable — "+e.message,true)};
 loadMesh();mesh.onchange=loadMesh;lit.onchange=draw;reset.onclick=()=>{yaw=.35;pitch=.2;zoom=1;draw()};
 canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY,yaw,pitch];canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=e=>{if(!drag)return;yaw=drag[2]+(e.clientX-drag[0])*.012;pitch=Math.max(-1.5,Math.min(1.5,drag[3]+(e.clientY-drag[1])*.012));draw()};
 canvas.onpointerup=canvas.onpointercancel=()=>drag=null;canvas.addEventListener("wheel",e=>{e.preventDefault();zoom=Math.max(.35,Math.min(2,zoom*Math.exp(-e.deltaY*.001)));draw()},{passive:false});
 canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();message("GPU context lost; reload Studio to restore preview",true)});
 return {update(graph,files={},options={}){
   paused=false;try{const source=generate(graph,{nodePreviews:options.nodePreviews||null}),entry="__preview.usl",all={...files,[entry]:source};latest={key:JSON.stringify(all),files:all,entry,material:clone(material(graph)),animate:!!options.animate,force:!!options.force};queue()}
   catch(e){++serial;clearTimeout(scheduled);queued=null;queuedKey="";latest=null;message("Preview: "+e.message+" (last successful preview retained)",true)}
  },pause(){paused=true;if(frame){cancelAnimationFrame(frame);frame=0}}};
}
