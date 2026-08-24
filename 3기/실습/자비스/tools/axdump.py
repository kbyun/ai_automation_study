"""카카오톡 접근성(AX) 트리 덤프 — 읽기 전용."""
import sys
import ApplicationServices as A
from AppKit import NSRunningApplication, NSWorkspace
import Quartz

BUNDLE = "com.kakao.KakaoTalkMac"

def attr(el, name):
    err, val = A.AXUIElementCopyAttributeValue(el, name, None)
    return val if err == 0 else None

def children(el):
    return attr(el, A.kAXChildrenAttribute) or []

def frame(el):
    v = attr(el, "AXFrame")
    if v is None: return None
    ok, r = A.AXValueGetValue(v, A.kAXValueCGRectType, None)
    return (round(r.origin.x), round(r.origin.y), round(r.size.width), round(r.size.height)) if ok else None

def desc(el):
    role = attr(el, A.kAXRoleAttribute) or ""
    sub  = attr(el, A.kAXSubroleAttribute) or ""
    title= attr(el, A.kAXTitleAttribute) or ""
    d    = attr(el, A.kAXDescriptionAttribute) or ""
    val  = attr(el, A.kAXValueAttribute)
    val  = val if isinstance(val, str) else ("" if val is None else f"<{type(val).__name__}>")
    parts = [role]
    if sub: parts.append(f"sub={sub}")
    if title: parts.append(f"title={title!r}")
    if d: parts.append(f"desc={d!r}")
    if val: parts.append(f"val={val[:120]!r}")
    f = frame(el)
    if f: parts.append(f"@{f}")
    return " ".join(parts)

def walk(el, depth=0, maxdepth=40, seen=None, out=None):
    if seen is None: seen = set()
    if out is None: out = []
    h = A.CFHash(el)
    if h in seen or depth > maxdepth: return out
    seen.add(h)
    out.append("  " * depth + desc(el))
    for c in children(el):
        walk(c, depth + 1, maxdepth, seen, out)
    return out

def main():
    apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)
    if not apps:
        print("카카오톡이 실행 중이 아닙니다."); return 1
    pid = apps[0].processIdentifier()
    app = A.AXUIElementCreateApplication(pid)
    wins = attr(app, A.kAXWindowsAttribute) or []
    print(f"# pid={pid} 창 개수={len(wins)}")
    which = int(sys.argv[1]) if len(sys.argv) > 1 else None
    md = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    for i, w in enumerate(wins):
        t = attr(w, A.kAXTitleAttribute) or ""
        print(f"\n=== [{i}] title={t!r} {desc(w)}")
        if which is None or which == i:
            for line in walk(w, 1, md):
                print(line)
    return 0

sys.exit(main())
