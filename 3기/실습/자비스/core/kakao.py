"""
카카오톡 데스크탑(macOS) 접근성 제어 — 실측 검증된 참조 구현.

검증 환경: macOS 26.5.2 / KakaoTalk 26.6.1 / Apple M1 Pro / 2026-08-24
문서: ../자비스_음성비서_macOS_자율완주_프롬프트.md 3장
"""
import time
from typing import Optional

import ApplicationServices as A
import Quartz
from AppKit import (NSRunningApplication, NSPasteboard, NSPasteboardTypeString,
                    NSWorkspace)

BUNDLE_ID = "com.kakao.KakaoTalkMac"


# ─────────────────────────── 접근성 기본 도우미 ───────────────────────────

def _attr(el, name):
    err, val = A.AXUIElementCopyAttributeValue(el, name, None)
    return val if err == 0 else None


def _children(el):
    return _attr(el, A.kAXChildrenAttribute) or []


def _role(el):
    return _attr(el, A.kAXRoleAttribute) or ""


def _rect(el):
    v = _attr(el, "AXFrame")
    if v is None:
        return None
    ok, r = A.AXValueGetValue(v, A.kAXValueCGRectType, None)
    return r if ok else None


def is_trusted() -> bool:
    """손쉬운 사용 권한이 있는지. False면 카카오톡 조작이 전부 실패한다."""
    return bool(A.AXIsProcessTrusted())


def request_trust() -> bool:
    """
    손쉬운 사용 권한을 요청한다. 권한이 없으면 macOS 가 안내 창을 띄우고
    **이 프로그램을 시스템 설정 목록에 자동으로 넣어 준다**(꺼진 상태로).
    사용자는 목록에서 스위치만 켜면 된다.

    ★자동 실행(launchd)으로 띄우면 권한 주체가 터미널이 아니라 파이썬 자체가 된다.★
      그래서 터미널에 권한을 줬어도 자동 실행 때는 다시 받아야 한다.
      이 함수를 호출해 두지 않으면 사용자는 목록에서 파이썬을 손수 찾아야 하는데,
      숨은 폴더에 있어서 사실상 찾지 못한다.
    """
    try:
        return bool(A.AXIsProcessTrustedWithOptions({A.kAXTrustedCheckOptionPrompt: True}))
    except Exception:
        return is_trusted()


def 실행중인_실행파일() -> str:
    """시스템 설정 목록에서 찾아야 할 실제 실행 파일 경로(안내용)."""
    import os
    import sys
    return os.path.realpath(sys.executable)


def blocking_dialog() -> Optional[str]:
    """
    화면을 가로막고 있는 시스템 권한 창이 있으면 그 문구를 돌려준다.

    ★실측 함정★ 권한 요청 창(UserNotificationCenter)이 떠 있으면 다른 앱을 앞으로
      가져올 수 없어 좌표 클릭이 통째로 실패한다. 오류도 안 난다. 그냥 아무 일도
      안 일어난다. 카카오톡을 조작하기 전에 반드시 이걸 먼저 확인하라.
    """
    front = NSWorkspace.sharedWorkspace().frontmostApplication()
    if front is None or front.bundleIdentifier() != "com.apple.UserNotificationCenter":
        return None
    app = A.AXUIElementCreateApplication(front.processIdentifier())
    말 = []
    def walk(el, d=0):
        if d > 5:
            return
        if _role(el) == "AXStaticText":
            v = _attr(el, A.kAXValueAttribute)
            if isinstance(v, str) and v.strip():
                말.append(v)
        for c in _children(el):
            walk(c, d + 1)
    for w in (_attr(app, A.kAXWindowsAttribute) or []):
        walk(w)
    return " / ".join(말) if 말 else "시스템 권한 확인 창"


def _app():
    apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE_ID)
    return apps[0] if apps else None


def is_running() -> bool:
    return _app() is not None


def _windows():
    ns = _app()
    if ns is None:
        return []
    return _attr(A.AXUIElementCreateApplication(ns.processIdentifier()),
                 A.kAXWindowsAttribute) or []


def _main_window():
    for w in _windows():
        if (_attr(w, A.kAXTitleAttribute) or "") == "KakaoTalk":
            return w
    return None


def _texts(el, depth=0, acc=None, limit=6, roles=("AXStaticText",)):
    """요소 아래의 텍스트를 모은다. roles 에 AXTextArea 를 넣으면 메시지 본문도 잡힌다."""
    if acc is None:
        acc = []
    if depth > 10 or len(acc) >= limit:
        return acc
    if _role(el) in roles:
        v = _attr(el, A.kAXValueAttribute)
        if isinstance(v, str) and v.strip():
            acc.append(v)
    for c in _children(el):
        _texts(c, depth + 1, acc, limit, roles)
    return acc


# ─────────────────────────── 채팅 목록 ───────────────────────────

def _chat_table():
    """메인 창의 채팅 목록 테이블과 스크롤 영역·스크롤바를 함께 돌려준다."""
    win = _main_window()
    if win is None:
        return None, None, None
    for c in _children(win):
        if _role(c) != "AXScrollArea":
            continue
        table = bar = None
        for cc in _children(c):
            if _role(cc) == "AXTable":
                table = cc
            elif _role(cc) == "AXScrollBar":
                bar = cc
        if table is not None:
            return table, c, bar
    return None, None, None


def list_rooms(limit: int = 15) -> list[dict]:
    """
    채팅 목록 상위 limit개를 읽는다.

    ★목록은 최신순이라 안 읽은 방은 거의 항상 위쪽에 있다.
      499개 전체를 순회하면 2분 넘게 걸린다. 상위 몇 개만 본다.

    돌려주는 값: [{"이름", "인원", "시각", "안읽은수", "행번호"}, ...]
    """
    table, _, _ = _chat_table()
    if table is None:
        return []
    rows = _attr(table, A.kAXRowsAttribute) or _children(table)
    out = []
    for i, r in enumerate(rows[:limit]):
        t = _texts(r, limit=4)
        if not t:
            continue
        name, rest = t[0], t[1:]
        인원 = 시각 = 안읽은수 = None
        # [이름, (인원), 시각, (안읽은수)] — 인원과 안읽은수는 숫자로만 이뤄진 값이다
        nums = [x for x in rest if x.isdigit()]
        times = [x for x in rest if not x.isdigit()]
        if times:
            시각 = times[0]
        if nums:
            # 시각보다 앞에 오는 숫자가 인원수, 뒤에 오는 숫자가 안 읽은 개수다
            idx_time = rest.index(times[0]) if times else len(rest)
            앞 = [x for x in rest[:idx_time] if x.isdigit()]
            뒤 = [x for x in rest[idx_time:] if x.isdigit()]
            인원 = 앞[0] if 앞 else None
            안읽은수 = 뒤[0] if 뒤 else None
        out.append({"이름": name, "인원": 인원, "시각": 시각,
                    "안읽은수": 안읽은수, "행번호": i})
    return out


def unread_rooms(limit: int = 15) -> list[dict]:
    """안 읽은 메시지가 있는 방만 추린다."""
    return [r for r in list_rooms(limit) if r["안읽은수"]]


# ─────────────────────────── 방 열기 ───────────────────────────

def _double_click(pt):
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(
        src, Quartz.kCGEventMouseMoved, pt, Quartz.kCGMouseButtonLeft))
    time.sleep(0.06)
    for click_state in (1, 2):
        for ev_type in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
            e = Quartz.CGEventCreateMouseEvent(src, ev_type, pt, Quartz.kCGMouseButtonLeft)
            Quartz.CGEventSetIntegerValueField(e, Quartz.kCGMouseEventClickState, click_state)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)
            time.sleep(0.05)


def open_room(name: str, search_limit: int = 60) -> bool:
    """
    이름으로 채팅방을 연다. 이미 열려 있으면 그대로 True.

    ★방을 여는 순간 읽음 처리된다.★ 사용자가 요청한 방만 열어라.
    ★방 줄의 좌표는 화면 좌표가 아니다.★ 스크롤바 값을 맞춰야 화면 안으로 들어온다.
    """
    for w in _windows():
        if (_attr(w, A.kAXTitleAttribute) or "") == name:
            return True

    table, scroll_area, bar = _chat_table()
    if table is None:
        return False
    rows = _attr(table, A.kAXRowsAttribute) or _children(table)

    target = None
    for r in rows[:search_limit]:
        t = _texts(r, limit=1)
        if t and t[0] == name:
            target = r
            break
    if target is None:
        return False

    # 스크롤바 값을 계산해 해당 줄을 화면 안으로 끌어온다
    tf, sf = _rect(table), _rect(scroll_area)
    if bar is not None and tf and sf and tf.size.height > sf.size.height:
        val = (_rect(target).origin.y - sf.origin.y) / (tf.size.height - sf.size.height)
        A.AXUIElementSetAttributeValue(bar, A.kAXValueAttribute,
                                       float(max(0.0, min(1.0, val))))
        time.sleep(0.7)

    r = _rect(target)
    if r is None:
        return False

    origin = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))  # 마우스 원위치 기억
    ns = _app()

    # ★카카오톡이 실제로 맨 앞에 오지 않으면 클릭이 엉뚱한 앱으로 간다.★
    #  activateWithOptions_ 는 True 를 돌려주면서도 활성화에 실패할 수 있으므로
    #  isActive() 로 확인하고, 안 되면 창을 직접 앞으로(AXRaise) 끌어올린다.
    for _ in range(3):
        ns.activateWithOptions_(1 << 1)
        time.sleep(0.5)
        if ns.isActive():
            break
        win = _main_window()
        if win is not None:
            A.AXUIElementPerformAction(win, "AXRaise")
            A.AXUIElementSetAttributeValue(win, "AXMain", True)
    if not ns.isActive():
        return False        # 가려진 채로 클릭하면 다른 앱이 눌린다. 차라리 실패로 알린다
    _double_click(Quartz.CGPointMake(r.origin.x + r.size.width / 2,
                                     r.origin.y + r.size.height / 2))
    time.sleep(2.0)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(
        None, Quartz.kCGEventMouseMoved, origin, Quartz.kCGMouseButtonLeft))  # 마우스 복귀

    return any((_attr(w, A.kAXTitleAttribute) or "") == name for w in _windows())


def close_room(name: str) -> bool:
    for w in _windows():
        if (_attr(w, A.kAXTitleAttribute) or "") != name:
            continue
        for c in _children(w):
            if (_attr(c, A.kAXSubroleAttribute) or "") == "AXCloseButton":
                A.AXUIElementPerformAction(c, "AXPress")
                time.sleep(0.6)
                return True
    return False


# ─────────────────────────── 방 안 읽기·쓰기 ───────────────────────────

def _room_parts(name: str):
    """채팅방 창에서 (메시지테이블, 입력창, 전송버튼)을 찾는다."""
    win = None
    for w in _windows():
        if (_attr(w, A.kAXTitleAttribute) or "") == name:
            win = w
            break
    if win is None:
        return None, None, None

    areas = [c for c in _children(win) if _role(c) == "AXScrollArea"]
    if not areas:
        return None, None, None
    # ★큰 쪽이 메시지 영역, 작은 쪽이 입력창이다 (높이로 구분)
    msg_area = max(areas, key=lambda x: _rect(x).size.height)
    inp_area = min(areas, key=lambda x: _rect(x).size.height)

    table = next((c for c in _children(msg_area) if _role(c) == "AXTable"), None)
    textarea = next((c for c in _children(inp_area) if _role(c) == "AXTextArea"), None)
    send = next((c for c in _children(win)
                 if _role(c) == "AXButton" and (_attr(c, A.kAXTitleAttribute) or "") == "Send"), None)
    return table, textarea, send


def read_messages(name: str, count: int = 5) -> list[dict]:
    """
    방의 최근 메시지를 읽는다.

    ★메시지 본문은 AXStaticText 가 아니라 AXTextArea 의 AXValue 에 있다.★
      AXStaticText 만 모으면 시각만 나오고 내용은 하나도 안 나온다.
    """
    table, _, _ = _room_parts(name)
    if table is None:
        return []
    rows = _attr(table, A.kAXRowsAttribute) or _children(table)
    out = []
    for r in rows[-count * 3:]:          # 시각 줄·구분선이 섞여 있어 넉넉히 훑는다
        본문, 시각, 날짜 = [], None, None
        def walk(el, d=0):
            nonlocal 시각, 날짜
            if d > 8:
                return
            role = _role(el)
            v = _attr(el, A.kAXValueAttribute)
            if role == "AXTextArea" and isinstance(v, str) and v.strip():
                본문.append(v)
            elif role == "AXStaticText" and isinstance(v, str) and v.strip():
                시각 = 시각 or v
                날짜 = 날짜 or _attr(el, "AXHelp")
            for c in _children(el):
                walk(c, d + 1)
        walk(r)
        if 본문:
            out.append({"본문": " ".join(본문), "시각": 시각, "날짜": 날짜})
    return out[-count:]


def send_message(name: str, text: str) -> bool:
    """
    방에 메시지를 보낸다.

    ★AXPress 가 오류(-25200)를 돌려줘도 전송은 성공한다.★
      반환값으로 판단해 다시 누르면 같은 메시지가 두 번 나간다.
      성공 판정은 ① 메시지 줄 수 증가 ② 입력창 비워짐 으로 한다.
    """
    table, textarea, send = _room_parts(name)
    if textarea is None or send is None or table is None:
        return False

    before = len(_attr(table, A.kAXRowsAttribute) or _children(table))

    # A안: 입력창 값에 직접 넣는다 (한글 입력기를 거치지 않는다)
    A.AXUIElementSetAttributeValue(textarea, A.kAXValueAttribute, text)
    time.sleep(0.4)

    if (_attr(textarea, A.kAXValueAttribute) or "") != text:
        # B안: 클립보드 + Cmd+V. 쓰고 나서 클립보드를 되돌린다
        ns = _app()
        ns.activateWithOptions_(1 << 1)
        time.sleep(0.4)
        A.AXUIElementSetAttributeValue(textarea, A.kAXFocusedAttribute, True)
        time.sleep(0.3)
        pb = NSPasteboard.generalPasteboard()
        saved = pb.stringForType_(NSPasteboardTypeString)
        pb.clearContents()
        pb.setString_forType_(text, NSPasteboardTypeString)
        for down in (True, False):
            e = Quartz.CGEventCreateKeyboardEvent(None, 9, down)   # 9 = V
            Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)
            time.sleep(0.04)
        time.sleep(0.8)
        if saved:
            pb.clearContents()
            pb.setString_forType_(saved, NSPasteboardTypeString)

    if (_attr(textarea, A.kAXValueAttribute) or "").strip() == "":
        return False                                   # 입력 자체가 실패

    A.AXUIElementPerformAction(send, "AXPress")        # 반환값은 믿지 않는다
    time.sleep(1.5)

    after = len(_attr(table, A.kAXRowsAttribute) or _children(table))
    emptied = (_attr(textarea, A.kAXValueAttribute) or "") == ""
    return after > before and emptied
