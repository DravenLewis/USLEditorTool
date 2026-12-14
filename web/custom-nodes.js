import {parse} from "./language/language.js";
import {types,defaultValue,validPath} from "./graph-model.js";
const identifier=s=>typeof s==="string"&&/^[A-Za-z_]\w*$/.test(s);
export function discoverNodes(path,source){
 if(!validPath(path))throw Error("Use a relative .usl file name");
 const model=parse(source,path);if(model.moduleKind!=="module")throw Error("Node source must start with module Name");
 const alias="Node_"+path.replace(/[^a-zA-Z0-9]/g,"_"),result=[];
 for(const f of model.root.children){
   if(f.kind!=="function"||!f.params.every(p=>identifier(p.name)&&types.includes(p.type)))continue;
   const aggregate=model.root.children.find(s=>s.kind==="class"&&s.name===f.type);
   if(!types.includes(f.type)&&!aggregate)continue;
   let meta={},annotated=false;
   for(let i=f.line-1;i>=0;i--){const l=model.source[i].trim();if(!l)continue;if(!l.startsWith("#"))break;const m=/^#\s*@node\s+(\{.*\})$/.exec(l);if(m){try{meta=JSON.parse(m[1]);annotated=true}catch{throw Error("Invalid @node metadata for "+f.name)}break}}
   if(path.startsWith("builtin/")&&!annotated)continue;
   if(f.name.startsWith("_")&&!annotated)continue;
   const outputs=aggregate?aggregate.children.filter(p=>p.kind==="field").map(p=>({name:p.name,type:p.type,field:p.name,label:meta.outputs?.[p.name]||p.name})):[{name:"value",type:f.type,label:meta.outputs?.value||"value"}];
   if(!outputs.length||outputs.some(p=>!types.includes(p.type)))continue;
   const builtin=path.startsWith("builtin/"),qualified=builtin?f.name:alias+"::"+f.name;
   const designer=meta.designer?.version===1?meta.designer:null;
   result.push({op:"call",title:typeof meta.title==="string"?meta.title:f.name,type:f.type,function:qualified,module:path,category:meta.category||(builtin?"Built-in":"Custom"),surface:meta.output===true,domain:meta.domain||"unlit",style:meta.style||{},description:meta.description||"",preview:meta.preview||"color",input_ports:f.params.map(p=>({name:p.name,type:p.type,label:meta.inputs?.[p.name]||p.name,default:Object.hasOwn(meta.defaults||{},p.name)?meta.defaults[p.name]:defaultValue(p.type),...(designer?.inputs?.find(x=>x.name===p.name)?.id?{id:designer.inputs.find(x=>x.name===p.name).id}:{})})),outputs:outputs.map(p=>({...p,...(designer?.outputs?.find(x=>x.name===p.name)?.id?{id:designer.outputs.find(x=>x.name===p.name).id}:{})}))})
 }
 if(!result.length)throw Error("No supported functions in module");return result;
}
