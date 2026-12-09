"""A plain Word (.docx) writer: headings, paragraphs, quotes and simple tables.

The XML parts are the ones the browser app's buildDocx writes, with the same
Title, Heading1, Heading2 and Quote styles, so a document from the companion
looks the same in Word as one from the app. The zip itself is written with
Python's zipfile (compressed), which Word and the app both read.
"""

import io
import zipfile

from . import model as M

_BORDERS = '<w:tblBorders>' + ''.join(
    '<w:' + e + ' w:val="single" w:sz="4" w:space="0" w:color="999999"/>'
    for e in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')) + '</w:tblBorders>'


def xml_esc(s):
    s = '' if s is None else M.js_string(s)
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def run_xml(text, opt=None):
    o = opt or {}
    rpr = (('<w:b/>' if o.get('b') else '') + ('<w:i/>' if o.get('i') else '')
           + ('<w:color w:val="' + o['colour'] + '"/>' if o.get('colour') else '')
           + ('<w:sz w:val="' + str(o['size']) + '"/>' if o.get('size') else ''))
    return ('<w:r>' + ('<w:rPr>' + rpr + '</w:rPr>' if rpr else '') + '<w:t xml:space="preserve">' + xml_esc(text)
            + '</w:t></w:r>')


def para_xml(style, runs):
    return '<w:p>' + ('<w:pPr><w:pStyle w:val="' + style + '"/></w:pPr>' if style else '') + runs + '</w:p>'


def _block_xml(b):
    t = b.get('t')
    if t == 'title':
        return para_xml('Title', run_xml(b['text']))
    if t == 'h1':
        return para_xml('Heading1', run_xml(b['text']))
    if t == 'h2':
        return para_xml('Heading2', run_xml(b['text']))
    if t == 'quote':
        return para_xml('Quote', run_xml('\u201c' + b['text'] + '\u201d')
                        + (run_xml(' (' + b['cite'] + ')', {'i': True}) if b.get('cite') else ''))
    if t == 'note':
        return para_xml(None, run_xml(b['text'], {'i': True, 'colour': '555555'}))
    if t == 'bullet':
        return para_xml(None, run_xml('\u2022 ') + (run_xml(b['label'], {'b': True}) + run_xml(' ') if b.get('label') else '')
                        + run_xml(b['text']))
    if t == 'table':
        rows = ''
        for ri, r in enumerate([b['head']] + list(b['rows'])):
            rows += '<w:tr>' + ''.join('<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/></w:tcPr>'
                                       + para_xml(None, run_xml(c, {'b': ri == 0, 'size': 18})) + '</w:tc>'
                                       for c in r) + '</w:tr>'
        return '<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/>' + _BORDERS + '</w:tblPr>' + rows + '</w:tbl>' + \
            para_xml(None, '')
    return para_xml(None, run_xml(b.get('text'), b.get('opt')))


def _style(sid, name, ppr, rpr, based):
    return ('<w:style w:type="paragraph" w:styleId="' + sid + '"><w:name w:val="' + name + '"/>'
            + ('<w:basedOn w:val="' + based + '"/><w:next w:val="Normal"/>' if based else '') + '<w:qFormat/>'
            + ('<w:pPr>' + ppr + '</w:pPr>' if ppr else '') + ('<w:rPr>' + rpr + '</w:rPr>' if rpr else '') + '</w:style>')


XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def docx_parts(blocks, title=None):
    """The (name, xml) parts of the document, exactly as the app writes them."""
    body = ''.join(_block_xml(b) for b in blocks)
    doc = (XML_HEAD + '<w:document xmlns:w="' + W_NS + '"><w:body>' + body
           + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
           'w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    styles = (XML_HEAD + '<w:styles xmlns:w="' + W_NS + '">'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
              '<w:sz w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
              '<w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
              + _style('Title', 'Title', '<w:spacing w:after="240"/>', '<w:b/><w:sz w:val="40"/><w:color w:val="1F3A6E"/>',
                       'Normal')
              + _style('Heading1', 'heading 1', '<w:keepNext/><w:spacing w:before="360" w:after="120"/>'
                       '<w:outlineLvl w:val="0"/>', '<w:b/><w:sz w:val="30"/><w:color w:val="1F3A6E"/>', 'Normal')
              + _style('Heading2', 'heading 2', '<w:keepNext/><w:spacing w:before="240" w:after="80"/>'
                       '<w:outlineLvl w:val="1"/>', '<w:b/><w:sz w:val="24"/>', 'Normal')
              + _style('Quote', 'Quote', '<w:ind w:left="567" w:right="567"/><w:spacing w:after="160"/>',
                       '<w:i/><w:color w:val="333333"/>', 'Normal') + '</w:styles>')
    ct = (XML_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/'
          'vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" '
          'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
    rels = (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.'
            'org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
    doc_rels = (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'styles" Target="styles.xml"/></Relationships>')
    core = (XML_HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
            'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + xml_esc(title or 'Findings')
            + '</dc:title></cp:coreProperties>')
    return [('[Content_Types].xml', ct), ('_rels/.rels', rels), ('word/document.xml', doc),
            ('word/_rels/document.xml.rels', doc_rels), ('word/styles.xml', styles), ('docProps/core.xml', core)]


def build_docx(blocks, title=None, date_time=(2026, 1, 1, 0, 0, 0)):
    """blocks: [{'t': 'title'|'h1'|'h2'|'p'|'quote'|'note'|'bullet'|'table', ...}] -> .docx bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, xml in docx_parts(blocks, title):
            info = zipfile.ZipInfo(name, date_time=date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, xml.encode('utf-8'))
    return buf.getvalue()


def findings_blocks(p):
    """The findings draft: method, then each theme with its codes and quotes."""
    blocks = [{'t': 'title', 'text': p['name'] + ': findings draft'},
              {'t': 'note', 'text': 'Drafted from the coded transcripts. Write your interpretation under each theme; '
                                    'the quotes are the evidence, not the argument.'}]
    meth = M.methods_paragraph(p)
    if meth:
        blocks += [{'t': 'h1', 'text': 'Method'}, {'t': 'p', 'text': meth}]
    for th in M.findings(p):
        n = th['segments']
        blocks += [{'t': 'h1', 'text': th['name']},
                   {'t': 'note', 'text': th['prevalence'] + ' (' + str(n) + ' excerpt' + ('' if n == 1 else 's') + ')'}]
        for c in th['codes']:
            if c['segments']:
                blocks.append({'t': 'bullet', 'label': c['name'] + ' (' + str(c['cases']) + ' of ' + str(th['of']) + ').',
                               'text': c['definition'] or ''})
        for q in th['quotes']:
            blocks.append({'t': 'quote', 'text': q['text'], 'cite': q['who']})
    return blocks


def codebook_blocks(p):
    """The codebook for an appendix: one table of codes per theme."""
    cs = M.code_stats(p)
    blocks = [{'t': 'title', 'text': p['name'] + ': codebook'}]
    for th in p['codebook']['themes']:
        codes = [c for c in p['codebook']['codes'] if c.get('theme') == th['id']]
        if not codes:
            continue
        blocks.append({'t': 'h1', 'text': th['name']})
        blocks.append({'t': 'table', 'head': ['Code', 'Definition', 'Include when', 'Exclude when', 'Participants'],
                       'rows': [[c['name'], c.get('definition'), c.get('include'), c.get('exclude'),
                                 str(cs[c['id']]['caseCount'])] for c in codes]})
    return blocks
