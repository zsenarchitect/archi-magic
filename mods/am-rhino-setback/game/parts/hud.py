#! python3
# -*- coding: utf-8 -*-
"""Setback HUD layout. Pure Python: boxes are (x, y, w, h) in viewport client pixels,
origin top-left. The bottom BAR_H pixels are covered by the modal control bar, so no box
goes there. No Rhino import."""

MARGIN = 8        # pixels kept free at the view edges and between boxes
MIN_TEXT_PX = 7   # the smallest text size
MAX_TEXT_PX = 20  # the largest text size
CHAR_W = 0.6      # width of one monospace character, per pixel of text size
BAR_H = 64        # height of the control bar over the bottom of the view
LINE_K = 1.4      # line height per pixel of text size

SCALES = ("plan", "street", "ground")


def text_size(view_w, view_h=None):
    """Text size in pixels for a view: grows with width, never below MIN_TEXT_PX."""
    size = int(view_w / 60.0)
    if view_h is not None:
        size = min(size, int(view_h / 36.0))
    return max(MIN_TEXT_PX, min(MAX_TEXT_PX, size))


def _line_h(size):
    return int(size * LINE_K) + 2


def layout(view_w, view_h, scale_name):
    """Place the HUD boxes in a view_w x view_h view. Returns {name: (x, y, w, h)}.
    Boxes: status, scale, party, note, plus crosshair (ground), speed (street) or
    pick (plan). All boxes stay MARGIN inside the view and above the control bar,
    and none overlap."""
    m = MARGIN
    size = text_size(view_w, view_h)
    lh = _line_h(size)
    col_w = max(1, (view_w - 3 * m) // 2)
    right_x = m + col_w + m
    top = m
    status_h = 2 * lh
    below = top + status_h + m
    boxes = {
        "status": (m, top, col_w, status_h),
        "scale": (right_x, top, col_w, status_h),
        "party": (m, below, col_w, 3 * lh),
        "note": (right_x, below, col_w, 3 * lh),
    }
    bottom = view_h - BAR_H - m
    if scale_name == "ground":
        cw = 3 * lh
        boxes["crosshair"] = ((view_w - cw) // 2, (view_h - cw) // 2, cw, cw)
    elif scale_name == "street":
        boxes["speed"] = (m, bottom - lh, col_w, lh)
    elif scale_name == "plan":
        boxes["pick"] = (m, bottom - 2 * lh, view_w - 2 * m, 2 * lh)
    return boxes


def text_px(size, s):
    """Approximate width in pixels of monospace text s at `size` pixels."""
    return len(s) * size * CHAR_W


def fit_text(text, size, max_w):
    """Cut text with '...' so text_px(size, result) <= max_w."""
    if text_px(size, text) <= max_w:
        return text
    n = int(max_w / (size * CHAR_W))
    if n <= 0:
        return ""
    if n <= 3:
        return "..."[:n]
    return text[:n - 3] + "..."


def wrap_lines(messages, max_chars, max_rows):
    """Word-wrap messages to max_chars and keep the last max_rows lines.
    Returns a list of (line, from_newest_message)."""
    rows = []
    for i, msg in enumerate(messages):
        newest = i == len(messages) - 1
        line = ""
        for word in msg.split():
            while len(word) > max_chars:
                if line:
                    rows.append((line, newest))
                    line = ""
                rows.append((word[:max_chars], newest))
                word = word[max_chars:]
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= max_chars:
                line += " " + word
            else:
                rows.append((line, newest))
                line = word
        rows.append((line, newest))
    return rows[-max_rows:]


def end_screen_lines(months, peak_population, recruited):
    """The lines of the end screen."""
    return [
        "THE CITY HAS FALLEN",
        "Months survived: %d" % months,
        "Peak population: %d" % peak_population,
        "Monsters recruited: %d" % recruited,
    ]
