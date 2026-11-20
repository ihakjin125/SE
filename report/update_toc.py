import subprocess, time, uno, sys, os
from com.sun.star.beans import PropertyValue
def pv(n, v):
    p = PropertyValue(); p.Name = n; p.Value = v; return p
proc = subprocess.Popen(["soffice", "--headless", "--invisible", "--nologo", "--norestore",
    '--accept=socket,host=localhost,port=2002;urp;'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ctx = None
for _ in range(60):
    try:
        local = uno.getComponentContext()
        res = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        ctx = res.resolve("uno:socket,host=localhost,port=2002;urp;StarOffice.ComponentContext"); break
    except Exception:
        time.sleep(0.5)
desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
src = uno.systemPathToFileUrl(os.path.abspath(sys.argv[1]))
doc = desk.loadComponentFromURL(src, "_blank", 0, (pv("Hidden", True),))
from com.sun.star.style import LineSpacing
ps = doc.getStyleFamilies().getByName("ParagraphStyles")
for nm in ("Contents 1", "Contents 2"):          # 목차 줄 간격을 좁혀 표지 쪽에 '문서 구성'까지 들어가게 함
    if ps.hasByName(nm):
        st = ps.getByName(nm); st.ParaTopMargin = 0; st.ParaBottomMargin = 35
        ls = LineSpacing(); ls.Mode = 0; ls.Height = 100; st.ParaLineSpacing = ls
        st.CharHeight = 9.5; st.CharHeightAsian = 9.5
idx = doc.getDocumentIndexes()
for i in range(idx.getCount()):
    idx.getByIndex(i).update()
doc.refresh()
idx = doc.getDocumentIndexes()
for i in range(idx.getCount()):   # 목차 자체가 쪽을 차지하므로 한 번 더 갱신
    idx.getByIndex(i).update()
doc.storeToURL(uno.systemPathToFileUrl(os.path.abspath(sys.argv[2])), (pv("FilterName", "MS Word 2007 XML"),))
doc.storeToURL(uno.systemPathToFileUrl(os.path.abspath(sys.argv[3])), (pv("FilterName", "writer_pdf_Export"),))
print("indexes", idx.getCount())
doc.close(True)
try: desk.terminate()
except Exception: pass
proc.wait(10)
