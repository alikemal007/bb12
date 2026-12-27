# -*- coding: utf-8 -*-
"""Ek kurulum gerektirmeyen basit .xlsx okuma ve yazma."""
import io
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _harf(n):
    s = ""
    while n:
        n, k = divmod(n - 1, 26)
        s = chr(65 + k) + s
    return s


def yaz(satirlar):
    out = []
    for i, sat in enumerate(satirlar, 1):
        h = []
        for j, v in enumerate(sat, 1):
            if v is None or v == "":
                continue
            yer = _harf(j) + str(i)
            if isinstance(v, (int, float)):
                h.append('<c r="%s"><v>%s</v></c>' % (yer, v))
            else:
                t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v))
                h.append('<c r="%s" t="inlineStr"%s><is><t xml:space="preserve">%s</t></is></c>' % (yer, ' s="1"' if i == 1 else "", escape(t)))
        out.append('<row r="%d">%s</row>' % (i, "".join(h)))
    ana = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    bas = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pk = "http://schemas.openxmlformats.org/package/2006/"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", bas + '<Types xmlns="%scontent-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="%ssheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="%sworksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="%sstyles+xml"/></Types>' % (pk, ct, ct, ct))
        z.writestr("_rels/.rels", bas + '<Relationships xmlns="%srelationships"><Relationship Id="rId1" Type="%s/officeDocument" Target="xl/workbook.xml"/></Relationships>' % (pk, rel))
        z.writestr("xl/workbook.xml", bas + '<workbook %s xmlns:r="%s"><sheets><sheet name="Liste" sheetId="1" r:id="rId1"/></sheets></workbook>' % (ana, rel))
        z.writestr("xl/_rels/workbook.xml.rels", bas + '<Relationships xmlns="%srelationships"><Relationship Id="rId1" Type="%s/worksheet" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Type="%s/styles" Target="styles.xml"/></Relationships>' % (pk, rel, rel))
        z.writestr("xl/styles.xml", bas + '<styleSheet %s><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
                   '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf/><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>' % ana)
        z.writestr("xl/worksheets/sheet1.xml", bas + '<worksheet %s><cols><col min="1" max="40" width="18" customWidth="1"/></cols><sheetData>%s</sheetData></worksheet>' % (ana, "".join(out)))
    return b.getvalue()


def oku(veri):
    """İlk sayfayı satır listesi olarak döndürür. Hatalı dosyada ValueError verir."""
    try:
        z = zipfile.ZipFile(io.BytesIO(veri))
    except zipfile.BadZipFile:
        raise ValueError("Dosya .xlsx biçiminde değil. Excel'de Farklı Kaydet > .xlsx seçin.")
    if sum(i.file_size for i in z.infolist()) > 60000000:
        raise ValueError("Dosya çok büyük.")

    def xml(ad):
        ham = z.read(ad)
        if b"<!DOCTYPE" in ham or b"<!ENTITY" in ham:
            raise ValueError("Dosya güvenli değil.")
        return ET.fromstring(ham)
    try:
        ortak = []
        if "xl/sharedStrings.xml" in z.namelist():
            ortak = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in xml("xl/sharedStrings.xml").findall(NS + "si")]
        rid = xml("xl/workbook.xml").find(NS + "sheets")[0].get(R + "id")
        hedef = [r.get("Target") for r in xml("xl/_rels/workbook.xml.rels") if r.get("Id") == rid][0]
        hedef = hedef.lstrip("/") if hedef.startswith("/") else "xl/" + hedef
        sonuc = []
        for row in xml(hedef).iter(NS + "row"):
            sat = {}
            for sira, c in enumerate(row.findall(NS + "c")):
                m = re.match(r"[A-Z]+", c.get("r") or "")
                k = sira
                if m:
                    k = 0
                    for h in m.group():
                        k = k * 26 + ord(h) - 64
                    k -= 1
                if k > 200:
                    continue
                v, t = c.find(NS + "v"), c.get("t")
                if t == "inlineStr":
                    s = "".join(x.text or "" for x in c.iter(NS + "t"))
                elif v is None or v.text is None:
                    s = ""
                elif t == "s":
                    s = ortak[int(v.text)]
                else:
                    s = v.text
                    if t in (None, "n"):
                        s = re.sub(r"\.0+$", "", s)
                sat[k] = s.strip()
            sonuc.append([sat.get(i, "") for i in range(max(sat) + 1)] if sat else [])
        return sonuc
    except (KeyError, IndexError, TypeError, ET.ParseError):
        raise ValueError("Excel dosyası okunamadı.")


def tarih(s):
    """'5.9.2026', '2026-09-05' veya Excel gün sayısını YYYY-AA-GG yapar."""
    s = (s or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", s)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return date.fromisoformat(s[:10]).isoformat()
    if re.match(r"^\d{5}(\.\d+)?$", s):
        return (date(1899, 12, 30) + timedelta(days=int(float(s)))).isoformat()
    raise ValueError("tarih anlaşılamadı: " + s)
