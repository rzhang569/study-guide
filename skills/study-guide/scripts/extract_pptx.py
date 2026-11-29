#!/usr/bin/env python3
"""Read the text, tables and speaker notes out of a .pptx deck, slide by slide, as JSON.

Use it when a deck can't be converted to PDF, or when its speaker notes matter. Slides are numbered
1, 2, 3 in presentation order; hidden slides count too and are marked "hidden". Text inside pictures, diagrams and charts is not
read, so every slide that has one is marked "look": open those slides and look at them. The deck itself
is only read, never changed. Standard library only.

    python3 extract_pptx.py lecture.pptx                     # JSON to the screen
    python3 extract_pptx.py lecture.pptx --output l1.json    # JSON to a file
"""
import argparse
import json
import os
import posixpath
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
R_ID = f"{{{NS['r']}}}id"
NOTES_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
# PowerPoint's "Strict Open XML" format names the same elements with other namespaces
STRICT = {
    "http://purl.oclc.org/ooxml/drawingml/main": NS["a"],
    "http://purl.oclc.org/ooxml/presentationml/main": NS["p"],
    "http://purl.oclc.org/ooxml/officeDocument/relationships": NS["r"],
}
UNREADABLE = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, LookupError)
# placeholders PowerPoint fills in by itself; their text is not slide content
AUTO_PLACEHOLDERS = {"sldNum", "dt", "ftr", "hdr", "sldImg"}
TITLES = {"title", "ctrTitle"}
MAX_PART = 50 * 1024 * 1024  # one slide's XML is far smaller; a bigger part is not a real deck


class DeckError(Exception):
    pass


def tag(el):
    return el.tag.rsplit("}", 1)[-1]


def unstrict(name):
    if name.startswith("{"):
        uri, local = name[1:].split("}", 1)
        if uri in STRICT:
            return f"{{{STRICT[uri]}}}{local}"
    return name


class Deck:
    def __init__(self, zf):
        self.zf = zf
        self.names = {n.lower(): n for n in zf.namelist()}  # part names ignore case

    def has(self, name):
        return name.lower() in self.names

    def xml(self, name):
        if not self.has(name):
            raise DeckError(f"the deck has no {name}")
        info = self.zf.getinfo(self.names[name.lower()])
        if info.file_size > MAX_PART:
            raise DeckError(f"{name} is too large to be part of a slide deck")
        try:
            root = ET.fromstring(self.zf.read(info))
        except ET.ParseError as e:
            raise DeckError(f"{name} is damaged ({e})") from None
        except UNREADABLE as e:
            raise DeckError(f"{name} can't be unpacked ({e})") from None
        for el in root.iter():
            el.tag = unstrict(el.tag)
            for k in [k for k in el.attrib if k.startswith("{")]:
                el.attrib[unstrict(k)] = el.attrib.pop(k)
        return root

    def main_part(self):
        """The presentation part the package's root links to; ppt/presentation.xml in every common deck."""
        for kind, target in self.rels("").values():
            if kind.endswith("/officeDocument"):
                return target
        return "ppt/presentation.xml"

    def rels(self, part):
        """{relationship id: (type, target part)} for one part; a part without links has none."""
        folder, base = posixpath.split(part)
        name = posixpath.join(folder, "_rels", base + ".rels")
        if not self.has(name):
            return {}
        out = {}
        for r in self.xml(name).findall("rel:Relationship", NS):
            if r.get("TargetMode") == "External":
                continue
            target = r.get("Target", "")
            target = posixpath.normpath(target if target.startswith("/") else posixpath.join("/", folder, target))
            out[r.get("Id")] = (r.get("Type", ""), target.lstrip("/"))
        return out


def shift(run):
    """+1 for raised text, -1 for lowered, 0 otherwise. PowerPoint writes "30000" (30%), Strict files "30%"."""
    rpr = run.find("a:rPr", NS)
    try:
        value = float((rpr.get("baseline") or "0").rstrip("%")) if rpr is not None else 0
    except ValueError:
        return 0
    return (value > 0) - (value < 0)


def paragraphs(body):
    """The text of a text body, one string per paragraph; a line break inside a paragraph stays a newline.
    Raised and lowered text is marked so values keep their meaning: 10 with a raised 12 is 10^(12), not 1012."""
    out = []
    for para in body.findall("a:p", NS):
        pieces = []  # [shift, text]; neighbouring runs at the same height are joined first
        for el in para:
            if tag(el) in ("r", "fld"):
                text, up = "".join(t.text or "" for t in el.findall("a:t", NS)), shift(el)
                if pieces and pieces[-1][0] == up:
                    pieces[-1][1] += text
                elif text:
                    pieces.append([up, text])
            elif tag(el) == "br":
                pieces.append([0, "\n"])
        bits = []
        for up, text in pieces:
            if up:
                text = ("^" if up > 0 else "_") + (text if len(text) == 1 else f"({text})")
            bits.append(text)
        out.append("".join(bits))
    while out and not out[-1].strip():
        out.pop()
    return out


def placeholder(shape):
    ph = shape.find("./*/p:nvPr/p:ph", NS)
    if ph is None:
        return None
    return ph.get("type", "body")


def table_rows(tbl):
    rows = []
    for tr in tbl.findall("a:tr", NS):
        row = []
        for tc in tr.findall("a:tc", NS):
            if tc.get("hMerge") == "1" or tc.get("vMerge") == "1":
                row.append("")  # covered by a merged neighbour, which holds the text
                continue
            body = tc.find("a:txBody", NS)
            row.append("\n".join(paragraphs(body)) if body is not None else "")
        rows.append(row)
    return rows


def branches(alt):
    """An mc:AlternateContent's newer choice first, then its fallback for older readers (often a picture)."""
    return [b for b in (alt.find(MC + "Choice"), alt.find(MC + "Fallback")) if b is not None]


def seen(visuals, kind):
    visuals[kind] = visuals.get(kind, 0) + 1


def to_look(visuals):
    """What to look at. Templates put one or two plain shapes without text on most slides (a rule, a colour
    band); three or more, or any line or arrow, may be a diagram."""
    return sorted(k for k, n in visuals.items() if k != "shapes" or n >= 3)


def walk(tree, slide, visuals):
    """Shapes in the order they are stacked on the slide; groups are opened."""
    for shape in tree:
        kind = tag(shape)
        if kind == "grpSp":
            walk(shape, slide, visuals)
        elif kind == "sp":
            ph = placeholder(shape)
            if ph in AUTO_PLACEHOLDERS:
                continue
            if shape.find("p:spPr/a:blipFill", NS) is not None:
                seen(visuals, "picture")  # a shape filled with a photo
            geom = shape.find("p:spPr/a:prstGeom", NS)
            if geom is not None and "arrow" in geom.get("prst", "").lower():
                seen(visuals, "lines or arrows")  # a block arrow, e.g. ATP → ADP drawn as two boxes and an arrow
            body = shape.find("p:txBody", NS)
            text = "\n".join(paragraphs(body)) if body is not None else ""
            if text.strip():
                if ph in TITLES and not slide["title"]:
                    slide["title"] = text
                else:
                    slide["text"].append(text)
            elif ph in ("pic", "chart", "clipArt", "media", "dgm", "obj"):
                seen(visuals, "empty " + ph + " placeholder")
            elif ph is None and shape.find("p:spPr/a:blipFill", NS) is None:
                seen(visuals, "shapes")  # boxes without text can still be part of a diagram
        elif kind == "cxnSp":
            seen(visuals, "lines or arrows")
        elif kind == "pic":
            seen(visuals, "picture")
        elif kind == "graphicFrame":
            data = shape.find("a:graphic/a:graphicData", NS)
            uri = data.get("uri", "") if data is not None else ""
            tbl = data.find("a:tbl", NS) if data is not None else None
            if tbl is not None:
                slide["tables"].append(table_rows(tbl))
            elif uri.endswith("/chart"):
                seen(visuals, "chart")
            elif uri.endswith("/diagram"):
                seen(visuals, "diagram")
            else:
                seen(visuals, "embedded object")
        elif kind == "contentPart":
            seen(visuals, "ink")
        elif kind == "AlternateContent":
            # the same content twice: newer (equations, 3D models, ink) and a fallback. Take the text of the first
            # branch that has some, so nothing comes out twice; list what either branch would show to look at.
            took_text = False
            for branch in branches(shape):
                part = {"title": "", "text": [], "tables": []}
                walk(branch, part, visuals)
                filled = any(cell.strip() for table in part["tables"] for row in table for cell in row)
                if not took_text and (part["title"] or part["text"] or filled):
                    took_text = True
                    if part["title"] and not slide["title"]:
                        slide["title"] = part["title"]
                    elif part["title"]:
                        slide["text"].append(part["title"])
                    slide["text"] += part["text"]
                    slide["tables"] += part["tables"]


def note_lines(tree):
    """The notes body text; of an mc:AlternateContent, only the first branch that has some."""
    out = []
    for shape in tree:
        kind = tag(shape)
        if kind == "sp":
            body = shape.find("p:txBody", NS)
            if placeholder(shape) == "body" and body is not None:
                out.extend(paragraphs(body))
        elif kind == "grpSp":
            out.extend(note_lines(shape))
        elif kind == "AlternateContent":
            for branch in branches(shape):
                lines = note_lines(branch)
                if "".join(lines).strip():
                    out.extend(lines)
                    break
    return out


def notes_text(deck, slide_part):
    for kind, target in deck.rels(slide_part).values():
        if kind.endswith("/notesSlide"):
            tree = deck.xml(target).find("p:cSld/p:spTree", NS)
            return "\n".join(note_lines(tree) if tree is not None else []).strip()
    return ""


def extract(path):
    if not os.path.isfile(path):
        raise DeckError(f"{path} not found")
    if os.path.splitext(path)[1].lower() != ".pptx":
        raise DeckError(f"{path} is not a .pptx file; save a copy as .pptx (old .ppt and Keynote files can't be read)")
    try:
        zf = zipfile.ZipFile(path)
    except UNREADABLE:
        raise DeckError(f"{path} can't be opened as a .pptx; it may be damaged or password-protected") from None
    with zf:
        deck = Deck(zf)
        pres = deck.main_part()
        links = deck.rels(pres)
        ids = deck.xml(pres).findall("p:sldIdLst/p:sldId", NS)
        slides = []
        for number, sid in enumerate(ids, 1):
            # one damaged slide or notes page is reported on that slide; the rest of the deck still comes out
            slide = {"slide": number, "title": "", "text": [], "tables": [], "notes": "", "look": []}
            slides.append(slide)
            part = links.get(sid.get(R_ID), ("", ""))[1]
            try:
                if not part:
                    raise DeckError("its link points at nothing")
                root = deck.xml(part)
            except DeckError as e:
                slide["problem"] = f"this slide can't be read: {e}"
                continue
            visuals = {}
            tree = root.find("p:cSld/p:spTree", NS)
            if tree is not None:
                walk(tree, slide, visuals)
            if root.find("p:cSld/p:bg/p:bgPr/a:blipFill", NS) is not None:
                seen(visuals, "background picture")
            slide["look"] = to_look(visuals)
            if root.get("show") in ("0", "false"):
                slide["hidden"] = True
            try:
                slide["notes"] = notes_text(deck, part)
            except DeckError as e:
                slide["problem"] = f"the speaker notes can't be read: {e}"
    return {
        "file": os.path.basename(path),
        "slides": slides,
        "note": "Text inside pictures, charts and diagrams is not read. Look at every slide listed under 'look', "
                "and skim the rest too: a slide layout or master can add pictures this list doesn't see.",
    }


def write_atomically(text, output):
    folder = os.path.dirname(os.path.abspath(output))
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, output)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read the text, tables and speaker notes of a .pptx deck as JSON.")
    ap.add_argument("deck", help="the .pptx file")
    ap.add_argument("--output", help="write the JSON to this file instead of the screen")
    args = ap.parse_args(argv)
    try:
        if args.output and os.path.exists(args.output) and os.path.exists(args.deck) and os.path.samefile(args.output, args.deck):
            raise DeckError("--output must be a new file, not the deck itself")
        text = json.dumps(extract(args.deck), ensure_ascii=False, indent=1) + "\n"
        if args.output:
            write_atomically(text, args.output)
        else:
            sys.stdout.buffer.write(text.encode("utf-8"))
    except (DeckError, OSError) as e:
        print(f"extract_pptx: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
