import {installCodeEditor} from "./code-workspace.js";
import {installShaderPreview} from "./code-preview.js";
import {builtinFiles} from "./builtin-library.js";
const $ = id => document.getElementById(id);
const starter = {"main.usl":`shader Example
import "color.usl" as Color

class Pixel:
    position: vec4(POSITION)

def frag(p: Pixel) -> vec4:
    return Color::blue()
`,"color.usl":`module Color
def blue() -> vec4:
    return vec4(0.20392157, 0.59607843, 0.85882353, 1.0)
`};
const key = "usl-studio-project-v1";
function validPath(p){return typeof p==="string" && /^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\.usl$/.test(p)}
function validate(value){if(!value || typeof value!=="object" || Array.isArray(value)) throw Error("Expected a project object");const entries=Object.entries(value);if(!entries.length || entries.some(([p,s])=>!validPath(p)||typeof s!=="string"))throw Error("Invalid .usl project paths or contents");return Object.assign(Object.create(null),value)}
let files;try{files=validate(JSON.parse(localStorage.getItem(key)))}catch{files=validate(starter)}
files=Object.assign(Object.create(null),builtinFiles,files);
let active=Object.hasOwn(files,"main.usl")?"main.usl":Object.keys(files)[0], entry=Object.hasOwn(files,"main.usl")?"main.usl":active, ready=false, busy=false, codeEditor=null;
function persist(){try{localStorage.setItem(key,JSON.stringify(files))}catch{$("status").textContent="Local save unavailable; export your project."}}
function refresh(){const list=$("files"), selector=$("entry");list.replaceChildren();selector.replaceChildren();for(const name of Object.keys(files).sort()){const b=document.createElement("button");b.textContent=name;b.classList.toggle("active",name===active);b.onclick=()=>{active=name;refresh();window.dispatchEvent(new Event("usl:file-opened"))};list.append(b);const o=document.createElement("option");o.value=o.textContent=name;selector.append(o)}selector.value=entry;$("source").value=files[active];$("filename").textContent=active;persist();codeEditor?.refresh();window.dispatchEvent(new Event("usl:files"))}
$("source").addEventListener("input",()=>{files[active]=$("source").value;persist();window.dispatchEvent(new Event("usl:files"))});
codeEditor=installCodeEditor({getFiles:()=>files,getActive:()=>active,open:path=>{if(Object.hasOwn(files,path)){active=path;refresh()}},compile:()=>$("compile").click(),preview:()=>$("code-preview-run").click()});
$("entry").onchange=e=>entry=e.target.value;
$("add").onclick=()=>{const p=prompt("Relative .usl file path","new.usl");if(p===null)return;if(!validPath(p)||Object.hasOwn(files,p)){alert("Invalid or existing .usl path");return}files[p]="module NewModule\n";active=p;refresh()};
$("remove").onclick=()=>{if(Object.keys(files).length===1||!confirm("Delete "+active+"?"))return;delete files[active];if(entry===active)entry=Object.keys(files)[0];active=Object.keys(files)[0];refresh()};
$("save").onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(files,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="usl-project.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
$("load").onclick=()=>$("upload").click();
$("upload").onchange=async e=>{try{const f=e.target.files[0];if(f&&confirm("Replace the current project?")){files=Object.assign(Object.create(null),builtinFiles,validate(JSON.parse(await f.text())));active=entry=Object.keys(files)[0];refresh()}}catch(err){alert(err.message)}finally{e.target.value=""}};
function setReady(value){ready=value;$("compile").disabled=!ready||busy}
const worker=new Worker("./compiler-worker.js");
worker.onmessage=({data})=>{if(data.kind==="ready"){$("status").textContent="Compiler ready";setReady(true)}else if(data.kind==="result"){busy=false;setReady(true);$("output-title").textContent=data.target==="glsl"?"Generated GLSL ES":"Generated HLSL";$("output").textContent=data.output||"";$("diagnostics").textContent=data.error||"";$("status").textContent=data.error?"Compilation failed":"Compilation successful";codeEditor.diagnostics(data.error||"");if(data.error)window.dispatchEvent(new Event("usl:compile-error"))}else if(data.kind==="fatal"){busy=false;setReady(false);$("status").textContent="Compiler unavailable";$("diagnostics").textContent=data.error}};
worker.onerror=e=>{busy=false;setReady(false);$("status").textContent="Compiler unavailable";$("diagnostics").textContent=e.message};
$("compile").onclick=()=>{const limit=Number($("limit").value);if(!ready||busy||!Number.isInteger(limit)||limit<1||limit>65536){$("diagnostics").textContent="Enter a valid binding slot count.";return}busy=true;setReady(true);$("status").textContent="Compiling…";$("diagnostics").textContent="";codeEditor.diagnostics("");worker.postMessage({files,entry,stage:Number($("stage").value),limit,target:$("target").value,allowDeprecated:$("legacy").checked})};refresh();
$("copy-output").onclick=async()=>{try{await navigator.clipboard.writeText($("output").textContent)}catch{alert("Select and copy the generated code manually.")}};
// Share local project files with graph authoring without exposing credentials or a server.
window.uslProject={active:()=>active,files:()=>({...files}),restore:incoming=>{files=validate(incoming);if(!Object.hasOwn(files,active))active=Object.keys(files)[0];if(!Object.hasOwn(files,entry))entry=active;refresh()},putMany:incoming=>{const next=validate(incoming);files=Object.assign(Object.create(null),files,next);persist();refresh()},put:(path,source)=>{if(!validPath(path)||typeof source!=="string")throw Error("Invalid USL file");files[path]=source;persist();refresh()},open:path=>{if(Object.hasOwn(files,path)){active=path;refresh();$("code-tab").click();window.dispatchEvent(new Event("usl:file-opened"))}}};
window.addEventListener("usl:project-changed",()=>refresh());
installShaderPreview({getFiles:()=>({...files}),getActive:()=>active,getEntry:()=>entry,getLegacy:()=>$("legacy").checked,getLimit:()=>Number($("limit").value)});
// Graph authoring only writes a named generated file, never overwrites arbitrary source.
window.addEventListener("usl:generated",event=>{
    const path="graph.usl";
    if(Object.hasOwn(files,path)&&!confirm("Replace the generated graph.usl file?"))return;
    files[path]=event.detail.source;active=entry=path;$("stage").value="1";refresh();
    $("code-tab").click();
    if(event.detail.compile&&ready&&!busy)$("compile").click();
    else if(event.detail.compile)$("diagnostics").textContent="Compiler is not ready. Use Compile when it becomes available.";
});

$("source-to-graph").onclick=()=>window.dispatchEvent(new CustomEvent("usl:import-graph",{detail:{source:files[active],path:active}}));
$("source-download").onclick=()=>{const a=document.createElement("a"),url=URL.createObjectURL(new Blob([files[active]],{type:"text/plain"}));a.href=url;a.download=active.split("/").at(-1);a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
$("source-upload-button").onclick=()=>$("source-upload").click();$("source-upload").onchange=async e=>{try{for(const file of e.target.files){if(!validPath(file.name))throw Error("Invalid USL file name");if(Object.hasOwn(files,file.name)&&!confirm("Replace "+file.name+"?"))continue;files[file.name]=await file.text();active=entry=file.name}refresh()}catch(err){alert(err.message)}finally{e.target.value=""}};
