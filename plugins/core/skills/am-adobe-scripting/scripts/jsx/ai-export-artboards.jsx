// ai-export-artboards.jsx - Illustrator. WRITES NEW FILES in a NEW folder. Never saves over the source.
// Body of a function: adobe-run.ps1 wraps it.
// ARGS[0] = output folder (must not exist, or must be empty)
// ARGS[1] = format: "pdf" or "png"   (default "pdf")
// ARGS[2] = artboard range, for example "1-3,5" (default: all)
// ARGS[3] = PNG scale in percent (default 100)
// PDF note: Illustrator has no export call for PDF. The script uses saveAs with PDFSaveOptions. Illustrator then
// points the open document at the new PDF. The source file on disk is not touched. Close the document without saving.
if (ARGS.length < 1 || ARGS[0] === '') { return __toJson({ error: 'ARGS[0] output folder is required' }); }
if (app.documents.length === 0) { return __toJson({ error: 'no document is open' }); }
var doc = app.activeDocument;
var fmt = (ARGS.length > 1 && ARGS[1] !== '') ? ARGS[1].toLowerCase() : 'pdf';
if (fmt !== 'pdf' && fmt !== 'png') { return __toJson({ error: 'format must be pdf or png' }); }
var rangeText = (ARGS.length > 2) ? ARGS[2] : '';
var scale = (ARGS.length > 3 && ARGS[3] !== '') ? parseFloat(ARGS[3]) : 100;

// Output folder: new or empty, and not the folder of the source file.
var out = new Folder(ARGS[0]);
function norm(p) { var s = String(p).split('/').join('\\').toLowerCase(); while (s.length > 0 && s.charAt(s.length - 1) === '\\') { s = s.substring(0, s.length - 1); } return s + '\\'; }
var srcDir = __try(function () { return doc.fullName.parent.fsName; }, null);
if (srcDir !== null && norm(out.fsName).indexOf(norm(srcDir)) === 0) {
    return __toJson({ error: 'the output folder is the source folder or inside it' });
}
if (out.exists && out.getFiles().length > 0) { return __toJson({ error: 'the output folder is not empty' }); }
if (!out.exists && !out.create()) { return __toJson({ error: 'cannot create the output folder' }); }

// Artboard range -> list of 0-based indexes.
var want = [];
var total = doc.artboards.length;
if (rangeText === '') {
    for (var i = 0; i < total; i++) { want.push(i); }
} else {
    var parts = rangeText.split(',');
    for (var s = 0; s < parts.length; s++) {
        var m = parts[s].replace(/\s/g, '').split('-');
        var a = parseInt(m[0], 10), b = (m.length > 1) ? parseInt(m[1], 10) : a;
        for (var k = a; k <= b; k++) { if (k >= 1 && k <= total) { want.push(k - 1); } }
    }
}
if (want.length === 0) { return __toJson({ error: 'the artboard range is empty' }); }

function clean(s) {
    var bad = '\\/:*?"<>|', o = '';
    s = String(s);
    for (var i = 0; i < s.length; i++) { o += (bad.indexOf(s.charAt(i)) >= 0) ? '_' : s.charAt(i); }
    return o;
}
var base = clean(doc.name.replace(/\.[^.]*$/, ''));
var files = [];
for (var w = 0; w < want.length; w++) {
    var idx = want[w];
    var abName = doc.artboards[idx].name;
    var num = String(idx + 1); while (num.length < 2) { num = '0' + num; }
    var target = new File(out.fsName + '/' + base + '_' + num + '_' + clean(abName) + '.' + fmt);
    if (target.exists) { return __toJson({ error: 'file exists: ' + target.name, files: files }); }
    if (fmt === 'png') {
        doc.artboards.setActiveArtboardIndex(idx);
        var po = new ExportOptionsPNG24();
        po.artBoardClipping = true;
        po.transparency = true;
        po.antiAliasing = true;
        po.horizontalScale = scale;
        po.verticalScale = scale;
        doc.exportFile(target, ExportType.PNG24, po);
    } else {
        var so = new PDFSaveOptions();
        so.artboardRange = String(idx + 1);
        so.preserveEditability = false;
        so.viewAfterSaving = false;
        so.compatibility = PDFCompatibility.ACROBAT7;
        doc.saveAs(target, so);
    }
    files.push({ artboard: idx + 1, artboardName: abName, file: target.name, path: target.fsName, exists: target.exists, bytes: target.exists ? target.length : 0 });
}
var bad = 0;
for (var f = 0; f < files.length; f++) { if (!files[f].exists || files[f].bytes === 0) { bad++; } }
return __toJson({ outFolder: out.fsName, format: fmt, artboardsInDocument: total, exported: files.length, failed: bad, documentNameNow: doc.name, files: files });
