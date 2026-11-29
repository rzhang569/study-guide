"""extract_pptx.py on small decks written here as raw ZIP/XML, so the tests need no PowerPoint and no packages."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/study-guide/scripts/extract_pptx.py"
spec = importlib.util.spec_from_file_location("extract_pptx", SCRIPT)
x = importlib.util.module_from_spec(spec)
spec.loader.exec_module(x)

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')
REL_NS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
SLIDE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"


def sp(text_paras, ph=None):
    nv = f'<p:nvPr><p:ph type="{ph}"/></p:nvPr>' if ph else '<p:nvPr/>'
    paras = "".join(f"<a:p>{p}</a:p>" for p in text_paras)
    return f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="s"/><p:cNvSpPr/>{nv}</p:nvSpPr><p:spPr/><p:txBody>{paras}</p:txBody></p:sp>'


def run(t):
    return f"<a:r><a:t>{t}</a:t></a:r>"


def slide(shapes, show=None):
    attr = f' show="{show}"' if show is not None else ""
    return f'<p:sld {NS}{attr}><p:cSld><p:spTree>{shapes}</p:spTree></p:cSld></p:sld>'


def deck(path, slides, order=None, notes=None):
    """slides: {"slide1.xml": xml}; order: file names in presentation order; notes: {"slide1.xml": xml or None}.
    Links are listed in file-name order, so only the slide list says which slide comes first."""
    order = order or list(slides)
    notes = notes or {}
    rid = {n: f"rId{i + 1}" for i, n in enumerate(sorted(slides))}
    with zipfile.ZipFile(path, "w") as z:
        ids = "".join(f'<p:sldId id="{256 + i}" r:id="{rid[n]}"/>' for i, n in enumerate(order))
        z.writestr("ppt/presentation.xml", f'<p:presentation {NS}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>')
        rels = "".join(f'<Relationship Id="{rid[n]}" Type="{SLIDE_REL}" Target="slides/{n}"/>' for n in sorted(slides))
        z.writestr("ppt/_rels/presentation.xml.rels", f"<Relationships {REL_NS}>{rels}</Relationships>")
        for name, xml in slides.items():
            z.writestr(f"ppt/slides/{name}", xml)
        for name, xml in notes.items():
            target = "notes_" + name
            if xml is not None:  # None: the slide links to a notes page that isn't there
                z.writestr(f"ppt/notesSlides/{target}", xml)
            z.writestr(f"ppt/slides/_rels/{name}.rels",
                       f'<Relationships {REL_NS}><Relationship Id="rId9" Type="{x.NOTES_REL}" '
                       f'Target="../notesSlides/{target}"/></Relationships>')


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "deck.pptx"

    def tearDown(self):
        self.tmp.cleanup()

    def test_presentation_order_not_file_names(self):
        # PowerPoint keeps the file names when slides are moved, so slide2.xml can be shown first
        deck(self.path, {"slide1.xml": slide(sp([run("second")])), "slide2.xml": slide(sp([run("first")]))},
             order=["slide2.xml", "slide1.xml"])
        got = x.extract(str(self.path))["slides"]
        self.assertEqual([(s["slide"], s["text"]) for s in got], [(1, ["first"]), (2, ["second"])])

    def test_title_text_breaks_and_auto_placeholders(self):
        shapes = (sp([run("Bayes")], ph="title")
                  + sp([run("P(A|B)") + "<a:br/>" + run("= ..."), run("café Ω 日本語"), ""])
                  + sp([run("7")], ph="sldNum") + sp([run("Fall 2026")], ph="ftr"))
        deck(self.path, {"slide1.xml": slide(shapes)})
        s = x.extract(str(self.path))["slides"][0]
        self.assertEqual(s["title"], "Bayes")
        self.assertEqual(s["text"], ["P(A|B)\n= ...\ncafé Ω 日本語"])  # page number and footer left out
        self.assertEqual(s["look"], [])

    def test_groups_tables_and_merged_cells(self):
        tbl = ('<p:graphicFrame><p:nvGraphicFramePr/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
               '<a:tbl><a:tr><a:tc gridSpan="2"><a:txBody><a:p>' + run("both") + '</a:p></a:txBody></a:tc><a:tc hMerge="1"/></a:tr>'
               '<a:tr><a:tc><a:txBody><a:p>' + run("A") + '</a:p></a:txBody></a:tc><a:tc><a:txBody><a:p/></a:txBody></a:tc></a:tr>'
               '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
        group = "<p:grpSp><p:nvGrpSpPr/><p:grpSpPr/>" + sp([run("inside a group")]) + "</p:grpSp>"
        deck(self.path, {"slide1.xml": slide(group + tbl)})
        s = x.extract(str(self.path))["slides"][0]
        self.assertEqual(s["text"], ["inside a group"])
        self.assertEqual(s["tables"], [[["both", ""], ["A", ""]]])

    def test_visuals_are_listed_to_look_at(self):
        frame = ('<p:graphicFrame><p:nvGraphicFramePr/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/{}">'
                 '</a:graphicData></a:graphic></p:graphicFrame>')
        equation = ('<mc:AlternateContent><mc:Choice Requires="a14">' + sp([""]) + '</mc:Choice>'
                    '<mc:Fallback><p:pic><p:nvPicPr/></p:pic></mc:Fallback></mc:AlternateContent>')
        deck(self.path, {
            "slide1.xml": slide("<p:pic><p:nvPicPr/></p:pic>"),
            "slide2.xml": slide(frame.format("chart") + frame.format("diagram")),
            "slide3.xml": slide('<p:cxnSp/>' + sp([""]) * 3),
            "slide4.xml": slide(equation),
            "slide5.xml": slide(sp([run("just text")])),
            "slide6.xml": slide(sp([run("text")]) + sp([""]) * 2),  # a template's bare shapes, not a diagram
            "slide7.xml": slide(sp([run("ATP")]) + sp([""]).replace("<p:spPr/>", '<p:spPr><a:prstGeom prst="rightArrow"/></p:spPr>')
                                + sp([run("ADP")])),
        })
        looks = [s["look"] for s in x.extract(str(self.path))["slides"]]
        self.assertEqual(looks, [["picture"], ["chart", "diagram"], ["lines or arrows", "shapes"], ["picture"], [], [], ["lines or arrows"]])

    def test_speaker_notes_without_the_slide_image_or_number(self):
        note = slide(sp([""], ph="sldImg") + sp([run("Say this out loud."), run("Then this.")], ph="body")
                     + sp([run("3")], ph="sldNum")).replace("p:sld ", "p:notes ").replace("</p:sld>", "</p:notes>")
        deck(self.path, {"slide1.xml": slide(sp([run("x")])), "slide2.xml": slide(sp([run("y")]))},
             notes={"slide1.xml": note})
        got = x.extract(str(self.path))["slides"]
        self.assertEqual([s["notes"] for s in got], ["Say this out loud.\nThen this.", ""])

    def test_hidden_slides_are_marked(self):
        deck(self.path, {"slide1.xml": slide(sp([run("shown")])), "slide2.xml": slide(sp([run("hidden")]), show="0"),
                         "slide3.xml": slide(sp([run("also hidden")]), show="false")})
        got = x.extract(str(self.path))["slides"]
        self.assertEqual([s.get("hidden", False) for s in got], [False, True, True])

    def test_raised_and_lowered_text_keeps_its_meaning(self):
        up = '<a:r><a:rPr baseline="30000"/><a:t>{}</a:t></a:r>'
        down = '<a:r><a:rPr baseline="-25000"/><a:t>{}</a:t></a:r>'
        deck(self.path, {"slide1.xml": slide(sp([run("10") + up.format("3") + run(" and x") + down.format("i")
                                                 + run(" and e") + up.format("-x2")]))})
        self.assertEqual(x.extract(str(self.path))["slides"][0]["text"], ["10^3 and x_i and e^(-x2)"])

    def test_raised_text_split_into_runs_and_other_spellings(self):
        up = '<a:r><a:rPr baseline="{}"/><a:t>{}</a:t></a:r>'
        deck(self.path, {"slide1.xml": slide(sp([run("10") + up.format("30000", "1") + up.format("30000", "2"),
                                                 run("10") + up.format("30%", "3"),
                                                 run("10") + up.format("--30000", "4")]))})
        # PowerPoint often splits one superscript into several runs; Strict files write percentages
        self.assertEqual(x.extract(str(self.path))["slides"][0]["text"], ["10^(12)\n10^3\n104"])

    def test_a_shape_filled_with_a_photo_is_listed(self):
        photo = sp([run("Microscopy")]).replace("<p:spPr/>", "<p:spPr><a:blipFill/></p:spPr>")
        deck(self.path, {"slide1.xml": slide(photo)})
        s = x.extract(str(self.path))["slides"][0]
        self.assertEqual((s["text"], s["look"]), (["Microscopy"], ["picture"]))

    def test_newer_content_is_read_once(self):
        alt = '<mc:AlternateContent><mc:Choice Requires="a14">{}</mc:Choice><mc:Fallback>{}</mc:Fallback></mc:AlternateContent>'
        note = slide(alt.format(sp([run("Say it once.")], ph="body"), sp([run("Say it once.")], ph="body")))
        note = note.replace("p:sld ", "p:notes ").replace("</p:sld>", "</p:notes>")
        deck(self.path, {"slide1.xml": slide(alt.format(sp([run("only in the newer branch")]), "")),
                         "slide2.xml": slide(alt.format(sp([run("newer")]), sp([run("older")])))},
             notes={"slide1.xml": note})
        got = x.extract(str(self.path))["slides"]
        self.assertEqual(got[0]["text"], ["only in the newer branch"])
        self.assertEqual(got[0]["notes"], "Say it once.")
        self.assertEqual(got[1]["text"], ["newer"])

    def test_newer_content_next_to_a_picture(self):
        # an equation-style block: text in the newer branch, a picture as the fallback, after another picture
        alt = ('<mc:AlternateContent><mc:Choice Requires="a14">' + sp([run("E = mc") + '<a:r><a:rPr baseline="30000"/><a:t>2</a:t></a:r>'])
               + '</mc:Choice><mc:Fallback><p:pic><p:nvPicPr/></p:pic></mc:Fallback></mc:AlternateContent>')
        note_alt = ('<mc:AlternateContent><mc:Choice Requires="a14">' + sp([run("Remember the units")], ph="body")
                    + '</mc:Choice><mc:Fallback>' + sp([""], ph="body") + '</mc:Fallback></mc:AlternateContent>')
        note = slide(note_alt).replace("p:sld ", "p:notes ").replace("</p:sld>", "</p:notes>")
        deck(self.path, {"slide1.xml": slide("<p:pic><p:nvPicPr/></p:pic>" + alt)}, notes={"slide1.xml": note})
        s = x.extract(str(self.path))["slides"][0]
        self.assertEqual((s["text"], s["look"], s["notes"]), (["E = mc^2"], ["picture"], "Remember the units"))

    def test_a_damaged_slide_or_notes_page_does_not_lose_the_deck(self):
        deck(self.path, {"slide1.xml": slide(sp([run("fine")])), "slide2.xml": slide(sp([run("also fine")])),
                         "slide3.xml": "<p:sld"}, notes={"slide2.xml": None})
        got = x.extract(str(self.path))["slides"]
        self.assertEqual([s["text"] for s in got], [["fine"], ["also fine"], []])
        self.assertNotIn("problem", got[0])
        self.assertIn("speaker notes", got[1]["problem"])
        self.assertIn("can't be read", got[2]["problem"])

    def test_unusual_but_valid_packages(self):
        # Strict Open XML namespaces, the main part outside ppt/, and a link whose case differs from the file name
        strict = {"http://schemas.openxmlformats.org/drawingml/2006/main": "http://purl.oclc.org/ooxml/drawingml/main",
                  "http://schemas.openxmlformats.org/presentationml/2006/main": "http://purl.oclc.org/ooxml/presentationml/main",
                  "http://schemas.openxmlformats.org/officeDocument/2006/relationships": "http://purl.oclc.org/ooxml/officeDocument/relationships"}
        def s(xml):
            for old, new in strict.items():
                xml = xml.replace(old, new)
            return xml
        ns_s = s(NS)
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("_rels/.rels", f'<Relationships {REL_NS}><Relationship Id="r1" '
                       'Type="http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument" Target="/deck/main.xml"/></Relationships>')
            z.writestr("deck/main.xml", f'<p:presentation {ns_s}><p:sldIdLst><p:sldId id="256" r:id="a"/></p:sldIdLst></p:presentation>')
            z.writestr("deck/_rels/main.xml.rels", f'<Relationships {REL_NS}><Relationship Id="a" Type="{SLIDE_REL}" Target="Slides/One.XML"/></Relationships>')
            z.writestr("deck/slides/one.xml", s(slide(sp([run("strict text")], ph="title"))))
        got = x.extract(str(self.path))["slides"]
        self.assertEqual((len(got), got[0]["title"]), (1, "strict text"))


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "deck.pptx"
        deck(self.path, {"slide1.xml": slide(sp([run("日本語 café Ω")]))})

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True,
                              env=dict(os.environ, **env))

    def test_utf8_on_screen_and_in_a_file_even_on_a_legacy_code_page(self):
        out = self.cli(self.path, PYTHONIOENCODING="cp1252")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout.decode("utf-8"))["slides"][0]["text"], ["日本語 café Ω"])
        target = self.dir / "out.json"
        out = self.cli(self.path, "--output", target, PYTHONIOENCODING="cp1252")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["slides"][0]["text"], ["日本語 café Ω"])
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["deck.pptx", "out.json"])  # no temp file left

    def test_the_deck_is_never_written(self):
        before = self.path.read_bytes()
        out = self.cli(self.path, "--output", self.path)
        self.assertEqual(out.returncode, 1)
        self.assertIn(b"not the deck itself", out.stderr)
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_inputs_fail_with_one_line(self):
        bad = self.dir / "bad.pptx"
        bad.write_text("not a deck", encoding="utf-8")
        old = self.dir / "old.ppt"
        old.write_bytes(b"\xd0\xcf\x11\xe0")
        odd = self.dir / "odd.pptx"
        deck(odd, {"slide1.xml": '<?xml version="1.0" encoding="UTF-9"?>' + slide(""), "slide2.xml": slide(sp([run("ok")]))})
        out = self.cli(odd)
        self.assertEqual(out.returncode, 0, out.stderr)  # the odd slide is reported, the other one still comes out
        self.assertEqual([s.get("problem", "")[:24] for s in json.loads(out.stdout)["slides"]], ["this slide can't be read", ""])
        empty = self.dir / "empty.pptx"
        with zipfile.ZipFile(empty, "w") as z:
            z.writestr("hello.txt", "no slides here")
        for path, words in [(bad, b"can't be opened"), (old, b"not a .pptx"), (empty, b"has no ppt/presentation.xml"),
                            (self.dir / "missing.pptx", b"not found")]:
            out = self.cli(path)
            self.assertEqual(out.returncode, 1, path)
            self.assertIn(words, out.stderr)
            self.assertEqual(out.stdout, b"")
            self.assertEqual(out.stderr.count(b"\n"), 1)


if __name__ == "__main__":
    unittest.main()
