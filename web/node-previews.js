import {createPreview} from "./preview.js";
export function createNodePreviews(status){
 const atlas=document.createElement("canvas"),mesh=document.createElement("select"),lit=document.createElement("input"),reset=document.createElement("button");
 mesh.add(new Option("Quad","Quad"));let targets=[],key="";
 const renderer=createPreview(atlas,status,mesh,lit,reset,{flat:true,onDraw(c){
  if(!targets.length)return;const cols=Math.ceil(Math.sqrt(targets.length)),rows=Math.ceil(targets.length/cols);
  targets.forEach((t,i)=>{const ctx=t.canvas.getContext("2d");ctx.drawImage(c,(i%cols)*96,(rows-1-Math.floor(i/cols))*96,96,96,0,0,96,96)})
 }});
 return {update(graph,files,next,animate){targets=next;const cols=Math.ceil(Math.sqrt(next.length)),rows=Math.ceil(next.length/cols);if(atlas.width!==cols*96||atlas.height!==rows*96){atlas.width=cols*96;atlas.height=rows*96}renderer.update(graph,files,{nodePreviews:next.map(({id,port,mode})=>({id,port,mode})),animate})},pause(){targets=[];renderer.pause()}}
}
