"""#7: turn raw HTML (or pasted text) into clean text for Document.text.

Output is markdown-style: headings become "## Heading" lines, bullet lists become
"- item" lines, table rows become "cell | cell" lines, blocks are separated by a
blank line. rag/ingestion/chunker.py reads exactly this format back.

Nav bars, footers, scripts, styles, forms, hidden elements and similar page
furniture are dropped (contract step 1).

    title, text = clean_html(raw_html)
    text = clean_text(pasted_or_uploaded_text)
"""

import re

from bs4 import BeautifulSoup, NavigableString

_REMOVE_TAGS = ["head", "script", "style", "noscript", "nav", "footer", "aside", "iframe", "svg",
                "form", "button", "select", "template", "canvas"]
_REMOVE_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary"}
# class/id words that mark page furniture, e.g. "main-menu", "breadcrumbs", "cookie-banner",
# "translations-available" (the language picker on Ready.gov), "fema-callout" (Ready.gov's "If you are a
# disaster survivor..." banner on every hazard page), "generic-cta-panel" (Red Cross sign-up / donate panels)
_JUNK_NAME = re.compile(
    r"(?:^|[-_\s])(?:nav|navbar|topnav|menu|breadcrumbs?|cookie|footer|sidebar|skip|social|share|translations?|languages?"
    r"|callout|cta)(?:$|[-_\s])",
    re.I,
)
# Link tiles: a "card" with only a title, e.g. Red Cross "Older Adults" / "Pets" tiles. Cards with text are kept.
_CARD_NAME = re.compile(r"(?:^|[-_\s])card(?:$|[-_\s])", re.I)
MAX_TILE_WORDS = 5
_JUNK_TAGS_FOR_NAME_CHECK = {"div", "section", "ul", "ol", "span", "p"}
# weather.gov puts a right-hand widget column (logo + "Flooding Resources" box) in div.one-third-last.
# A column with only a few words is a widget, not content, so it is dropped; a big one is kept.
_WIDGET_COLUMN_CLASS = "one-third-last"
MAX_WIDGET_WORDS = 20

_HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
_BLOCK_TAGS = _HEADINGS + [
    "p", "div", "section", "article", "main", "header", "footer", "aside", "nav", "ul", "ol",
    "li", "dl", "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "pre",
    "blockquote", "figure", "figcaption", "details", "summary", "form", "hr", "address", "fieldset",
]
# Blocks that are only a leftover UI label once the page furniture is gone.
_BOILERPLATE = {"skip to main content", "skip to content", "back to top", "print", "share",
                "menu", "search", "close", "toggle navigation", "return to top"}
MIN_WORDS_FOR_ROOT = 20


def _ws(text):
    """Collapse all whitespace (including newlines and non-breaking spaces) to single spaces."""
    return " ".join(text.split())


# ------------------------------------------------------------------------ HTML

def _page_title(soup):
    if soup.title and soup.title.get_text().strip():
        return _ws(soup.title.get_text().split("|")[0])
    h1 = soup.find("h1")
    return _ws(h1.get_text()) if h1 else ""


def _strip_boilerplate(soup):
    for tag in soup.find_all(_REMOVE_TAGS):
        tag.extract()
    # <header> is page furniture unless it sits inside the article itself
    for header in soup.find_all("header"):
        if not header.find_parent(["main", "article"]):
            header.extract()
    for el in soup.find_all(True):
        if el.name in ("html", "body", "main", "article"):
            continue
        if (el.get("role") in _REMOVE_ROLES or el.has_attr("hidden")
                or el.get("aria-hidden") == "true"):
            el.extract()
        elif (el.name == "div" and _WIDGET_COLUMN_CLASS in (el.get("class") or [])
              and len(el.get_text().split()) <= MAX_WIDGET_WORDS):
            el.extract()
        elif el.name == "a" and (el.get("href") or "").startswith("#") and el.find(_BLOCK_TAGS):
            # in-page jump links wrapping a block: a table of contents ("Before / During / After")
            el.extract()
        elif (el.name == "div" and _CARD_NAME.search(" ".join(el.get("class") or []))
              and len(el.get_text().split()) <= MAX_TILE_WORDS):
            el.extract()
        elif el.name in _JUNK_TAGS_FOR_NAME_CHECK:
            name = " ".join(el.get("class") or []) + " " + (el.get("id") or "")
            # never remove a wrapper that holds the main content
            if _JUNK_NAME.search(name) and not el.find(["main", "article"]):
                el.extract()


def _list_lines(list_el, depth=0):
    lines = []
    for li in list_el.find_all("li", recursive=False):
        own, nested = [], []
        for child in li.children:
            if getattr(child, "name", None) in ("ul", "ol"):
                nested.append(child)
            elif isinstance(child, NavigableString):
                if type(child) is NavigableString:
                    own.append(str(child))
            else:
                own.append(child.get_text())
        text = _ws("".join(own))
        if text:
            lines.append("  " * depth + "- " + text)
        for sub in nested:
            lines.extend(_list_lines(sub, depth + 1))
    return lines


def _table_rows(table):
    rows = []
    for tr in table.find_all("tr"):
        cells = [_ws(c.get_text()) for c in tr.find_all(["th", "td"])]
        cells = [c for c in cells if c]
        if cells:
            rows.append(" | ".join(cells))
    return rows


def _collect_blocks(node, out, title):
    """Walk `node` in document order, appending one string per block (paragraph, list, table, heading)."""
    inline = []

    def flush():
        text = _ws("".join(inline))
        inline.clear()
        if text:
            out.append(text)

    for child in node.children:
        if isinstance(child, NavigableString):
            if type(child) is NavigableString:  # skip comments, doctype, CDATA
                inline.append(str(child))
            continue
        name = child.name
        if name in _HEADINGS:
            flush()
            text = _ws(child.get_text())
            if text and text.lower() != title.lower():  # the page title is already the breadcrumb
                out.append("## " + text)
        elif name in ("ul", "ol"):
            flush()
            lines = _list_lines(child)
            if lines:
                out.append("\n".join(lines))  # one block, so the list stays together
        elif name == "table" and not child.find(_HEADINGS + ["ul", "ol", "table"]):
            flush()
            rows = _table_rows(child)
            if rows:
                out.append("\n".join(rows))
        elif name in _BLOCK_TAGS or child.find(_BLOCK_TAGS):
            flush()
            _collect_blocks(child, out, title)
        else:  # inline element (a, span, strong...): part of the surrounding text
            inline.append(child.get_text())
    flush()


def clean_html(html):
    """Return (title, text) for a raw HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    title = _page_title(soup)
    _strip_boilerplate(soup)
    for br in soup.find_all("br"):
        br.replace_with("\n")

    # Prefer the page's main content; if that has almost nothing, try the next candidate.
    candidates = [soup.find("main"), soup.find("article"), soup.find(attrs={"role": "main"}),
                  soup.body, soup]
    first_non_empty = ""
    for root in (c for c in candidates if c is not None):
        blocks = []
        _collect_blocks(root, blocks, title)
        text = clean_text("\n\n".join(blocks))
        if len(text.split()) >= MIN_WORDS_FOR_ROOT:
            return title, text
        first_non_empty = first_non_empty or text
    return title, first_non_empty


# ------------------------------------------------------------------------ text

def clean_text(text):
    """Normalize whitespace, drop UI-label leftovers and repeated blocks. Safe on any text, markdown included."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[\u200b\u200c\u200d\ufeff\u00ad]", "", text)
    lines = [re.sub(r"(?<=\S)[ \t]{2,}", " ", line).rstrip() for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    blocks = []
    for block in text.split("\n\n"):
        label = re.sub(r"[^a-z0-9 ]", "", block.lower()).strip()
        if label in _BOILERPLATE:
            continue
        if blocks and block == blocks[-1]:
            continue
        blocks.append(block)
    return "\n\n".join(blocks)
