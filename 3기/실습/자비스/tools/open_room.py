"""지정한 이름의 채팅방을 열고 그 창의 AX 구조를 덤프 — 안전장치 포함."""
import sys, time
import ApplicationServices as A
import Quartz
from AppKit import NSRunningApplication

TARGET = sys.argv[1]
BUNDLE = "com.kakao.KakaoTalkMac"

def attr(el,n):
    e,v=A.AXUIElementCopyAttributeValue(el,n,None); return v if e==0 else None
def ch(el): return attr(el,A.kAXChildrenAttribute) or []
def role(el): return attr(el,A.kAXRoleAttribute) or ""
def frame(el):
    v=attr(el,"AXFrame")
    if v is None: return None
    ok,r=A.AXValueGetValue(v,A.kAXValueCGRectType,None)
    return r if ok else None
def texts(el,depth=0,acc=None,limit=4):
    if acc is None: acc=[]
    if depth>8 or len(acc)>=limit: return acc
    if role(el)=="AXStaticText":
        v=attr(el,A.kAXValueAttribute)
        if isinstance(v,str) and v.strip(): acc.append(v)
    for c in ch(el): texts(c,depth+1,acc,limit)
    return acc

def double_click(pt):
    src=Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    def ev(t,cs):
        e=Quartz.CGEventCreateMouseEvent(src,t,pt,Quartz.kCGMouseButtonLeft)
        Quartz.CGEventSetIntegerValueField(e,Quartz.kCGMouseEventClickState,cs)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap,e)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap,
        Quartz.CGEventCreateMouseEvent(src,Quartz.kCGEventMouseMoved,pt,Quartz.kCGMouseButtonLeft))
    time.sleep(0.05)
    ev(Quartz.kCGEventLeftMouseDown,1); time.sleep(0.05)
    ev(Quartz.kCGEventLeftMouseUp,1);   time.sleep(0.05)
    ev(Quartz.kCGEventLeftMouseDown,2); time.sleep(0.05)
    ev(Quartz.kCGEventLeftMouseUp,2)

app_ns=NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)[0]
pid=app_ns.processIdentifier()
app=A.AXUIElementCreateApplication(pid)
wins=attr(app,A.kAXWindowsAttribute) or []
main=wins[0]

# 이미 열려 있으면 다시 열지 않는다
for w in wins:
    if (attr(w,A.kAXTitleAttribute) or "")==TARGET:
        print(f"이미 열려 있음: {TARGET}"); sys.exit(0)

table=None
for c in ch(main):
    if role(c)=="AXScrollArea":
        for cc in ch(c):
            if role(cc)=="AXTable": table=cc;break
    if table:break
rows=attr(table,A.kAXRowsAttribute) or ch(table)

target_row=None
for i,r in enumerate(rows[:80]):
    t=texts(r)
    if t and t[0]==TARGET:
        target_row=r; print(f"행 {i} 발견: {t}"); break
if target_row is None:
    print(f"'{TARGET}' 행을 상위 80개에서 못 찾음"); sys.exit(1)

# 마우스 원위치 저장
orig=Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
app_ns.activateWithOptions_(1<<1)
time.sleep(0.5)
# 행이 화면 밖이면 스크롤해서 보이게 한다
A.AXUIElementPerformAction(target_row,"AXScrollToVisible")
time.sleep(0.6)
f=frame(target_row)
if f is None: print("행 좌표 없음"); sys.exit(1)
pt=Quartz.CGPointMake(f.origin.x+f.size.width/2, f.origin.y+f.size.height/2)
print(f"더블클릭 좌표: {pt.x:.0f},{pt.y:.0f}")
double_click(pt)
time.sleep(1.8)
Quartz.CGEventPost(Quartz.kCGHIDEventTap,
    Quartz.CGEventCreateMouseEvent(None,Quartz.kCGEventMouseMoved,orig,Quartz.kCGMouseButtonLeft))

wins=attr(app,A.kAXWindowsAttribute) or []
print(f"창 개수={len(wins)}: {[attr(w,A.kAXTitleAttribute) for w in wins]}")
