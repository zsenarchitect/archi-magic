// Checks for an HTML portfolio mockup. Paste this file into the Browser pane's
// JavaScript tool, on the rendered mockup page. It changes nothing on the page.
// Each function returns plain data, so the tool can print it.
//
//   amLastLineCheck()               text blocks whose last line holds one word
//   amFontMissing(["Font A", ...])  fonts that the browser does not have
//
// Run both after the page has fully loaded and the web fonts are ready
// (a block can reflow when a font arrives).

function amLastLineCheck() {
  var report = { fontsStatus: document.fonts ? document.fonts.status : "unknown", blocks: 0, oneWordLastLine: [] };
  var inlineDisplays = { "inline": 1, "inline-block": 1, "contents": 1 };

  function isInline(el) {
    return !!inlineDisplays[getComputedStyle(el).display];
  }

  // Text nodes of one block: its own text and the text of inline children (b, i, span, a).
  // A child that is a block of its own is skipped, because it is checked by itself.
  function textNodesOf(el, out) {
    for (var n = el.firstChild; n; n = n.nextSibling) {
      if (n.nodeType === 3) {
        if (n.nodeValue.trim()) out.push(n);
      } else if (n.nodeType === 1 && isInline(n) && !/^(SCRIPT|STYLE|SVG|IMG|BR)$/i.test(n.tagName)) {
        textNodesOf(n, out);
      }
    }
    return out;
  }

  // Words of a block with the top edge of each word. Words on one line share a top edge.
  function wordTops(nodes) {
    var words = [];
    nodes.forEach(function (node) {
      var re = /\S+/g, m;
      while ((m = re.exec(node.nodeValue))) {
        var r = document.createRange();
        r.setStart(node, m.index);
        r.setEnd(node, m.index + m[0].length);
        var rects = r.getClientRects();
        if (rects.length) words.push({ word: m[0], top: rects[0].top, bottom: rects[0].bottom });
      }
    });
    return words;
  }

  var all = document.body.querySelectorAll("*");
  for (var i = 0; i < all.length; i++) {
    var el = all[i];
    if (isInline(el)) continue;
    var cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    var nodes = textNodesOf(el, []);
    if (!nodes.length) continue;
    var words = wordTops(nodes);
    if (!words.length) continue;
    report.blocks++;
    // A new line starts when a word begins below the bottom half of the previous word.
    var lines = [[words[0]]];
    for (var j = 1; j < words.length; j++) {
      var prev = words[j - 1];
      var midPrev = (prev.top + prev.bottom) / 2;
      if (words[j].top >= midPrev) lines.push([words[j]]);
      else lines[lines.length - 1].push(words[j]);
    }
    var last = lines[lines.length - 1];
    if (lines.length >= 2 && last.length === 1) {
      report.oneWordLastLine.push({
        tag: el.tagName.toLowerCase() + (el.className ? "." + String(el.className).split(/\s+/)[0] : ""),
        lines: lines.length,
        lastWord: last[0].word,
        start: el.textContent.trim().slice(0, 50)
      });
    }
  }
  return report;
}

function amFontMissing(families) {
  // A font is missing when text in that family, with a fallback, is exactly as wide as
  // the fallback alone, for two different fallbacks. document.fonts.check() is not used:
  // it answers true for a family that does not exist.
  var probe = "mmmmmmmmmmlliWWWW 0123456789";
  var canvas = document.createElement("canvas").getContext("2d");
  function width(font) {
    canvas.font = "48px " + font;
    return canvas.measureText(probe).width;
  }
  var missing = [];
  (families || []).forEach(function (name) {
    var quoted = '"' + name + '"';
    var sameAsMono = width(quoted + ", monospace") === width("monospace");
    var sameAsSerif = width(quoted + ", serif") === width("serif");
    if (sameAsMono && sameAsSerif) missing.push(name);
  });
  return { checked: families || [], missing: missing };
}

// Example: JSON.stringify({ lines: amLastLineCheck(), fonts: amFontMissing(["Font A", "Font B"]) })
