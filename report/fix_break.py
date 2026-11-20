# LibreOffice가 목차 뒤 첫 제목에 넣는 명시적 쪽 나눔 제거 (스타일의 '앞에서 쪽 나눔'과 겹쳐 Word에서 빈 쪽 발생)
import sys, zipfile, re, shutil
src, dst = sys.argv[1], sys.argv[2]
zin = zipfile.ZipFile(src); zout = zipfile.ZipFile(dst + ".tmp", "w", zipfile.ZIP_DEFLATED)
for it in zin.infolist():
    data = zin.read(it.filename)
    if it.filename == "word/document.xml":
        s = data.decode("utf-8")
        s, n = re.subn(r'(<w:pStyle w:val="Heading1"/>(?:(?!</w:pPr>).)*</w:pPr>)<w:r><w:br w:type="page"/></w:r>', r"\1", s)
        print("removed", n); data = s.encode("utf-8")
    if not it.filename.endswith("/"): zout.writestr(it, data)
zout.close(); shutil.move(dst + ".tmp", dst)
