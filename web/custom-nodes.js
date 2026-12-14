import {parse} from "./language/language.js";
import {types,defaultValue} from "./graph-model.js";
const validPath=p=>/^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\.usl$/.test(p);
export function discoverNodes(path,source){
 if(!validPath(path))throw Error("Use a relative .usl file name");
 const model=parse(source,path);if(model.moduleKind!=="module")throw Error("Custom node source must start with module Name");
 const alias="Node_"+path.replace(/[^a-zA-Z0-9]/g,"_"),result=[];
 for(const f of model.root.children){if(f.kind!=="function"||!types.includes(f.type)||!f.params.every(p=>types.includes(p.type)))continue;
   let metadata={};const line=model.source[f.line-1]||"",m=/^\s*#\s*@node\s+(\{.*\})\s*$/.exec(line);if(m){try{metadata=JSON.parse(m[1])}catch{throw Error("Invalid @node metadata for "+f.name)}}
   
   const def=defaultValue;
   result.push({op:"call",title:typeof metadata.title==="string"?metadata.title:f.name,type:f.type,function:alias+"::"+f.name,module:path,category:metadata.category||"Custom",surface:metadata.output===true,domain:metadata.domain||"unlit",input_ports:f.params.map(p=>({name:p.name,type:p.type,default:typeof metadata.defaults?.[p.name]==="string"?metadata.defaults[p.name]:def(p.type)}))})
 }
 if(!result.length)throw Error("No supported float/vector functions in module");return result;
}
