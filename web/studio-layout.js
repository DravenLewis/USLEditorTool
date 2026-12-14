const $=id=>document.getElementById(id),mobile=matchMedia("(max-width: 900px)");
const state={graph:"canvas",code:"editor"},panes={graph:[["library","Nodes"],["canvas","Graph"],["inspector","Inspector"],["preview","Preview"],["bottom","Output"]],code:[["library","Files"],["editor","Code"],["preview","Preview"],["bottom","Output"]]};
const isGraph=()=>!$("graph-workspace").hidden,workspace=()=>isGraph()?"graph":"code";
const click=id=>$(id)?.click();
function showBottom(ws,pane){const root=$(ws+"-bottom");root.hidden=false;for(const b of root.querySelectorAll("[data-bottom]")){const active=b.dataset.bottom===pane;b.setAttribute("aria-selected",String(active));$(b.dataset.bottom).hidden=!active}if(pane==="graph-source-pane"&&!$("graph-source-toggle").checked)click("graph-source-toggle");notify()}
function notify(){window.dispatchEvent(new Event("usl:layout"))}
function setPane(pane){const ws=workspace();if(!panes[ws].some(([id])=>id===pane))return;state[ws]=pane;$(ws+"-workspace").dataset.pane=pane;if(pane==="bottom"){const root=$(ws+"-bottom");root.hidden=false;if(ws==="graph"&&!$("graph-source-toggle").checked)click("graph-source-toggle")}if(pane==="preview"){$(ws+"-right").classList.remove("dock-off");$(ws+"-preview-dock").classList.remove("dock-off")}if(pane==="inspector")$("graph-inspector").classList.remove("dock-off");if(pane==="library")$(ws+"-library").classList.remove("dock-off");renderNav();notify()}
function renderNav(){const ws=workspace(),nav=$("mobile-panes");nav.replaceChildren();for(const [id,label] of panes[ws]){const b=document.createElement("button");b.type="button";b.textContent=label;b.dataset.pane=id;b.setAttribute("aria-selected",String(state[ws]===id));b.onclick=()=>setPane(id);nav.append(b)}}
function sync(){const graph=isGraph();$("graph-tools").hidden=!graph;$("graph-auto-label").hidden=!graph;$("code-auto-label").hidden=graph;renderNav();notify()}
function toggleDock(id,pane){const target=$(id);if(mobile.matches){target.classList.remove("dock-off");setPane(pane)}else{target.classList.toggle("dock-off");notify()}}
const actions={
 "context-save":()=>click(isGraph()?"graph-export":"source-download"),
 "graph-copy":()=>window.uslGraphCommands.copy(),"graph-paste":()=>window.uslGraphCommands.paste(),"graph-duplicate":()=>window.uslGraphCommands.duplicate(),"graph-delete":()=>window.uslGraphCommands.delete(),"graph-select-all":()=>window.uslGraphCommands.selectAll(),
 "library-reload":()=>window.uslGraphCommands.reload(),
 "workspace-preview":()=>{if(isGraph())window.uslGraphCommands.preview();else click("code-preview-run");if(mobile.matches)setPane("preview")},
 "view-library":()=>{if(!isGraph())click("graph-tab");toggleDock("graph-library","library")},
 "view-inspector":()=>{if(!isGraph())click("graph-tab");toggleDock("graph-inspector","inspector")},
 "view-preview":()=>toggleDock(workspace()+"-preview-dock","preview"),
 "view-project":()=>{if(isGraph())click("code-tab");toggleDock("code-library","library")},
 "view-generated":()=>{const ws=workspace();showBottom(ws,ws==="graph"?"graph-source-pane":"code-output-pane");if(mobile.matches)setPane("bottom")},
 "view-diagnostics":()=>{const ws=workspace();showBottom(ws,ws==="graph"?"graph-diagnostic-pane":"code-diagnostic-pane");if(mobile.matches)setPane("bottom")},
 "view-settings":()=>{if(isGraph())click("code-tab");$("compiler-options").open=!$("compiler-options").open;if(mobile.matches)setPane("editor")},
 "help-controls":()=>$("controls-help").showModal()
};
$("workspace-save").onclick=actions["context-save"];$("workspace-preview").onclick=actions["workspace-preview"];
for(const m of document.querySelectorAll(".menu")){m.addEventListener("toggle",()=>{if(m.open)for(const other of document.querySelectorAll(".menu[open]"))if(other!==m)other.open=false})}
document.addEventListener("click",e=>{const item=e.target.closest("[data-command]");if(item){const ws=item.dataset.workspace;if(ws&&ws!==workspace())click(ws+"-tab");const target=item.dataset.command;if(actions[target])actions[target]();else click(target);for(const m of document.querySelectorAll(".menu[open]"))m.open=false}else if(!e.target.closest(".menu"))for(const m of document.querySelectorAll(".menu[open]"))m.open=false});
for(const b of document.querySelectorAll("[data-bottom]"))b.onclick=()=>showBottom(b.dataset.bottom.split("-")[0],b.dataset.bottom);
$("graph-bottom-close").onclick=()=>{if(mobile.matches)setPane("canvas");else $("graph-bottom").hidden=true;notify()};
$("add-source").onclick=()=>click("add");$("source-open-command").onclick=()=>click("source-upload-button");$("source-save-command").onclick=()=>click("source-download");
$("use-in-material").onclick=()=>window.uslGraphCommands.useModule(window.uslProject.active());
$("edit-node-interface").onclick=()=>window.uslGraphCommands.editInterface(window.uslProject.active());
$("graph-preview-mode").onchange=e=>{if(e.target.selectedIndex===0)return;const mode=["","post","fullscreen","scene","surface"][e.target.selectedIndex];e.target.selectedIndex=0;click("code-tab");$("code-preview-mode").value=mode;click("code-preview-run");if(mobile.matches)setPane("preview")};
window.addEventListener("usl:workspace",sync);window.addEventListener("usl:file-opened",()=>{if(mobile.matches&&!isGraph())setPane("editor")});window.addEventListener("usl:node-added",()=>{if(mobile.matches&&isGraph())setPane("canvas")});
window.addEventListener("usl:compile-error",()=>{if(!isGraph()){showBottom("code","code-diagnostic-pane");if(mobile.matches)setPane("bottom")}});
$("code-preview-run").addEventListener("click",()=>{if(mobile.matches)setPane("preview")});
for(const el of [$("preview-status"),$("graph-status")])new MutationObserver(()=>{$("graph-diagnostics").textContent=[$("graph-status").textContent,$("preview-status").textContent].filter(Boolean).join("\n")}).observe(el,{childList:true,subtree:true,characterData:true});
mobile.addEventListener("change",()=>{sync();$("compiler-options").open=!mobile.matches;if(!mobile.matches)for(const p of document.querySelectorAll(".dock-off"))p.classList.remove("dock-off")});
document.addEventListener("keydown",e=>{if(e.key==="Escape")for(const m of document.querySelectorAll(".menu[open]"))m.open=false;if(e.key==="F5"&&isGraph()&&!$("custom-dialog").open&&!$("node-designer").open){e.preventDefault();actions["workspace-preview"]()}});
for(const c of [$("material-preview"),$("code-preview")])c.addEventListener("dblclick",()=>click(c.id==="material-preview"?"preview-reset":"code-preview-reset"));
sync();

if(mobile.matches)$("compiler-options").open=false;
