"""Tiny HTML helper on the standard library (no new dependency): build a light DOM and run a small CSS-selector subset.
Supported selectors: tag, .class, #id, [attr], [attr=value], compounds of those (a.title, li[data-x]), descendant ' ' and child '>' combinators, comma lists.
Pages are treated as untrusted text: scripts, styles, comments and templates are dropped, nothing is executed or rendered."""
import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP = {"script", "style", "template", "noscript", "svg", "iframe"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text_parts")

    def __init__(self, tag: str, attrs: dict, parent: "Node | None"):
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node] = []
        self.text_parts: list[str] = []

    def text(self) -> str:
        out = list(self.text_parts)
        for c in self.children:
            out.append(c.text())
        return re.sub(r"\s+", " ", " ".join(out)).strip()

    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def walk(self):
        for c in self.children:
            yield c
            yield from c.walk()


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.cur = self.root
        self.skip = 0
        self.nodes = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
            return
        if self.skip or self.nodes > 60000:
            return
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(n)
        self.nodes += 1
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        if tag in SKIP or self.skip:
            return
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(n)
        self.nodes += 1

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.cur.text_parts.append(data)


def parse(html: str) -> Node:
    b = _Builder()
    b.feed(html[:3_000_000])
    b.close()
    return b.root


_COMPOUND = re.compile(r"^(?P<tag>[a-zA-Z][\w-]*|\*)?(?P<rest>(?:[.#][\w-]+|\[[\w:-]+(?:=[^\]]*)?\])*)$")
_PART = re.compile(r"[.#][\w-]+|\[[\w:-]+(?:=[^\]]*)?\]")


def _match(n: Node, compound: str) -> bool:
    m = _COMPOUND.match(compound)
    if not m:
        raise ValueError(f"unsupported selector: {compound!r}")
    tag = m.group("tag")
    if tag and tag != "*" and n.tag != tag.lower():
        return False
    for part in _PART.findall(m.group("rest") or ""):
        if part[0] == ".":
            if part[1:] not in n.classes():
                return False
        elif part[0] == "#":
            if n.attrs.get("id") != part[1:]:
                return False
        else:
            body = part[1:-1]
            if "=" in body:
                k, v = body.split("=", 1)
                if n.attrs.get(k) != v.strip("\"'"):
                    return False
            elif body not in n.attrs:
                return False
    return True


def _tokens(sel: str) -> list[str]:
    return re.sub(r"\s*>\s*", " > ", sel.strip()).split()


def _matches_chain(n: Node, toks: list[str], scope: Node | None) -> bool:
    if not _match(n, toks[-1]):
        return False
    rest = toks[:-1]
    cur = n
    while rest:
        child_only = rest[-1] == ">"
        if child_only:
            rest = rest[:-1]
        comp = rest[-1]
        p = cur.parent
        found = None
        while p is not None and p is not scope:
            if _match(p, comp):
                found = p
                break
            if child_only:
                break
            p = p.parent
        if found is None:
            return False
        cur, rest = found, rest[:-1]
    return True


def select(root: Node, selector: str, limit: int = 500) -> list[Node]:
    chains = [_tokens(s) for s in selector.split(",") if s.strip()]
    out = []
    for n in root.walk():
        if any(_matches_chain(n, t, root) for t in chains):
            out.append(n)
            if len(out) >= limit:
                break
    return out


def select_one(root: Node, selector: str) -> Node | None:
    r = select(root, selector, 1)
    return r[0] if r else None
