// Supported browser subset of the desktop USL graph v2 document format.
export const types=["float","vec2","vec3","vec4","int","uint","bool","ivec2","ivec3","ivec4","uvec2","uvec3","uvec4","mat2","mat3","mat4","texture2D"];
export const palette={
    color:{op:"literal",title:"Color",type:"vec4",value:"vec4(0.2, 0.6, 0.86, 1.0)",input_ports:[]},
    scalar:{op:"literal",title:"Float",type:"float",value:"1.0",input_ports:[]},
    uv:{op:"reference",title:"Texture Coordinates",type:"vec2",expression:"input.uv",input_ports:[]},
    multiply:{op:"binary",title:"Multiply Color",type:"vec4",operator:"*",input_ports:[{name:"A",type:"vec4",default:"vec4(1.0)"},{name:"B",type:"vec4",default:"vec4(1.0)"}]},
    scale:{op:"binary",title:"Scale Color",type:"vec4",operator:"*",input_ports:[{name:"Color",type:"vec4",default:"vec4(1.0)"},{name:"Scale",type:"float",default:"1.0"}]},
    add:{op:"binary",title:"Add Color",type:"vec4",operator:"+",input_ports:[{name:"A",type:"vec4",default:"vec4(0.0)"},{name:"B",type:"vec4",default:"vec4(0.0)"}]},
    mix:{op:"call",title:"Mix",type:"vec4",function:"mix",input_ports:[{name:"A",type:"vec4",default:"vec4(0.0)"},{name:"B",type:"vec4",default:"vec4(1.0)"},{name:"Factor",type:"float",default:"0.5"}]},
    output:{op:"return",title:"Material Output",type:"void",input_ports:[{name:"Color",type:"vec4",default:"vec4(0.0, 0.0, 0.0, 1.0)"}]}
};
const clone=x=>JSON.parse(JSON.stringify(x));
Object.assign(palette,{
    subtract:{op:"binary",title:"Subtract Color",type:"vec4",operator:"-",input_ports:[{name:"A",type:"vec4",default:"vec4(1.0)"},{name:"B",type:"vec4",default:"vec4(0.0)"}]},
    divide:{op:"binary",title:"Divide Color",type:"vec4",operator:"/",input_ports:[{name:"A",type:"vec4",default:"vec4(1.0)"},{name:"B",type:"vec4",default:"vec4(1.0)"}]},
    saturate:{op:"call",title:"Saturate Color",type:"vec4",function:"saturate",input_ports:[{name:"Color",type:"vec4",default:"vec4(0.5)"}]},
    clamp:{op:"call",title:"Clamp Color",type:"vec4",function:"clamp",input_ports:[{name:"Color",type:"vec4",default:"vec4(0.5)"},{name:"Low",type:"vec4",default:"vec4(0.0)"},{name:"High",type:"vec4",default:"vec4(1.0)"}]},
    uvcolor:{op:"call",title:"UV to Color",type:"vec4",function:"vec4",input_ports:[{name:"UV",type:"vec2",default:"input.uv"},{name:"Blue",type:"float",default:"0.0"},{name:"Alpha",type:"float",default:"1.0"}]},
    sin:{op:"call",title:"Sine",type:"float",function:"sin",input_ports:[{name:"Value",type:"float",default:"0.0"}]}
});

export const BUILTIN_MATERIAL="builtin/material.usl", BUILTIN_OUTPUTS="builtin/outputs.usl";
const identifier=x=>typeof x==="string"&&/^[A-Za-z_]\w*$/.test(x);
export const validPath=p=>typeof p==="string"&&/^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\.usl$/.test(p);
export const inputTypes=["float","vec2","vec3","vec4","int","uint","bool","texture2D"];
export const defaultValue=t=>t==="float"?"0.0":t==="int"?"0":t==="uint"?"0u":t==="bool"?"False":t==="texture2D"?null:t+"(0.0)";
export const surfaces={
 color:{title:"Material Output",input_ports:[{name:"Color",type:"vec4",default:"vec4(0.0, 0.0, 0.0, 1.0)"}]},
 unlit_surface:{title:"Unlit Surface",function:"unlit_surface",input_ports:[{name:"color",type:"vec4",default:"vec4(1.0)"},{name:"emission",type:"vec3",default:"vec3(0.0)"}]},
 principled_bsdf:{title:"Principled BSDF",function:"principled_bsdf",input_ports:[
 {name:"albedo",type:"vec3",default:"vec3(0.7, 0.32, 0.12)"},{name:"normal",type:"vec3",default:"input.normal"},
 {name:"metallic",type:"float",default:"0.0"},{name:"roughness",type:"float",default:"0.4"},{name:"specular",type:"float",default:"0.5"},
 {name:"emission",type:"vec3",default:"vec3(0.0)"},{name:"occlusion",type:"float",default:"1.0"},{name:"alpha",type:"float",default:"1.0"},
 {name:"view_direction",type:"vec3",default:"normalize(MaterialScene.eye.xyz - input.worldPosition)"}]}
};
Object.assign(palette,{
 normal:{op:"reference",title:"Surface Normal",type:"vec3",expression:"input.normal",input_ports:[]},
 worldPosition:{op:"reference",title:"World Position",type:"vec3",expression:"input.worldPosition",input_ports:[]},
 reroute:{op:"reroute",title:"Reroute Color",type:"vec4",input_ports:[{name:"Value",type:"vec4",default:"vec4(0.0)"}]},
 rgb:{op:"member",title:"Color RGB",type:"vec3",member:"rgb",input_ports:[{name:"Color",type:"vec4",default:"vec4(0.0)"}]},
 alpha:{op:"member",title:"Color Alpha",type:"float",member:"a",input_ports:[{name:"Color",type:"vec4",default:"vec4(1.0)"}]},
 rgba:{op:"call",title:"RGBA",type:"vec4",function:"vec4",input_ports:[{name:"RGB",type:"vec3",default:"vec3(0.5)"},{name:"Alpha",type:"float",default:"1.0"}]},
 sampleTexture:{op:"sample_texture",title:"Sample Texture",type:"vec4",input_ports:[{name:"Texture",type:"texture2D",default:null},{name:"UV",type:"vec2",default:"input.uv"}]}
});
function metadata(graph){return graph.material??(graph.material={meta:{name:"Browser Material",domain:"unlit",schema:1},images:[],inputs:[],usl:[]})}
export function material(graph){return metadata(graph)}
export function customNode(def,id,position){const n=clone(def);return {...n,id,position,inputs:n.input_ports.map(()=>null),outputs:n.outputs||[{name:"value",type:n.type}]}}
export function makeNode(kind,id,position){const n=clone(palette[kind]);if(!n)throw Error("Unknown node type");return {...n,id,position,inputs:n.input_ports.map(()=>null),outputs:n.type==="void"?[]:[{name:"value",type:n.type}]}}
export function imageNode(image,id,position){return {id,position,op:"image",title:"Sample / "+image.id,type:"vec4",image:image.id,inputs:[null],input_ports:[{name:"UV",type:"vec2",default:"input.uv"}],outputs:[{name:"value",type:"vec4"}]}}
export function materialInputNode(item,id,position){return {id,position,op:"material_input",title:item.name,type:item.type,input:item.id,inputs:[],input_ports:[],outputs:[{name:"value",type:item.type}]}}
export function newGraph(){const a=makeNode("color","color",[35,75]),b=makeNode("output","material_output",[320,75]);b.inputs[0]=[a.id,"value"];return {version:2,kind:"usl_graph",functions:[{name:"frag",params:[{name:"input",type:"Pixel"}],return_type:"vec4",signature:"def frag(input: Pixel) -> vec4:",decorators:"",nodes:[a,b],sequence:[b.id],source_line:1}],active:"frag",comments:[],material:{meta:{name:"Browser Material",domain:"unlit",schema:1},images:[],inputs:[],usl:[]}}}
export function activeFunction(graph){if(graph?.version!==2||graph.kind!=="usl_graph"||!Array.isArray(graph.functions)||!graph.functions.length)throw Error("Invalid USL graph document");const fn=graph.functions.find(f=>f.name===graph.active);if(!fn||!Array.isArray(fn.nodes))throw Error("Invalid active graph function");return fn}
const nodeMap=fn=>new Map(fn.nodes.map(n=>[n.id,n]));
export function outputType(n,port){return n.outputs?.find(o=>o.name===port)?.type}
function compatible(a,b){return a===b||a==="auto"||b==="auto"||a!==undefined&&["float","int","uint"].includes(a)&&["float","int","uint"].includes(b)}
export function addInput(graph,item){const m=metadata(graph);if(m.inputs.length>=64||!identifier(item.id)||m.inputs.some(i=>i.id===item.id)||!inputTypes.includes(item.type))throw Error("Invalid or duplicate material input");m.inputs.push(clone(item));try{validate(graph)}catch(e){m.inputs.pop();throw e}}
export function setSurface(graph,kind,custom=null,nodeId=null){const f=graph.functions.find(x=>x.name==="frag");if(!f)throw Error("Material has no fragment graph");const node=nodeId?f.nodes.find(n=>n.op==="return"&&n.id===nodeId):f.nodes.find(n=>n.op==="return"&&f.sequence.includes(n.id))||f.nodes.find(n=>n.op==="return");if(!node)throw Error("Missing output node");const def=custom||surfaces[kind];if(!def)throw Error("Unknown surface");const old=new Map(node.input_ports.map((p,i)=>[p.name.toLowerCase()+":"+p.type,node.inputs[i]]));node.title=def.title;node.input_ports=clone(def.input_ports);node.inputs=node.input_ports.map(p=>old.get(p.name.toLowerCase()+":"+p.type)||null);node.domain=kind==="principled_bsdf"||def.domain==="pbr"?"pbr":"unlit";if(def.function)node.function=def.function;else delete node.function;if(def.module)node.module=def.module;else delete node.module;if(f.sequence.includes(node.id))metadata(graph).meta.domain=kind==="principled_bsdf"||def.domain==="pbr"?"pbr":"unlit"}
export function activateOutput(graph,id){const f=graph.functions.find(f=>f.name==="frag"),n=f?.nodes.find(n=>n.id===id&&n.op==="return");if(!n)throw Error("Invalid surface output");const ids=new Set(f.nodes.filter(n=>n.op==="return").map(n=>n.id));f.sequence=f.sequence.filter(k=>!ids.has(k));f.sequence.push(id);metadata(graph).meta.domain=n.function==="principled_bsdf"||n.domain==="pbr"?"pbr":"unlit"}
export function addOutput(graph,id,position){const f=graph.functions.find(f=>f.name==="frag");if(!f||graph.raw)throw Error("Requires a material graph");const n=makeNode("output",id,position);f.nodes.push(n);activateOutput(graph,id);return n}
export function validate(graph){
 activeFunction(graph);const m=metadata(graph);
 if(!Array.isArray(m.images)||!Array.isArray(m.inputs)||!Array.isArray(m.usl))throw Error("Invalid material dependencies");
 const ids=new Set();for(const i of m.images){if(!identifier(i.id)||ids.has(i.id)||typeof i.path!=="string"||!["linear","srgb"].includes(i.color_space))throw Error("Invalid image reference");ids.add(i.id)}
 const maxImages=m.meta?.domain==="pbr"?12:m.inputs.some(i=>i.type!=="texture2D")?13:14;if(m.images.length>maxImages)throw Error("This material supports up to "+maxImages+" images with its current binding reservations");
 const names=new Set();for(const i of m.inputs){if(!identifier(i.id)||names.has(i.id)||!inputTypes.includes(i.type)||!["value","time"].includes(i.semantic||"value")||i.semantic==="time"&&i.type!=="float")throw Error("Invalid material input");names.add(i.id);
 if(i.type==="texture2D"){if(i.value&&!ids.has(i.value))throw Error("Unknown image for "+i.id)}else{const a=Array.isArray(i.value)?i.value:[i.value],count=i.type.startsWith("vec")?Number(i.type.at(-1)):1;if(a.length!==count||a.some(x=>typeof x!=="number"||!Number.isFinite(x)||Math.abs(x)>3.4e38))throw Error("Invalid numeric input "+i.id);if(["int","uint"].includes(i.type)&&a.some(x=>!Number.isInteger(x)||x<(i.type==="int"?-2147483648:0)||x>(i.type==="int"?2147483647:4294967295)))throw Error("Invalid integer input "+i.id)}}
 if(names.size>64)throw Error("Too many material inputs");
 const fnNames=new Set();for(const fn of graph.functions){if(!identifier(fn.name)||fnNames.has(fn.name)||!Array.isArray(fn.nodes)||!Array.isArray(fn.sequence))throw Error("Invalid graph function");fnNames.add(fn.name);
 const map=nodeMap(fn);if(map.size!==fn.nodes.length)throw Error("Duplicate node ID");
 for(const n of fn.nodes){if(!identifier(n.id)||!Array.isArray(n.position)||n.position.length!==2||!n.position.every(Number.isFinite))throw Error("Invalid node identity or position");
 if(!["literal","reference","parameter","binary","unary","call","return","image","material_input","sample_texture","member","index","reroute","expression","assign","code"].includes(n.op))throw Error("Unsupported node: "+n.op);
 if(!Array.isArray(n.inputs)||!Array.isArray(n.input_ports)||!Array.isArray(n.outputs)||n.inputs.length!==n.input_ports.length)throw Error("Invalid ports on "+n.id);
 if(new Set(n.outputs.map(p=>p.name)).size!==n.outputs.length||n.outputs.some(p=>!identifier(p.name)||typeof p.type!=="string"))throw Error("Invalid outputs");
 if(n.op==="return"&&n.type!=="void")throw Error("Invalid output type");
 if(n.op==="binary"&&(!["*","+","-","/","%","&","|","^","<<",">>","==","!=","<",">","<=",">=","and","or","@"].includes(n.operator)||n.inputs.length!==2))throw Error("Unsupported binary operator");
 if(n.op==="unary"&&!["-","+","not","~","!"].includes(n.operator))throw Error("Invalid unary operator");
 if((n.op==="call"||n.op==="return"&&n.function)&&(!/^(?:[A-Za-z_]\w*::)*[A-Za-z_]\w*$/.test(n.function)||n.function==="frag"))throw Error("Invalid function name");
 if(n.op==="image"&&!ids.has(n.image))throw Error("Missing image reference "+n.image);
 if(n.op==="material_input"&&!m.inputs.some(i=>i.id===n.input&&i.type===n.type))throw Error("Missing or changed material input "+n.input);
 for(let i=0;i<n.inputs.length;i++){const ref=n.inputs[i];if(ref!==null&&(!Array.isArray(ref)||ref.length!==2||!compatible(outputType(map.get(ref[0])||{},ref[1]),n.input_ports[i].type)))throw Error("Incompatible connection on "+n.id)}
 }
 const done=new Set(),visiting=new Set();function visit(n){if(done.has(n.id))return;if(visiting.has(n.id))throw Error("Graph connection would create a cycle");visiting.add(n.id);for(const r of n.inputs)if(r)visit(map.get(r[0]));visiting.delete(n.id);done.add(n.id)}for(const n of fn.nodes)visit(n);
 if(fn.sequence.some(id=>!map.has(id)))throw Error("Missing statement node");
 }
 if(!graph.raw&&!graph.functions.some(f=>f.name==="frag"))throw Error("Material requires a fragment function");return activeFunction(graph)
}
export function connect(graph,source,destination,slot,port="value"){const fn=activeFunction(graph),n=nodeMap(fn).get(destination);if(!n||!Number.isInteger(slot)||slot<0||slot>=n.inputs.length)throw Error("Invalid input socket");const old=n.inputs[slot];n.inputs[slot]=[source,port];try{validate(graph)}catch(e){n.inputs[slot]=old;throw e}}
function expression(text){if(typeof text!=="string"||!text.trim()||/[\r\n;{}#]/.test(text))throw Error("Expected a single USL expression");return text.trim()}
const aliasFor=path=>"Node_"+path.replace(/[^a-zA-Z0-9]/g,"_");
export function modulePath(path){const shipped=/(?:^|\/)usl\/nodes\/(material|outputs|color|coordinates|math|procedural|shading)\.usl$/.exec(path);if(shipped)return "builtin/"+shipped[1]+".usl";if(validPath(path))return path;return "custom/"+path.split("/").at(-1)}
function inputExpression(m,key){const item=m.inputs.find(i=>i.id===key);if(!item)throw Error("Missing input "+key);if(item.type==="texture2D"){if(!item.value)throw Error("Choose image for "+key);return "img_"+item.value}let exp="MaterialInputs.p_"+key;if(item.type==="vec4")return exp;if(item.type.startsWith("vec"))return exp+"."+"xyzw".slice(0,+item.type.at(-1));return item.type==="bool"?"bool("+exp+".x)":exp+".x"}
function declarationHeader(graph,modules,preview=false){const m=metadata(graph),numeric=m.inputs.filter(i=>i.type!=="texture2D"),images=m.images;
 const lines=["shader IgnisMaterial",...Array.from(modules,([alias,path])=>'import "'+path+'"'+(alias?" as "+alias:""))];
 if(!preview)lines.push("uniform Draw(BINDING_0):","    transform: mat4","    tint: vec4");
 images.forEach((i,n)=>lines.push("input<Texture2D> img_"+i.id+"(BINDING_"+(n+1)+")"));
 if(images.length)lines.push("input<Sampler> materialSampler(BINDING_15)");
 if(numeric.length){lines.push("uniform MaterialInputs(BINDING_14):");for(const i of numeric)lines.push("    p_"+i.id+": "+(i.type==="int"?"ivec4":i.type==="uint"?"uvec4":"vec4"))}
 if(m.meta?.domain==="pbr")lines.push("uniform MaterialScene(BINDING_13):","    eye: vec4");
 if(!preview&&!graph.functions.some(f=>f.name==="vert"))lines.push("class Vertex:","    position: vec3(LOCATION_0)","    uv: vec2(LOCATION_1)","    color: vec4(LOCATION_2)","    normal: vec3(LOCATION_3)");
 lines.push("class Pixel:","    position: vec4(POSITION)","    uv: vec2(LOCATION_0)","    color: vec4(LOCATION_1)","    normal: vec3(LOCATION_2)","    worldPosition: vec3(LOCATION_3)");
 if(!preview&&!graph.functions.some(f=>f.name==="vert"))lines.push("def vert(input: Vertex) -> Pixel:","    return Pixel(Draw.transform @ vec4(input.position, 1.0), input.uv, input.color * Draw.tint, input.normal, input.position)");
 return lines.join("\n")+"\n\n"
}
export function generate(graph,{preview=false,nodePreview=null,nodePreviews=null}={}){
 validate(graph);const m=metadata(graph),modules=new Map();
 function importModule(path,alias=""){if(!validPath(path))throw Error("Invalid node module path "+path);const k=alias||"@"+path;if(modules.has(k)&&modules.get(k).path!==path)throw Error("Conflicting module aliases");modules.set(k,{alias,path})}
 for(const dep of m.usl){const path=modulePath(dep.path);if(validPath(path))importModule(path)}
 const chunks=[];
 for(const fn of graph.functions){const map=nodeMap(fn),lines=[],emitted=new Map(),symbols=new Map();const isPreview=(nodePreview||nodePreviews?.length)&&fn.name==="frag";
 function emit(n){
 if(emitted.has(n.id))return;const args=n.inputs.map((r,i)=>{const p=n.input_ports[i];if(r){emit(map.get(r[0]));let v=symbols.get(r[0]+"."+r[1]);if(v===undefined)throw Error("Missing emitted output "+r.join("."));const t=outputType(map.get(r[0]),r[1]);return t!==p.type&&compatible(t,p.type)?p.type+"("+v+")":v}return expression(p.default)});
 let value;
 const call=()=>{let target=n.function;if(n.module){const path=modulePath(n.module),alias=path.startsWith("builtin/")?"":target.includes("::")?target.split("::")[0]:aliasFor(path);importModule(path,alias);if(alias&&!target.includes("::"))target=alias+"::"+target}else if(["principled_bsdf","unlit_surface"].includes(target)){importModule(BUILTIN_OUTPUTS)}return target+"("+args.join(", ")+")"};
 if(n.op==="literal")value=n.inputs.some(Boolean)?n.type+"("+args.join(", ")+")":expression(n.value);
 else if(n.op==="reference"||n.op==="parameter")value=expression(n.expression||n.name);
 else if(n.op==="material_input")value=inputExpression(m,n.input);
 else if(n.op==="image")value="sample(img_"+n.image+", materialSampler, "+args[0]+")";
 else if(n.op==="sample_texture")value="sample("+args[0]+", materialSampler, "+args[1]+")";
 else if(n.op==="binary")value="("+args[0]+" "+n.operator+" "+args[1]+")";
 else if(n.op==="unary")value="("+n.operator+(n.operator==="not"?" ":"")+args[0]+")";
 else if(n.op==="call")value=call();
 else if(n.op==="member"){if(!identifier(n.member))throw Error("Invalid member");value=args[0]+"."+n.member}
 else if(n.op==="index")value=args[0]+"["+args[1]+"]";
 else if(n.op==="reroute")value=args[0];
 else if(n.op==="expression"){value=expression(n.expression);for(let i=0;i<(n.variables||[]).length;i++){if(!identifier(n.variables[i]))throw Error("Invalid expression variable");value=value.replace(new RegExp("\\b"+n.variables[i]+"\\b","g"),()=>args[i])}}
 else if(n.op==="assign"){if(!identifier(n.name))throw Error("Invalid assignment");lines.push("    "+n.name+(n.annotation?": "+n.annotation:"")+" = "+args[0]);value=n.name}
 else if(n.op==="code"){for(let i=0;i<(n.variables||[]).length;i++){if(!identifier(n.variables[i]))throw Error("Invalid source variable");lines.push("    "+n.variables[i]+" = "+args[i])}for(const l of String(n.code||"").split("\n"))lines.push("    "+l);for(const p of n.outputs){if(!identifier(p.name))throw Error("Invalid source output");symbols.set(n.id+"."+p.name,p.name)}emitted.set(n.id,true);return}
 else if(n.op==="return"){lines.push("    return"+(n.function?" "+call():args.length?" "+args[0]:""));emitted.set(n.id,true);return}
 if(value===undefined)throw Error("Unknown graph expression");
 const name="node_"+emitted.size;const inline=["texture2D","sampler"].includes(n.type)||n.type.includes("[")||(graph.raw&&["reference","parameter","assign"].includes(n.op));
 if(n.type==="void")lines.push("    "+value);else if(!inline)lines.push("    "+name+(n.type==="auto"?"":": "+(n.type.includes("::")?n.type:n.module&&!modulePath(n.module).startsWith("builtin/")&&n.outputs.some(p=>p.field)?(n.function.includes("::")?n.function.split("::")[0]:aliasFor(modulePath(n.module)))+"::"+n.type:n.type))+" = "+value);
 for(const p of n.outputs){if(p.field&&!identifier(p.field))throw Error("Invalid output field");symbols.set(n.id+"."+p.name,(inline?value:name)+(p.field?"."+p.field:""))}
 emitted.set(n.id,true)
 }
 if(isPreview){
 const targets=nodePreviews?.length?nodePreviews:[nodePreview],cols=Math.ceil(Math.sqrt(targets.length)),rows=Math.ceil(targets.length/cols);
 if(targets.length>1){lines.push("    cell: int = int(floor(input.uv.x * "+cols+".0)) + int(floor(input.uv.y * "+rows+".0)) * "+cols);lines.push("    input.uv = fract(input.uv * vec2("+cols+".0, "+rows+".0))")}
 for(const [i,target] of targets.entries()){const n=map.get(target.id);if(!n)throw Error("Missing preview node");const p=n.outputs.find(p=>p.name===target.port);if(!p)throw Error("Missing preview port");
 const first=lines.length;emitted.clear();symbols.clear();emit(n);const v=symbols.get(n.id+"."+p.name);let color=p.type==="vec4"?v:p.type==="vec3"?"vec4("+v+", 1.0)":p.type==="vec2"?"vec4("+v+", 0.0, 1.0)":"vec4(vec3(float("+v+")), 1.0)";
 if(target.mode==="normal")color="vec4(("+color+").xyz * 0.5 + vec3(0.5), 1.0)";else if(target.mode==="scalar")color="vec4(vec3(("+color+").x), 1.0)";
 lines.push("    return "+color);if(targets.length>1){const block=lines.splice(first);lines.push("    if cell == "+i+":",...block.map(l=>"    "+l))}}
 if(targets.length>1)lines.push("    return vec4(0.0)")
 }
 else for(const key of fn.sequence)emit(map.get(key));
 if(!lines.length)lines.push("    return"+(fn.return_type==="None"||fn.return_type==="void"?"":" "+defaultValue(fn.return_type||"vec4")));
 const sig=fn.name==="frag"&&!graph.raw?"def frag(input: Pixel) -> vec4:":fn.signature;
 if(typeof sig!=="string"||(!graph.raw&&/[\r\n]/.test(sig))||!sig.startsWith("def "))throw Error("Invalid graph function signature");
 chunks.push((fn.decorators?fn.decorators+"\n":"")+sig+"\n"+lines.join("\n"))
 }
 const imports=new Map();for(const {alias,path} of modules.values()){const key=alias||"@"+path;imports.set(key,path)}
 // Unqualified desktop calls use original library imports; aliased browser calls
 // use an explicit namespace. Avoid importing the same module twice.
 const pathsWithAlias=new Set([...modules.values()].filter(x=>x.alias).map(x=>x.path));
 const finalModules=new Map();for(const {alias,path} of modules.values()){if(!alias&&pathsWithAlias.has(path))continue;finalModules.set(alias||"@"+path,path)}
  // Map permits only one empty key; keep all unaliased imports individually.
 const headerModules=[...finalModules].map(([alias,path])=>[alias.startsWith("@")?"":alias,path]);
 return (graph.raw?graph.header.trimEnd()+"\n\n":declarationHeader(graph,headerModules,preview))+chunks.join("\n\n")+"\n"
}
export function toMaterial(graph){validate(graph);if(graph.raw)throw Error("Raw shader graphs export as USL, not .material documents");const m=metadata(graph),g=clone(graph);delete g.material;const deps=clone(m.usl);for(const fn of graph.functions)for(const n of fn.nodes){const path=n.module||(n.function&&["principled_bsdf","unlit_surface"].includes(n.function)?BUILTIN_OUTPUTS:null);if(path&&!deps.some(d=>modulePath(d.path)===modulePath(path)))deps.push({path})}return {format:"ignis.material",version:1,meta:clone(m.meta),images:clone(m.images),inputs:clone(m.inputs),usl:deps,graph:g}}
export function fromMaterial(doc){if(doc?.format!=="ignis.material"||doc.version!==1||!doc.graph)throw Error("Expected ignis.material version 1");const graph=clone(doc.graph);graph.material={meta:clone(doc.meta||{name:"Material",domain:"unlit"}),images:clone(doc.images||[]),inputs:clone(doc.inputs||[]),usl:clone(doc.usl||[])};validate(graph);return graph}
