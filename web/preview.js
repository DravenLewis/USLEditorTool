import {validate,generate} from "./graph-model.js";
// Deliberately limited GLSL lowering for the built-in graph subset, not an HLSL
// translator. Arbitrary custom USL is checked by the real WASM compiler instead.
const functions=new Set(["sin","cos","tan","abs","sqrt","floor","ceil","fract","min","max","pow","mix","clamp","smoothstep","step","length","dot","normalize","saturate","float","vec2","vec3","vec4"]);
function expr(source){
 if(typeof source!=="string"||!source.trim()||source.length>512)throw Error("Unsupported preview expression");
 const text=source.replace(/\binput\.uv\b/g,"vUV");
 const re=/\s+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[fF]?|[A-Za-z_]\w*|[(),+*\/-]|\.[xyzwrgba]{1,4}/gy;let result="",i=0;
 while(i<text.length){re.lastIndex=i;const m=re.exec(text);if(!m)throw Error("Preview supports numeric/vector expressions only");let t=m[0];if(/^[A-Za-z_]/.test(t)&&t!=="vUV"&&!functions.has(t))throw Error("Unsupported preview symbol: "+t);if(/^(?:\d|\.\d)/.test(t)){t=t.replace(/[fF]$/,"");if(/^\d+$/.test(t))t+=".0"}result+=t;i=re.lastIndex}
 return result;
}
export function graphGLSL(graph){
 const fn=validate(graph),nodes=new Map(fn.nodes.map(n=>[n.id,n])),done=new Map(),lines=[];
 function emit(n){if(done.has(n.id))return done.get(n.id);if(n.module)throw Error("Custom USL nodes require the full GLSL backend");const args=n.inputs.map((r,i)=>r?emit(nodes.get(r[0])):expr(n.input_ports[i].default));let value;
 if(n.op==="return")return args[0];if(n.op==="literal")value=expr(n.value);else if(n.op==="reference")value=expr(n.expression);else if(n.op==="binary")value="("+args[0]+" "+n.operator+" "+args[1]+")";else if(n.op==="call"&&functions.has(n.function))value=n.function+"("+args.join(", ")+")";else throw Error("Unsupported preview node: "+n.title);
 const name="n"+done.size;lines.push(n.type+" "+name+" = "+value+";");done.set(n.id,name);return name}
 const color=emit(fn.nodes.find(n=>n.op==="return"));return lines.join("\n")+"\nreturn "+color+";";
}
const vertex=`#version 300 es
precision highp float;
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
uniform vec2 orbit; uniform float zoom;
out vec2 vUV; out vec3 vNormal; out vec2 usl_vary_0; out vec3 usl_vary_1; out vec3 usl_vary_2;
void main(){
 float cy=cos(orbit.x),sy=sin(orbit.x),cx=cos(orbit.y),sx=sin(orbit.y);
 mat3 yaw=mat3(cy,0.,-sy, 0.,1.,0., sy,0.,cy);
 mat3 pitch=mat3(1.,0.,0., 0.,cx,sx, 0.,-sx,cx);
 mat3 rot=pitch*yaw;
 vec3 p=rot*position;vNormal=rot*normal;vUV=uv;usl_vary_0=uv;usl_vary_1=vNormal;usl_vary_2=p;
 float w=3.8-p.z;
 gl_Position=vec4(p.xy*zoom*2.6, -p.z*.25,w);
}`;
const fragHead=`#version 300 es
precision highp float;
in vec2 vUV;in vec3 vNormal;out vec4 outColor;uniform bool lit;
float saturate(float x){return clamp(x,0.,1.);}
vec2 saturate(vec2 x){return clamp(x,0.,1.);}
vec3 saturate(vec3 x){return clamp(x,0.,1.);}
vec4 saturate(vec4 x){return clamp(x,0.,1.);}
vec4 material(){
`;
const fragTail=`\n}
void main(){vec4 c=material();float light=lit?(.24+.76*max(0.,dot(normalize(vNormal),normalize(vec3(-.5,.8,1.))))):1.;outColor=vec4(clamp(c.rgb*light,0.,1.),clamp(c.a,0.,1.));}`;
function geometry(name){
 const data=[],put=(p,n,uv)=>data.push(...p,...n,...uv);
 if(name==="Sphere"){
 const point=(u,v)=>{const a=u*2*Math.PI,b=v*Math.PI;return [Math.cos(a)*Math.sin(b),Math.cos(b),Math.sin(a)*Math.sin(b)]};
 for(let y=0;y<32;y++)for(let x=0;x<48;x++){const a=x/48,b=(x+1)/48,c=y/32,d=(y+1)/32;for(const [u,v] of [[a,c],[a,d],[b,d],[a,c],[b,d],[b,c]]){const p=point(u,v);put(p,p,[u,1-v])}}
 }else{
 const quad=(corners,n)=>{const uv=[[0,0],[1,0],[1,1],[0,1]];for(const i of [0,1,2,0,2,3])put(corners[i],n,uv[i])};
 if(name==="Plane")quad([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],[0,0,1]);
 else{const a=.76;for(const [n,u,v] of [[[0,0,1],[1,0,0],[0,1,0]],[[0,0,-1],[-1,0,0],[0,1,0]],[[1,0,0],[0,0,-1],[0,1,0]],[[-1,0,0],[0,0,1],[0,1,0]],[[0,1,0],[1,0,0],[0,0,-1]],[[0,-1,0],[1,0,0],[0,0,1]]])quad([[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,y])=>n.map((z,i)=>a*(z+x*u[i]+y*v[i]))),n)}
 }
 return new Float32Array(data);
}
export function createPreview(canvas,status,mesh,lit,reset){
 let gl;try{gl=canvas.getContext("webgl2",{alpha:false,antialias:true,preserveDrawingBuffer:true})}catch{}
 const message=(text,error=false)=>{status.textContent=text;status.classList.toggle("error",error)};
 if(!gl){message("WebGL 2 is unavailable on this device",true);return {update(){}}}
 let program=null,key="",count=0,yaw=.35,pitch=.2,zoom=1,drag=null;
 const vao=gl.createVertexArray(),buffer=gl.createBuffer();gl.bindVertexArray(vao);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
 for(const [i,size,offset] of [[0,3,0],[1,3,12],[2,2,24]]){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,size,gl.FLOAT,false,32,offset)}
 function loadMesh(){const data=geometry(mesh.value);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);count=data.length/8;draw()}
 function shader(kind,source){const s=gl.createShader(kind);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){const msg=gl.getShaderInfoLog(s);gl.deleteShader(s);throw Error(msg)}return s}
 function build(source,compiled=false){let vs,fs,p;try{vs=shader(gl.VERTEX_SHADER,vertex);fs=shader(gl.FRAGMENT_SHADER,compiled?source.replace(/void main\(\)\s*\{/, "void usl_material_main() {")+"\nin vec3 vNormal; uniform bool lit;\nvoid main(){usl_material_main(); if(lit){float light=.24+.76*max(0.,dot(normalize(vNormal),normalize(vec3(-.5,.8,1.))));usl_target_0.rgb*=light;}}":fragHead+source+fragTail);p=gl.createProgram();gl.attachShader(p,vs);gl.attachShader(p,fs);gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));return p}catch(e){if(p)gl.deleteProgram(p);throw e}finally{if(vs)gl.deleteShader(vs);if(fs)gl.deleteShader(fs)}}
 function draw(){gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.075,.095,.13,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);if(!program)return;gl.enable(gl.DEPTH_TEST);gl.useProgram(program);gl.bindVertexArray(vao);gl.uniform2f(gl.getUniformLocation(program,"orbit"),yaw,pitch);gl.uniform1f(gl.getUniformLocation(program,"zoom"),zoom);gl.uniform1i(gl.getUniformLocation(program,"lit"),lit.checked?1:0);gl.drawArrays(gl.TRIANGLES,0,count)}
 loadMesh();mesh.onchange=loadMesh;lit.onchange=draw;reset.onclick=()=>{yaw=.35;pitch=.2;zoom=1;draw()};
 canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY,yaw,pitch];canvas.setPointerCapture(e.pointerId)};canvas.onpointermove=e=>{if(!drag)return;yaw=drag[2]+(e.clientX-drag[0])*.012;pitch=Math.max(-1.5,Math.min(1.5,drag[3]+(e.clientY-drag[1])*.012));draw()};canvas.onpointerup=canvas.onpointercancel=()=>drag=null;canvas.addEventListener("wheel",e=>{e.preventDefault();zoom=Math.max(.35,Math.min(2,zoom*Math.exp(-e.deltaY*.001)));draw()},{passive:false});
 canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();message("GPU context lost; reload Studio to restore preview",true)});
 // The standalone graph test can run without a built compiler; only that
 // fallback uses the restricted JS preview. Normal Studio uses native GLSL.
 let workerReady=false,workerUnavailable=false,request=0,last=null,scheduled=null,pendingKey="";
 const worker=new Worker("./compiler-worker.js");
 function install(source,compiled){const next=build(source,compiled);if(program)gl.deleteProgram(program);program=next;draw();message(compiled?"Compiled USL preview ready":"WebGL preview ready (compiler unavailable)")}
 function fallback(graph){try{const src=graphGLSL(graph);if(src!==key){install(src,false);key=src}else draw()}catch(e){message("Preview: "+e.message+" (last successful preview retained)",true)}}
 function queue(){if(!last)return;clearTimeout(scheduled);if(workerUnavailable){fallback(last.graph);return}if(!workerReady)return;const {graph,files}=last;try{const source=generate(graph),entry="__preview.usl",all={...files,[entry]:source};const signature=JSON.stringify(all);if(signature===pendingKey)return;pendingKey=signature;const id=++request;message("Compiling USL preview…");scheduled=setTimeout(()=>worker.postMessage({id,files:all,entry,stage:1,limit:32,target:"glsl",allowDeprecated:false}),80)}catch(e){message(e.message,true)}}
 worker.onmessage=({data})=>{if(data.kind==="ready"){workerReady=true;queue()}else if(data.kind==="fatal"){workerUnavailable=true;if(last)fallback(last.graph)}else if(data.kind==="result"&&data.id===request){if(data.error){message("Preview: "+data.error+" (last successful preview retained)",true);return}try{install(data.output,true)}catch(e){message("Preview: "+e.message+" (last successful preview retained)",true)}}};
 worker.onerror=()=>{workerUnavailable=true;if(last)fallback(last.graph)};
 return {update(graph,files={}){last={graph:JSON.parse(JSON.stringify(graph)),files};queue()}};
}
