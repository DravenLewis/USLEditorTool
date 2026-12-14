import {palette,newGraph,activeFunction,makeNode,customNode,validate,connect,generate,toMaterial,fromMaterial,material,inputTypes,addInput,setSurface,activateOutput,addOutput,imageNode,materialInputNode,modulePath,validPath} from "./graph-model.js";
import {discoverNodes} from "./custom-nodes.js";
import {createPreview} from "./preview.js";
import {createNodePreviews} from "./node-previews.js";
import {installDesigner} from "./node-designer.js";
import {importSourceGraph,exportSourceGraph} from "./source-graph.js";
import {sampleMaterials} from "./builtin-library.js";
import {getImage,saveImage,fileData,collectImages,imageKey} from "./asset-store.js";
const $=id=>document.getElementById(id),key="usl-studio-graph-v1",copy=x=>JSON.parse(JSON.stringify(x));
let graph;try{graph=JSON.parse(localStorage.getItem(key));validate(graph)}catch{graph=newGraph()}
let selected=null,multi=new Set(),pending=null,undo=[],redo=[],serial=0,zoom=1,clipboard=null,preview=null,nodePreviews=null,libraryTab="nodes",relinkId=null,resourceToken=0;
const fn=()=>activeFunction(graph),status=t=>$("graph-status").textContent=t;
function persist(){try{localStorage.setItem(key,JSON.stringify(graph))}catch{status("Local save unavailable; export material.")}}
function before(){undo.push({graph:copy(graph)});if(undo.length>50)undo.shift();redo=[]}
function commit(action,filesBefore=null){const previous=copy(graph);try{action();validate(graph);undo.push({graph:previous,files:filesBefore});if(undo.length>50)undo.shift();redo=[];persist();status("");render();return true}catch(e){graph=previous;if(filesBefore)window.uslProject.restore(filesBefore);render();status(e.message);return false}}
function tab(isGraph){$("code-workspace").hidden=isGraph;$("graph-workspace").hidden=!isGraph;$("code-tab").setAttribute("aria-selected",String(!isGraph));$("graph-tab").setAttribute("aria-selected",String(isGraph));if(isGraph){updatePalette();render();requestAnimationFrame(wires)}else{preview?.pause();nodePreviews?.pause()}window.dispatchEvent(new CustomEvent("usl:workspace",{detail:{graph:isGraph}}))}
$("code-tab").onclick=()=>tab(false);$("graph-tab").onclick=()=>tab(true);
function element(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e}
function button(text,action){const b=element("button","",text);b.type="button";b.onclick=action;return b}
function option(value,label=value){const o=element("option","",label);o.value=value;return o}
function select(values,value,change){const s=element("select");for(const v of values)s.append(Array.isArray(v)?option(v[0],v[1]):option(v));s.value=value;s.onchange=()=>change(s.value);return s}
function labeled(parent,label,input){const l=element("label","",label);l.append(input);parent.append(l);return input}
function field(parent,label,value,action,kind="text"){const input=element("input");input.type=kind;input.value=value??"";input.onchange=()=>action(input.value);return labeled(parent,label,input)}
function nextId(){let id;do{id="node_"+(++serial)}while(fn().nodes.some(n=>n.id===id));return id}
function spawn(factory){const added=commit(()=>{const id=nextId(),p=[50+(fn().nodes.length%5)*210,50+Math.floor(fn().nodes.length/5)*180];fn().nodes.push(factory(id,p));selected=id;multi=new Set([id])});if(added)window.dispatchEvent(new Event("usl:node-added"))}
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
$("custom-save").onclick=()=>{try{const path=$("custom-path").value,source=$("custom-source").value;if(!path.startsWith("custom/"))throw Error("Save custom modules under custom/");const defs=discoverNodes(path,source);if(Object.hasOwn(window.uslProject.files(),path)&&!confirm("Replace "+path+"?"))return;const previousFiles=window.uslProject.files();window.uslProject.put(path,source);if(!commit(()=>migratePorts(path,defs),previousFiles))return;$("custom-dialog").close();updatePalette();status("Saved "+path+"; compiled preview validates the used node body.")}catch(e){$("custom-error").textContent=e.message}};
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
 for(const item of m.inputs){const row=element("div","input-row");row.append(element("strong","",item.name+" : "+item.type));field(row,"Display name",item.name,v=>commit(()=>{item.name=v;for(const f of graph.functions)for(const n of f.nodes)if(n.op==="material_input"&&n.input===item.id)n.title=v}));inputValueControl(row,item);row.append(button("Add input node",()=>spawn((id,p)=>materialInputNode(item,id,p))),button("Remove input",()=>{if(usedInput(item.id)){status("Remove its input nodes first.");return}commit(()=>m.inputs=m.inputs.filter(i=>i.id!==item.id))}));inputs.append(row)}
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
$("surface-kind").onchange=()=>{const k=$("surface-kind").value,def=libraryNodes().find(d=>d.n?.surface&&d.n.function===k)?.n;commit(()=>setSurface(graph,k,["color","unlit_surface","principled_bsdf"].includes(k)?null:def,fn().nodes.find(n=>n.id===selected&&n.op==="return")?.id||null))};
$("graph-function").onchange=()=>{graph.active=$("graph-function").value;selected=pending=null;multi.clear();persist();render()};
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
 if(n.op==="material_input"){const item=material(graph).inputs.find(i=>i.id===n.input);if(item){labeled(p,"Input",select(material(graph).inputs.filter(i=>i.type===n.type).map(i=>[i.id,i.name]),n.input,v=>commit(()=>{n.input=v;n.title=material(graph).inputs.find(i=>i.id===v).name})));inputValueControl(p,item)}}
 for(const [i,port] of n.input_ports.entries()){if(!n.inputs[i])field(p,(port.label||port.name)+" default",port.default,v=>commit(()=>port.default=v||null));else p.append(button("Disconnect "+port.name,()=>commit(()=>n.inputs[i]=null)))}
 if(n.op!=="return"){p.append(button("Duplicate node",()=>duplicate(n)),button("Delete node",()=>deleteNode(n.id)))}else if(!graph.raw){const active=fn().sequence.includes(n.id);p.append(element("p","",active?"Active surface output":"Inactive surface output"));if(!active){p.append(button("Make active output",()=>commit(()=>activateOutput(graph,n.id))),button("Remove output",()=>commit(()=>fn().nodes=fn().nodes.filter(x=>x.id!==n.id))))}}
}
const outId=(id,port)=>"out-"+id+"-"+port;
function wires(){
 const svg=$("graph-wires"),canvas=$("graph-canvas").getBoundingClientRect();svg.replaceChildren();
 for(const n of fn().nodes)n.inputs.forEach((ref,i)=>{if(!ref)return;const a=document.getElementById(outId(ref[0],ref[1])),b=document.getElementById("in-"+n.id+"-"+i);if(!a||!b)return;
 const center=r=>({x:(r.left+r.width/2-canvas.left)/zoom,y:(r.top+r.height/2-canvas.top)/zoom}),x=center(a.getBoundingClientRect()),y=center(b.getBoundingClientRect()),d=Math.max(50,Math.abs(y.x-x.x)*.5),path=document.createElementNS("http://www.w3.org/2000/svg","path");
 path.setAttribute("d","M "+x.x+" "+x.y+" C "+(x.x+d)+" "+x.y+", "+(y.x-d)+" "+y.y+", "+y.x+" "+y.y);path.setAttribute("fill","none");path.setAttribute("stroke","#80c6ef");path.setAttribute("stroke-width","2.5");path.classList.add("graph-wire");path.style.pointerEvents="stroke";path.onclick=e=>{if(e.altKey){e.stopPropagation();commit(()=>n.inputs[i]=null)}};path.ondblclick=e=>{e.stopPropagation();const pos=[Math.max(0,(e.clientX-canvas.left)/zoom-80),Math.max(0,(e.clientY-canvas.top)/zoom-20)],type=n.input_ports[i].type;commit(()=>{const id=nextId(),node={id,op:"reroute",title:"Reroute",type,inputs:[ref],input_ports:[{name:"Value",type}],outputs:[{name:"value",type}],position:pos};fn().nodes.push(node);n.inputs[i]=[id,"value"];selected=id;multi=new Set([id])})};svg.append(path)});drawOverview();
}
function connectPending(id,i){const ref=pending;pending=null;if(ref)commit(()=>connect(graph,ref.id,id,i,ref.port))}
function render(){
 const layer=$("graph-nodes"),functionSelect=$("graph-function");functionSelect.replaceChildren(...graph.functions.map(f=>option(f.name)));functionSelect.value=graph.active;
 const frag=graph.functions.find(f=>f.name==="frag"),output=frag?.nodes.find(n=>n.id===selected&&n.op==="return")||frag?.nodes.find(n=>n.op==="return"&&frag.sequence.includes(n.id));$("surface-kind").value=output?.function||"color";$("surface-kind").disabled=!!graph.raw;
 layer.replaceChildren();for(const n of fn().nodes){
 const item=element("article","graph-node"+(selected===n.id||multi.has(n.id)?" selected":""));if(Number.isInteger(n.style?.width))item.style.width=Math.max(185,Math.min(480,n.style.width))+"px";item.dataset.nodeId=n.id;item.style.left=n.position[0]+"px";item.style.top=n.position[1]+"px";
 const title=element("div","node-title",n.op==="return"&&!graph.raw&&fn().sequence.includes(n.id)?"● "+n.title:n.title);title.title=n.description||n.title;if(/^#[0-9a-fA-F]{6}$/.test(n.style?.color||""))title.style.background=n.style.color;
 title.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();if(e.ctrlKey||e.metaKey||e.shiftKey){if(multi.has(n.id))multi.delete(n.id);else multi.add(n.id);selected=multi.has(n.id)?n.id:[...multi].at(-1)||null;render();return}
 if(!multi.has(n.id))multi=new Set([n.id]);selected=n.id;inspector();for(const el of document.querySelectorAll(".graph-node"))el.classList.toggle("selected",multi.has(el.dataset.nodeId));const start=[e.clientX,e.clientY],group=fn().nodes.filter(x=>multi.has(x.id)).map(x=>[x,x.position.slice()]);let moving=false;title.setPointerCapture(e.pointerId);
 title.onpointermove=ev=>{const dx=(ev.clientX-start[0])/zoom,dy=(ev.clientY-start[1])/zoom;if(!moving&&Math.abs(dx)+Math.abs(dy)>3){before();moving=true}if(!moving)return;for(const [x,old] of group){x.position=[Math.max(0,old[0]+dx),Math.max(0,old[1]+dy)];const node=document.querySelector('.graph-node[data-node-id="'+x.id+'"]');if(node){node.style.left=x.position[0]+"px";node.style.top=x.position[1]+"px"}}wires()};
 title.onpointerup=title.onpointercancel=()=>{title.onpointermove=null;title.onpointerup=null;title.onpointercancel=null;persist();render()}};
 title.ondblclick=()=>{if(n.module)window.uslProject.open(modulePath(n.module))};
 item.append(title);const body=element("div","node-body");
 for(const port of n.outputs){const row=element("div","node-port out"),socket=button("●",()=>{pending={id:n.id,port:port.name};selected=n.id;status("Select a compatible input socket.");render()});
 socket.id=outId(n.id,port.name);socket.title="Connect "+port.type+" output";socket.setAttribute("aria-label","Output "+n.title+(n.outputs.length>1&&port.name!=="value"?" "+port.name:""));
 if(pending?.id===n.id&&pending.port===port.name)socket.classList.add("pending");
 socket.draggable=true;socket.ondragstart=e=>{pending={id:n.id,port:port.name};e.dataTransfer.setData("text/plain",n.id+"."+port.name);e.dataTransfer.effectAllowed="link"};
 row.append(element("span","node-output-label",n.outputs.length>1?(port.label||port.name)+" : "+port.type:port.type),socket);body.append(row)}
 n.input_ports.forEach((p,i)=>{const row=element("div","node-port"),socket=button("●",()=>{selected=n.id;if(pending)connectPending(n.id,i);else if(n.inputs[i])commit(()=>n.inputs[i]=null);else render()});socket.addEventListener("pointerdown",e=>{if(e.altKey&&n.inputs[i]){e.preventDefault();commit(()=>n.inputs[i]=null)}});socket.id="in-"+n.id+"-"+i;socket.title=p.type+" input; click connected input to disconnect";socket.setAttribute("aria-label",n.title+" input "+p.name);
 socket.ondragover=e=>{if(pending){e.preventDefault();e.dataTransfer.dropEffect="link"}};socket.ondrop=e=>{e.preventDefault();connectPending(n.id,i)};
 if(n.inputs[i])socket.classList.add("connected");row.append(socket,element("span","",p.label||p.name),element("span","node-type",p.type));body.append(row)});
 if(n.op==="literal"){field(body,"Value",n.value,v=>commit(()=>n.value=v));inlineVector(body,n)}
 if(n.op!=="return"&&n.outputs.some(p=>["float","int","uint","bool","vec2","vec3","vec4"].includes(p.type))){const mode=typeof n.preview==="string"?n.preview:n.preview?.mode;if(mode!=="off"&&n.preview!==false){const d=element("details","node-preview");d.open=!!n.previewOpen;d.append(element("summary","","Output preview"));const ports=n.outputs.filter(p=>["float","int","uint","bool","vec2","vec3","vec4"].includes(p.type));const port=ports.find(p=>p.name===n.previewPort)||ports.find(p=>p.name===n.preview?.output)||ports[0];if(ports.length>1)d.append(select(ports.map(p=>[p.name,p.label||p.name]),port.name,v=>{n.previewPort=v;persist();render()}));const c=element("canvas","node-thumbnail");c.width=c.height=96;c.dataset.nodeId=n.id;c.dataset.port=port.name;c.dataset.mode=mode||"color";d.append(c);d.ontoggle=()=>{if(n.previewOpen===d.open)return;n.previewOpen=d.open;persist();wires();updateNodePreviews()};body.append(d)}}
 if(n.style?.subtitle)body.append(element("div","node-subtitle",n.style.subtitle));item.append(body);layer.append(item)}
 const maxX=Math.max(1800,...fn().nodes.map(n=>n.position[0]+300)),maxY=Math.max(1100,...fn().nodes.map(n=>n.position[1]+400));$("graph-canvas").style.width=maxX+"px";$("graph-canvas").style.height=maxY+"px";$("graph-scale").style.width=maxX*zoom+"px";$("graph-scale").style.height=maxY*zoom+"px";
 inspector();wires();$("graph-undo").disabled=!undo.length;$("graph-redo").disabled=!redo.length;
 if(libraryTab!=="nodes")renderResources();updatePreview();updateNodePreviews();if($("graph-source-toggle").checked)updateSource()
}
$("graph-undo").onclick=()=>{if(!undo.length)return;const previous=undo.pop();redo.push({graph:copy(graph),files:previous.files?window.uslProject.files():null});graph=previous.graph;if(previous.files)window.uslProject.restore(previous.files);selected=pending=null;multi.clear();persist();updatePalette();render()};
$("graph-redo").onclick=()=>{if(!redo.length)return;const next=redo.pop();undo.push({graph:copy(graph),files:next.files?window.uslProject.files():null});graph=next.graph;if(next.files)window.uslProject.restore(next.files);selected=pending=null;multi.clear();persist();updatePalette();render()};
function emit(compile){try{const source=generate(graph);window.dispatchEvent(new CustomEvent("usl:generated",{detail:{source,compile}}));status("Generated graph.usl")}catch(e){status(e.message)}}
$("graph-generate").onclick=()=>emit(false);$("graph-compile").onclick=()=>emit(true);
function download(name,value){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));const a=element("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
$("graph-export").onclick=()=>{try{download("Material.material",toMaterial(graph))}catch(e){status(e.message)}};
function replaceGraph(next){commit(()=>{graph=next;selected=pending=null;multi.clear();for(const f of graph.functions){const x=Math.min(0,...f.nodes.map(n=>n.position[0])),y=Math.min(0,...f.nodes.map(n=>n.position[1]));if(x||y)for(const n of f.nodes)n.position=[n.position[0]-x+20,n.position[1]-y+20]}});updatePalette();render();frameAll()}
$("graph-import").onclick=()=>$("graph-upload").click();$("graph-upload").onchange=async e=>{try{const f=e.target.files[0];if(f){const next=fromMaterial(JSON.parse(await f.text()));if(confirm("Replace current graph?"))replaceGraph(next)}}catch(err){status(err.message)}finally{e.target.value=""}};
$("graph-new").onclick=()=>{if(confirm("Replace current material with a new graph?"))replaceGraph(newGraph())};
$("sample-material").onchange=async e=>{try{const name=e.target.value;if(!name)return;if(!confirm("Load "+name+" sample?"))return;const next=fromMaterial(sampleMaterials[name]);if(name==="Reference"){const blob=await (await fetch("./builtin/reference.png")).blob(),data=await fileData(blob);await saveImage(imageKey(material(next).images[0]),data)}replaceGraph(next)}catch(err){status(err.message)}finally{e.target.value=""}};
$("bundle-export").onclick=async()=>{try{const doc=toMaterial(graph),images=await collectImages(doc.images),files=window.uslProject.files();download("Material.usl-bundle.json",{format:"usl.studio.bundle",version:1,material:doc,files,images})}catch(err){status(err.message)}};
$("bundle-import").onclick=()=>$("bundle-upload").click();$("bundle-upload").onchange=async e=>{try{const f=e.target.files[0];if(!f)return;const b=JSON.parse(await f.text());if(b.format!=="usl.studio.bundle"||b.version!==1)throw Error("Invalid material bundle");const next=fromMaterial(b.material);if(!confirm("Import material and merge its project files?"))return;for(const i of material(next).images)if(b.images?.[i.id])await saveImage(imageKey(i),b.images[i.id]);if(Object.keys(b.files||{}).length)window.uslProject.putMany(b.files);replaceGraph(next)}catch(err){status(err.message)}finally{e.target.value=""}};
document.addEventListener("keydown",e=>{if(e.key==="Escape"){pending=null;status("");if(!$("graph-workspace").hidden)render()}});window.addEventListener("resize",()=>{if(!$("graph-workspace").hidden)wires()});
function deleteNode(id){deleteNodes(new Set([id]))}
function deleteNodes(ids){const remove=new Set(fn().nodes.filter(n=>ids.has(n.id)&&n.op!=="return").map(n=>n.id));if(!remove.size)return;commit(()=>{const f=fn();f.nodes=f.nodes.filter(x=>!remove.has(x.id));f.sequence=f.sequence.filter(x=>!remove.has(x));for(const n of f.nodes)n.inputs=n.inputs.map(r=>remove.has(r?.[0])?null:r);selected=null;multi.clear()})}
function duplicate(n){if(!n||n.op==="return")return;commit(()=>{const next=copy(n);next.id=nextId();next.position=[n.position[0]+30,n.position[1]+45];const ids=new Set(fn().nodes.map(x=>x.id));next.inputs=next.inputs.map(r=>r&&ids.has(r[0])?r:null);fn().nodes.push(next);selected=next.id})}
function setZoom(value){zoom=Math.max(.2,Math.min(2,value));$("graph-canvas").style.transform="scale("+zoom+")";$("graph-scale").style.width=$("graph-canvas").offsetWidth*zoom+"px";$("graph-scale").style.height=$("graph-canvas").offsetHeight*zoom+"px";$("graph-zoom-label").textContent=Math.round(zoom*100)+"%";wires()}
function frameAll(){const nodes=fn().nodes,view=$("graph-viewport");if(!nodes.length)return;const minX=Math.min(...nodes.map(n=>n.position[0])),minY=Math.min(...nodes.map(n=>n.position[1])),maxX=Math.max(...nodes.map(n=>n.position[0]+205)),maxY=Math.max(...nodes.map(n=>n.position[1]+Math.max(150,n.input_ports.length*29+80)));setZoom(Math.min(1.25,(view.clientWidth-24)/(maxX-minX),(view.clientHeight-24)/(maxY-minY)));view.scrollLeft=Math.max(0,minX*zoom-12);view.scrollTop=Math.max(0,minY*zoom-12)}
$("graph-frame").onclick=frameAll;$("graph-zoom-out").onclick=()=>setZoom(zoom/1.2);$("graph-zoom-in").onclick=()=>setZoom(zoom*1.2);
$("graph-arrange").onclick=()=>commit(()=>{const map=new Map(fn().nodes.map(n=>[n.id,n])),depth=new Map(),counts=new Map();function level(n){if(!depth.has(n.id))depth.set(n.id,Math.max(0,...n.inputs.filter(Boolean).map(r=>level(map.get(r[0]))+1)));return depth.get(n.id)}for(const n of fn().nodes){const d=level(n),row=counts.get(d)||0;counts.set(d,row+1);n.position=[30+d*240,30+row*230]}});
const view=$("graph-viewport");view.addEventListener("wheel",e=>{if(!e.target.closest("input,select,textarea")){e.preventDefault();const r=view.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,a=(view.scrollLeft+x)/zoom,b=(view.scrollTop+y)/zoom;setZoom(zoom*(e.deltaY<0?1.1:1/1.1));view.scrollLeft=a*zoom-x;view.scrollTop=b*zoom-y}},{passive:false});
view.addEventListener("pointerdown",e=>{if(e.button!==1)return;e.preventDefault();const start=[e.clientX,e.clientY,view.scrollLeft,view.scrollTop];view.setPointerCapture(e.pointerId);const move=x=>{view.scrollLeft=start[2]+start[0]-x.clientX;view.scrollTop=start[3]+start[1]-x.clientY};const done=()=>{view.removeEventListener("pointermove",move);view.removeEventListener("pointerup",done);view.removeEventListener("pointercancel",done)};view.addEventListener("pointermove",move);view.addEventListener("pointerup",done);view.addEventListener("pointercancel",done)});
document.addEventListener("keydown",e=>{if($("graph-workspace").hidden||$("custom-dialog").open||$("node-designer").open||["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName))return;const n=fn().nodes.find(x=>x.id===selected),key=e.key.toLowerCase(),ids=multi.size?multi:new Set(n?[n.id]:[]);if(key==="f"){e.preventDefault();frameNodes(ids)}else if(key==="home"){e.preventDefault();frameAll()}else if(key==="tab"){e.preventDefault();showLibrary("nodes");$("node-search").focus()}else if(key==="delete"&&ids.size){e.preventDefault();deleteNodes(ids)}else if(e.ctrlKey||e.metaKey){if(key==="a"){e.preventDefault();multi=new Set(fn().nodes.map(n=>n.id));selected=[...multi].at(-1);render()}else if(key==="d"&&ids.size){e.preventDefault();pasteNodes(fn().nodes.filter(n=>ids.has(n.id)&&n.op!=="return"),true)}else if(key==="c"&&ids.size){e.preventDefault();clipboard=copy(fn().nodes.filter(n=>ids.has(n.id)&&n.op!=="return"))}else if(key==="v"&&clipboard){e.preventDefault();pasteNodes(clipboard,false)}else if(key==="z"){e.preventDefault();$(e.shiftKey?"graph-redo":"graph-undo").click()}else if(key==="y"){e.preventDefault();$("graph-redo").click()}}});
function pasteNodes(nodes,keepExternal){if(!nodes.length)return;commit(()=>{const map=new Map();for(const n of nodes)map.set(n.id,nextId());const present=new Set(fn().nodes.map(n=>n.id));for(const n of nodes){const c=copy(n);c.id=map.get(n.id);c.position=[n.position[0]+35,n.position[1]+45];c.inputs=c.inputs.map(r=>r?(map.has(r[0])?[map.get(r[0]),r[1]]:keepExternal&&present.has(r[0])?r:null):null);fn().nodes.push(c)}multi=new Set(map.values());selected=[...multi].at(-1)})}
function frameNodes(ids){if(!ids.size){frameAll();return}const nodes=fn().nodes.filter(n=>ids.has(n.id)),v=$("graph-viewport");if(!nodes.length)return;const minX=Math.min(...nodes.map(n=>n.position[0])),minY=Math.min(...nodes.map(n=>n.position[1])),maxX=Math.max(...nodes.map(n=>n.position[0]+240)),maxY=Math.max(...nodes.map(n=>n.position[1]+Math.max(170,n.input_ports.length*29+80)));setZoom(Math.min(1.25,(v.clientWidth-24)/(maxX-minX),(v.clientHeight-24)/(maxY-minY)));v.scrollLeft=Math.max(0,minX*zoom-12);v.scrollTop=Math.max(0,minY*zoom-12)}
function inlineVector(body,n){if(!/^vec[234]$/.test(n.type))return;const count=Number(n.type.at(-1)),match=new RegExp("^"+n.type+"\\((.*)\\)$").exec(String(n.value).trim());if(!match)return;let values=match[1].split(",").map(s=>s.trim());if(values.length===1)values=Array(count).fill(values[0]);if(values.length!==count||!values.every(s=>/^-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(s)))return;const d=element("details","vector-components");d.append(element("summary","","Components"));d.open=!!n.componentsOpen;d.ontoggle=()=>{n.componentsOpen=d.open;persist();wires()};for(let i=0;i<count;i++){field(d,"XYZW"[i],values[i],v=>{const number=Number(v);if(!Number.isFinite(number))return;commit(()=>{values[i]=Number.isInteger(number)?number+".0":String(number);n.value=n.type+"("+values.join(", ")+")";if(n.input_ports[i]?.name==="xyzw"[i])n.input_ports[i].default=values[i]})},"number")}body.append(d)}
let overviewTransform={scale:1,ox:0,oy:0};
function drawOverview(){const map=$("graph-overview");if(!map||$("graph-workspace").hidden)return;const ctx=map.getContext("2d"),w=map.width,h=map.height,view=$("graph-viewport"),canvas=$("graph-canvas"),boundsW=Math.max(canvas.offsetWidth,view.clientWidth/zoom),boundsH=Math.max(canvas.offsetHeight,view.clientHeight/zoom),s=Math.min((w-8)/boundsW,(h-8)/boundsH),ox=(w-boundsW*s)/2,oy=(h-boundsH*s)/2;overviewTransform={scale:s,ox,oy};ctx.fillStyle="#151e29";ctx.fillRect(0,0,w,h);ctx.strokeStyle="#526f88";for(const n of fn().nodes){for(const r of n.inputs){if(!r)continue;const a=fn().nodes.find(x=>x.id===r[0]);if(!a)continue;ctx.beginPath();ctx.moveTo(ox+(a.position[0]+185)*s,oy+(a.position[1]+30)*s);ctx.lineTo(ox+n.position[0]*s,oy+(n.position[1]+30)*s);ctx.stroke()}ctx.fillStyle=multi.has(n.id)||n.id===selected?"#9fc7f1":"#4d7092";ctx.fillRect(ox+n.position[0]*s,oy+n.position[1]*s,Math.max(2,185*s),Math.max(3,Math.max(75,n.input_ports.length*24+55)*s))}ctx.strokeStyle="#f7c479";ctx.lineWidth=1;ctx.strokeRect(ox+view.scrollLeft/zoom*s,oy+view.scrollTop/zoom*s,view.clientWidth/zoom*s,view.clientHeight/zoom*s)}
const overview=$("graph-overview");function navigateOverview(e){const r=overview.getBoundingClientRect(),{scale,ox,oy}=overviewTransform,x=((e.clientX-r.left)*overview.width/r.width-ox)/scale,y=((e.clientY-r.top)*overview.height/r.height-oy)/scale;view.scrollLeft=x*zoom-view.clientWidth/2;view.scrollTop=y*zoom-view.clientHeight/2;drawOverview()}
overview.onpointerdown=e=>{overview.setPointerCapture(e.pointerId);navigateOverview(e)};overview.onpointermove=e=>{if(e.buttons)navigateOverview(e)};overview.addEventListener("wheel",e=>{e.preventDefault();setZoom(zoom*(e.deltaY<0?1.12:1/1.12));navigateOverview(e)},{passive:false});view.addEventListener("scroll",drawOverview);
view.addEventListener("contextmenu",e=>{if(e.target.closest(".graph-node"))return;e.preventDefault();showLibrary("nodes");$("node-search").focus()});
view.addEventListener("pointerdown",e=>{if(e.pointerType==="touch"||e.button!==0||e.target.closest(".graph-node")||e.target.classList.contains("graph-wire"))return;const rect=$("graph-canvas").getBoundingClientRect(),x=(e.clientX-rect.left)/zoom,y=(e.clientY-rect.top)/zoom,start=[e.clientX,e.clientY],box=element("div","selection-box");$("graph-canvas").append(box);view.setPointerCapture(e.pointerId);let moved=false;const move=ev=>{const dx=(ev.clientX-start[0])/zoom,dy=(ev.clientY-start[1])/zoom;moved||=Math.abs(dx)+Math.abs(dy)>3;Object.assign(box.style,{left:Math.min(x,x+dx)+"px",top:Math.min(y,y+dy)+"px",width:Math.abs(dx)+"px",height:Math.abs(dy)+"px"})};const done=ev=>{view.removeEventListener("pointermove",move);view.removeEventListener("pointerup",done);view.removeEventListener("pointercancel",done);if(moved){const dx=(ev.clientX-start[0])/zoom,dy=(ev.clientY-start[1])/zoom,l=Math.min(x,x+dx),r=Math.max(x,x+dx),t=Math.min(y,y+dy),b=Math.max(y,y+dy);multi=new Set(fn().nodes.filter(n=>n.position[0]+185>=l&&n.position[0]<=r&&n.position[1]+100>=t&&n.position[1]<=b).map(n=>n.id));selected=[...multi].at(-1)||null}else{multi.clear();selected=null;pending=null}box.remove();render()};view.addEventListener("pointermove",move);view.addEventListener("pointerup",done);view.addEventListener("pointercancel",done)});

function updateSource(){try{$("graph-source-text").textContent=generate(graph)}catch(e){$("graph-source-text").textContent=e.message}}
$("graph-source-toggle").onchange=()=>{$("graph-source-text").hidden=!$("graph-source-toggle").checked;if($("graph-source-toggle").checked)updateSource()};
$("animate-inputs").onchange=()=>updatePreview(true);
function updatePreview(force=false){if($("graph-workspace").hidden||(!force&&!$("graph-auto").checked))return;if(graph.raw){preview?.pause();$("preview-status").textContent="Raw shader graph — Generate USL and use the code preview.";return}if(!preview)preview=createPreview($("material-preview"),$("preview-status"),$("preview-mesh"),$("preview-lit"),$("preview-reset"));preview.update(graph,window.uslProject?.files()||{}, {animate:$("animate-inputs").checked,force})}
updatePalette();

function updateNodePreviews(){
 if($("graph-workspace").hidden||graph.raw||graph.active!=="frag"||!$("node-previews-toggle").checked){nodePreviews?.pause();return}
 const targets=[...document.querySelectorAll(".node-preview[open] .node-thumbnail")].slice(0,64).map(c=>({id:c.dataset.nodeId,port:c.dataset.port,mode:c.dataset.mode,canvas:c}));
 if(!targets.length){nodePreviews?.pause();return}
 if(!nodePreviews)nodePreviews=createNodePreviews($("node-preview-status"));
 nodePreviews.update(graph,window.uslProject.files(),targets,$("animate-inputs").checked);
}
$("node-previews-toggle").onchange=updateNodePreviews;

const designer=installDesigner({getFiles:()=>window.uslProject.files(),library:libraryNodes,save(path,source){const defs=discoverNodes(path,source),previousFiles=window.uslProject.files();window.uslProject.put(path,source);if(!commit(()=>migratePorts(path,defs),previousFiles))throw Error("Unable to migrate the graph sockets");updatePalette();status("Validated and saved "+path)}});

window.addEventListener("usl:import-graph",async e=>{try{const next=await importSourceGraph(e.detail.source,e.detail.path,window.uslProject.files());if(!confirm("Open source in the graph workspace?"))return;tab(true);replaceGraph(next);status("Imported USL source graph")}catch(err){alert(err.message)}});
$("graph-export-usl").onclick=async()=>{try{const source=await exportSourceGraph(graph);const url=URL.createObjectURL(new Blob([source],{type:"text/plain"}));const a=element("a");a.href=url;a.download="graph.usl";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){status(e.message)}};

$("surface-add").onclick=()=>{if(graph.raw)return;commit(()=>{graph.active="frag";const id=nextId();addOutput(graph,id,[650,100+fn().nodes.filter(n=>n.op==="return").length*160]);selected=id;multi=new Set([id])})};

window.uslGraphCommands={
 preview:()=>{updatePreview(true);updateNodePreviews()},
 copy:()=>{const ids=multi.size?multi:new Set(selected?[selected]:[]);clipboard=copy(fn().nodes.filter(n=>ids.has(n.id)&&n.op!=="return"))},
 paste:()=>{if(clipboard)pasteNodes(clipboard,false)},
 duplicate:()=>{const ids=multi.size?multi:new Set(selected?[selected]:[]);pasteNodes(fn().nodes.filter(n=>ids.has(n.id)&&n.op!=="return"),true)},
 delete:()=>deleteNodes(multi.size?multi:new Set(selected?[selected]:[])),
 selectAll:()=>{multi=new Set(fn().nodes.map(n=>n.id));selected=[...multi].at(-1);render()},
 reload:()=>{updatePalette();render()},
 useModule:path=>{try{const files=window.uslProject.files(),defs=discoverNodes(path,files[path]);if(!defs.length)throw Error("No node definitions");commit(()=>{const m=material(graph);if(!m.usl.some(d=>modulePath(d.path)===path))m.usl.push({path})});tab(true);status("Linked "+path)}catch(e){alert(e.message)}},
 editInterface:path=>{try{const defs=discoverNodes(path,window.uslProject.files()[path]);if(!path.startsWith("custom/"))throw Error("Select a custom/ USL module first");const name=defs.length===1?defs[0].function.split("::").at(-1):prompt("Function name",defs[0].function.split("::").at(-1));if(name)designer.open(path,name)}catch(e){alert(e.message)}}
};
$("graph-auto").onchange=()=>{if($("graph-auto").checked)updatePreview(true)};
$("builtin-edit").onclick=()=>window.uslProject.open("builtin/material.usl");
window.addEventListener("usl:layout",()=>{if(!$("graph-workspace").hidden&&view.clientWidth){requestAnimationFrame(wires);requestAnimationFrame(drawOverview)}});
// Track every contact inside the viewport by coordinates. Chromium's touch
// hit adjustment may target a nearby node even if the finger is on blank space.
// One finger on a node retains normal node controls; two fingers navigate.
const touches=new Map();let touchGesture=null;
function touchPoint(t){return {x:t.clientX,y:t.clientY}}
function insideView(t){const r=view.getBoundingClientRect();return view.clientWidth>0&&view.clientHeight>0&&t.clientX>=r.left&&t.clientX<=r.right&&t.clientY>=r.top&&t.clientY<=r.bottom}
function beginTouch(){
 const [a,b]=touches.values();if(!a||(!b&&!a.background)){touchGesture=null;return}
 const rect=view.getBoundingClientRect(),x=b?(a.x+b.x)/2:a.x,y=b?(a.y+b.y)/2:a.y;
 touchGesture={zoom,dist:b?Math.hypot(a.x-b.x,a.y-b.y):0,anchorX:(view.scrollLeft+x-rect.left)/zoom,anchorY:(view.scrollTop+y-rect.top)/zoom};
}
document.addEventListener("touchstart",e=>{
 if($("graph-workspace").hidden||!view.clientWidth)return;
 for(const t of e.changedTouches){
  if(!insideView(t))continue;
  const hit=document.elementFromPoint(t.clientX,t.clientY);
  if(hit?.closest(".canvas-navigation,.graph-overview-bar"))continue;
  touches.set(t.identifier,{...touchPoint(t),background:!hit?.closest(".graph-node,.graph-wire")});
 }
 beginTouch();if(touchGesture)e.preventDefault();
},{passive:false,capture:true});
document.addEventListener("touchmove",e=>{
 if(!touchGesture)return;
 for(const t of e.touches){const old=touches.get(t.identifier);if(old)touches.set(t.identifier,{...old,...touchPoint(t)})}
 const [a,b]=touches.values();if(!a)return;
 e.preventDefault();const rect=view.getBoundingClientRect(),x=b?(a.x+b.x)/2:a.x,y=b?(a.y+b.y)/2:a.y;
 if(b&&touchGesture.dist>0)setZoom(touchGesture.zoom*Math.hypot(a.x-b.x,a.y-b.y)/touchGesture.dist);
 view.scrollLeft=touchGesture.anchorX*zoom-(x-rect.left);view.scrollTop=touchGesture.anchorY*zoom-(y-rect.top);
},{passive:false,capture:true});
function endTouch(e){let changed=false;for(const t of e.changedTouches)changed=touches.delete(t.identifier)||changed;if(changed)beginTouch()}
document.addEventListener("touchend",endTouch,true);document.addEventListener("touchcancel",endTouch,true);
