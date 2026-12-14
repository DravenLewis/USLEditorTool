import {palette,newGraph,activeFunction,makeNode,customNode,validate,connect,generate,toMaterial,fromMaterial,material,inputTypes,addInput,setSurface,imageNode,materialInputNode,modulePath,validPath} from "./graph-model.js";
import {discoverNodes} from "./custom-nodes.js";
import {createPreview} from "./preview.js";
import {createNodePreviews} from "./node-previews.js";
import {installDesigner} from "./node-designer.js";
import {importSourceGraph,exportSourceGraph} from "./source-graph.js";
import {sampleMaterials} from "./builtin-library.js";
import {getImage,saveImage,fileData,collectImages,imageKey} from "./asset-store.js";
const $=id=>document.getElementById(id),key="usl-studio-graph-v1",copy=x=>JSON.parse(JSON.stringify(x));
let graph;try{graph=JSON.parse(localStorage.getItem(key));validate(graph)}catch{graph=newGraph()}
let selected=null,pending=null,undo=[],redo=[],serial=0,zoom=1,clipboard=null,preview=null,nodePreviews=null,libraryTab="nodes",relinkId=null,resourceToken=0;
const fn=()=>activeFunction(graph),status=t=>$("graph-status").textContent=t;
function persist(){try{localStorage.setItem(key,JSON.stringify(graph))}catch{status("Local save unavailable; export material.")}}
function before(){undo.push(copy(graph));if(undo.length>50)undo.shift();redo=[]}
function commit(action){const previous=copy(graph);try{action();validate(graph);undo.push(previous);if(undo.length>50)undo.shift();redo=[];persist();status("");render()}catch(e){graph=previous;render();status(e.message)}}
function tab(isGraph){$("code-workspace").hidden=isGraph;$("graph-workspace").hidden=!isGraph;$("code-tab").setAttribute("aria-selected",String(!isGraph));$("graph-tab").setAttribute("aria-selected",String(isGraph));if(isGraph){updatePalette();render();requestAnimationFrame(wires)}else{preview?.pause();nodePreviews?.pause()}}
$("code-tab").onclick=()=>tab(false);$("graph-tab").onclick=()=>tab(true);
function element(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e}
function button(text,action){const b=element("button","",text);b.type="button";b.onclick=action;return b}
function option(value,label=value){const o=element("option","",label);o.value=value;return o}
function select(values,value,change){const s=element("select");for(const v of values)s.append(Array.isArray(v)?option(v[0],v[1]):option(v));s.value=value;s.onchange=()=>change(s.value);return s}
function labeled(parent,label,input){const l=element("label","",label);l.append(input);parent.append(l);return input}
function field(parent,label,value,action,kind="text"){const input=element("input");input.type=kind;input.value=value??"";input.onchange=()=>action(input.value);return labeled(parent,label,input)}
function nextId(){let id;do{id="node_"+(++serial)}while(fn().nodes.some(n=>n.id===id));return id}
function spawn(factory){commit(()=>{const id=nextId(),p=[50+(fn().nodes.length%5)*210,50+Math.floor(fn().nodes.length/5)*180];fn().nodes.push(factory(id,p));selected=id})}
function add(kind){if(kind==="output")return;spawn((id,p)=>makeNode(kind,id,p))}
function libraryNodes(){const defs=[];const files=window.uslProject?.files()||{};const refs=new Set(material(graph).usl.map(d=>modulePath(d.path)));for(const [path,source] of Object.entries(files)){
 if(!path.startsWith("custom/")&&!path.startsWith("builtin/")&&!refs.has(path))continue;
 try{for(const n of discoverNodes(path,source))defs.push({path,source,n})}catch(e){if(path.startsWith("custom/"))defs.push({path,source,error:e.message})}
 }return defs}
function updatePalette(){
 const query=$("node-search").value.toLowerCase(),built=$("node-palette"),custom=$("custom-palette");built.replaceChildren();custom.replaceChildren();
 const seen=new Set();for(const [kind,n] of Object.entries(palette))if(kind!=="output"&&n.title.toLowerCase().includes(query)){built.append(button(n.title,()=>add(kind)));seen.add(n.title)}
 const surfaces=$("surface-kind"),old=surfaces.value;surfaces.replaceChildren(option("color","Unlit Color"),option("unlit_surface","Unlit Surface"),option("principled_bsdf","Principled BSDF"));
 const groups=new Map();
 for(const d of libraryNodes()){
  const {path,source,n,error}=d;
  if(error){const b=button(path+" (invalid)",()=>openCustom(path,source));b.title=error;custom.append(b);continue}
  if(n.surface){if(!["principled_bsdf","unlit_surface"].includes(n.function))surfaces.append(option(n.function,n.title));continue}
  if(![n.title,n.category,path].join(" ").toLowerCase().includes(query))continue;
  const builtin=path.startsWith("builtin/");if(builtin&&seen.has(n.title))continue;
  const pane=builtin?built:custom,key=(builtin?"b:":"c:")+n.category;
  if(!groups.has(key)){const heading=element("div","library-section-title",n.category);pane.append(heading);const group=element("div");pane.append(group);groups.set(key,group)}
  const b=button(n.title,()=>spawn((id,p)=>customNode(n,id,p)));b.title=n.description||path;b.oncontextmenu=e=>{e.preventDefault();if(builtin)window.uslProject.open(path);else openCustom(path,source)};groups.get(key).append(b);if(builtin)seen.add(n.title)
 }
 surfaces.value=old;
}
$("node-search").oninput=updatePalette;
window.addEventListener("usl:files",()=>{updatePalette();if(!$("graph-workspace").hidden){renderResources();updatePreview()}});
const starterCustom='module TintNodes\n\n# @node {"title":"Tint Strength","defaults":{"color":"vec4(1.0)","strength":"1.0"}}\ndef tint_strength(color: vec4, strength: float) -> vec4:\n    return color * strength\n';
function openCustom(path="custom/tint.usl",source=starterCustom){$("custom-path").value=path;$("custom-source").value=source;$("custom-error").textContent="";$("custom-dialog").showModal()}
$("custom-add").onclick=()=>openCustom();
$("designer-add").onclick=()=>designer.open();$("custom-import").onclick=()=>$("custom-upload").click();$("custom-upload").onchange=async e=>{const f=e.target.files[0];if(f)openCustom("custom/"+f.name,await f.text());e.target.value=""};
function migratePorts(path,defs){
 const byName=new Map(defs.map(n=>[n.function.split("::").at(-1),n]));
 for(const f of graph.functions){
  const remap=new Map();
  for(const n of f.nodes){if(n.module!==path)continue;const d=byName.get(n.function.split("::").at(-1));if(!d)continue;
   const oldInputs=n.input_ports,oldRefs=n.inputs,oldOutputs=n.outputs;
   n.inputs=d.input_ports.map(p=>{const i=oldInputs.findIndex(q=>(p.id&&q.id?p.id===q.id:p.name===q.name)&&p.type===q.type);return i<0?null:oldRefs[i]});
   n.input_ports=d.input_ports.map(p=>{const q=oldInputs.find(q=>(p.id&&q.id?p.id===q.id:p.name===q.name)&&p.type===q.type);return q&&Object.hasOwn(q,"default")?{...p,default:q.default}:p});
   for(const q of oldOutputs){const p=d.outputs.find(p=>(p.id&&q.id?p.id===q.id:p.name===q.name)&&p.type===q.type);remap.set(n.id+"."+q.name,p?.name||null)}
   n.outputs=copy(d.outputs);n.type=d.type;n.title=d.title;n.style=copy(d.style||{});n.preview=d.preview;
  }
  for(const n of f.nodes)n.inputs=n.inputs.map(r=>{if(!r)return r;const k=r[0]+"."+r[1];return remap.has(k)?remap.get(k)?[r[0],remap.get(k)]:null:r});
 }
}
$("custom-save").onclick=()=>{try{const path=$("custom-path").value,source=$("custom-source").value;if(!path.startsWith("custom/"))throw Error("Save custom modules under custom/");const defs=discoverNodes(path,source);if(Object.hasOwn(window.uslProject.files(),path)&&!confirm("Replace "+path+"?"))return;window.uslProject.put(path,source);commit(()=>migratePorts(path,defs));$("custom-dialog").close();updatePalette();status("Saved "+path+"; compiled preview validates the used node body.")}catch(e){$("custom-error").textContent=e.message}};
function showLibrary(name){libraryTab=name;for(const x of ["nodes","inputs","resources"]){$("library-"+x+"-pane").hidden=x!==name;$("library-"+x).classList.toggle("active",x===name);$("library-"+x).setAttribute("aria-selected",String(x===name))}if(name!=="nodes")renderResources()}
for(const name of ["nodes","inputs","resources"])$("library-"+name).onclick=()=>showLibrary(name);
showLibrary("nodes");
function parseValue(type,text){if(type==="texture2D")return text;if(type==="bool")return text==="true"||text==="1"||text==="True"?1:0;const parts=text.split(",").map(x=>Number(x.trim()));if(!parts.every(Number.isFinite))throw Error("Expected finite numbers");return type.startsWith("vec")?parts:parts[0]}
function inputValueControl(parent,item){
 if(item.type==="texture2D")labeled(parent,"Image",select([["","Choose image"],...material(graph).images.map(i=>[i.id,i.id])],item.value,v=>commit(()=>item.value=v)));
 else if(item.type==="bool"){const b=element("input");b.type="checkbox";b.checked=!!item.value;b.onchange=()=>commit(()=>item.value=b.checked?1:0);labeled(parent,"Value",b)}
 else field(parent,"Value",Array.isArray(item.value)?item.value.join(", "):item.value,v=>commit(()=>item.value=parseValue(item.type,v)));
 if(item.type==="float")labeled(parent,"Semantic",select(["value","time"],item.semantic||"value",v=>commit(()=>item.semantic=v)))
}
$("input-add").onclick=()=>{const name=prompt("Input identifier","Roughness");if(!name)return;const type=prompt("Type: "+inputTypes.join(", "),"float");if(!type)return;commit(()=>addInput(graph,{id:name,name,type,value:type==="texture2D"?"":type.startsWith("vec")?Array(Number(type.at(-1))).fill(0):0,semantic:"value"}))};
function usedImage(id){return graph.functions.some(f=>f.nodes.some(n=>n.op==="image"&&n.image===id))||material(graph).inputs.some(i=>i.type==="texture2D"&&i.value===id)}
function usedInput(id){return graph.functions.some(f=>f.nodes.some(n=>n.op==="material_input"&&n.input===id))}
async function renderResources(){
 const ticket=++resourceToken,m=material(graph),inputs=$("material-input-list"),images=$("image-list"),modules=$("module-list");
 inputs.replaceChildren();images.replaceChildren();modules.replaceChildren();
 for(const item of m.inputs){const row=element("div","input-row");row.append(element("strong","",item.name+" : "+item.type));inputValueControl(row,item);row.append(button("Add input node",()=>spawn((id,p)=>materialInputNode(item,id,p))),button("Remove input",()=>{if(usedInput(item.id)){status("Remove its input nodes first.");return}commit(()=>m.inputs=m.inputs.filter(i=>i.id!==item.id))}));inputs.append(row)}
 const files=window.uslProject?.files()||{},deps=graph.raw?[]:toMaterial(graph).usl;
 for(const dep of deps){const path=modulePath(dep.path),row=element("div","resource-row");row.append(element("strong","",dep.path),element("div",Object.hasOwn(files,path)?"":"resource-missing",Object.hasOwn(files,path)?"Linked":"Missing module: import the .usl file"));
 if(Object.hasOwn(files,path))row.append(button("Open module",()=>window.uslProject.open(path)));
 if(m.usl.some(d=>d.path===dep.path))row.append(button("Remove library reference",()=>{if(graph.functions.some(f=>f.nodes.some(n=>n.module&&modulePath(n.module)===path))){status("Remove dependent nodes first.");return}commit(()=>m.usl=m.usl.filter(d=>d.path!==dep.path))}));
 modules.append(row)}
 for(const image of m.images){const row=element("div","resource-row");row.append(element("strong","",image.id),element("div","",image.path));const thumb=element("img","resource-thumb");thumb.alt=image.id;thumb.hidden=true;row.append(thumb);const state=element("div","resource-missing","Loading image…");row.append(state);labeled(row,"Color space",select(["srgb","linear"],image.color_space,v=>commit(()=>image.color_space=v)));row.append(button("Sample image",()=>spawn((id,p)=>imageNode(image,id,p))),button("Relink image",()=>{relinkId=image.id;$("image-upload").click()}),button("Remove image",()=>{if(usedImage(image.id)){status("Remove its sample nodes and input references first.");return}commit(()=>m.images=m.images.filter(i=>i.id!==image.id))}));images.append(row);
  const data=await getImage(imageKey(image));if(ticket!==resourceToken)return;if(data){thumb.src=data;thumb.hidden=false;state.textContent=""}else state.textContent="Missing image pixels — relink the file";
 }
}
$("image-add").onclick=()=>{relinkId=null;$("image-upload").click()};
$("image-upload").onchange=async e=>{try{const file=e.target.files[0];if(!file)return;const data=await fileData(file),m=material(graph);if(relinkId){const image=m.images.find(i=>i.id===relinkId);if(!image)throw Error("Image reference removed");await saveImage(imageKey(image),data);renderResources();updatePreview(true)}else{let base=file.name.replace(/\.[^.]+$/,"").replace(/[^A-Za-z0-9_]/g,"_");if(!/^[A-Za-z_]/.test(base))base="image_"+base;let id=base,n=1;while(m.images.some(i=>i.id===id))id=base+"_"+n++;const image={id,path:"images/"+file.name,color_space:"srgb"};await saveImage(imageKey(image),data);commit(()=>m.images.push(image))}}catch(err){status(err.message)}finally{e.target.value="";relinkId=null}};
$("library-import").onclick=()=>$("library-upload").click();
$("library-upload").onchange=async e=>{try{const incoming={},deps=[];for(const f of e.target.files){const name=f.name,path="custom/"+name;if(!validPath(path))throw Error("Invalid library file name");const source=await f.text();discoverNodes(path,source);incoming[path]=source;deps.push({path})}if(!deps.length)return;window.uslProject.putMany(incoming);commit(()=>{const m=material(graph);for(const d of deps)if(!m.usl.some(x=>modulePath(x.path)===d.path))m.usl.push(d)});updatePalette()}catch(err){status(err.message)}finally{e.target.value=""}};
$("surface-kind").onchange=()=>{const k=$("surface-kind").value,def=libraryNodes().find(d=>d.n?.surface&&d.n.function===k)?.n;commit(()=>setSurface(graph,k,["color","unlit_surface","principled_bsdf"].includes(k)?null:def))};
$("graph-function").onchange=()=>{graph.active=$("graph-function").value;selected=pending=null;persist();render()};
function inspector(){
 const p=$("node-inspector");p.replaceChildren();const n=fn().nodes.find(n=>n.id===selected);
 if(!n){p.textContent="Select a node.";return}
 p.append(element("strong","",n.title));if(n.description)p.append(element("p","",n.description));
 if(n.module){p.append(button("Edit USL module",()=>window.uslProject.open(modulePath(n.module))));if(!n.module.startsWith("builtin/"))p.append(button("Edit node interface",()=>designer.open(modulePath(n.module),n.function.split("::").at(-1))))}
 field(p,"Title",n.title,v=>commit(()=>n.title=v));
 if(n.op==="literal")field(p,"Value (USL)",n.value,v=>commit(()=>n.value=v));
 if(n.op==="reference"||n.op==="expression")field(p,"Expression",n.expression,v=>commit(()=>n.expression=v));
 if(n.op==="code"){const area=element("textarea");area.value=n.code||"";area.onchange=()=>commit(()=>n.code=area.value);labeled(p,"Preserved USL statements",area)}
 if(n.op==="image")labeled(p,"Image",select(material(graph).images.map(i=>[i.id,i.id]),n.image,v=>commit(()=>n.image=v)));
 if(n.op==="material_input"){const item=material(graph).inputs.find(i=>i.id===n.input);if(item)inputValueControl(p,item)}
 for(const [i,port] of n.input_ports.entries()){if(!n.inputs[i])field(p,(port.label||port.name)+" default",port.default,v=>commit(()=>port.default=v||null));else p.append(button("Disconnect "+port.name,()=>commit(()=>n.inputs[i]=null)))}
 if(n.op!=="return"){p.append(button("Duplicate node",()=>duplicate(n)),button("Delete node",()=>deleteNode(n.id)))}
}
const outId=(id,port)=>"out-"+id+"-"+port;
function wires(){
 const svg=$("graph-wires"),canvas=$("graph-canvas").getBoundingClientRect();svg.replaceChildren();
 for(const n of fn().nodes)n.inputs.forEach((ref,i)=>{if(!ref)return;const a=document.getElementById(outId(ref[0],ref[1])),b=document.getElementById("in-"+n.id+"-"+i);if(!a||!b)return;
 const center=r=>({x:(r.left+r.width/2-canvas.left)/zoom,y:(r.top+r.height/2-canvas.top)/zoom}),x=center(a.getBoundingClientRect()),y=center(b.getBoundingClientRect()),d=Math.max(50,Math.abs(y.x-x.x)*.5),path=document.createElementNS("http://www.w3.org/2000/svg","path");
 path.setAttribute("d","M "+x.x+" "+x.y+" C "+(x.x+d)+" "+x.y+", "+(y.x-d)+" "+y.y+", "+y.x+" "+y.y);path.setAttribute("fill","none");path.setAttribute("stroke","#80c6ef");path.setAttribute("stroke-width","2.5");svg.append(path)});
}
function connectPending(id,i){const ref=pending;pending=null;if(ref)commit(()=>connect(graph,ref.id,id,i,ref.port))}
function render(){
 const layer=$("graph-nodes"),functionSelect=$("graph-function");functionSelect.replaceChildren(...graph.functions.map(f=>option(f.name)));functionSelect.value=graph.active;
 const output=graph.functions.find(f=>f.name==="frag")?.nodes.find(n=>n.op==="return");$("surface-kind").value=output?.function||"color";$("surface-kind").disabled=!!graph.raw;
 layer.replaceChildren();for(const n of fn().nodes){
 const item=element("article","graph-node"+(selected===n.id?" selected":""));item.dataset.nodeId=n.id;item.style.left=n.position[0]+"px";item.style.top=n.position[1]+"px";
 const title=element("div","node-title",n.title);title.title=n.description||n.title;if(/^#[0-9a-fA-F]{6}$/.test(n.style?.color||""))title.style.background=n.style.color;
 title.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();selected=n.id;inspector();const start=[e.clientX,e.clientY],old=n.position.slice();let moving=false;title.setPointerCapture(e.pointerId);
 title.onpointermove=ev=>{const dx=(ev.clientX-start[0])/zoom,dy=(ev.clientY-start[1])/zoom;if(!moving&&Math.abs(dx)+Math.abs(dy)>3){before();moving=true}if(!moving)return;n.position=[Math.max(0,old[0]+dx),Math.max(0,old[1]+dy)];item.style.left=n.position[0]+"px";item.style.top=n.position[1]+"px";wires()};
 title.onpointerup=title.onpointercancel=()=>{title.onpointermove=null;title.onpointerup=null;title.onpointercancel=null;persist();render()}};
 item.append(title);const body=element("div","node-body");
 for(const port of n.outputs){const row=element("div","node-port out"),socket=button("●",()=>{pending={id:n.id,port:port.name};selected=n.id;status("Select a compatible input socket.");render()});
 socket.id=outId(n.id,port.name);socket.title="Connect "+port.type+" output";socket.setAttribute("aria-label","Output "+n.title+(n.outputs.length>1?" "+port.name:""));
 if(pending?.id===n.id&&pending.port===port.name)socket.classList.add("pending");
 socket.draggable=true;socket.ondragstart=e=>{pending={id:n.id,port:port.name};e.dataTransfer.setData("text/plain",n.id+"."+port.name);e.dataTransfer.effectAllowed="link"};
 row.append(element("span","node-output-label",n.outputs.length>1?(port.label||port.name)+" : "+port.type:port.type),socket);body.append(row)}
 n.input_ports.forEach((p,i)=>{const row=element("div","node-port"),socket=button("●",()=>{selected=n.id;if(pending)connectPending(n.id,i);else if(n.inputs[i])commit(()=>n.inputs[i]=null);else render()});socket.id="in-"+n.id+"-"+i;socket.title=p.type+" input; click connected input to disconnect";socket.setAttribute("aria-label",n.title+" input "+p.name);
 socket.ondragover=e=>{if(pending){e.preventDefault();e.dataTransfer.dropEffect="link"}};socket.ondrop=e=>{e.preventDefault();connectPending(n.id,i)};
 if(n.inputs[i])socket.classList.add("connected");row.append(socket,element("span","",p.label||p.name),element("span","node-type",p.type));body.append(row)});
 if(n.op==="literal")field(body,"Value",n.value,v=>commit(()=>n.value=v));
 if(n.op!=="return"&&n.outputs.some(p=>["float","int","uint","bool","vec2","vec3","vec4"].includes(p.type))){const mode=typeof n.preview==="string"?n.preview:n.preview?.mode;if(mode!=="off"&&n.preview!==false){const d=element("details","node-preview");d.open=!!n.previewOpen;d.append(element("summary","","Output preview"));const ports=n.outputs.filter(p=>["float","int","uint","bool","vec2","vec3","vec4"].includes(p.type));const port=ports.find(p=>p.name===n.previewPort)||ports.find(p=>p.name===n.preview?.output)||ports[0];if(ports.length>1)d.append(select(ports.map(p=>[p.name,p.label||p.name]),port.name,v=>{n.previewPort=v;persist();render()}));const c=element("canvas","node-thumbnail");c.width=c.height=96;c.dataset.nodeId=n.id;c.dataset.port=port.name;c.dataset.mode=mode||"color";d.append(c);d.ontoggle=()=>{if(n.previewOpen===d.open)return;n.previewOpen=d.open;persist();wires();updateNodePreviews()};body.append(d)}}
 item.append(body);layer.append(item)}
 const maxX=Math.max(1800,...fn().nodes.map(n=>n.position[0]+300)),maxY=Math.max(1100,...fn().nodes.map(n=>n.position[1]+400));$("graph-canvas").style.width=maxX+"px";$("graph-canvas").style.height=maxY+"px";$("graph-scale").style.width=maxX*zoom+"px";$("graph-scale").style.height=maxY*zoom+"px";
 inspector();wires();$("graph-undo").disabled=!undo.length;$("graph-redo").disabled=!redo.length;
 if(libraryTab!=="nodes")renderResources();updatePreview();updateNodePreviews();if($("graph-source-toggle").checked)updateSource()
}
$("graph-undo").onclick=()=>{if(!undo.length)return;redo.push(copy(graph));graph=undo.pop();selected=pending=null;persist();updatePalette();render()};
$("graph-redo").onclick=()=>{if(!redo.length)return;undo.push(copy(graph));graph=redo.pop();selected=pending=null;persist();updatePalette();render()};
function emit(compile){try{const source=generate(graph);window.dispatchEvent(new CustomEvent("usl:generated",{detail:{source,compile}}));status("Generated graph.usl")}catch(e){status(e.message)}}
$("graph-generate").onclick=()=>emit(false);$("graph-compile").onclick=()=>emit(true);
function download(name,value){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));const a=element("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
$("graph-export").onclick=()=>{try{download("Material.material",toMaterial(graph))}catch(e){status(e.message)}};
function replaceGraph(next){commit(()=>{graph=next;selected=pending=null;for(const f of graph.functions){const x=Math.min(0,...f.nodes.map(n=>n.position[0])),y=Math.min(0,...f.nodes.map(n=>n.position[1]));if(x||y)for(const n of f.nodes)n.position=[n.position[0]-x+20,n.position[1]-y+20]}});updatePalette();render();frameAll()}
$("graph-import").onclick=()=>$("graph-upload").click();$("graph-upload").onchange=async e=>{try{const f=e.target.files[0];if(f){const next=fromMaterial(JSON.parse(await f.text()));if(confirm("Replace current graph?"))replaceGraph(next)}}catch(err){status(err.message)}finally{e.target.value=""}};
$("graph-new").onclick=()=>{if(confirm("Replace current material with a new graph?"))replaceGraph(newGraph())};
$("sample-material").onchange=async e=>{try{const name=e.target.value;if(!name)return;if(!confirm("Load "+name+" sample?"))return;const next=fromMaterial(sampleMaterials[name]);if(name==="Reference"){const blob=await (await fetch("./builtin/reference.png")).blob(),data=await fileData(blob);await saveImage(imageKey(material(next).images[0]),data)}replaceGraph(next)}catch(err){status(err.message)}finally{e.target.value=""}};
$("bundle-export").onclick=async()=>{try{const doc=toMaterial(graph),images=await collectImages(doc.images),files=window.uslProject.files();download("Material.usl-bundle.json",{format:"usl.studio.bundle",version:1,material:doc,files,images})}catch(err){status(err.message)}};
$("bundle-import").onclick=()=>$("bundle-upload").click();$("bundle-upload").onchange=async e=>{try{const f=e.target.files[0];if(!f)return;const b=JSON.parse(await f.text());if(b.format!=="usl.studio.bundle"||b.version!==1)throw Error("Invalid material bundle");const next=fromMaterial(b.material);if(!confirm("Import material and merge its project files?"))return;for(const i of material(next).images)if(b.images?.[i.id])await saveImage(imageKey(i),b.images[i.id]);if(Object.keys(b.files||{}).length)window.uslProject.putMany(b.files);replaceGraph(next)}catch(err){status(err.message)}finally{e.target.value=""}};
document.addEventListener("keydown",e=>{if(e.key==="Escape"){pending=null;status("");if(!$("graph-workspace").hidden)render()}});window.addEventListener("resize",()=>{if(!$("graph-workspace").hidden)wires()});
function deleteNode(id){if(fn().nodes.find(n=>n.id===id)?.op==="return")return;commit(()=>{const f=fn();f.nodes=f.nodes.filter(x=>x.id!==id);f.sequence=f.sequence.filter(x=>x!==id);for(const n of f.nodes)n.inputs=n.inputs.map(r=>r?.[0]===id?null:r);selected=null})}
function duplicate(n){if(!n||n.op==="return")return;commit(()=>{const next=copy(n);next.id=nextId();next.position=[n.position[0]+30,n.position[1]+45];const ids=new Set(fn().nodes.map(x=>x.id));next.inputs=next.inputs.map(r=>r&&ids.has(r[0])?r:null);fn().nodes.push(next);selected=next.id})}
function setZoom(value){zoom=Math.max(.2,Math.min(2,value));$("graph-canvas").style.transform="scale("+zoom+")";$("graph-scale").style.width=$("graph-canvas").offsetWidth*zoom+"px";$("graph-scale").style.height=$("graph-canvas").offsetHeight*zoom+"px";$("graph-zoom-label").textContent=Math.round(zoom*100)+"%";wires()}
function frameAll(){const nodes=fn().nodes,view=$("graph-viewport");if(!nodes.length)return;const minX=Math.min(...nodes.map(n=>n.position[0])),minY=Math.min(...nodes.map(n=>n.position[1])),maxX=Math.max(...nodes.map(n=>n.position[0]+205)),maxY=Math.max(...nodes.map(n=>n.position[1]+Math.max(150,n.input_ports.length*29+80)));setZoom(Math.min(1.25,(view.clientWidth-24)/(maxX-minX),(view.clientHeight-24)/(maxY-minY)));view.scrollLeft=Math.max(0,minX*zoom-12);view.scrollTop=Math.max(0,minY*zoom-12)}
$("graph-frame").onclick=frameAll;$("graph-zoom-out").onclick=()=>setZoom(zoom/1.2);$("graph-zoom-in").onclick=()=>setZoom(zoom*1.2);
$("graph-arrange").onclick=()=>commit(()=>{const map=new Map(fn().nodes.map(n=>[n.id,n])),depth=new Map(),counts=new Map();function level(n){if(!depth.has(n.id))depth.set(n.id,Math.max(0,...n.inputs.filter(Boolean).map(r=>level(map.get(r[0]))+1)));return depth.get(n.id)}for(const n of fn().nodes){const d=level(n),row=counts.get(d)||0;counts.set(d,row+1);n.position=[30+d*240,30+row*230]}});
const view=$("graph-viewport");view.addEventListener("wheel",e=>{if(e.ctrlKey||e.metaKey){e.preventDefault();setZoom(zoom*(e.deltaY<0?1.1:1/1.1))}},{passive:false});
view.addEventListener("pointerdown",e=>{if(e.button!==1)return;e.preventDefault();const start=[e.clientX,e.clientY,view.scrollLeft,view.scrollTop];view.setPointerCapture(e.pointerId);const move=x=>{view.scrollLeft=start[2]+start[0]-x.clientX;view.scrollTop=start[3]+start[1]-x.clientY};const done=()=>{view.removeEventListener("pointermove",move);view.removeEventListener("pointerup",done);view.removeEventListener("pointercancel",done)};view.addEventListener("pointermove",move);view.addEventListener("pointerup",done);view.addEventListener("pointercancel",done)});
document.addEventListener("keydown",e=>{if($("graph-workspace").hidden||$("custom-dialog").open||["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName))return;const n=fn().nodes.find(x=>x.id===selected),key=e.key.toLowerCase();if(key==="f"){e.preventDefault();frameAll()}else if(key==="delete"&&n){e.preventDefault();deleteNode(n.id)}else if(e.ctrlKey||e.metaKey){if(key==="d"&&n){e.preventDefault();duplicate(n)}else if(key==="c"&&n&&n.op!=="return"){e.preventDefault();clipboard=copy(n)}else if(key==="v"&&clipboard){e.preventDefault();duplicate(clipboard)}else if(key==="z"){e.preventDefault();$(e.shiftKey?"graph-redo":"graph-undo").click()}else if(key==="y"){e.preventDefault();$("graph-redo").click()}}});
function updateSource(){try{$("graph-source-text").textContent=generate(graph)}catch(e){$("graph-source-text").textContent=e.message}}
$("graph-source-toggle").onchange=()=>{$("graph-source-text").hidden=!$("graph-source-toggle").checked;if($("graph-source-toggle").checked)updateSource()};
$("animate-inputs").onchange=()=>updatePreview(true);
function updatePreview(force=false){if($("graph-workspace").hidden)return;if(graph.raw){preview?.pause();$("preview-status").textContent="Raw shader graph — Generate USL and use the code preview.";return}if(!preview)preview=createPreview($("material-preview"),$("preview-status"),$("preview-mesh"),$("preview-lit"),$("preview-reset"));preview.update(graph,window.uslProject?.files()||{}, {animate:$("animate-inputs").checked,force})}
updatePalette();

function updateNodePreviews(){
 if($("graph-workspace").hidden||graph.raw||graph.active!=="frag"||!$("node-previews-toggle").checked){nodePreviews?.pause();return}
 const targets=[...document.querySelectorAll(".node-preview[open] .node-thumbnail")].slice(0,64).map(c=>({id:c.dataset.nodeId,port:c.dataset.port,mode:c.dataset.mode,canvas:c}));
 if(!targets.length){nodePreviews?.pause();return}
 if(!nodePreviews)nodePreviews=createNodePreviews($("node-preview-status"));
 nodePreviews.update(graph,window.uslProject.files(),targets,$("animate-inputs").checked);
}
$("node-previews-toggle").onchange=updateNodePreviews;

const designer=installDesigner({getFiles:()=>window.uslProject.files(),library:libraryNodes,save(path,source){const defs=discoverNodes(path,source);window.uslProject.put(path,source);commit(()=>migratePorts(path,defs));updatePalette();status("Validated and saved "+path)}});

window.addEventListener("usl:import-graph",async e=>{try{const next=await importSourceGraph(e.detail.source,e.detail.path,window.uslProject.files());if(!confirm("Open source in the graph workspace?"))return;tab(true);replaceGraph(next);status("Imported USL source graph")}catch(err){alert(err.message)}});
$("graph-export-usl").onclick=async()=>{try{const source=await exportSourceGraph(graph);const url=URL.createObjectURL(new Blob([source],{type:"text/plain"}));const a=element("a");a.href=url;a.download="graph.usl";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){status(e.message)}};
