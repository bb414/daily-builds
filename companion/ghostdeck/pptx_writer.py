"""Write a small, valid .pptx with the standard library only.

Used by `ghostdeck skeleton` (a ghost deck from an outline) and by
samples/make_samples.py (the sample decks). It writes real title and body
placeholders, speaker notes, tables, charts with cached values, hidden slides
and named sections, which is everything the reader needs to be tested on.
"""

import random
import zipfile
from xml.sax.saxutils import escape

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS_P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "application/vnd.openxmlformats-officedocument."
XMLDECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NSDECL = 'xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"' % (NS_A, NS_R, NS_P)

SLIDE_W, SLIDE_H = 12192000, 6858000
LAYOUTS = [
    ("title", "Title Slide"),
    ("obj", "Title and Content"),
    ("secHead", "Section Header"),
    ("titleOnly", "Title Only"),
    ("blank", "Blank"),
]
LAYOUT_INDEX = {"title": 1, "content": 2, "section": 3, "title-only": 4, "blank": 5}


def x(text):
    return escape(str(text), {'"': "&quot;"})


def _group_header():
    return ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')


def _xfrm(xx, yy, cx, cy, tag="a:xfrm"):
    return '<%s><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></%s>' % (tag, xx, yy, cx, cy, tag)


def _run(text, size=None, bold=False):
    attrs = ' lang="en-GB"'
    if size:
        attrs += ' sz="%d"' % size
    if bold:
        attrs += ' b="1"'
    return '<a:r><a:rPr%s dirty="0"/><a:t>%s</a:t></a:r>' % (attrs, x(text))


def _paras(lines, size=None):
    """lines: list of (level, text) or plain strings."""
    out = []
    for line in lines:
        level, text = (line if isinstance(line, tuple) else (0, line))
        ppr = '<a:pPr lvl="%d"/>' % level if level else ""
        out.append("<a:p>%s%s</a:p>" % (ppr, _run(text, size)))
    if not out:
        out.append('<a:p><a:endParaRPr lang="en-GB" dirty="0"/></a:p>')
    return "".join(out)


def _placeholder(shape_id, name, ph, body_xml, spPr="<p:spPr/>"):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr>%s</p:nvPr></p:nvSpPr>%s<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
            % (shape_id, x(name), ph, spPr, body_xml))


def _textbox(shape_id, name, pos, body_xml):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            '<p:txBody><a:bodyPr wrap="square" rtlCol="0"><a:spAutoFit/></a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>'
            % (shape_id, x(name), _xfrm(*pos), body_xml))


def _table(shape_id, rows, pos):
    cols = max(len(r) for r in rows)
    colw = pos[2] // cols
    grid = "".join('<a:gridCol w="%d"/>' % colw for _ in range(cols))
    trs = []
    for r in rows:
        cells = []
        for c in range(cols):
            text = r[c] if c < len(r) else ""
            cells.append('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p>%s</a:p></a:txBody><a:tcPr/></a:tc>'
                         % (_run(text, 1400) if text else '<a:endParaRPr lang="en-GB" sz="1400" dirty="0"/>'))
        trs.append('<a:tr h="370840">%s</a:tr>' % "".join(cells))
    return ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="Table %d"/><p:cNvGraphicFramePr>'
            '<a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>%s'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            '<a:tbl><a:tblPr firstRow="1" bandRow="1"/><a:tblGrid>%s</a:tblGrid>%s</a:tbl></a:graphicData></a:graphic>'
            '</p:graphicFrame>' % (shape_id, shape_id, _xfrm(*pos, tag="p:xfrm"), grid, "".join(trs)))


def _chart_frame(shape_id, rid, pos):
    return ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="Chart %d"/><p:cNvGraphicFramePr/><p:nvPr/>'
            '</p:nvGraphicFramePr>%s<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            '<c:chart xmlns:c="%s" r:id="%s"/></a:graphicData></a:graphic></p:graphicFrame>'
            % (shape_id, shape_id, _xfrm(*pos, tag="p:xfrm"), NS_C, rid))


def _col(n):
    return chr(ord("A") + n)


def chart_xml(chart):
    kind = chart.get("type", "bar")
    cats = [str(c) for c in chart["categories"]]
    sers = []
    for i, s in enumerate(chart["series"]):
        col = _col(i + 1)
        cat_pts = "".join('<c:pt idx="%d"><c:v>%s</c:v></c:pt>' % (k, x(c)) for k, c in enumerate(cats))
        val_pts = "".join('<c:pt idx="%d"><c:v>%s</c:v></c:pt>' % (k, repr(float(v)).rstrip("0").rstrip(".") if float(v) != int(v) else str(int(v)))
                          for k, v in enumerate(s["values"]) if v is not None)
        sers.append(
            '<c:ser><c:idx val="%d"/><c:order val="%d"/>'
            '<c:tx><c:strRef><c:f>Sheet1!$%s$1</c:f><c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>%s</c:v></c:pt></c:strCache></c:strRef></c:tx>'
            '%s'
            '<c:cat><c:strRef><c:f>Sheet1!$A$2:$A$%d</c:f><c:strCache><c:ptCount val="%d"/>%s</c:strCache></c:strRef></c:cat>'
            '<c:val><c:numRef><c:f>Sheet1!$%s$2:$%s$%d</c:f><c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="%d"/>%s</c:numCache></c:numRef></c:val>'
            '%s</c:ser>'
            % (i, i, col, x(s["name"]), '<c:marker><c:symbol val="circle"/></c:marker>' if kind == "line" else "",
               len(cats) + 1, len(cats), cat_pts, col, col, len(cats) + 1, len(cats), val_pts,
               '<c:smooth val="0"/>' if kind == "line" else ""))
    title = ""
    if chart.get("title"):
        title = ('<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p>%s</a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
                 '<c:autoTitleDeleted val="0"/>' % _run(chart["title"], 1400))
    else:
        title = '<c:autoTitleDeleted val="1"/>'
    axes = ('<c:catAx><c:axId val="5001"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
            '<c:axPos val="b"/><c:numFmt formatCode="General" sourceLinked="0"/><c:tickLblPos val="nextTo"/>'
            '<c:crossAx val="5002"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/></c:catAx>'
            '<c:valAx><c:axId val="5002"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
            '<c:axPos val="l"/><c:numFmt formatCode="General" sourceLinked="1"/><c:tickLblPos val="nextTo"/>'
            '<c:crossAx val="5001"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>')
    if kind == "pie":
        plot = '<c:pieChart><c:varyColors val="1"/>%s<c:firstSliceAng val="0"/></c:pieChart>' % "".join(sers)
        axes = ""
    elif kind == "line":
        plot = ('<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>%s<c:marker val="1"/>'
                '<c:axId val="5001"/><c:axId val="5002"/></c:lineChart>' % "".join(sers))
    else:
        plot = ('<c:barChart><c:barDir val="%s"/><c:grouping val="clustered"/><c:varyColors val="0"/>%s'
                '<c:gapWidth val="80"/><c:axId val="5001"/><c:axId val="5002"/></c:barChart>'
                % ("bar" if kind == "hbar" else "col", "".join(sers)))
    return (XMLDECL + '<c:chartSpace xmlns:c="%s" xmlns:a="%s" xmlns:r="%s"><c:date1904 val="0"/>'
            '<c:roundedCorners val="0"/><c:chart>%s<c:plotArea><c:layout/>%s%s</c:plotArea>'
            '<c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend><c:plotVisOnly val="1"/>'
            '<c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>' % (NS_C, NS_A, NS_R, title, plot, axes))


THEME = (XMLDECL + '<a:theme xmlns:a="%s" name="Ghost deck"><a:themeElements>'
         '<a:clrScheme name="Ghost deck"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
         '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F2A44"/></a:dk2>'
         '<a:lt2><a:srgbClr val="E7EAF0"/></a:lt2><a:accent1><a:srgbClr val="2F5DA8"/></a:accent1>'
         '<a:accent2><a:srgbClr val="D9534F"/></a:accent2><a:accent3><a:srgbClr val="5AA469"/></a:accent3>'
         '<a:accent4><a:srgbClr val="8E6CC2"/></a:accent4><a:accent5><a:srgbClr val="3BA3B5"/></a:accent5>'
         '<a:accent6><a:srgbClr val="C9A227"/></a:accent6><a:hlink><a:srgbClr val="2F5DA8"/></a:hlink>'
         '<a:folHlink><a:srgbClr val="8E6CC2"/></a:folHlink></a:clrScheme>'
         '<a:fontScheme name="Ghost deck"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
         '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
         '<a:fmtScheme name="Ghost deck"><a:fillStyleLst>' + '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3 +
         '</a:fillStyleLst><a:lnStyleLst>' + '<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' * 3 +
         '</a:lnStyleLst><a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3 +
         '</a:effectStyleLst><a:bgFillStyleLst>' + '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3 +
         '</a:bgFillStyleLst></a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>') % NS_A

CLRMAP = ('bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
          'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"')


def _master():
    title = _placeholder(2, "Title Placeholder 1", '<p:ph type="title"/>', _paras(["Click to edit Master title style"]),
                         "<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>" % _xfrm(838200, 365125, 10515600, 1325563))
    body = _placeholder(3, "Text Placeholder 2", '<p:ph type="body" idx="1"/>', _paras(["Click to edit Master text styles"]),
                        "<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>" % _xfrm(838200, 1825625, 10515600, 4351338))
    ids = "".join('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483649 + i, i + 1) for i in range(len(LAYOUTS)))
    styles = ('<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3200" b="1"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
              '<a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr></p:titleStyle><p:bodyStyle>'
              '<a:lvl1pPr marL="228600" indent="-228600"><a:buFont typeface="Arial"/><a:buChar char="&#8226;"/><a:defRPr sz="2000"/></a:lvl1pPr>'
              '<a:lvl2pPr marL="685800" indent="-228600"><a:buFont typeface="Arial"/><a:buChar char="&#8211;"/><a:defRPr sz="1800"/></a:lvl2pPr>'
              '<a:lvl3pPr marL="1143000" indent="-228600"><a:buFont typeface="Arial"/><a:buChar char="&#8226;"/><a:defRPr sz="1600"/></a:lvl3pPr>'
              '</p:bodyStyle><p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle></p:txStyles>')
    return (XMLDECL + '<p:sldMaster %s><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
            '<p:spTree>%s%s%s</p:spTree></p:cSld><p:clrMap %s/><p:sldLayoutIdLst>%s</p:sldLayoutIdLst>%s</p:sldMaster>'
            % (NSDECL, _group_header(), title, body, CLRMAP, ids, styles))


def _layout(kind, name):
    shapes = []
    if kind == "title":
        shapes.append(_placeholder(2, "Title 1", '<p:ph type="ctrTitle"/>', _paras(["Click to edit title"])))
        shapes.append(_placeholder(3, "Subtitle 2", '<p:ph type="subTitle" idx="1"/>', _paras(["Click to edit subtitle"])))
    elif kind == "obj":
        shapes.append(_placeholder(2, "Title 1", '<p:ph type="title"/>', _paras(["Click to edit title"])))
        shapes.append(_placeholder(3, "Content Placeholder 2", '<p:ph idx="1"/>', _paras(["Click to edit text"])))
    elif kind == "secHead":
        shapes.append(_placeholder(2, "Title 1", '<p:ph type="title"/>', _paras(["Click to edit title"])))
    elif kind == "titleOnly":
        shapes.append(_placeholder(2, "Title 1", '<p:ph type="title"/>', _paras(["Click to edit title"])))
    return (XMLDECL + '<p:sldLayout %s type="%s" preserve="1"><p:cSld name="%s"><p:spTree>%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>' % (NSDECL, kind, x(name), _group_header(), "".join(shapes)))


def _notes_master():
    img = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/>'
           '</p:cNvSpPr><p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr><p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:sp>'
           % _xfrm(685800, 1143000, 5486400, 3086100))
    body = _placeholder(3, "Notes Placeholder 2", '<p:ph type="body" sz="quarter" idx="3"/>', _paras(["Click to edit notes"]),
                        "<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>" % _xfrm(685800, 4400550, 5486400, 3600450))
    return (XMLDECL + '<p:notesMaster %s><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>%s%s%s</p:spTree></p:cSld>'
            '<p:clrMap %s/></p:notesMaster>' % (NSDECL, _group_header(), img, body, CLRMAP))


def _notes_slide(text):
    lines = [ln for ln in str(text).split("\n") if ln.strip()]
    img = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/>'
           '</p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>')
    body = _placeholder(3, "Notes Placeholder 2", '<p:ph type="body" idx="1"/>', _paras(lines))
    return (XMLDECL + '<p:notes %s><p:cSld><p:spTree>%s%s%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
            % (NSDECL, _group_header(), img, body))


def _slide_xml(slide, chart_rid):
    layout = slide.get("layout", "content")
    shapes = []
    sid = 2
    title = slide.get("title", "")
    if slide.get("title_as_textbox"):
        shapes.append(_textbox(sid, "TextBox %d" % sid, (609600, 304800, 10972800, 914400), _paras([title], size=3600)))
    elif layout != "blank":
        ph = '<p:ph type="ctrTitle"/>' if layout == "title" else '<p:ph type="title"/>'
        shapes.append(_placeholder(sid, "Title %d" % (sid - 1), ph, _paras([title] if title else [])))
    sid += 1
    body = slide.get("bullets") or []
    if layout == "title" and slide.get("subtitle"):
        shapes.append(_placeholder(sid, "Subtitle %d" % (sid - 1), '<p:ph type="subTitle" idx="1"/>', _paras([slide["subtitle"]])))
        sid += 1
    if body:
        size = 1000 if slide.get("small_text") else None
        if slide.get("body_as_textbox") or layout in ("title-only", "blank"):
            shapes.append(_textbox(sid, "TextBox %d" % sid, (838200, 1600200, 10515600, 4114800), _paras(body, size=size or 2000)))
        else:
            shapes.append(_placeholder(sid, "Content Placeholder %d" % (sid - 1), '<p:ph idx="1"/>', _paras(body, size=size)))
        sid += 1
    if slide.get("table"):
        shapes.append(_table(sid, slide["table"], (838200, 1825625 + (900000 if body else 0), 10515600, 2400000)))
        sid += 1
    if slide.get("chart"):
        top = 1825625 + (1300000 if body else 0)
        shapes.append(_chart_frame(sid, chart_rid, (838200, top, 10515600, 6000000 - top)))
        sid += 1
    if slide.get("source"):
        shapes.append(_textbox(sid, "Source %d" % sid, (838200, 6309360, 10515600, 320040), _paras([slide["source"]], size=1000)))
        sid += 1
    show = ' show="0"' if slide.get("hidden") else ""
    return (XMLDECL + '<p:sld %s%s><p:cSld><p:spTree>%s%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (NSDECL, show, _group_header(), "".join(shapes)))


def _rels(items):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, x(target)) for rid, typ, target in items)
    return XMLDECL + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % body


def build_pptx(deck, path, seed=7):
    """deck: {"title": str, "sections": [{"name": str, "slides": [1-based numbers]}], "slides": [dict]}.

    Each slide dict may have: layout (title, content, section, title-only, blank), title, subtitle,
    bullets [(level, text) or text], notes, table [[cells]], chart {type, title, categories, series},
    source, hidden, title_as_textbox, body_as_textbox, small_text.
    """
    rng = random.Random(seed)
    slides = deck["slides"]
    files = []
    overrides = [
        ("/ppt/presentation.xml", CT + "presentationml.presentation.main+xml"),
        ("/ppt/slideMasters/slideMaster1.xml", CT + "presentationml.slideMaster+xml"),
        ("/ppt/notesMasters/notesMaster1.xml", CT + "presentationml.notesMaster+xml"),
        ("/ppt/theme/theme1.xml", CT + "theme+xml"),
        ("/ppt/theme/theme2.xml", CT + "theme+xml"),
        ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
        ("/docProps/app.xml", CT + "extended-properties+xml"),
    ]
    for i in range(len(LAYOUTS)):
        overrides.append(("/ppt/slideLayouts/slideLayout%d.xml" % (i + 1), CT + "presentationml.slideLayout+xml"))
    chart_no = 0
    slide_parts = []
    for i, s in enumerate(slides):
        n = i + 1
        rels = [("rId1", REL + "slideLayout", "../slideLayouts/slideLayout%d.xml" % LAYOUT_INDEX.get(s.get("layout", "content"), 2))]
        chart_rid = None
        if s.get("chart"):
            chart_no += 1
            chart_rid = "rId3"
            rels.append((chart_rid, REL + "chart", "../charts/chart%d.xml" % chart_no))
            files.append(("ppt/charts/chart%d.xml" % chart_no, chart_xml(s["chart"])))
            overrides.append(("/ppt/charts/chart%d.xml" % chart_no, CT + "drawingml.chart+xml"))
        if s.get("notes"):
            rels.append(("rId2", REL + "notesSlide", "../notesSlides/notesSlide%d.xml" % n))
            files.append(("ppt/notesSlides/notesSlide%d.xml" % n, _notes_slide(s["notes"])))
            files.append(("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % n, _rels([
                ("rId1", REL + "notesMaster", "../notesMasters/notesMaster1.xml"),
                ("rId2", REL + "slide", "../slides/slide%d.xml" % n)])))
            overrides.append(("/ppt/notesSlides/notesSlide%d.xml" % n, CT + "presentationml.notesSlide+xml"))
        slide_parts.append(("ppt/slides/slide%d.xml" % n, _slide_xml(s, chart_rid)))
        files.append(("ppt/slides/_rels/slide%d.xml.rels" % n, _rels(rels)))
        overrides.append(("/ppt/slides/slide%d.xml" % n, CT + "presentationml.slide+xml"))

    pres_rels = [("rId1", REL + "slideMaster", "slideMasters/slideMaster1.xml"),
                 ("rId2", REL + "notesMaster", "notesMasters/notesMaster1.xml"),
                 ("rId3", REL + "theme", "theme/theme1.xml")]
    sld_ids = []
    for i in range(len(slides)):
        rid = "rId%d" % (10 + i)
        pres_rels.append((rid, REL + "slide", "slides/slide%d.xml" % (i + 1)))
        sld_ids.append('<p:sldId id="%d" r:id="%s"/>' % (256 + i, rid))
    ext = ""
    if deck.get("sections"):
        secs = []
        for sec in deck["sections"]:
            guid = "{%08X-%04X-%04X-%04X-%012X}" % (rng.getrandbits(32), rng.getrandbits(16), rng.getrandbits(16),
                                                  rng.getrandbits(16), rng.getrandbits(48))
            ids = "".join('<p14:sldId id="%d"/>' % (255 + n) for n in sec["slides"])
            secs.append('<p14:section name="%s" id="%s"><p14:sldIdLst>%s</p14:sldIdLst></p14:section>' % (x(sec["name"]), guid, ids))
        ext = ('<p:extLst><p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst xmlns:p14="%s">%s</p14:sectionLst>'
               '</p:ext></p:extLst>' % (NS_P14, "".join(secs)))
    presentation = (XMLDECL + '<p:presentation %s saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
                    '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst><p:sldIdLst>%s</p:sldIdLst>'
                    '<p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle><a:lvl1pPr><a:defRPr lang="en-GB"/></a:lvl1pPr></p:defaultTextStyle>%s</p:presentation>'
                    % (NSDECL, "".join(sld_ids), SLIDE_W, SLIDE_H, ext))
    content_types = (XMLDECL + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>%s</Types>'
                     % "".join('<Override PartName="%s" ContentType="%s"/>' % o for o in overrides))
    core = (XMLDECL + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>%s</dc:title><dc:creator>Ghost deck</dc:creator>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-12-01T09:00:00Z</dcterms:created></cp:coreProperties>' % x(deck.get("title", "")))
    app = (XMLDECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Application>Ghost deck</Application><Slides>%d</Slides></Properties>' % len(slides))
    master_rels = [("rId%d" % (i + 1), REL + "slideLayout", "../slideLayouts/slideLayout%d.xml" % (i + 1)) for i in range(len(LAYOUTS))]
    master_rels.append(("rId%d" % (len(LAYOUTS) + 1), REL + "theme", "../theme/theme1.xml"))

    ordered = [
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", _rels([("rId1", REL + "officeDocument", "ppt/presentation.xml"),
                               ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml"),
                               ("rId3", REL + "extended-properties", "docProps/app.xml")])),
        ("docProps/core.xml", core),
        ("docProps/app.xml", app),
        ("ppt/presentation.xml", presentation),
        ("ppt/_rels/presentation.xml.rels", _rels(pres_rels)),
        ("ppt/slideMasters/slideMaster1.xml", _master()),
        ("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels(master_rels)),
        ("ppt/notesMasters/notesMaster1.xml", _notes_master()),
        ("ppt/notesMasters/_rels/notesMaster1.xml.rels", _rels([("rId1", REL + "theme", "../theme/theme2.xml")])),
        ("ppt/theme/theme1.xml", THEME),
        ("ppt/theme/theme2.xml", THEME),
    ]
    for i, (kind, name) in enumerate(LAYOUTS):
        ordered.append(("ppt/slideLayouts/slideLayout%d.xml" % (i + 1), _layout(kind, name)))
        ordered.append(("ppt/slideLayouts/_rels/slideLayout%d.xml.rels" % (i + 1),
                        _rels([("rId1", REL + "slideMaster", "../slideMasters/slideMaster1.xml")])))
    ordered.extend(slide_parts)
    ordered.extend(files)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in ordered:
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data.encode("utf-8"))
    return path
