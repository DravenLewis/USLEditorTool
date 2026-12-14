// Included in Compiler.cpp inside namespace usl. Uses the validated internal AST.
namespace detail {
class GLSLEmitter {
    const Module& m;
    Stage stage;
    std::set<std::string> liveFunctions, liveTypes;
    std::map<std::string, const Function*> functions;
    std::map<std::string, const Resource*> resources;
    std::set<std::pair<unsigned,unsigned>> pairs;
    std::string out;
    std::set<std::string> emitted, visiting;
    [[noreturn]] void fail(const Token& t, const std::string& message) const {
        throw CompileError({t.file.empty()?m.file:t.file, "GLSL ES: "+message, t.at});
    }
    static std::string id(const std::string& n) { return "u_"+n; }
    static bool vec(const std::string& t) {
        return t.starts_with("vec") || t.starts_with("ivec") || t.starts_with("uvec");
    }
    static bool scalar(const std::string& t) {
        return t=="float" || t=="int" || t=="uint";
    }
    static bool integer(const std::string& t) { return t=="int" || t=="uint" || t.starts_with("ivec") || t.starts_with("uvec"); }
    std::string type(const std::string& t) const { return m.structs.contains(t)?id(t):t; }
    std::string field(const Field& f) const {
        return type(f.type)+" "+id(f.name)+(f.arraySize?"["+std::to_string(f.arraySize)+"]":"");
    }
    std::string cast(const std::string& t,const std::string& src,const std::string& value) const {
        if(t==src)return value;
        if(scalar(t)&&scalar(src))return type(t)+"("+value+")";
        if(vec(t)&&scalar(src))return type(t)+"("+value+")";
        return value;
    }
    std::string zero(const std::string& t) const {
        if(m.structs.contains(t))return id("usl_make_"+t)+"()";
        if(t=="bool")return "false";
        if(t=="int")return "0";
        if(t=="uint")return "0u";
        if(t=="float")return "0.0";
        return type(t)+"(0)";
    }
    const Resource& samplerResource(const Expr& e,ResourceKind kind) const {
        auto found=resources.find(e.token.text);
        if(e.kind!=Expr::Name||found==resources.end()||found->second->kind!=kind)
            fail(e.token,"texture and sampler arguments must reference global resources");
        return *found->second;
    }
    std::string pairName(const Expr& e) const {
        auto& a=samplerResource(*e.args[0],ResourceKind::Texture2D);
        auto& b=samplerResource(*e.args[1],ResourceKind::Sampler);
        return "usl_tex_"+std::to_string(a.binding)+"_"+std::to_string(b.binding);
    }
    void markType(const std::string& t) {
        if(m.structs.contains(t)&&liveTypes.insert(t).second)
            for(auto& f:m.structs.at(t).fields)markType(f.type);
    }
    void markExpr(const Expr& e) {
        markType(e.type);
        if(e.kind==Expr::Call&&functions.contains(e.token.text))markFunction(*functions.at(e.token.text));
        if(e.kind==Expr::Call&&(e.token.text=="sample"||e.token.text=="sampleLevel"))
            pairs.insert({samplerResource(*e.args[0],ResourceKind::Texture2D).binding,samplerResource(*e.args[1],ResourceKind::Sampler).binding});
        if(e.type.starts_with("storage:")||e.type.starts_with("rwstorage:"))
            fail(e.token,"storage buffers are not supported by WebGL 2");
        for(auto& a:e.args)markExpr(*a);
    }
    void markStatement(const Statement& s) {
        markType(s.type);
        if(s.expr)markExpr(*s.expr);
        if(s.right)markExpr(*s.right);
        for(auto& child:s.children)markStatement(*child);
    }
    void markFunction(const Function& f) {
        if(!liveFunctions.insert(f.name).second)return;
        markType(f.result);for(auto& p:f.params)markType(p.type);markStatement(*f.body);
    }
    std::string expr(const Expr& e) const {
        const auto& n=e.token.text;std::vector<std::string>a;
        for(auto& x:e.args)a.push_back(expr(*x));
        switch(e.kind) {
        case Expr::Name:return id(n);
        case Expr::Literal:{auto v=n;if(e.type=="float"){if(v.ends_with("f"))v.pop_back();if(v.find_first_of(".eE")==std::string::npos)v+=".0";}return v;}
        case Expr::Member:return "("+a[0]+")."+(vec(e.args[0]->type)?n:id(n));
        case Expr::Index:return "("+a[0]+")["+a[1]+"]";
        case Expr::Unary:return "("+n+a[0]+")";
        case Expr::Binary:{
            const auto& l=e.args[0]->type;const auto& r=e.args[1]->type;
            if(n=="=="||n=="!="||n=="<"||n==">"||n=="<="||n==">="){
                if(l!=r&&scalar(l)&&scalar(r)){const auto t=l=="float"||r=="float"?"float":l;a[0]=cast(t,l,a[0]);a[1]=cast(t,r,a[1]);}
            }else if(n!="<<"&&n!=">>"){
                if(scalar(l)&&scalar(r)&&scalar(e.type)){a[0]=cast(e.type,l,a[0]);a[1]=cast(e.type,r,a[1]);}
                else if(vec(e.type)){const auto t=e.type.starts_with("ivec")?"int":e.type.starts_with("uvec")?"uint":"float";if(scalar(l))a[0]=cast(t,l,a[0]);if(scalar(r))a[1]=cast(t,r,a[1]);}
                else if(e.type.starts_with("mat")){if(scalar(l))a[0]=cast("float",l,a[0]);if(scalar(r))a[1]=cast("float",r,a[1]);}
            }
            return "("+a[0]+" "+n+" "+a[1]+")";
        }
        case Expr::Conditional:return "("+a[0]+" ? "+cast(e.type,e.args[1]->type,a[1])+" : "+cast(e.type,e.args[2]->type,a[2])+")";
        case Expr::MethodCall:fail(e.token,"unresolved method");
        case Expr::Call:{
            if(n=="sample"||n=="sampleLevel")
                return std::string(n=="sample"?"texture(":"textureLod(")+pairName(e)+", "+a[2]+(a.size()==4?", "+cast("float",e.args[3]->type,a[3]):"")+")";
            std::string target=n;
            if(functions.contains(n)){target=id(n);const auto& f=*functions.at(n);for(std::size_t i=0;i<a.size();++i)a[i]=cast(f.params[i].type,e.args[i]->type,a[i]);}
            else if(n.starts_with("usl_make_")){target=id(n);auto& f=m.structs.at(e.type).fields;for(std::size_t i=0;i<a.size();++i)a[i]=cast(f[i].type,e.args[i]->type,a[i]);}
            else if(n.starts_with("usl_diagonal_")){target=e.type;a[0]=cast("float",e.args[0]->type,a[0]);}
            else if(n=="saturate")target="usl_saturate";
            else if(n=="atan2")target="atan";
            else if(n=="dFdx"||n=="dFdy"){if(stage!=Stage::Fragment)fail(e.token,"derivatives require fragment stage");}
            // USL/HLSL accepts numeric scalar conversions at call sites.
            else if(n=="mix"||n=="clamp"||n=="smoothstep"||n=="min"||n=="max"||n=="pow"||n=="step"||n=="mod"){
                for(std::size_t i=1;i<a.size();++i)if(scalar(e.args[i]->type)){
                    auto base=e.args[0]->type; if(vec(base))base=base.starts_with("ivec")?"int":base.starts_with("uvec")?"uint":"float";
                    a[i]=cast(base,e.args[i]->type,a[i]);
                    if(vec(e.args[0]->type)&&(n=="pow"||n=="smoothstep"||n=="step"))a[i]=cast(e.args[0]->type,base,a[i]);
                }
            }
            std::string result=target+"(";for(std::size_t i=0;i<a.size();++i)result+=(i?", ":"")+a[i];return result+")";
        }
        }
        return {};
    }
    std::string stmt(const Statement& s,const Function& f,int indent=0) const {
        const auto pad=std::string(indent*4,' ');std::string result=pad;
        switch(s.kind){
        case Statement::Block:result+="{\n";for(auto& c:s.children)result+=stmt(*c,f,indent+1);return result+pad+"}\n";
        case Statement::Declare:result+=type(s.type)+" "+id(s.name)+" = "+(s.expr?cast(s.type,s.expr->type,expr(*s.expr)):zero(s.type));break;
        case Statement::Assign:result+=expr(*s.expr)+" "+s.op+(s.right?" "+cast(s.expr->type,s.right->type,expr(*s.right)):"");break;
        case Statement::Expression:result+=expr(*s.expr);break;
        case Statement::Return:result+="return"+(s.expr?" "+cast(f.result,s.expr->type,expr(*s.expr)):"");break;
        case Statement::If:result+="if ("+expr(*s.expr)+")\n"+stmt(*s.children[0],f,indent);if(s.children.size()==2)result+=pad+"else\n"+stmt(*s.children[1],f,indent);return result;
        case Statement::While:return result+"while ("+expr(*s.expr)+")\n"+stmt(*s.children[0],f,indent);
        case Statement::For:{auto a=stmt(*s.children[0],f),b=stmt(*s.children[1],f);a.resize(a.size()-2);b.resize(b.size()-2);return result+"for ("+a+"; "+expr(*s.expr)+"; "+b+")\n"+stmt(*s.children[2],f,indent);}
        case Statement::Break:result+="break";break;
        case Statement::Continue:result+="continue";break;
        case Statement::Discard:if(stage!=Stage::Fragment)fail(s.token,"discard requires fragment stage");result+="discard";break;
        }
        return result+";\n";
    }
    void structure(const Struct& s) {
        if(emitted.contains(s.name))return;
        if(!visiting.insert(s.name).second)fail(s.token,"recursive structure");
        for(auto& f:s.fields)if(m.structs.contains(f.type))structure(m.structs.at(f.type));
        if(s.fields.empty())fail(s.token,"empty structures are not supported");
        out+="struct "+id(s.name)+" {\n";for(auto& f:s.fields)out+="    "+field(f)+";\n";out+="};\n";
        const auto helper=id("usl_make_"+s.name);
        out+=id(s.name)+" "+helper+"() { "+id(s.name)+" r; ";
        for(auto& f:s.fields){if(f.arraySize)out+="for (int i=0;i<"+std::to_string(f.arraySize)+";++i) r."+id(f.name)+"[i]="+zero(f.type)+"; ";else out+="r."+id(f.name)+"="+zero(f.type)+"; ";}
        out+="return r; }\n";
        if(std::none_of(s.fields.begin(),s.fields.end(),[](const auto& f){return f.arraySize!=0;})){
            out+=id(s.name)+" "+helper+"(";std::string args;
            for(std::size_t i=0;i<s.fields.size();++i){const auto arg="a"+std::to_string(i);out+=(i?", ":"")+type(s.fields[i].type)+" "+arg;args+=(i?", ":"")+arg;}
            out+=") { return "+id(s.name)+"("+args+"); }\n";
        }
        visiting.erase(s.name);emitted.insert(s.name);
    }
    std::string signature(const Function& f)const{
        std::string sig=type(f.result)+" "+id(f.name)+"(";
        for(std::size_t i=0;i<f.params.size();++i)sig+=(i?", ":"")+type(f.params[i].type)+" "+id(f.params[i].name);
        return sig+")";
    }
    std::string location(const std::string& prefix,const Field& f)const{return prefix+std::to_string(f.location);}
    void interface(const Function& f){
        const auto& input=m.structs.at(f.params[0].type);
        for(const auto& p:input.fields){
            if(p.arraySize)fail(f.token,"array stage interfaces are not supported");
            if(p.semantic=="location"){
                if(stage==Stage::Vertex)out+="layout(location="+std::to_string(p.location)+") in "+type(p.type)+" "+location("usl_attr_",p)+";\n";
                else out+=std::string(integer(p.type)?"flat ":"")+"in "+type(p.type)+" "+location("usl_vary_",p)+";\n";
            }
        }
        if(stage==Stage::Vertex){
            for(auto& p:m.structs.at(f.result).fields)if(p.semantic=="location"){
                if(p.arraySize)fail(f.token,"array stage interfaces are not supported");
                out+=std::string(integer(p.type)?"flat ":"")+"out "+type(p.type)+" "+location("usl_vary_",p)+";\n";
            }
        }else if(f.result=="vec4")out+="layout(location=0) out vec4 usl_target_0;\n";
        else for(auto& p:m.structs.at(f.result).fields)out+="layout(location="+std::to_string(p.location)+") out vec4 "+location("usl_target_",p)+";\n";
        out+="void main() {\n    "+id(input.name)+" a;\n";
        for(auto& p:input.fields){
            std::string v;
            if(p.semantic=="location")v=location(stage==Stage::Vertex?"usl_attr_":"usl_vary_",p);
            else if(p.semantic=="position")v="gl_FragCoord";
            else if(p.semantic=="vertex_id")v=type(p.type)+"(gl_VertexID)";
            else if(p.semantic=="instance_id")v=type(p.type)+"(gl_InstanceID)";
            else fail(f.token,"unsupported stage input");
            out+="    a."+id(p.name)+"="+v+";\n";
        }
        out+="    "+type(f.result)+" r="+id(f.name)+"(a);\n";
        if(stage==Stage::Fragment&&f.result=="vec4")out+="    usl_target_0=r;\n";
        else for(auto& p:m.structs.at(f.result).fields){
            const auto v=p.semantic=="position"?"gl_Position":location(stage==Stage::Vertex?"usl_vary_":"usl_target_",p);
            out+="    "+v+"=r."+id(p.name)+";\n";
        }
        out+="}\n";
    }
public:
    GLSLEmitter(const Module& module,Stage target):m(module),stage(target){
        for(auto& f:m.functions)functions.emplace(f.name,&f);
        for(auto& r:m.resources)resources.emplace(r.name,&r);
    }
    std::string run(){
        if(stage==Stage::Compute)throw CompileError({m.file,"GLSL ES: compute shaders require a different target than WebGL 2",{}});
        const Entry* entry=nullptr;for(auto& e:m.entries)if(e.stage==stage)entry=&e;
        if(!entry)throw CompileError({m.file,std::string("Missing ")+stageName(stage)+" stage",{}});
        const auto& f=*functions.at(entry->name);markFunction(f);
        for(auto& r:m.resources)if(r.kind==ResourceKind::Uniform)for(auto& p:r.fields)markType(p.type);
        out="#version 300 es\n// Generated by USL\nprecision highp float;\nprecision highp int;\n";
        for(auto t:{"float","vec2","vec3","vec4"})out+=std::string(t)+" usl_saturate("+t+" x){return clamp(x,0.0,1.0);}\n";
        for(auto& [n,s]:m.structs)if(liveTypes.contains(n))structure(s);
        for(auto& r:m.resources)if(r.kind==ResourceKind::Uniform){
            const auto t="usl_uniform_"+std::to_string(r.binding);
            out+="struct "+t+" {\n";for(auto& p:r.fields)out+="    "+field(p)+";\n";out+="};\nuniform "+t+" "+id(r.name)+";\n";
        }
        for(auto [a,b]:pairs)out+="uniform highp sampler2D usl_tex_"+std::to_string(a)+"_"+std::to_string(b)+";\n";
        for(auto& fn:m.functions)if(liveFunctions.contains(fn.name))out+=signature(fn)+";\n";
        for(auto& fn:m.functions)if(liveFunctions.contains(fn.name))out+=signature(fn)+"\n"+stmt(*fn.body,fn);
        interface(f);return out;
    }
};
} // namespace detail
std::string Compiler::glsl(const Module& module,Stage stage)const{
    return detail::GLSLEmitter(*module.data_,stage).run();
}
