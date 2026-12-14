// Browser ESM adaptation of the desktop language service.
import {types,builtins} from './catalog.js';

// Preserve offsets/newlines while hiding comments and (optionally) strings. Completion must never
// mistake a declaration in a comment for a real symbol, including legacy /* ... */ comments.
function mask(text, hideStrings = true) {
    let out = '', state = 'code';
    for (let i = 0; i < text.length; ++i) {
        const c = text[i], n = text[i + 1];
        if (state === 'line') {
            if (c === '\n') state = 'code';
            out += c === '\n' || c === '\r' ? c : ' ';
        } else if (state === 'block') {
            if (c === '*' && n === '/') { out += '  '; ++i; state = 'code'; }
            else out += c === '\n' || c === '\r' ? c : ' ';
        } else if (state === 'string') {
            if (c === '\\' && n && n !== '\n') {
                out += hideStrings ? '  ' : c + n; ++i;
            } else {
                out += hideStrings && c !== '\n' && c !== '\r' ? ' ' : c;
                if (c === '"' || c === '\n') state = 'code';
            }
        } else if (c === '#' || (c === '/' && n === '/')) {
            out += ' '; state = 'line';
        } else if (c === '/' && n === '*') {
            out += '  '; ++i; state = 'block';
        } else if (c === '"') {
            state = 'string'; out += hideStrings ? ' ' : c;
        } else out += c;
    }
    return out;
}

function inTrivia(text, offset, hideStrings = true) {
    // Append a probe so an empty string/comment at the cursor is also recognized.
    const prefix = text.slice(0, offset) + '\u0001';
    return mask(prefix, hideStrings).at(-1) !== '\u0001';
}

function documentation(lines, line) {
    const result = [];
    for (let i = line - 1; i >= 0 && /^\s*#/.test(lines[i]); --i)
        result.unshift(lines[i].replace(/^\s*#\s?/, ''));
    return result.join('\n');
}

function parse(text, file) {
    const source = text.split(/\r?\n/), clean = mask(text).split(/\r?\n/);
    const commentsOnly = mask(text, false).split(/\r?\n/);
    const root = { kind: 'root', indent: -1, line: 0, endLine: source.length - 1, children: [] };
    const scopes = [root], all = [], imports = [], stack = [root];
    let moduleKind = '', moduleName = '';
    function symbol(name, kind, line, extra = {}) {
        const s = Object.assign({ name, kind, file, line, column: Math.max(0, clean[line].indexOf(name)), endLine: line,
            documentation: documentation(source, line), scope: stack.at(-1), children: [] }, extra);
        stack.at(-1).children.push(s); all.push(s); return s;
    }
    for (let row = 0; row < clean.length; ++row) {
        const raw = clean[row];
        if (!raw.trim()) continue;
        const indent = raw.match(/^\s*/)[0].replace(/\t/g, '    ').length;
        while (stack.length > 1 && indent <= stack.at(-1).indent) stack.pop().endLine = row - 1;
        let statement = raw.trim(), last = row;
        let depth = [...statement].reduce((n, c) => n + ('(['.includes(c) ? 1 : ')]'.includes(c) ? -1 : 0), 0);
        while (depth > 0 && last + 1 < clean.length) {
            const continuation = clean[++last].trim();
            statement += ' ' + continuation;
            depth += [...continuation].reduce((n, c) => n + ('(['.includes(c) ? 1 : ')]'.includes(c) ? -1 : 0), 0);
        }
        let m;
        if ((m = /^(shader|module)\s+(\w+)/.exec(statement))) {
            moduleKind = m[1]; moduleName = m[2];
        } else if ((m = /^\s*import\s+(?:"([^"]+)"|([\w.]+))/.exec(commentsOnly[row]))) {
            imports.push({ request: m[1] || m[2].replace(/\./g, '/') + '.usl', line: row,
                column: commentsOnly[row].indexOf(m[1] || m[2]), quoted: !!m[1], alias: /\s+as\s+(\w+)\s*$/.exec(commentsOnly[row])?.[1] });
        } else if ((m = /^(class|struct)\s+(\w+)\s*:/.exec(statement)) ||
            (m = /^(uniform)\s+(\w+)\s*\(\s*(?:binding\s*=\s*|BINDING_)?(\d+)\s*\)\s*:/.exec(statement))) {
            const s = symbol(m[2], m[1] === 'uniform' ? 'uniform' : 'class', row,
                { type: m[2], signature: statement, indent, binding: m[3] });
            stack.push(s); scopes.push(s);
        } else if ((m = /^def\s+(\w+)\s*\((.*)\)\s*(?:->\s*(\w+))?\s*:/.exec(statement))) {
            const owner = stack.at(-1).kind === 'class' ? stack.at(-1) : undefined;
            const params = m[2].split(',').map(p => p.trim()).filter(Boolean).map(p => {
                if (p === 'self') return { name: 'self', type: owner?.name || '' };
                const match = /^(\w+)\s*:\s*(\w+)/.exec(p);
                return match ? { name: match[1], type: match[2] } : { name: p, type: '' };
            });
            const s = symbol(m[1], owner ? 'method' : 'function', row,
                { params, type: m[3] || 'None', signature: statement.replace(/:$/, ''), indent, owner });
            stack.push(s); scopes.push(s);
        } else if ((m = /^(texture2D|sampler|(?:storage|rwstorage|input|buffer)\s*<\s*(?:\w+::)*\w+(?:\[\])?\s*>)\s+(\w+)\s*\(\s*(?:binding\s*=\s*|BINDING_)?(\d+)/.exec(statement))) {
            symbol(m[2], 'resource', row, { type: m[1].replace(/\s/g, ''), signature: statement, binding: m[3] });
        } else if (/^(if|elif|else|for|while)\b.*:\s*$/.test(statement)) {
            const scope = { kind: 'block', indent, line: row, endLine: row, children: [], scope: stack.at(-1) };
            stack.push(scope); scopes.push(scope);
            if ((m = /^for\s+(\w+)\s+in\s+range\(/.exec(statement))) symbol(m[1], 'variable', row, { type: 'int' });
        } else if ((m = /^(\w+)\s*:\s*(\w+(?:\[\d+\])?)(?:\s*(?:@\w+(?:\([^)]*\))?|\(\w+\)))?(?:\s*=\s*(.*))?$/.exec(statement))) {
            const field = ['class', 'uniform'].includes(stack.at(-1).kind);
            symbol(m[1], field ? 'field' : 'variable', row,
                { type: m[2], expression: m[3], signature: `${m[1]}: ${m[2]}` });
        } else if ((m = /^(\w+)\s*=(?!=)\s*(.*)$/.exec(statement))) {
            // A reassignment does not declare another variable (or change its inferred type).
            let current = stack.at(-1), found = false;
            while (current) {
                if (current.children.some(s => s.name === m[1]) || current.params?.some(s => s.name === m[1])) found = true;
                current = current.scope;
            }
            if (!found) symbol(m[1], 'variable', row, { expression: m[2] });
        }
        row = last;
    }
    while (stack.length > 1) stack.pop().endLine = source.length - 1;
    return { file, text, root, all, scopes, imports, moduleKind, moduleName, source };
}

function globals(models) {
    const result = new Map();
    // Current document wins; imported symbols share USL's global namespace.
    for (const model of models)
        for (const s of model.root.children) if (!result.has(s.name)) result.set(s.name, s);
    return result;
}

function visible(models, row, character = Infinity) {
    const result = globals(models), model = models[0];
    for (const scope of model.scopes) {
        if (scope.kind === 'root' || row < scope.line || row > scope.endLine) continue;
        for (const p of scope.params || []) result.set(p.name, Object.assign({}, p, { kind: 'parameter', file: model.file,
            line: scope.line, column: Math.max(0, model.source[scope.line].indexOf(p.name)) }));
        if (['function', 'method', 'block'].includes(scope.kind))
            for (const s of scope.children)
                if (s.line < row || (s.line === row && s.column < character)) result.set(s.name, s);
    }
    return result;
}

function vectorMembers(type) {
    const match = /^([iu]?)vec([234])$/.exec(type);
    if (!match) return [];
    const width = Number(match[2]), result = new Map(), scalar = match[1] === 'i' ? 'int' : match[1] === 'u' ? 'uint' : 'float';
    for (const alphabet of ['xyzw'.slice(0, width), 'rgba'.slice(0, width)]) {
        for (const c of alphabet) result.set(c, scalar);
        for (const s of ['xy', 'xyz', 'xyzw', 'xx', 'yy', 'zz', 'ww', 'xz', 'yz', 'zw', 'rgb', 'rgba', 'rg', 'ba'])
            if ([...s].every(c => alphabet.includes(c))) result.set(s, `${match[1]}vec${s.length}`);
    }
    return [...result].map(([name, type]) => ({ name, type, kind: 'field', signature: `${name}: ${type}`, documentation: 'Vector swizzle.' }));
}

function typeOf(symbol, models, row, depth = 0) {
    if (!symbol || depth > 12) return '';
    return symbol.type || expressionType(symbol.expression || '', models, symbol.line ?? row, depth + 1);
}

function members(type, models) {
    if (!type) return [];
    const symbol = globals(models).get(type);
    return symbol?.kind === 'class' || symbol?.kind === 'uniform' ? symbol.children : vectorMembers(type);
}

function expressionType(expression, models, row, depth = 0) {
    if (depth > 12) return '';
    // A small type-only expression reader. This is deliberately tolerant of unfinished code;
    // the actual USL compiler remains responsible for correctness and diagnostics.
    const tokens = expression.match(/0[xX][\da-fA-F]+[uU]?|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?[uUfF]?|[A-Za-z_]\w*|==|!=|<=|>=|<<|>>|[^\s]/g) || [];
    if (tokens.length > 1024) return '';
    const names = visible(models, row), global = globals(models);
    const precedence = { or: 1, and: 2, '|': 3, '^': 4, '&': 5, '==': 6, '!=': 6, '<': 7, '>': 7,
        '<=': 7, '>=': 7, '<<': 8, '>>': 8, '+': 9, '-': 9, '*': 10, '/': 10, '%': 10, '@': 10 };
    let cursor = 0, nesting = 0;
    const scalar = type => type.startsWith('ivec') ? 'int' : type.startsWith('uvec') ? 'uint' : 'float';
    function args() {
        const result = []; ++cursor;
        while (cursor < tokens.length && tokens[cursor] !== ')') {
            const before = cursor; result.push(binary(0));
            if (tokens[cursor] === ',') ++cursor;
            else if (cursor === before || tokens[cursor] !== ')') break;
        }
        if (tokens[cursor] === ')') ++cursor;
        return result;
    }
    function primary() {
        if (++nesting > 32) { --nesting; return ''; }
        const token = tokens[cursor++];
        let type = '';
        if (token === '(') { type = binary(0); if (tokens[cursor] === ')') ++cursor; }
        else if (['-', '+', '~', 'not'].includes(token)) { type = primary(); if (token === 'not') type = 'bool'; }
        else if (/^(True|False)$/.test(token || '')) type = 'bool';
        else if (/^(?:\d|\.\d)/.test(token || '')) type = /[uU]$/.test(token) ? 'uint' : /[.eEfF]/.test(token) && !/^0x/i.test(token) ? 'float' : 'int';
        else if (tokens[cursor] === '(') {
            const parameters = args();
            const fn = global.get(token) || builtins.get(token);
            type = types.includes(token) || fn?.kind === 'class' ? token : fn?.type === 'T' ? parameters[0] || '' : fn?.type || '';
        } else type = typeOf(names.get(token), models, row, depth + 1);
        while (cursor < tokens.length) {
            if (tokens[cursor] === '.') {
                ++cursor; const name = tokens[cursor++] || '';
                const member = members(type, models).find(s => s.name === name);
                if (member) type = member.type || '';
                else {
                    const vector = /^([iu]?)vec([234])$/.exec(type);
                    const valid = vector && name.length > 0 && name.length <= 4 && ['xyzw', 'rgba'].some(a => [...name].every(c => a.slice(0, Number(vector[2])).includes(c)));
                    type = valid ? name.length === 1 ? scalar(type) : `${vector[1]}vec${name.length}` : '';
                }
                if (tokens[cursor] === '(') args(); // method return type is already known
            } else if (tokens[cursor] === '[') {
                ++cursor; binary(0); if (tokens[cursor] === ']') ++cursor;
                const storage = /^(?:storage|rwstorage|input|buffer)<(.+?)(?:\[\])?>$/.exec(type);
                type = storage ? storage[1] : /\[\d+\]$/.test(type) ? type.replace(/\[\d+\]$/, '') :
                    /^[iu]?vec[234]$/.test(type) ? scalar(type) : /^mat[234]$/.test(type) ? 'vec' + type.at(-1) : '';
            } else break;
        }
        --nesting; return type;
    }
    function binary(minimum) {
        let left = primary();
        while ((precedence[tokens[cursor]] || 0) > minimum) {
            const operator = tokens[cursor++], right = binary(precedence[operator]);
            if (['and', 'or', '==', '!=', '<', '>', '<=', '>='].includes(operator)) left = 'bool';
            else if (operator === '@' && /^mat[234]$/.test(left) && /^vec[234]$/.test(right)) left = right;
            else if (/^(float|int|uint)$/.test(left) && /^[iu]?vec[234]$/.test(right)) left = right;
            else if (left === 'int' && right === 'float') left = right;
        }
        return left;
    }
    return binary(0);
}

function memberAt(models, row, prefix) {
    const match = /([A-Za-z_]\w*(?:(?:\s*\.\s*[A-Za-z_]\w*)|(?:\[[^\]]*\]))*)\s*\.\s*(\w*)$/.exec(prefix);
    if (!match) return undefined;
    return { members: members(expressionType(match[1], models, row), models), partial: match[2] };
}

function symbolAt(models, row, start, word) {
    const prefix = models[0].source[row].slice(0, start);
    const context = memberAt(models, row, prefix);
    if (context) return context.members.find(s => s.name === word);
    return visible(models, row, start + word.length).get(word) || builtins.get(word);
}

function importContext(linePrefix) {
    const quoted = /^\s*import\s+"([^"\r\n]*)$/.exec(linePrefix);
    if (quoted) return { value: quoted[1], quoted: true, start: linePrefix.length - quoted[1].length };
    const dotted = /^\s*import\s+([\w.]*)$/.exec(linePrefix);
    if (dotted) return { value: dotted[1], quoted: false, start: linePrefix.length - dotted[1].length };
    return undefined;
}

function importCandidates(file, request, includePaths) {
    if (request.startsWith("/")) return [];
    return [file.split("/").slice(0,-1).join("/"),...includePaths].map(base=>{
        const result=[];
        for(const p of (base+"/"+request).split("/")) {
            if(!p||p===".")continue;
            if(p===".."){if(!result.length)return "";result.pop()}else result.push(p)
        }
        return result.join("/")
    }).filter(Boolean);
}

function parseDiagnostic(output) {
    const result = [];
    for (const line of output.split(/\r?\n/)) {
        const m = /^(.*):(\d+):(\d+):\s*(.*)$/.exec(line);
        if (m) result.push({ file: m[1], line: Math.max(0, Number(m[2]) - 1), column: Math.max(0, Number(m[3]) - 1), message: m[4] });
    }
    return result;
}

export { mask, inTrivia, parse, globals, visible, expressionType, memberAt, symbolAt,
    importContext, importCandidates, parseDiagnostic };
