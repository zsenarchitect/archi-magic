// ai-inventory.jsx - Illustrator, READ ONLY. Returns JSON text for the ACTIVE document.
// Body of a function: adobe-run.ps1 wraps it. ARGS[0] (optional) = max text frames to scan for fonts (default 300).
// This file must not contain any write call. The test suite checks that.
var maxFrames = 300;
if (ARGS.length > 0 && ARGS[0] !== '') { maxFrames = parseInt(ARGS[0], 10); }

var result = { app: 'Illustrator', version: String(app.version), documentCount: app.documents.length, openDocuments: [], active: null };
for (var d = 0; d < app.documents.length; d++) {
    var dd = app.documents[d];
    result.openDocuments.push({ name: dd.name, saved: __try(function () { return dd.saved; }, null) });
}
if (app.documents.length === 0) { return __toJson(result); }

var doc = app.activeDocument;
var info = {
    name: doc.name,
    hasPath: __try(function () { var f = doc.fullName; return f.exists; }, false),
    saved: doc.saved,
    colorSpace: String(doc.documentColorSpace),
    rulerUnits: String(__try(function () { return doc.rulerUnits; }, '')),
    artboards: [], layers: [], links: [], embeddedRasterCount: 0, fonts: []
};

// Artboards. artboardRect = [left, top, right, bottom] in points.
for (var a = 0; a < doc.artboards.length; a++) {
    var ab = doc.artboards[a];
    var r = ab.artboardRect;
    info.artboards.push({ index: a + 1, name: ab.name, left: r[0], top: r[1], right: r[2], bottom: r[3], widthPt: r[2] - r[0], heightPt: r[1] - r[3] });
}

// Layers, with sub-layers (depth 0 = top level).
function walkLayers(layers, depth) {
    for (var i = 0; i < layers.length; i++) {
        var L = layers[i];
        info.layers.push({ name: L.name, depth: depth, visible: L.visible, locked: L.locked, pageItems: L.pageItems.length, sublayers: L.layers.length });
        if (L.layers.length > 0) { walkLayers(L.layers, depth + 1); }
    }
}
walkLayers(doc.layers, 0);

// Linked files. A link whose file is gone throws when read: report it as missing.
for (var p = 0; p < doc.placedItems.length; p++) {
    var pi = doc.placedItems[p];
    var path = __try(function () { return pi.file.fsName; }, null);
    var exists = __try(function () { return pi.file.exists; }, false);
    info.links.push({ index: p + 1, path: path, missing: (path === null || !exists), layer: __try(function () { return pi.layer.name; }, '') });
}
info.embeddedRasterCount = doc.rasterItems.length;

// Fonts used by the text frames (first maxFrames frames). "installed" compares with the fonts of this PC.
var seen = {};
var scanned = Math.min(doc.textFrames.length, maxFrames);
for (var t = 0; t < scanned; t++) {
    var runs = doc.textFrames[t].textRange.textRuns;
    for (var q = 0; q < runs.length; q++) {
        var fname = __try(function () { return runs[q].characterAttributes.textFont.name; }, null);
        if (fname !== null && !seen.hasOwnProperty(fname)) {
            seen[fname] = true;
            var inst = __try(function () { return app.textFonts.getByName(fname) !== null; }, false);
            info.fonts.push({ name: fname, installed: inst });
        }
    }
}
info.textFrameCount = doc.textFrames.length;
info.textFramesScanned = scanned;
result.active = info;
return __toJson(result);
