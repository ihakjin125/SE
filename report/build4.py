from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import copy

KO = "맑은 고딕"
d = Document("body.docx")

def set_font(style, size=None, bold=None, color=None, name=KO, mono=False):
    f = style.font
    f.name = "Consolas" if mono else name
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts"); rpr.append(rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(a), "Consolas" if mono else name)
    rfonts.set(qn("w:eastAsia"), KO)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(a), None)
    if size: f.size = Pt(size)
    if bold is not None: f.bold = bold
    if color is not None: f.color.rgb = RGBColor.from_string(color)

st = d.styles
ST = {s.name: s for s in d.styles}
for name in ("Normal", "Body Text", "First Paragraph", "Compact"):
    if name in ST:
        set_font(ST[name], 9.5)
        pf = ST[name].paragraph_format
        pf.space_after = Pt(3); pf.line_spacing = 1.15
heads = {"Heading 1": 17, "Heading 2": 13, "Heading 3": 11.5, "Heading 4": 10.5, "Heading 5": 10}
for n, sz in heads.items():
    if n in ST:
        set_font(ST[n], sz, True, "1F2937"); ST[n].font.italic = False
        pf = ST[n].paragraph_format
        pf.space_before = Pt(11 if n != "Heading 1" else 0); pf.space_after = Pt(5); pf.keep_with_next = True
ST["Heading 1"].paragraph_format.page_break_before = True
for n in ("Source Code", "Verbatim Char"):
    if n in ST:
        set_font(ST[n], 7.5, mono=True)
        if hasattr(ST[n], "paragraph_format"):
            ST[n].paragraph_format.line_spacing = 1.0
            ST[n].paragraph_format.space_after = Pt(0)
if "Image Caption" in ST:
    set_font(ST["Image Caption"], 9, False, "4B5563")
    ST["Image Caption"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

# 표: 테두리·머리글 음영·글자 크기
def borders(tbl):
    tblPr = tbl._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}"); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), "9CA3AF"); b.append(e)
    tblPr.append(b)
for tbl in d.tables:
    borders(tbl)
    tblPr = tbl._tbl.tblPr                      # 표 너비를 본문 폭에 맞춤
    for old in tblPr.findall(qn("w:tblW")): tblPr.remove(old)
    w = OxmlElement("w:tblW"); w.set(qn("w:w"), "9638"); w.set(qn("w:type"), "dxa"); tblPr.append(w)
    # 열 너비를 내용 길이에 비례해 배분 (같은 너비로 나뉘어 행이 길어지는 것 방지)
    import math
    rows = tbl.rows; ncol = len(tbl.columns)
    lens = [0.0] * ncol
    for r in rows:
        for ci, c in enumerate(r.cells[:ncol]):
            t = c.text.strip()
            ln = sum(2 if ord(ch) > 0x2E80 else 1 for ch in t)      # 한글은 영문 2자 폭
            lens[ci] = max(lens[ci], min(ln, 70)) * 0.4 + lens[ci] * 0.6 if lens[ci] else min(ln, 70)
    total_w = 9638
    weights = [max(math.sqrt(max(l, 4)), 2.2) for l in lens]
    widths = [int(total_w * w / sum(weights)) for w in weights]
    for old in tblPr.findall(qn("w:tblLayout")): tblPr.remove(old)
    lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed"); tblPr.append(lay)
    grid = tbl._tbl.find(qn("w:tblGrid"))
    if grid is not None:
        for gc, wv in zip(grid.findall(qn("w:gridCol")), widths): gc.set(qn("w:w"), str(wv))
    for r in rows:
        for c, wv in zip(r.cells[:ncol], widths):
            tcPr = c._tc.get_or_add_tcPr()
            for w_ in tcPr.findall(qn("w:tcW")): tcPr.remove(w_)
            e = OxmlElement("w:tcW"); e.set(qn("w:w"), str(wv)); e.set(qn("w:type"), "dxa"); tcPr.insert(0, e)
    mar = OxmlElement("w:tblCellMar")                 # 셀 안쪽 여백 축소
    for side, v in (("top", 15), ("bottom", 15), ("left", 70), ("right", 70)):
        e = OxmlElement(f"w:{side}"); e.set(qn("w:w"), str(v)); e.set(qn("w:type"), "dxa"); mar.append(e)
    tblPr.append(mar)
    for i, row in enumerate(tbl.rows):
        for cell in row.cells:
            if i == 0:
                tcPr = cell._tc.get_or_add_tcPr(); sh = OxmlElement("w:shd")
                sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), "E5E7EB"); tcPr.append(sh)
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(0); p.paragraph_format.space_before = Pt(0); p.paragraph_format.line_spacing = 1.05
                for r in p.runs:
                    r.font.size = Pt(8)
                    if i == 0: r.font.bold = True
    # 머리글 행 반복
    trPr = tbl.rows[0]._tr.get_or_add_trPr(); h = OxmlElement("w:tblHeader"); h.set(qn("w:val"), "true"); trPr.append(h)

# 쪽 설정: A4, 여백, 쪽 번호(표지 제외)
sec = d.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.0); sec.top_margin = sec.bottom_margin = Cm(2.0)
fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
def field(par, instr):
    r = par.add_run(); f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin"); r._r.append(f1)
    r2 = par.add_run(); it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = instr; r2._r.append(it)
    r3 = par.add_run(); f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "separate"); r3._r.append(f2)
    r4 = par.add_run("1")
    r5 = par.add_run(); f3 = OxmlElement("w:fldChar"); f3.set(qn("w:fldCharType"), "end"); r5._r.append(f3)
    return r4
field(fp, "PAGE")
for r in fp.runs: r.font.size = Pt(9)


# ── 쪽 넘김 규칙: 표·그림이 애매하게 걸치지 않도록 ──
from docx.text.paragraph import Paragraph
def keep_next(p_el):
    pPr = p_el.get_or_add_pPr()
    if pPr.find(qn("w:keepNext")) is None:
        k = OxmlElement("w:keepNext"); pPr.insert(1 if pPr.find(qn("w:pStyle")) is not None else 0, k)
for tbl in d.tables:
    rows = tbl.rows; n = len(rows)
    whole = n <= 8                       # 짧은 표는 통째로 다음 쪽으로
    for ri, r in enumerate(rows):
        trPr = r._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))       # 행 하나가 두 쪽에 나뉘지 않게
        if ri == 0 and trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))       # 넘어가면 머리행 반복
        if (whole and ri < n - 1) or (not whole and ri < 3):   # 긴 표는 머리행+2행 이상 함께
            for c in r.cells:
                for p in c.paragraphs: keep_next(p._p)
    prev = tbl._tbl.getprevious()                         # 표 바로 앞 제목·안내 문장은 표와 함께
    if prev is not None and prev.tag == qn("w:p"):
        keep_next(prev)
# 그림은 캡션과 함께, 그림 앞 안내 문장도 그림과 함께
for p in d.paragraphs:
    if p._p.findall(".//" + qn("w:drawing")):
        keep_next(p._p)

# 짧은 절(제목 + 문단 몇 개, 표·그림 없음)은 쪽 사이에서 나뉘지 않게 통째로 묶음
body_el = d.element.body
els = list(body_el.iterchildren())
def is_heading(el):
    if el.tag != qn("w:p"): return False
    ps = el.find(qn("w:pPr") + "/" + qn("w:pStyle"))
    return ps is not None and ps.get(qn("w:val"), "").startswith("Heading")
i = 0
while i < len(els):
    if is_heading(els[i]):
        j = i + 1
        while j < len(els) and not is_heading(els[j]) and els[j].tag != qn("w:sectPr"): j += 1
        block = els[i:j]
        simple = all(e.tag == qn("w:p") and not e.findall(".//" + qn("w:drawing")) for e in block)
        if simple and 2 <= len(block) <= 9:
            for e in block[:-1]: keep_next(e)
        i = j
    else:
        i += 1

# 표 정렬: 표는 쪽 가운데, 셀은 세로 가운데, 머리행과 짧은 값 열(ID·번호 등)은 가로 가운데
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
for tbl in d.tables:
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    ncol = len(tbl.columns)
    short = []
    for ci in range(ncol):
        vals = [r.cells[ci].text.strip() for r in tbl.rows[1:] if ci < len(r.cells)]
        short.append(bool(vals) and max(len(v) for v in vals) <= 14)
    for ri, r in enumerate(tbl.rows):
        for ci, c in enumerate(r.cells[:ncol]):
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if ri == 0 or short[ci]:
                for p in c.paragraphs: p.alignment = WD_ALIGN_PARAGRAPH.CENTER

# 표지 + 목차를 본문 앞에 삽입
body = d.element.body
first = body[0]
def para(text="", size=10, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, before=0, after=0, color=None):
    p = d.add_paragraph(); p.alignment = align
    p.paragraph_format.space_before = Pt(before); p.paragraph_format.space_after = Pt(after)
    if text:
        r = p.add_run(text); r.font.size = Pt(size); r.font.bold = bold
        r.font.name = KO; r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), KO)
        if color: r.font.color.rgb = RGBColor.from_string(color)
    return p
cover = [
    para("과제 4: 구현 및 테스트", 22, True, before=6, after=4),
    para("작업 묶음 및 재사용 예측 기반 개인화 PC 자원 관리 제어기", 12, False, after=8, color="374151"),
    para("22212050 컴퓨터공학전공 이학진", 10, False, align=WD_ALIGN_PARAGRAPH.RIGHT, after=4),
    para("과제 1(프로젝트 관리)·과제 2(요구사항 작성)·과제 3(설계)를 1~3부로 포함", 9, False, align=WD_ALIGN_PARAGRAPH.RIGHT, after=18, color="6B7280"),
]
toc_title = para("목차", 14, True, align=WD_ALIGN_PARAGRAPH.LEFT, after=8)
toc = d.add_paragraph()
r = toc.add_run(); f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin"); f1.set(qn("w:dirty"), "true"); r._r.append(f1)
r = toc.add_run(); it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = 'TOC \\o "1-2" \\h \\z \\u'; r._r.append(it)
r = toc.add_run(); f = OxmlElement("w:fldChar"); f.set(qn("w:fldCharType"), "separate"); r._r.append(f)
toc.add_run("목차를 표시하려면 여기를 마우스 오른쪽 클릭 → 필드 업데이트")
r = toc.add_run(); f = OxmlElement("w:fldChar"); f.set(qn("w:fldCharType"), "end"); r._r.append(f)
for el in [c._p for c in cover] + [toc_title._p, toc._p]:
    first.addprevious(el)
d.save("assembled.docx")
print("ok", len(d.tables), "tables")
