"""Minimal Markdown renderer for Dear PyGui.

DPG has no rich-text widget, so this module turns a small Markdown subset
into DPG items. It is used by the hint panel, the diagnostics panel, the
block tooltips and the separate user-guide window.

Supported syntax:

    # / ## / ###        headings
    blank line          paragraph break
    - item / * item     bullet list (indent with 2 spaces to nest)
    1. item             numbered list
    > text              note / callout
    ```                 code block (fenced)
    ---                 horizontal rule
    ![alt](path)        image (PNG/JPG/BMP), scaled to the available width
    | a | b |           table (the |---| row is skipped)
    **bold**  *italic*  `code`  [text](url)     inline styles

Inline styles need a flow layout: each line is a horizontal group of text
runs, and the line breaks are computed here by measuring the words. That is
why `render()` needs the available width, and why the caller must render
again when the width or the global font scale changes.
"""

import os
import re
import webbrowser

import dearpygui.dearpygui as dpg

# Colours on the app's dark background
PALETTE = {
    "text":   (196, 204, 222),
    "strong": (246, 248, 255),
    "em":     (170, 180, 204),
    "code":   (126, 205, 160),
    "link":   (130, 176, 250),
    "head":   (126, 205, 160),
    "quote":  (232, 186, 68),
    "dim":    (130, 138, 158),
    "rule":   (70, 78, 100),
}

_INLINE = re.compile(
    r"(\*\*(?P<b>.+?)\*\*)"            # **bold**
    r"|(`(?P<c>[^`]+)`)"               # `code`
    r"|(\[(?P<lt>[^\]]+)\]\((?P<lu>[^)]+)\))"   # [text](url)
    r"|(\*(?P<i>[^*\s][^*]*?)\*)"      # *italic*
)
_IMAGE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<path>[^)]+)\)\s*$")
_BULLET = re.compile(r"^(?P<ind>\s*)(?P<mark>[-*]|\d+\.)\s+(?P<text>.*)$")
_HEADING = re.compile(r"^(?P<hashes>#{1,3})\s+(?P<text>.*)$")

_textures = {}          # image path -> (texture id, width, height)
_link_urls = {}         # text item -> url
_link_handler = None


# ======================================================================
# PARSING
# ======================================================================
def parse_inline(text):
    """[(style, text, url)] with style in text/strong/em/code/link."""
    runs, pos = [], 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            runs.append(("text", text[pos:m.start()], None))
        if m.group("b") is not None:
            runs.append(("strong", m.group("b"), None))
        elif m.group("c") is not None:
            runs.append(("code", m.group("c"), None))
        elif m.group("lt") is not None:
            runs.append(("link", m.group("lt"), m.group("lu")))
        else:
            runs.append(("em", m.group("i"), None))
        pos = m.end()
    if pos < len(text):
        runs.append(("text", text[pos:], None))
    return runs


def plain_text(md):
    """The Markdown with its markers removed (for places that cannot render)."""
    out = []
    for line in (md or "").splitlines():
        line = re.sub(r"^#{1,3}\s+|^>\s?|^\s*[-*]\s+", "", line)
        out.append("".join(t for _s, t, _u in parse_inline(line)))
    return "\n".join(out)


def parse_blocks(md):
    """Split the document into blocks: (kind, data)."""
    blocks, para = [], []
    lines = (md or "").replace("\t", "    ").splitlines()

    def flush():
        if para:
            blocks.append(("para", " ".join(s.strip() for s in para)))
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(("code", code))
        elif stripped.startswith("<details"):
            flush()
            m = re.search(r"<summary>(.*?)</summary>", stripped)
            title = m.group(1) if m else "Details"
            inner, depth = [], 1
            i += 1
            while i < len(lines):
                s = lines[i].strip()
                if s.startswith("<details"):
                    depth += 1
                elif s.startswith("</details>"):
                    depth -= 1
                    if depth == 0:
                        break
                inner.append(lines[i])
                i += 1
            blocks.append(("details", (title, "\n".join(inner))))        
        elif not stripped:
            flush()
            blocks.append(("blank", None))
        elif re.fullmatch(r"-{3,}|\*{3,}", stripped):
            flush()
            blocks.append(("rule", None))
        elif _HEADING.match(stripped):
            flush()
            m = _HEADING.match(stripped)
            blocks.append(("heading", (len(m.group("hashes")), m.group("text"))))
        elif _IMAGE.match(stripped):
            flush()
            m = _IMAGE.match(stripped)
            blocks.append(("image", (m.group("alt"), m.group("path"))))
        elif stripped.startswith(">"):
            flush()
            quote = [stripped.lstrip(">").strip()]
            while i + 1 < len(lines) and lines[i + 1].strip().startswith(">"):
                i += 1
                quote.append(lines[i].strip().lstrip(">").strip())
            blocks.append(("quote", " ".join(quote)))
        elif stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            i -= 1
            blocks.append(("table", rows))
        elif _BULLET.match(line):
            flush()
            m = _BULLET.match(line)
            level = len(m.group("ind")) // 2
            text = m.group("text")
            # Continuation lines of the same item
            while (i + 1 < len(lines) and lines[i + 1].strip()
                   and lines[i + 1].startswith("  ")
                   and not _BULLET.match(lines[i + 1])):
                i += 1
                text += " " + lines[i].strip()
            blocks.append(("bullet", (level, m.group("mark"), text)))
        else:
            para.append(line)
        i += 1
    flush()
    return blocks


# ======================================================================
# MEASURING
# ======================================================================
def _scale():
    try:
        return dpg.get_global_font_scale()
    except Exception:
        return 1.0


def text_width(text, font=0):
    """On-screen width of `text`. get_text_size works at the loaded font
    size, so the global font scale has to be applied by hand."""
    try:
        size = dpg.get_text_size(text, font=font or 0)
    except Exception:
        size = None
    if not size or size[0] <= 0 and text.strip():
        return 7.0 * len(text) * _scale()
    return size[0] * _scale()


def line_height(font=0):
    try:
        size = dpg.get_text_size("Ag", font=font or 0)
    except Exception:
        size = None
    return (size[1] if size else 16) * _scale()


# ======================================================================
# RENDERING
# ======================================================================
class _Ctx:
    def __init__(self, palette, fonts, base_dir, color):
        self.pal = dict(PALETTE)
        self.pal.update(palette or {})
        if color is not None:
            self.pal["text"] = color
        self.body_font = (fonts or {}).get("body") or 0
        self.head_font = (fonts or {}).get("heading")
        self.base_dir = base_dir


def _on_link(sender, app_data, user_data=None):
    item = app_data[1] if isinstance(app_data, (list, tuple)) else app_data
    url = _link_urls.get(item)
    if url:
        webbrowser.open(url)


def _register_link(item, url):
    global _link_handler
    if _link_handler is None or not dpg.does_item_exist(_link_handler):
        _link_handler = dpg.add_item_handler_registry()
        dpg.add_item_clicked_handler(callback=_on_link, parent=_link_handler)
    _link_urls[item] = url
    dpg.bind_item_handler_registry(item, _link_handler)


def _flow(parent, runs, width, ctx, first_prefix=0.0, indent=0.0,
          bullet=None, font=0, base_style=None):
    """Lay out inline runs in lines of at most `width` pixels.

    `indent` is the left margin of every line; `bullet` (text) is drawn on
    the first line, and the following lines hang after it.
    """
    # Tokens: a word plus its trailing spaces, keeping the run style
    tokens = []
    for style, text, url in runs:
        style = base_style if (base_style and style == "text") else style
        for word in re.findall(r"\S+\s*|\s+", text):
            tokens.append((style, word, url))

    # Words: tokens glued together (no space between them) cannot be split
    # across lines, e.g. "`alfa`." or "**Term**:".
    words = []
    for tok in tokens:
        if words and not words[-1][-1][1][-1:].isspace() and not tok[1][:1].isspace():
            words[-1].append(tok)
        else:
            words.append([tok])

    hang = indent
    lines, line, x = [], [], 0.0
    bullet_w = text_width(bullet + " ", font) if bullet else 0.0
    if bullet:
        hang = indent + bullet_w
    avail = max(40.0, width - hang)
    for word in words:
        text = "".join(t[1] for t in word)
        w = text_width(text.rstrip(), font)
        if line and x + w > avail:
            lines.append(line)
            line, x = [], 0.0
            if not text.strip():
                continue
        line.extend(word)
        x += text_width(text, font)
    if line:
        lines.append(line)
    if not lines:
        lines = [[]]

    for n, line in enumerate(lines):
        with dpg.group(horizontal=True, parent=parent):
            if hang > 0:
                dpg.add_spacer(width=int(indent if (bullet and n == 0) else hang))
            if bullet and n == 0:
                dpg.add_text(bullet + " ", color=ctx.pal["dim"])
            # Merge consecutive tokens with the same style into one item
            merged = []
            for style, word, url in line:
                if merged and merged[-1][0] == style and merged[-1][2] == url:
                    merged[-1] = (style, merged[-1][1] + word, url)
                else:
                    merged.append((style, word, url))
            if not merged:
                dpg.add_text("")
            for style, text, url in merged:
                color = ctx.pal.get(style, ctx.pal["text"])
                item = dpg.add_text(text, color=color)
                if font:
                    dpg.bind_item_font(item, font)
                if style == "link" and url:
                    _register_link(item, url)


def _image(parent, alt, path, width, ctx):
    full = path if os.path.isabs(path) or not ctx.base_dir else \
        os.path.join(ctx.base_dir, path)
    tex = _textures.get(full)
    if tex is None and os.path.exists(full):
        try:
            w, h, _ch, data = dpg.load_image(full)
            if not dpg.does_item_exist("__rich_textures"):
                dpg.add_texture_registry(tag="__rich_textures")
            tid = dpg.add_static_texture(w, h, data, parent="__rich_textures")
            tex = _textures[full] = (tid, w, h)
        except Exception:
            tex = None
    if tex is None:
        dpg.add_text(f"[image not found: {path}]", color=ctx.pal["quote"],
                     parent=parent)
        return
    tid, w, h = tex
    shown_w = min(float(w), width)
    dpg.add_image(tid, width=int(shown_w), height=int(h * shown_w / w),
                  parent=parent)
    if alt:
        _flow(parent, [("em", alt, None)], width, ctx, font=ctx.body_font)


def _table(parent, rows, width, ctx):
    ncols = max(len(r) for r in rows)
    col_w = max(60.0, (width - 12 * ncols) / ncols)
    with dpg.table(parent=parent, header_row=False, borders_innerH=True,
                   borders_outerH=True, policy=dpg.mvTable_SizingStretchSame):
        for _ in range(ncols):
            dpg.add_table_column()
        for r, cells in enumerate(rows):
            with dpg.table_row():
                for c in range(ncols):
                    text = cells[c] if c < len(cells) else ""
                    cell = dpg.add_group()
                    _flow(cell, parse_inline(text), col_w, ctx,
                          font=ctx.body_font,
                          base_style="strong" if r == 0 else None)


_SPACING_THEME = None


def _spacing_theme():
    global _SPACING_THEME
    if _SPACING_THEME is None or not dpg.does_item_exist(_SPACING_THEME):
        with dpg.theme() as _SPACING_THEME:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 0, 2)
    return _SPACING_THEME


def render(parent, md, width, palette=None, fonts=None, base_dir=None,
           color=None, anchors=None):
    """Render `md` inside `parent` (which is NOT cleared). Returns the group.

    fonts:    {"body": font id, "heading": font id} (both optional)
    base_dir: folder that relative image paths are resolved against
    color:    override of the normal text colour (e.g. red for errors)
    anchors:  optional list; gets (level, title, item) for every heading
    """
    ctx = _Ctx(palette, fonts, base_dir, color)
    width = max(60.0, float(width))
    root = dpg.add_group(parent=parent)
    dpg.bind_item_theme(root, _spacing_theme())
    gap = max(3, int(line_height(ctx.body_font) * 0.45))
    prev = None

    for kind, data in parse_blocks(md):
        if kind == "blank":
            if prev not in (None, "blank"):
                dpg.add_spacer(height=gap, parent=root)
            prev = kind
            continue
        if kind == "heading":
            level, text = data
            if prev not in (None, "blank"):
                dpg.add_spacer(height=gap, parent=root)
            font = ctx.head_font if (level <= 2 and ctx.head_font) else ctx.body_font
            before = len(dpg.get_item_children(root, 1) or [])
            _flow(root, parse_inline(text), width, ctx, font=font,
                  base_style="head")
            if anchors is not None:
                # Anchor = first text of the heading (text items report a
                # position, groups and spacers do not)
                line = (dpg.get_item_children(root, 1) or [])[before]
                first = (dpg.get_item_children(line, 1) or [line])[0]
                anchors.append((level, plain_text(text), first))
            if level == 1:
                dpg.add_separator(parent=root)
        elif kind == "para":
            _flow(root, parse_inline(data), width, ctx, font=ctx.body_font)
        elif kind == "bullet":
            level, mark, text = data
            sym = mark if mark[0].isdigit() else ("•" if level == 0 else "◦")
            if not _glyph_ok(sym):
                sym = "-"
            _flow(root, parse_inline(text), width, ctx, indent=10 + 16 * level,
                  bullet=sym, font=ctx.body_font)
        elif kind == "quote":
            _flow(root, parse_inline(data), width, ctx, indent=10,
                  bullet="|", font=ctx.body_font, base_style="quote")
        elif kind == "code":
            for line in data or [""]:
                with dpg.group(horizontal=True, parent=root):
                    dpg.add_spacer(width=12)
                    dpg.add_text(line or " ", color=ctx.pal["code"])
        elif kind == "rule":
            dpg.add_separator(parent=root)
        elif kind == "image":
            _image(root, data[0], data[1], width, ctx)
        elif kind == "table":
            if data:
                _table(root, data, width, ctx)
        elif kind == "details":
            title, inner = data
            hdr = dpg.add_collapsing_header(label=plain_text(title),
                                            parent=root, default_open=False)
            render(hdr, inner, width - 8, palette=palette, fonts=fonts,
                   base_dir=base_dir, color=color)
        prev = kind
    return root


def _glyph_ok(sym):
    """Fonts loaded without extra glyph ranges may lack the bullet glyph;
    in that case it measures like a character no font has (U+E000, private
    use). Comparing with "?" failed when both happened to be equally wide."""
    try:
        return dpg.get_text_size(sym)[0] != dpg.get_text_size("\ue000")[0]
    except Exception:
        return False


class RichTextBox:
    """A group that shows Markdown and re-renders only when needed.

    Call `set(text)` as often as you like (e.g. on every mouse move) and
    `set_width(w)` from the layout code: the items are rebuilt only when
    the text, the width or the global font scale actually change.
    """

    def __init__(self, parent, width=200, palette=None, fonts=None,
                 base_dir=None, color=None):
        self.parent = parent
        self.width = width
        self.palette = palette
        self.fonts = fonts
        self.base_dir = base_dir
        self.color = color
        self.text = None
        self._key = None

    def set(self, text, color=None):
        self.text = text or ""
        if color is not None:
            self.color = color
        self._refresh()

    def set_width(self, width):
        self.width = width
        self._refresh()

    def _refresh(self):
        if not dpg.does_item_exist(self.parent) or self.text is None:
            return
        key = (self.text, int(self.width), round(_scale(), 3), self.color)
        if key == self._key:
            return
        self._key = key
        dpg.delete_item(self.parent, children_only=True)
        if self.text:
            render(self.parent, self.text, self.width, palette=self.palette,
                   fonts=self.fonts, base_dir=self.base_dir, color=self.color)
