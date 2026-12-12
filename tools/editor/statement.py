"""Extract and sanitize problem statements from acmicpc.net problem pages.

Only the standard library is used. Everything that reaches the editor page goes
through `sanitize_html()`, an allow-list cleaner: unknown tags keep their text,
dangerous tags lose their content too, and only http(s) links and images survive.
"""

import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

BASE_URL = "https://www.acmicpc.net/"

ALLOWED_TAGS = {
    "p", "br", "hr", "b", "strong", "i", "em", "u", "s", "sub", "sup", "small",
    "ul", "ol", "li", "table", "thead", "tbody", "tfoot", "caption", "tr", "th", "td",
    "pre", "code", "span", "div", "img", "a", "h3", "h4", "h5", "h6",
    "blockquote", "figure", "figcaption",
}
DROP_CONTENT_TAGS = {
    "script", "style", "iframe", "object", "embed", "form", "input", "textarea",
    "select", "button", "noscript", "template", "svg", "math",
}
# HTML void elements never get an end tag, so they must not open a nesting level.
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
             "param", "source", "track", "wbr"}
_URL_JUNK_RE = re.compile(r"[\x00-\x20\x7f-\x9f\s]+")
_DIGITS_RE = re.compile(r"^[0-9]{1,4}%?$")


def clean_url(url, base_url=BASE_URL):
    """Absolute http(s) URL for `url`, or None when it is unsafe or unusable."""
    url = _URL_JUNK_RE.sub("", url or "")
    if not url:
        return None
    try:
        absolute = urljoin(base_url, url)
        parts = urlsplit(absolute)
    except ValueError:  # e.g. an unclosed IPv6 bracket: drop this link, not the whole statement
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    return absolute


def _attr(name, value):
    return f' {name}="{html.escape(value, quote=True)}"'


class _Sanitizer(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.out = []
        self.stack = []  # open allowed elements, innermost last
        self.drop = None  # [tag, depth] while skipping a dangerous element's content

    def _open_tag(self, tag, attrs):
        values = {k.lower(): (v or "") for k, v in attrs}
        parts = []
        if tag == "a":
            href = clean_url(values.get("href"), self.base_url)
            if not href:
                return None
            parts += [_attr("href", href), _attr("target", "_blank"), _attr("rel", "noopener noreferrer")]
        elif tag == "img":
            src = clean_url(values.get("src"), self.base_url)
            if not src:
                return None
            parts.append(_attr("src", src))
            for name in ("alt", "width", "height"):
                if name in values and (name == "alt" or _DIGITS_RE.match(values[name])):
                    parts.append(_attr(name, values[name]))
            parts += [_attr("referrerpolicy", "no-referrer"), _attr("loading", "lazy")]
        elif tag in ("td", "th"):
            for name in ("colspan", "rowspan"):
                if values.get(name, "").isdigit():
                    parts.append(_attr(name, values[name]))
        return f"<{tag}{''.join(parts)}>"

    def handle_starttag(self, tag, attrs):
        if self.drop is not None:
            if tag == self.drop[0]:
                self.drop[1] += 1
            return
        if tag in DROP_CONTENT_TAGS:
            if tag not in VOID_TAGS:
                self.drop = [tag, 1]
            return
        if tag not in ALLOWED_TAGS:
            return
        text = self._open_tag(tag, attrs)
        if text is None:
            return
        self.out.append(text)
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.drop is not None:
            if tag == self.drop[0]:
                self.drop[1] -= 1
                if self.drop[1] == 0:
                    self.drop = None
            return
        if tag not in self.stack:
            return  # stray or dropped element: never emit an unmatched end tag
        while self.stack:
            open_tag = self.stack.pop()
            self.out.append(f"</{open_tag}>")
            if open_tag == tag:
                break

    def handle_data(self, data):
        if self.drop is None:
            self.out.append(html.escape(data, quote=False))

    def result(self):
        self.close()
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


def sanitize_html(fragment, base_url=BASE_URL):
    """Allow-listed, well-formed copy of an HTML fragment that is safe to put in innerHTML."""
    parser = _Sanitizer(base_url)
    parser.feed(fragment or "")
    return parser.result()


def _classes(attrs):
    return (dict(attrs).get("class") or "").split()


def _has_content(fragment):
    if "<img" in fragment:
        return True
    return bool(html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip())


class _StatementParser(HTMLParser):
    """Collect problem labels and each `section.problem-section`'s heading and text HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels = []
        self.sections = []  # dicts: id, heading, raw
        self._label = None  # [depth, chunks]
        self._section = None  # current section dict, plus its nesting depth
        self._section_depth = 0
        self._heading = None  # chunks while inside the section's h2
        self._button = 0
        self._text = None  # [div depth, chunks] while inside .problem-text

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, self.get_starttag_text(), void=tag in VOID_TAGS)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, self.get_starttag_text(), void=True)

    def _start(self, tag, attrs, raw, void):
        if self._label is not None and tag == "span" and not void:
            self._label[0] += 1
        elif self._section is None and tag == "span" and "problem-label" in _classes(attrs):
            self._label = [1, []]
            return

        if self._text is not None:
            self._text[1].append(raw)
            if tag == "div" and not void:
                self._text[0] += 1
            return
        if self._section is None:
            if tag == "section" and "problem-section" in _classes(attrs):
                self._section = {"id": dict(attrs).get("id") or "", "heading": [], "raw": None}
                self._section_depth = 1
            return
        if tag == "section" and not void:
            self._section_depth += 1
        elif tag == "h2" and self._heading is None:
            self._heading = []
        elif tag == "button" and self._heading is not None:
            self._button += 1
        elif tag == "div" and "problem-text" in _classes(attrs) and self._section["raw"] is None:
            self._text = [1, []]

    def handle_endtag(self, tag):
        if self._label is not None and tag == "span":
            self._label[0] -= 1
            if self._label[0] == 0:
                text = " ".join("".join(self._label[1]).split())
                if text:
                    self.labels.append(text)
                self._label = None
            return

        if self._text is not None:
            if tag == "div":
                self._text[0] -= 1
                if self._text[0] == 0:
                    self._section["raw"] = "".join(self._text[1])
                    self._text = None
                    return
            self._text[1].append(f"</{tag}>")
            return
        if self._section is None:
            return
        if tag == "button" and self._button:
            self._button -= 1
        elif tag == "h2" and self._heading is not None:
            self._section["heading"] = self._heading
            self._heading = None
        elif tag == "section":
            self._section_depth -= 1
            if self._section_depth == 0:
                self.sections.append(self._section)
                self._section = None

    def handle_data(self, data):
        if self._label is not None:
            self._label[1].append(data)
        if self._text is not None:
            self._text[1].append(html.escape(data, quote=False))
        elif self._heading is not None and not self._button:
            self._heading.append(data)


_EXPLAIN_RE = re.compile(r"^sample_explain_([1-9][0-9]*)$")


def extract(page):
    """Problem labels, statement sections and sample explanations from a problem page.

    Returns {"labels": [str], "sections": [{"id", "heading", "html"}], "explains": {int: html}}.
    Sample input/output sections have no `.problem-text` and are skipped; empty sections
    (acmicpc.net hides those) are skipped as well. All HTML is already sanitized.
    """
    parser = _StatementParser()
    parser.feed(page or "")
    parser.close()
    sections, explains = [], {}
    for sec in parser.sections:
        if sec["raw"] is None:
            continue
        body = sanitize_html(sec["raw"]).strip()
        if not _has_content(body):
            continue
        m = _EXPLAIN_RE.match(sec["id"])
        if m:
            explains[int(m.group(1))] = body
            continue
        heading = " ".join("".join(sec["heading"]).split())
        sections.append({"id": sec["id"], "heading": heading, "html": body})
    return {"labels": parser.labels, "sections": sections, "explains": explains}
