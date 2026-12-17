// lib-json.jsx - ExtendScript (ES3) has no JSON object. adobe-run.ps1 puts this text before every script.
// Output is ASCII only: a character above 126 becomes \uXXXX.
function __jsonStr(s) {
    var out = '"';
    s = String(s);
    for (var i = 0; i < s.length; i++) {
        var c = s.charAt(i), n = s.charCodeAt(i);
        if (c === '\\') { out += '\\\\'; }
        else if (c === '"') { out += '\\"'; }
        else if (n === 10) { out += '\\n'; }
        else if (n === 13) { out += '\\r'; }
        else if (n === 9) { out += '\\t'; }
        else if (n < 32 || n > 126) {
            var h = n.toString(16);
            while (h.length < 4) { h = '0' + h; }
            out += '\\u' + h;
        } else { out += c; }
    }
    return out + '"';
}
function __toJson(v) {
    if (v === null || v === undefined) { return 'null'; }
    var t = typeof v;
    if (t === 'string') { return __jsonStr(v); }
    if (t === 'number') { return isFinite(v) ? String(v) : 'null'; }
    if (t === 'boolean') { return v ? 'true' : 'false'; }
    if (Object.prototype.toString.call(v) === '[object Array]') {
        var a = [];
        for (var i = 0; i < v.length; i++) { a.push(__toJson(v[i])); }
        return '[' + a.join(',') + ']';
    }
    var p = [];
    for (var k in v) {
        if (v.hasOwnProperty(k)) { p.push(__jsonStr(k) + ':' + __toJson(v[k])); }
    }
    return '{' + p.join(',') + '}';
}
function __errJson(e) {
    var line = '';
    try { line = e.line; } catch (x) { }
    return __toJson({ error: String(e && e.message ? e.message : e), line: line });
}
// Safe read: the value of fn(), or the fallback when it throws (an unsaved document has no path).
function __try(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
}
