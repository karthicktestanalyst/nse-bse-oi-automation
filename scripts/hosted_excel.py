"""Write a new Excel package on the hosted runner using standard libraries only."""
import json, shutil, subprocess, zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def relationships(items):
    rows = ''.join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{path}"/>'
                   for i, (kind, path) in enumerate(items, 1))
    return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rows}</Relationships>'


def stylesheet(keys):
    formats = list(dict.fromkeys(fmt for _, fmt in keys if fmt))
    nums = ''.join(f'<numFmt numFmtId="{i}" formatCode={quoteattr(fmt)}/>' for i, fmt in enumerate(formats,164))
    fonts = ''
    for color, size, bold in [('142F46',10,False),('FFFFFF',15,True),('FFFFFF',10,True),
                              ('145A57',10,True),('1256B2',10,False),('405B70',10,False)]:
        fonts += '<font>'+('<b/>' if bold else '')+f'<sz val="{size}"/><color rgb="FF{color}"/><name val="Calibri"/></font>'
    fills = '<fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    for color in ['112E46','086B6B','DCF4EE','FFF3D4','EDF4FA']:
        fills += f'<fill><patternFill patternType="solid"><fgColor rgb="FF{color}"/><bgColor indexed="64"/></patternFill></fill>'
    styles = ''
    for key, fmt in keys:
        font, fill = dict(title=(1,2),head=(2,3),sub=(2,2),sum=(3,4),input=(4,5),
                          link=(4,6),note=(5,6),ref=(3,6)).get(key,(0,0))
        num = formats.index(fmt)+164 if fmt else 0
        wrap = int(key in ('head','wrap','note','sub'))
        styles += f'<xf numFmtId="{num}" fontId="{font}" fillId="{fill}" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center" wrapText="{wrap}"/></xf>'
    return (f'<styleSheet xmlns="{MAIN}"><numFmts count="{len(formats)}">{nums}</numFmts>'
            f'<fonts count="6">{fonts}</fonts><fills count="7">{fills}</fills>'
            '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            f'<cellXfs count="{len(keys)}">{styles}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def sheet_xml(sheet, keys):
    rows = defaultdict(dict)
    for address, cell in sheet['cells'].items():
        rows[int(address[1:])][address[0]] = cell
    cols = ''.join(f'<col min="{i}" max="{i}" width="{width+2}" customWidth="1"/>'
                   for i,width in enumerate(sheet['widths'],1))
    freeze = sheet['freeze']
    pane = f'<pane ySplit="{freeze}" topLeftCell="A{freeze+1}" activePane="bottomLeft" state="frozen"/>' if freeze else ''
    parts = [f'<worksheet xmlns="{MAIN}"><sheetViews><sheetView workbookViewId="0" showGridLines="0">{pane}</sheetView></sheetViews><cols>{cols}</cols><sheetData>']
    merges = []
    end = chr(64+len(sheet['widths']))
    for row, cells in sorted(rows.items()):
        height = sheet['heights'].get(str(row),20)
        used = sorted(k for k,c in cells.items() if 'value' in c or 'formula' in c)
        if used:
            k = used[-1]
            if k < end and (cells[k].get('style') in ('note','sub','title','wrap') or
                            (len(used)<=2 and isinstance(cells[k].get('value'),str) and len(cells[k]['value'])>35)):
                merges.append(f'<mergeCell ref="{k}{row}:{end}{row}"/>')
        if any(c.get('style')=='head' for c in cells.values()):
            height=max(height,34)
        parts.append(f'<row r="{row}" ht="{height+3}" customHeight="1">')
        for col, c in sorted(cells.items()):
            style = keys.index((c.get('style'),c.get('format')))
            val = c.get('value')
            formula = c.get('formula')
            body = f'<f>{escape(formula)}</f>' if formula else ''
            kind = 'n'
            if isinstance(val,str):
                kind = 'str' if formula else 'inlineStr'
                body += f'<v>{escape(val)}</v>' if formula else f'<is><t xml:space="preserve">{escape(val)}</t></is>'
            elif val is not None:
                if isinstance(val,bool):
                    kind, val = 'b',int(val)
                body += f'<v>{val}</v>'
            elif formula:
                raise ValueError(f'Missing result in {sheet["name"]} {col}{row}')
            parts.append(f'<c r="{col}{row}" s="{style}" t="{kind}">{body}</c>')
        parts.append('</row>')
    parts.append('</sheetData>')
    if merges:
        parts.extend([f'<mergeCells count="{len(merges)}">',*merges,'</mergeCells>'])
    return ''.join(parts)+'</worksheet>'


def build_workbook(snapshot, target, model):
    grid = snapshot.with_name('grid.json')
    subprocess.run([shutil.which('node') or 'node',str(Path(__file__).with_name('calculate.mjs')),
                    str(snapshot),str(grid)],check=True,timeout=90)
    sheets = json.loads(grid.read_text(encoding='utf8'))
    if len(sheets)!=11:
        raise ValueError('Expected 11 tabs')
    keys = list(dict.fromkeys([(None,None)]+[(c.get('style'),c.get('format')) for s in sheets.values() for c in s['cells'].values()]))
    links = []
    tabs = ''
    types = '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        def write(name, xml):
            ET.fromstring(xml)
            z.writestr(name,XML+xml)
        for i,(name,s) in enumerate(sheets.items(),1):
            path = f'worksheets/sheet{i}.xml'
            tabs += f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>'
            links.append(('worksheet',path))
            write('xl/'+path,sheet_xml(s,keys))
        links.append(('styles','styles.xml'))
        for kind,path in links+[('sheet.main','workbook.xml')]:
            types += f'<Override PartName="/xl/{path}" ContentType="{MIME}{kind}+xml"/>'
        write('xl/styles.xml',stylesheet(keys))
        write('xl/workbook.xml',f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>{tabs}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
        write('xl/_rels/workbook.xml.rels',relationships(links))
        write('_rels/.rels',relationships([('officeDocument','xl/workbook.xml')]))
        write('[Content_Types].xml',types+'</Types>')
    with zipfile.ZipFile(target) as z:
        if z.testzip():
            raise RuntimeError('Corrupted workbook')

