import {discoverNodes} from "./custom-nodes.js";
import {parse} from "./language/language.js";
import {types,defaultValue,validPath} from "./graph-model.js";
const numeric=types.filter(t=>!["void","texture2D","sampler"].includes(t)),clone=x=>JSON.parse(JSON.stringify(x)),uid=()=>crypto.randomUUID().replace(/-/g,""),ident=s=>/^[A-Za-z_]\w*$/.test(s||"");
const port=(name,type,extra={})=>({id:uid(),name,type,label:name,...extra});
function checkName(s){if(!ident(s)||["module","shader","class","def","return","if","else","for","while","uniform","input","output","buffer","implementation","node_result"].includes(s))throw Error("Invalid or reserved identifier: "+s);return s}
function expr(s){if(typeof s!=="string"||!s.trim()||/[\r\n;{}#]/.test(s))throw Error("Enter a single USL expression");return s.trim()}
function relative(from,to){let a=from.split("/").slice(0,-1),b=to.split("/");while(a.length&&b.length&&a[0]===b[0]){a.shift();b.shift()}return [...a.map(()=>".."),...b].join("/")}
function resolve(from,to){let a=from.split("/").slice(0,-1);for(const p of to.split("/")){if(p==="..")a.pop();else if(p!==".")a.push(p)}return a.join("/")}
function section(source,name,kind="def"){const lines=source.split("\n"),i=lines.findIndex(l=>new RegExp("^"+kind+"\\s+"+name+"(?:\\s*\\(|\\s*:)").test(l));if(i<0)return null;let end=i+1,balance=(lines[i].match(/\(/g)||[]).length-(lines[i].match(/\)/g)||[]).length;while(end<lines.length&&(balance>0||/^\s/.test(lines[end])||!lines[end].trim())){balance+=(lines[end].match(/\(/g)||[]).length-(lines[end].match(/\)/g)||[]).length;end++}return {lines,start:i,end,text:lines.slice(i,end).join("\n").trimEnd()+"\n"}}
function metadata(source,name){const s=section(source,name);if(!s)return {};for(let i=s.start-1;i>=0;i--){const l=s.lines[i].trim();if(!l)continue;if(l.startsWith("# @node "))return JSON.parse(l.slice(8));if(!l.startsWith("#"))break}return {}}
export function loadDesign(path,source,name){
 if(!source)return {path,function:"custom_color",title:"Custom Color",category:"Custom",description:"",color:"#5876ac",preview:"color",inputs:[port("color","vec4",{default:"vec4(1.0)"}),port("amount","float",{default:"1.0"})],outputs:[port("value","vec4",{expression:"color * amount"})],calls:[],implementation:null,source:""};
 const n=discoverNodes(path,source).find(n=>n.function.split("::").at(-1)===name);if(!n)throw Error("Function not found");
 const meta=metadata(source,name),saved=meta.designer||{},body=section(source,name),handwritten=!saved.version||saved.body_source&&saved.body_source!==body.text;
 const inputs=n.input_ports.map(p=>({...p,id:saved.inputs?.find(x=>x.name===p.name)?.id||p.id||p.name}));
 const outputs=n.outputs.map(p=>({...p,id:saved.outputs?.find(x=>x.name===p.name)?.id||p.id||p.name,expression:saved.outputs?.find(x=>x.name===p.name)?.expression||"implementation"+(p.field?"."+p.field:"")}));
 let implementation=saved.implementation||null;
 if(handwritten){let fn="ignis_impl_"+name;while(section(source,fn))fn+="_original";implementation={function:fn,inputs:clone(inputs),return_type:n.type,outputs:clone(n.outputs)};for(const p of outputs)p.expression="implementation"+(p.field?"."+p.field:"")}
 return {path,function:name,title:n.title,category:n.category,description:n.description||"",color:n.style?.color||"#5876ac",preview:typeof n.preview==="string"?n.preview:n.preview?.mode||"color",inputs,outputs,calls:handwritten?[]:clone(saved.calls||[]).map(c=>({...c,path:resolve(path,c.path)})),implementation,source};
}
export function generateDesign(d,files){
 const name=checkName(d.function);if(!validPath(d.path)||!d.path.startsWith("custom/"))throw Error("Choose a custom/*.usl module");
 if(!d.title.trim()||!d.outputs.length)throw Error("Give the node a title and at least one output");
 const names=new Set(),outs=new Set(),body=[],imports=new Map();
 for(const p of d.inputs){checkName(p.name);if(names.has(p.name)||!numeric.includes(p.type))throw Error("Invalid or duplicate input "+p.name);names.add(p.name);if(p.default!==null&&p.default!=="")expr(p.default)}
 for(const p of d.outputs){checkName(p.name);if(outs.has(p.name)||!numeric.includes(p.type))throw Error("Invalid or duplicate output "+p.name);outs.add(p.name);expr(p.expression)}
 let source=d.source||"module Custom_"+name+"\n",impl=d.implementation;
 if(impl){const args=impl.inputs.map(old=>{const p=d.inputs.find(p=>p.id===old.id);return p?(p.type===old.type?p.name:old.type+"("+p.name+")"):expr(old.default||defaultValue(old.type))});body.push("implementation = "+impl.function+"("+args.join(", ")+")");names.add("implementation")}
 for(const c of d.calls){checkName(c.name);if(names.has(c.name)||c.path===d.path)throw Error("Duplicate or recursive nested node "+c.name);names.add(c.name);const def=discoverNodes(c.path,files[c.path]||"").find(n=>n.function.split("::").at(-1)===c.function);if(!def)throw Error("Missing nested function "+c.function);const alias="Lib_"+c.path.replace(/[^A-Za-z0-9]/g,"_");imports.set(alias,c.path);
 const args=def.input_ports.map(p=>expr(c.arguments[p.id||p.name]??p.default??defaultValue(p.type)));
 body.push(c.name+" = "+alias+"::"+c.function+"("+args.join(", ")+")");
 }
 const structured=d.outputs.length!==1||d.outputs[0].name!=="value",result=structured?"IgnisNode_"+name+"_Outputs":d.outputs[0].type;
 if(structured){body.push("node_result = "+result+"()");for(const p of d.outputs)body.push("node_result."+p.name+" = "+expr(p.expression));body.push("return node_result")}else body.push("return "+expr(d.outputs[0].expression));
 const fn="def "+name+"("+d.inputs.map(p=>p.name+": "+p.type).join(", ")+") -> "+result+":\n"+body.map(l=>"    "+l).join("\n")+"\n";
 let oldMeta=d.source?metadata(d.source,name):{};
 delete oldMeta.designer;
 const meta={...oldMeta,title:d.title,category:d.category,description:d.description,style:{...oldMeta.style,color:d.color},preview:{mode:d.preview,output:d.outputs[0].name},inputs:Object.fromEntries(d.inputs.map(p=>[p.name,p.label])),outputs:Object.fromEntries(d.outputs.map(p=>[p.name,p.label])),defaults:Object.fromEntries(d.inputs.map(p=>[p.name,p.default||null])),designer:{version:1,inputs:d.inputs.map(({id,name})=>({id,name})),outputs:d.outputs.map(({id,name,expression})=>({id,name,expression})),calls:d.calls.map(c=>({...c,path:relative(d.path,c.path)})),implementation:impl,body_source:fn}};
 const generated="# @node "+JSON.stringify(meta)+"\n"+fn;
 const old=section(source,name);if(old){let start=old.start;while(start>0&&(!old.lines[start-1].trim()||old.lines[start-1].trim().startsWith("#")))start--;const comments=old.lines.slice(start,old.start).filter(l=>!l.trim().startsWith("# @node ")&&!l.trim().startsWith("# @color ")).join("\n");let helper="";
 if(impl&&!section(source,impl.function)){helper=old.text.replace(new RegExp("^def\\s+"+name+"\\b"),"def "+impl.function);if(impl.return_type==="IgnisNode_"+name+"_Outputs"){const original=section(source,impl.return_type,"class"),renamed=impl.function+"_Result";if(original){helper=original.text.replace(new RegExp("\\b"+impl.return_type+"\\b","g"),renamed)+"\n"+helper.replace(new RegExp("\\b"+impl.return_type+"\\b","g"),renamed);impl.return_type=renamed;meta.designer.implementation=impl}}}
 source=old.lines.slice(0,start).join("\n")+"\n"+comments+"\n"+helper+"\n"+generated+"\n"+old.lines.slice(old.end).join("\n")
 }else source=source.trimEnd()+"\n\n"+generated;
 const prior=section(source,"IgnisNode_"+name+"_Outputs","class");if(prior)source=prior.lines.slice(0,prior.start).concat(prior.lines.slice(prior.end)).join("\n");
 const additions=[];for(const [alias,path] of imports){const line='import "'+relative(d.path,path)+'" as '+alias;if(!source.split("\n").some(l=>l.trim()===line))additions.push(line)}
 if(structured)additions.push("class "+result+":\n"+d.outputs.map(p=>"    "+p.name+": "+p.type).join("\n"));
 const lines=source.split("\n");lines.splice(1,0,"",...additions,"");return lines.join("\n").trimEnd()+"\n";
}
export function validateDesign(path,source,files,name){
 return new Promise((resolve,reject)=>{
 const worker=new Worker("./compiler-worker.js"),timer=setTimeout(()=>finish(Error("Compiler validation timed out")),30000);
 function finish(error){clearTimeout(timer);worker.terminate();error?reject(error):resolve()}
 try{const def=discoverNodes(path,source).find(n=>n.function.split("::").at(-1)===name);if(!def)throw Error("Generated function not found");const args=def.input_ports.map(p=>defaultValue(p.type)).join(", "),first=def.outputs[0],v="r"+(first.field?"."+first.field:""),t=first.type,color=t==="vec4"?v:t==="vec3"?"vec4("+v+",1.0)":t==="vec2"?"vec4("+v+",0.0,1.0)":"vec4(vec3(float("+v+")),1.0)";
 const entry="__designer_check.usl",check="shader DesignerCheck\nimport \""+path+"\" as Design\nclass Pixel:\n    position: vec4(POSITION)\ndef frag(p: Pixel) -> vec4:\n    r = Design::"+name+"("+args+")\n    return "+color+"\n";
 worker.onmessage=({data})=>{if(data.kind==="ready")worker.postMessage({files:{...files,[path]:source,[entry]:check},entry,stage:1,target:"hlsl",limit:32,allowDeprecated:false});else if(data.kind==="fatal"||data.error)finish(Error(data.error));else if(data.kind==="result")finish()};
 worker.onerror=e=>finish(Error(e.message))
 }catch(e){finish(e)}
 })
}
export function installDesigner({getFiles,save,library}){
 const $=id=>document.getElementById(id),dialog=$("node-designer"),el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e};let d=null;
 const button=(label,fn)=>{const b=el("button",label);b.type="button";b.onclick=fn;return b};
 function input(parent,label,value,change,choices=null){const l=el("label",label),e=el(choices?"select":"input");if(choices)for(const [v,t] of choices.map(x=>Array.isArray(x)?x:[x,x]))e.add(new Option(t,v));e.value=value??"";e.oninput=()=>change(e.value);l.append(e);parent.append(l);return e}
 function render(){
 const panel=$("designer-form");panel.replaceChildren();
 input(panel,"Module path",d.path,v=>d.path=v).disabled=!!d.source;input(panel,"Function",d.function,v=>d.function=v).disabled=!!d.source;
 input(panel,"Title",d.title,v=>d.title=v);input(panel,"Category",d.category,v=>d.category=v);input(panel,"Description",d.description,v=>d.description=v);input(panel,"Header color",d.color,v=>d.color=v).type="color";input(panel,"Preview",d.preview,v=>d.preview=v,["color","scalar","normal","off"]);
 for(const [label,ports,isOutput] of [["Inputs",d.inputs,false],["Outputs",d.outputs,true]]){panel.append(el("h3",label));ports.forEach((p,i)=>{const row=el("div");row.className="designer-row";input(row,"Name",p.name,v=>{const old=p.name;p.name=v;if(!isOutput&&ident(v)){const rename=s=>typeof s==="string"?s.replace(new RegExp("\\b"+old+"\\b","g"),v):s;for(const o of d.outputs)o.expression=rename(o.expression);for(const c of d.calls)for(const k of Object.keys(c.arguments))c.arguments[k]=rename(c.arguments[k])}});input(row,"Type",p.type,v=>p.type=v,numeric);input(row,"Label",p.label,v=>p.label=v);input(row,isOutput?"Expression":"Default",isOutput?p.expression:p.default,v=>{if(isOutput)p.expression=v;else p.default=v||null});row.append(button("↑",()=>{if(i){[ports[i-1],ports[i]]=[ports[i],ports[i-1]];render()}}),button("↓",()=>{if(i+1<ports.length){[ports[i+1],ports[i]]=[ports[i],ports[i+1]];render()}}),button("Remove",()=>{ports.splice(i,1);render()}));panel.append(row)});panel.append(button("Add "+(isOutput?"output":"input"),()=>{ports.push(port((isOutput?"out":"in")+"_"+ports.length,"float",isOutput?{expression:"0.0"}:{default:"0.0"}));render()}))}
 panel.append(el("h3","Nested nodes"));if(d.implementation)panel.append(el("p","Original handwritten implementation retained as implementation."));
 const defs=library().filter(x=>x.n&&!x.n.surface&&x.path!==d.path);
 const key=x=>x.path+"|"+x.n.function.split("::").at(-1);
 for(const [i,c] of d.calls.entries()){const row=el("div");row.className="designer-row";const def=defs.find(x=>key(x)===c.path+"|"+c.function);
 input(row,"Node",c.path+"|"+c.function,v=>{const x=defs.find(x=>key(x)===v);if(!x)return;c.path=x.path;c.function=x.n.function.split("::").at(-1);c.arguments={};render()},defs.map(x=>[key(x),x.n.title]));
 input(row,"Result name",c.name,v=>c.name=v);for(const p of def?.n.input_ports||[])input(row,p.label||p.name,c.arguments[p.id||p.name]??p.default??defaultValue(p.type),v=>c.arguments[p.id||p.name]=v);row.append(button("Remove",()=>{d.calls.splice(i,1);render()}));panel.append(row)}
 panel.append(button("Add nested node",()=>{const x=defs[0];if(!x)return;d.calls.push({id:uid(),name:"part_"+d.calls.length,path:x.path,function:x.n.function.split("::").at(-1),arguments:{}});render()}));
 }
 $("designer-save").onclick=async()=>{const b=$("designer-save");b.disabled=true;$("designer-status").textContent="Validating USL…";try{const source=generateDesign(d,getFiles());$("designer-source").textContent=source;await validateDesign(d.path,source,getFiles(),d.function);if(!d.source&&Object.hasOwn(getFiles(),d.path)&&!confirm("Replace "+d.path+"?"))return;save(d.path,source);dialog.close()}catch(e){$("designer-status").textContent=e.message}finally{b.disabled=false}};
 $("designer-generate").onclick=()=>{try{$("designer-source").textContent=generateDesign(d,getFiles());$("designer-status").textContent=""}catch(e){$("designer-status").textContent=e.message}};
 return {open(path="custom/designed.usl",name=null){const files=getFiles(),source=name?files[path]:"";d=loadDesign(path,source,name);$("designer-status").textContent="";$("designer-source").textContent="";render();dialog.showModal()}}
}
