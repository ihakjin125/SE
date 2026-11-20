import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
fp = [f for f in fm.findSystemFonts() if "NotoSansCJK-Regular" in f or "NotoSansCJKkr-Regular" in f]
plt.rcParams["font.family"] = fm.FontProperties(fname=fp[0]).get_name() if fp else "Noto Sans CJK KR"
L = ["타이머", "C-01\n자원 수집기", "C-02\n대상 레지스트리", "C-05\n정책 엔진", "C-07\n재사용 예측기", "C-06\n조치 실행기", "C-04/C-03\n브리지·Edge", "C-08\n이력 저장소"]
msgs = [(0,1,"collect()"),(1,2,"update(snapshot, tabs)"),(3,3,"update_state(): ELEVATED"),(3,4,"predict(targets)"),(4,3,"p (재사용 확률)",True),
        (3,3,"select_candidates()"),(3,5,"execute(Decision)"),(5,2,"resolve(key) 재검사"),(5,6,"send(discard)"),(6,5,"{ok: true}",True),
        (5,7,"record_action(result)"),(6,7,"탭 활성화 → 복귀 지연 기록")]
W, H = 13, 7.2
fig, ax = plt.subplots(figsize=(W, H)); ax.set_xlim(-0.6, len(L)-0.4); ax.set_ylim(len(msgs)+0.8, -1.3); ax.axis("off")
for i, n in enumerate(L):
    ax.add_patch(plt.Rectangle((i-0.42, -1.2), 0.84, 0.75, fc="#eef2ff", ec="#4f46e5", lw=1.2))
    ax.text(i, -0.82, n, ha="center", va="center", fontsize=9.5)
    ax.plot([i, i], [-0.45, len(msgs)+0.6], color="#94a3b8", lw=1, ls="--")
for k, m in enumerate(msgs, start=0):
    a, b, t = m[0], m[1], m[2]; ret = len(m) > 3; y = k + 0.4
    if a == b:
        ax.annotate("", xy=(a+0.03, y+0.32), xytext=(a+0.03, y), arrowprops=dict(arrowstyle="->", color="#334155", connectionstyle="arc3,rad=-1.2"))
        ax.text(a+0.18, y+0.12, f"{k+1}. {t}", fontsize=8.8, va="center")
    else:
        ax.annotate("", xy=(b, y), xytext=(a, y), arrowprops=dict(arrowstyle="->", color="#7c3aed" if ret else "#334155", ls="--" if ret else "-", lw=1.2))
        ax.text((a+b)/2, y-0.15, f"{k+1}. {t}", ha="center", fontsize=8.8, color="#7c3aed" if ret else "#111827")
plt.tight_layout(); plt.savefig("seq.png", dpi=200, facecolor="white")
