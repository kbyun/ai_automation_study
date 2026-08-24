"""카카오톡 채팅 목록 상위 N개 행 읽기 — 읽기 전용."""
import sys, time
import ApplicationServices as A
from AppKit import NSRunningApplication

BUNDLE = "com.kakao.KakaoTalkMac"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8

def attr(el, name):
    err, val = A.AXUIElementCopyAttributeValue(el, name, None)
    return val if err == 0 else None

def children(el):
    return attr(el, A.kAXChildrenAttribute) or []

def texts(el, depth=0, acc=None):
    if acc is None: acc = []
    if depth > 8: return acc
    role = attr(el, A.kAXRoleAttribute) or ""
    if role == "AXStaticText":
        v = attr(el, A.kAXValueAttribute)
        if isinstance(v, str) and v.strip(): acc.append(v)
    for c in children(el):
        texts(c, depth + 1, acc)
    return acc

pid = NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)[0].processIdentifier()
app = A.AXUIElementCreateApplication(pid)
win = (attr(app, A.kAXWindowsAttribute) or [])[0]

# 스크롤영역 → 테이블 (전체 순회 대신 직속 자식만 훑는다)
table = None
for c in children(win):
    if (attr(c, A.kAXRoleAttribute) or "") == "AXScrollArea":
        for cc in children(c):
            if (attr(cc, A.kAXRoleAttribute) or "") == "AXTable":
                table = cc; break
    if table: break
if table is None:
    print("AXTable 못 찾음"); sys.exit(1)

t0 = time.time()
rows = attr(table, A.kAXRowsAttribute) or children(table)
print(f"총 행 수={len(rows)}  (조회 {time.time()-t0:.2f}s)")
for i, r in enumerate(rows[:N]):
    t1 = time.time()
    print(f"[{i}] {texts(r)}   ({time.time()-t1:.2f}s)")
