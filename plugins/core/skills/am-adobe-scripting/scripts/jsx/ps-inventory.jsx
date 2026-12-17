// ps-inventory.jsx - Photoshop, READ ONLY. Returns JSON text for the ACTIVE document.
// Body of a function: adobe-run.ps1 wraps it. ARGS[0] (optional) = max layers to list (default 500).
// This file must not contain any write call. The test suite checks that.
var maxLayers = 500;
if (ARGS.length > 0 && ARGS[0] !== '') { maxLayers = parseInt(ARGS[0], 10); }

var result = { app: 'Photoshop', version: String(app.version), documentCount: app.documents.length, openDocuments: [], active: null };
for (var d = 0; d < app.documents.length; d++) {
    var dd = app.documents[d];
    result.openDocuments.push({ name: dd.name });
}
if (app.documents.length === 0) { return __toJson(result); }

var doc = app.activeDocument;
var info = {
    name: doc.name,
    hasPath: __try(function () { return doc.path !== null && doc.fullName.exists; }, false),
    widthPx: __try(function () { return doc.width.as('px'); }, null),
    heightPx: __try(function () { return doc.height.as('px'); }, null),
    resolutionPpi: doc.resolution,
    colorMode: String(doc.mode),
    bitsPerChannel: String(doc.bitsPerChannel),
    colorProfile: __try(function () { return doc.colorProfileName; }, null),
    colorProfileType: String(__try(function () { return doc.colorProfileType; }, '')),
    layerCountTop: doc.layers.length,
    layerCountAll: __try(function () { return doc.artLayers.length; }, null),
    layerSetCount: __try(function () { return doc.layerSets.length; }, null),
    layers: [], layersListed: 0, layersTruncated: false
};

function walk(layers, depth) {
    for (var i = 0; i < layers.length; i++) {
        if (info.layers.length >= maxLayers) { info.layersTruncated = true; return; }
        var L = layers[i];
        var isSet = (L.typename === 'LayerSet');
        info.layers.push({
            name: L.name, depth: depth, type: L.typename,
            kind: isSet ? 'group' : String(__try(function () { return L.kind; }, '')),
            visible: L.visible, opacity: __try(function () { return L.opacity; }, null)
        });
        if (isSet) { walk(L.layers, depth + 1); }
    }
}
walk(doc.layers, 0);
info.layersListed = info.layers.length;
result.active = info;
return __toJson(result);
