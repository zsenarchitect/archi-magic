// ps-convert-folder.jsx - Photoshop. WRITES NEW JPEG FILES in a NEW folder. The source files are never saved.
// Body of a function: adobe-run.ps1 wraps it.
// ARGS[0] = source folder (read only, not recursive)
// ARGS[1] = output folder (must not exist, or must be empty; not the source folder; not inside it)
// ARGS[2] = target size in pixels of the LONG edge (default 2000)
// ARGS[3] = JPEG quality 1-100 (default 85; mapped to the Photoshop scale 0-12)
// ARGS[4] = "1" to allow upscaling (default: never upscale)
// Each source opens, is changed in memory only, is saved as a copy (saveAs asCopy), and closes WITHOUT saving.
if (ARGS.length < 2 || ARGS[0] === '' || ARGS[1] === '') { return __toJson({ error: 'ARGS[0] source folder and ARGS[1] output folder are required' }); }
var longEdge = (ARGS.length > 2 && ARGS[2] !== '') ? parseInt(ARGS[2], 10) : 2000;
var qPct = (ARGS.length > 3 && ARGS[3] !== '') ? parseInt(ARGS[3], 10) : 85;
var allowUp = (ARGS.length > 4 && ARGS[4] === '1');
if (!(longEdge >= 16 && longEdge <= 30000)) { return __toJson({ error: 'target size must be 16 to 30000 pixels' }); }
if (!(qPct >= 1 && qPct <= 100)) { return __toJson({ error: 'quality must be 1 to 100' }); }
var q12 = Math.max(0, Math.min(12, Math.round(qPct * 12 / 100)));

var src = new Folder(ARGS[0]);
var out = new Folder(ARGS[1]);
function norm(p) { var s = String(p).split('/').join('\\').toLowerCase(); while (s.length > 0 && s.charAt(s.length - 1) === '\\') { s = s.substring(0, s.length - 1); } return s + '\\'; }
if (!src.exists) { return __toJson({ error: 'the source folder does not exist' }); }
if (norm(out.fsName).indexOf(norm(src.fsName)) === 0) { return __toJson({ error: 'the output folder is the source folder or inside it' }); }
if (out.exists && out.getFiles().length > 0) { return __toJson({ error: 'the output folder is not empty' }); }
if (!out.exists && !out.create()) { return __toJson({ error: 'cannot create the output folder' }); }

var list = src.getFiles(function (f) { return (f instanceof File) && /\.(jpe?g|png|tiff?|psd|bmp)$/i.test(f.name); });
var converted = [], skipped = [];
var usedNames = {};
var oldDialogs = app.displayDialogs;
app.displayDialogs = DialogModes.NO;
try {
    for (var i = 0; i < list.length; i++) {
        var file = list[i];
        var doc = null;
        try {
            doc = app.open(file);
            if (doc.mode === DocumentMode.BITMAP) { doc.changeMode(ChangeMode.GRAYSCALE); }
            if (doc.mode === DocumentMode.GRAYSCALE || doc.mode === DocumentMode.INDEXEDCOLOR) { doc.changeMode(ChangeMode.RGB); }
            if (doc.mode !== DocumentMode.RGB) {
                doc.convertProfile('sRGB IEC61966-2.1', Intent.RELATIVECOLORIMETRIC, true, true);
            } else if (__try(function () { return doc.colorProfileName; }, '') !== 'sRGB IEC61966-2.1') {
                doc.convertProfile('sRGB IEC61966-2.1', Intent.RELATIVECOLORIMETRIC, true, true);
            }
            if (doc.bitsPerChannel !== BitsPerChannelType.EIGHT) { doc.bitsPerChannel = BitsPerChannelType.EIGHT; }
            var w = doc.width.as('px'), h = doc.height.as('px');
            var factor = longEdge / Math.max(w, h);
            if (factor < 1 || (allowUp && factor > 1)) {
                var nw = Math.max(1, Math.round(w * factor)), nh = Math.max(1, Math.round(h * factor));
                doc.resizeImage(UnitValue(nw, 'px'), UnitValue(nh, 'px'), doc.resolution, factor < 1 ? ResampleMethod.BICUBICSHARPER : ResampleMethod.BICUBICSMOOTHER);
            }
            var stem = file.name.replace(/\.[^.]*$/, '');
            var name = stem + '.jpg', n = 2;
            while (usedNames.hasOwnProperty(name.toLowerCase())) { name = stem + '_' + n + '.jpg'; n++; }
            usedNames[name.toLowerCase()] = true;
            var target = new File(out.fsName + '/' + name);
            var jo = new JPEGSaveOptions();
            jo.quality = q12;
            jo.embedColorProfile = true;
            jo.formatOptions = FormatOptions.STANDARDBASELINE;
            jo.matte = MatteType.WHITE;
            doc.saveAs(target, jo, true, Extension.LOWERCASE);
            converted.push({
                source: file.name, output: target.name, exists: target.exists, bytes: target.exists ? target.length : 0,
                widthPx: Math.round(doc.width.as('px')), heightPx: Math.round(doc.height.as('px')),
                colorMode: String(doc.mode), profile: __try(function () { return doc.colorProfileName; }, null)
            });
        } catch (e) {
            skipped.push({ source: file.name, reason: String(e.message ? e.message : e) });
        } finally {
            if (doc !== null) { try { doc.close(SaveOptions.DONOTSAVECHANGES); } catch (x) { } }
        }
    }
} finally {
    app.displayDialogs = oldDialogs;
}
var bad = 0;
for (var c = 0; c < converted.length; c++) { if (!converted[c].exists || converted[c].bytes === 0) { bad++; } }
return __toJson({ sourceFolder: src.fsName, outFolder: out.fsName, longEdgePx: longEdge, quality: qPct, candidates: list.length, converted: converted.length, failedChecks: bad, skippedCount: skipped.length, files: converted, skipped: skipped });
