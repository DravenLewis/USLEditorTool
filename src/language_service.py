"""Reuse the VS Code extension's actual parser and catalog in Qt's JavaScript engine."""

import json
from pathlib import Path
import re
import sys

from app_paths import ROOT, LANGUAGE_ROOT, TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from PySide6.QtQml import QJSEngine

BRIDGE = r"""
function compact(s) {
    return {name:s.name,kind:s.kind||'variable',type:s.type||'',detail:s.signature||s.type||'',
        documentation:s.documentation||'',file:s.file||'',line:s.line||0,column:s.column||0,
        params:(s.params||[]).filter(p=>p.name!=='self')};
}
function build(request){return request.documents.map(d=>language.parse(d.text,d.file));}
function complete(request){
    const models=build(request),text=models[0].text,row=request.row,col=request.column;
    const prefix=(models[0].source[row]||'').slice(0,col);
    const offset=models[0].source.slice(0,row).reduce((n,l)=>n+l.length+1,0)+col;
    if(language.inTrivia(text,offset))return [];
    const member=language.memberAt(models,row,prefix);
    let result;
    if(member)result=member.members.map(compact);
    else if(/@\w*$/.test(prefix))result=catalog.annotations.map(([name,args,doc])=>({name,kind:'annotation',detail:'@'+name,documentation:doc,insert:name+(args.length?'('+args.join(', ')+')':'')}));
    else if(/(?::|->|(?:rw)?storage<)\s*\w*$/.test(prefix))result=[...catalog.types,'None',...[...language.globals(models).values()].filter(s=>s.kind==='class').map(s=>s.name)].map(name=>({name,kind:'type'}));
    else{
        const symbols=language.visible(models,row,col);result=[...symbols.values()].map(compact);
        for(const s of catalog.builtins.values())if(!symbols.has(s.name))result.push(compact(s));
        for(const name of [...catalog.types,...catalog.keywords])if(!symbols.has(name)&&!catalog.builtins.has(name))result.push({name,kind:catalog.types.includes(name)?'type':'keyword'});
    }
    const partial=(prefix.match(/[A-Za-z_]\w*$/)||[''])[0].toLowerCase();
    return result.filter(s=>s.name.toLowerCase().startsWith(partial)).map(s=>{
        if(!s.insert)s.insert=s.name+(['function','method'].includes(s.kind)?'('+(s.params||[]).map(p=>p.name).join(', ')+')':'');
        return s;
    });
}
function signature(request){
    const models=build(request),prefix=(models[0].source[request.row]||'').slice(0,request.column);
    const m=/([A-Za-z_]\w*)\(([^()]*)$/.exec(prefix);if(!m)return null;
    const symbol=language.visible(models,request.row,request.column).get(m[1])||catalog.builtins.get(m[1]);
    if(!symbol)return null;const result=compact(symbol);result.active=(m[2].match(/,/g)||[]).length;return result;
}
function definition(request){
    const models=build(request),line=models[0].source[request.row]||'',col=request.column;
    const start=line.slice(0,col).search(/[A-Za-z_]\w*$/),tail=/^\w*/.exec(line.slice(col))[0];
    if(start<0)return null;const word=line.slice(start,col)+tail,s=language.symbolAt(models,request.row,start,word);return s?compact(s):null;
}
function hover(request){
    const models=build(request),model=models[0],row=request.row,col=request.column;
    const line=model.source[row]||'';
    const offset=model.source.slice(0,row).reduce((n,l)=>n+l.length+1,0)+col;
    if(language.inTrivia(model.text,offset))return null;
    const pattern=/\b(?:\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|[A-Za-z_]\w*)\b/g;
    let token;
    while((token=pattern.exec(line))!==null){
        if(col<token.index||col>=token.index+token[0].length)continue;
        const word=token[0];
        if(/^\d/.test(word))return {name:word,detail:word+' : '+(/[.eE]/.test(word)?'float':'int'),documentation:'Numeric literal. Vector constructors can broadcast one value to all components.'};
        const stages={vert:'Vertex stage entry point. Transforms vertices and returns a structure containing vec4 @position.',frag:'Fragment stage entry point. Returns an RGBA vec4 or a structure with @target outputs.',compute:'Compute stage entry point. Use @workgroup(x, y, z) and invocation ID annotations.'};
        if(stages[word.toLowerCase()])return {name:word,detail:word+'() — shader entry point',documentation:stages[word.toLowerCase()]};
        const symbol=language.symbolAt(models,row,token.index,word);
        if(symbol){
            const result=compact(symbol);
            result.documentation=result.documentation.split('\n').map(line=>{
                if(line.startsWith('@node ')){try{return JSON.parse(line.slice(6)).description||'';}catch(e){return '';}}
                return line;
            }).filter(Boolean).join('\n');
            return result;
        }
        if(catalog.types.includes(word))return {name:word,detail:word,documentation:'USL GPU value type. Use '+word+'(...) to construct a value.'};
        return null;
    }
    return null;
}
"""


class LanguageService:
    def __init__(self):
        self.engine = QJSEngine()
        self.evaluate(
            "for (const p of [Array.prototype,String.prototype]) if(!p.at)Object.defineProperty(p,'at',{value:function(i){i=Math.trunc(i);if(i<0)i+=this.length;return this[i];}});"
        )
        folder = LANGUAGE_ROOT
        self.evaluate(
            "var catalog=(function(){const module={exports:{}};"
            + (folder / "catalog.js").read_text(encoding="utf-8")
            + ";return module.exports;})();"
        )
        self.evaluate(
            'var language=(function(){const module={exports:{}};const require=name=>name==="./catalog"?catalog:{};'
            + (folder / "language.js").read_text(encoding="utf-8")
            + ";return module.exports;})();"
        )
        self.evaluate(BRIDGE)
        self.buffers = {}
        self.include_paths = []

    def evaluate(self, source):
        result = self.engine.evaluate(source)
        if result.isError():
            raise ValueError(
                "USL language service: "
                + result.toString()
                + " at "
                + result.property("lineNumber").toString()
            )
        return result.toVariant()

    def imports(self, text, file):
        return (
            self.evaluate(
                "language.parse("
                + json.dumps(text)
                + ","
                + json.dumps(str(file))
                + ").imports"
            )
            or []
        )

    def documents(self, text, file):
        file = Path(file).resolve()
        result = [{"text": text, "file": str(file)}]
        visited = {str(file).casefold()}
        i = 0
        while i < len(result) and len(result) < 64:
            item = result[i]
            i += 1
            for request in self.imports(item["text"], item["file"]):
                for directory in [Path(item["file"]).parent, *self.include_paths]:
                    target = (Path(directory) / request["request"]).resolve()
                    key = str(target).casefold()
                    if key in visited:
                        break
                    try:
                        content = self.buffers.get(str(target))
                    except KeyError:
                        content = None
                    if content is None:
                        if not target.is_file() or target.stat().st_size > 512 * 1024:
                            continue
                        content = target.read_text(encoding="utf-8-sig")
                    visited.add(key)
                    result.append({"text": content, "file": str(target)})
                    break
        return result

    def request(self, action, text, file, row, column):
        if len(text) > 512 * 1024:
            return [] if action == "complete" else None
        request = {
            "documents": self.documents(text, file),
            "row": row,
            "column": column,
        }
        return self.evaluate(action + "(" + json.dumps(request) + ")")

    def complete(self, text, file, row, column):
        prefix = text.splitlines()[row][:column] if row < len(text.splitlines()) else ""
        match = re.match(r'^\s*import\s+("?)([^"\r\n]*)$', prefix)
        if match:
            quoted = bool(match[1])
            request = match[2] if quoted else match[2].replace(".", "/")
            folder, _, partial = request.rpartition("/")
            items = {}
            for root in [Path(file).parent, *self.include_paths]:
                directory = Path(root) / folder
                if not directory.is_dir():
                    continue
                for path in sorted(directory.iterdir())[:1024]:
                    if path.name.startswith("."):
                        continue
                    if path.is_file() and path.suffix != ".usl":
                        continue
                    name = path.name if quoted or path.is_dir() else path.stem
                    if not name.lower().startswith(partial.lower()):
                        continue
                    if path.is_file() and not re.search(
                        r"^\s*module\s+", path.read_text(encoding="utf-8-sig"), re.M
                    ):
                        continue
                    items[name] = {
                        "name": name,
                        "kind": "module",
                        "insert": (
                            name + ("/" if quoted else ".") if path.is_dir() else name
                        ),
                        "detail": str(path),
                        "replace_length": len(partial),
                    }
            return list(items.values())
        return self.request("complete", text, file, row, column) or []
