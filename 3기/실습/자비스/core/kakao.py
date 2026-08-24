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


def _정규화(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def 방_찾기(말한이름: str, limit: int = 40) -> str | None:
    """
    말한 이름과 가장 비슷한 채팅방 이름을 찾는다.

    ★음성으로는 "커머스" 인데 실제 방 이름은 "Commerce" 다.★ 이런 건 글자 비교로 못 잇는다.
      여기서는 글자가 겹치는 경우만 처리하고, 실패하면 호출한 쪽에서 AI 에게 목록을 주고 고르게 한다.
    """
    목표 = _정규화(말한이름)
    if not 목표:
        return None
    방들 = [r["이름"] for r in list_rooms(limit)]
    for 이름 in 방들:                       # 완전히 같은 것
        if _정규화(이름) == 목표:
            return 이름
    후보 = [이름 for 이름 in 방들 if 목표 in _정규화(이름) or _정규화(이름) in 목표]
    if len(후보) == 1:
        return 후보[0]
    for 이름 in 방들:                       # 한 조각이라도 겹치는 것
        조각들 = [_정규화(x) for x in 이름.split() if len(x) >= 2]
        if any(조각 and (조각 in 목표 or 목표 in 조각) for 조각 in 조각들):
            return 이름
    return 후보[0] if 후보 else None


def 방목록_이름만(limit: int = 30) -> list[str]:
    return [r["이름"] for r in list_rooms(limit)]


def unread_rooms(limit: int = 15) -> list[dict]:
    """안 읽은 메시지가 있는 방만 추린다."""
    return [r for r in list_rooms(limit) if r["안읽은수"]]


# ─────────────────────────── 방 열기 ───────────────────────────

# ★우리가 연 방만 기억한다.★ 사용자가 손수 열어 둔 창을 닫으면
#  쓰고 있던 메시지가 날아간다. 되돌릴 수 없다.
_우리가_연_방: set = set()


def 우리가_열었나(name: str) -> bool:
    return name in _우리가_연_방


def 우리가_연_방이면_닫기(name: str) -> bool:
    """
    우리가 연 방만 닫는다. 사용자가 열어 둔 창은 그대로 둔다.
    """
    if name not in _우리가_연_방:
        print(f"[close] {name!r} 은 사용자가 열어 둔 창이다. 닫지 않는다")
        return False
    ok = close_room(name)
    if ok:
        _우리가_연_방.discard(name)
    return ok


def _좌표의_행이름(pt) -> str | None:
    """
    화면 좌표에 실제로 놓여 있는 채팅방 줄의 이름을 읽는다.

    ★이 확인이 없으면 엉뚱한 사람의 방을 연다.★
      채팅 목록은 최신순이라 새 메시지가 도착하면 순서가 바뀐다.
      좌표를 계산한 뒤 클릭하기까지 사이에 목록이 밀리면 다른 방을 누르게 되고,
      그 방은 열리는 순간 읽음 처리된다. 되돌릴 수 없다.
    """
    ns = _app()
    if ns is None:
        return None
    app = A.AXUIElementCreateApplication(ns.processIdentifier())
    err, el = A.AXUIElementCopyElementAtPosition(app, pt.x, pt.y, None)
    if err != 0 or el is None:
        return None
    # 눌린 지점에서 위로 올라가며 AXRow 를 찾는다
    현재, 깊이 = el, 0
    while 현재 is not None and 깊이 < 8:
        if _role(현재) == "AXRow":
            이름 = _texts(현재, limit=1)
            return 이름[0] if 이름 else None
        현재 = _attr(현재, A.kAXParentAttribute)
        깊이 += 1
    return None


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


def open_room(name: str, search_limit: int = 60, 시도: int = 3) -> bool:
    """
    이름으로 채팅방을 연다. 이미 열려 있으면 그대로 True.

    ★방을 여는 순간 읽음 처리된다.★ 사용자가 요청한 방만 열어라.
    ★방 줄의 좌표는 화면 좌표가 아니다.★ 스크롤바 값을 맞춰야 화면 안으로 들어온다.
    ★목록은 최신순이라 새 메시지가 오면 순서가 밀린다.★ 그래서 누르기 직전에
      그 자리에 정말 그 방이 있는지 확인하고, 아니면 처음부터 다시 한다.
    """
    for w in _windows():
        if (_attr(w, A.kAXTitleAttribute) or "") == name:
            _우리가_연_방.discard(name)     # 사용자가 이미 열어 둔 창이다. 건드리지 않는다
            return True

    ns = _app()
    if ns is None:
        return False

    # ★카카오톡이 실제로 맨 앞에 와야 클릭이 먹는다.★
    #  activateWithOptions_ 는 True 를 돌려주면서도 활성화에 실패한다. isActive() 로 확인하라.
    for _ in range(3):
        ns.activateWithOptions_(1 << 1)
        time.sleep(0.5)
        if ns.isActive():
            break
    if not ns.isActive():
        print("[open_room] 카카오톡을 앞으로 가져오지 못했다. 클릭하지 않는다")
        return False

    # ★★앱이 맨 앞이어도 부족하다.★★ 먼저 열어 둔 채팅방 창이 목록 창을 덮고 있으면
    #  그 좌표를 채팅방 창이 가로채서, 목록을 누른다고 한 클릭이 엉뚱한 곳에 들어간다.
    #  그래서 목록 창(제목이 "KakaoTalk")을 반드시 맨 위로 올린다.
    본창 = _main_window()
    if 본창 is None:
        print("[open_room] 카카오톡 목록 창을 찾지 못했다")
        return False
    A.AXUIElementPerformAction(본창, "AXRaise")
    A.AXUIElementSetAttributeValue(본창, "AXMain", True)
    time.sleep(0.4)

    origin = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))   # 마우스 원위치 기억
    # ★열기 전 창 목록을 기억해 둔다.★ 더블클릭 두 번 중 한 번이 다른 줄에 들어가면
    #  목표 방과 함께 엉뚱한 방까지 열린다(실측). 뒤에서 비교해 새로 열린 것만 닫는다.
    이전창들 = {(_attr(w, A.kAXTitleAttribute) or "") for w in _windows()}

    for 회차 in range(1, 시도 + 1):
        table, scroll_area, bar = _chat_table()
        if table is None:
            return False
        rows = _attr(table, A.kAXRowsAttribute) or _children(table)

        target = None
        for r_ in rows[:search_limit]:
            t = _texts(r_, limit=1)
            if t and t[0] == name:
                target = r_
                break
        if target is None:
            print(f"[open_room] 상위 {search_limit}개에서 {name!r} 을 찾지 못했다")
            return False

        # 그 줄을 화면 안으로 끌어온다
        tf, sf = _rect(table), _rect(scroll_area)
        if bar is not None and tf and sf and tf.size.height > sf.size.height:
            val = (_rect(target).origin.y - sf.origin.y) / (tf.size.height - sf.size.height)
            A.AXUIElementSetAttributeValue(bar, A.kAXValueAttribute,
                                           float(max(0.0, min(1.0, val))))
            time.sleep(0.7)

        r = _rect(target)
        if r is None or sf is None:
            return False
        if r.origin.y < sf.origin.y or r.origin.y + r.size.height > sf.origin.y + sf.size.height:
            print(f"[open_room] {회차}회차 — 스크롤했는데도 화면 밖이다. 다시 시도")
            continue

        pt = Quartz.CGPointMake(r.origin.x + r.size.width / 2,
                                r.origin.y + r.size.height / 2)

        # ★★누르기 직전 확인 — 이게 없으면 엉뚱한 사람의 방을 열고 읽음 처리해 버린다★★
        실제 = _좌표의_행이름(pt)
        if 실제 != name:
            print(f"[open_room] {회차}회차 — 그 자리는 {실제!r}, 목표는 {name!r}. 다시 시도")
            time.sleep(0.5)
            continue

        _double_click(pt)
        time.sleep(2.0)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(
            None, Quartz.kCGEventMouseMoved, origin, Quartz.kCGMouseButtonLeft))

        열린것 = [(_attr(w, A.kAXTitleAttribute) or "") for w in _windows()]

        # 목표 외의 창이 새로 보이면 알리기만 한다.
        # ★함부로 닫지 마라.★ 사용자가 그 사이에 손수 연 창일 수 있고,
        #   쓰던 메시지가 날아간다. 실제로 그런 일이 있었다.
        for 제목 in 열린것:
            if 제목 and 제목 != "KakaoTalk" and 제목 != name and 제목 not in 이전창들:
                print(f"[open_room] 알림 — {제목!r} 창도 함께 보인다(닫지 않는다)")

        if name in 열린것:
            _우리가_연_방.add(name)          # 우리가 열었으니 우리가 닫아도 된다
            return True
        print(f"[open_room] {회차}회차 — 열리지 않았다")

    return False


def close_room(name: str) -> bool:
    """
    채팅방 창을 닫는다.

    ★닫기 버튼을 누른 것으로 닫혔다고 판단하지 마라.★
      창이 다른 창에 가려져 있으면 AXPress 가 성공을 알리면서도 실제로는 닫히지 않는다.
      닫히지 않은 창은 목록 창을 덮어 이후의 모든 클릭을 가로챈다(실측).
      그래서 창을 앞으로 올린 뒤 누르고, 창 목록에서 사라졌는지로 판정한다.
    """
    def 남아있나() -> bool:
        return any((_attr(w, A.kAXTitleAttribute) or "") == name for w in _windows())

    if not 남아있나():
        return True

    for 회차 in range(3):
        대상 = None
        for w in _windows():
            if (_attr(w, A.kAXTitleAttribute) or "") == name:
                대상 = w
                break
        if 대상 is None:
            return True

        A.AXUIElementPerformAction(대상, "AXRaise")          # 가려져 있으면 눌러도 안 닫힌다
        A.AXUIElementSetAttributeValue(대상, "AXMain", True)
        time.sleep(0.3)

        닫기 = None
        for c in _children(대상):
            if (_attr(c, A.kAXSubroleAttribute) or "") == "AXCloseButton":
                닫기 = c
                break
        if 닫기 is not None:
            A.AXUIElementPerformAction(닫기, "AXPress")      # 반환값은 믿지 않는다
            time.sleep(0.7)
            if not 남아있나():
                return True

        # 닫기 버튼이 안 먹으면 키보드로 닫는다
        ns = _app()
        if ns is not None:
            ns.activateWithOptions_(1 << 1)
            time.sleep(0.3)
            A.AXUIElementPerformAction(대상, "AXRaise")
            time.sleep(0.3)
            for down in (True, False):
                e = Quartz.CGEventCreateKeyboardEvent(None, 13, down)   # 13 = W
                Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskCommand)
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)
                time.sleep(0.05)
            time.sleep(0.7)
            if not 남아있나():
                return True
        print(f"[close_room] {회차+1}회차 — {name!r} 이 아직 닫히지 않았다")

    return not 남아있나()


def 남은_채팅방_창들() -> list[str]:
    """목록 창(KakaoTalk)을 뺀, 열려 있는 채팅방 창 제목들."""
    return [t for t in ((_attr(w, A.kAXTitleAttribute) or "") for w in _windows())
            if t and t != "KakaoTalk"]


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


def read_messages(name: str, count: int = 5, 날짜: str | None = None) -> list[dict]:
    """
    방의 메시지를 읽는다.

    ★메시지 본문은 AXStaticText 가 아니라 AXTextArea 의 AXValue 에 있다.★
      AXStaticText 만 모으면 시각만 나오고 내용은 하나도 안 나온다.

    한 줄(AXRow) 안에서 이렇게 구분한다.
      - AXStaticText 인데 AXHelp 가 있는 것  → 시각. AXHelp 가 날짜("8/24/26")다
        값이 "3\n11:11 PM" 처럼 오는데 앞 숫자는 '아직 안 읽은 사람 수'다
      - AXStaticText 인데 AXHelp 가 없는 것  → 발신자 이름
      - AXTextArea                          → 본문

    ★단체방에서 같은 사람이 연달아 보내면 이름이 생략된다.★ 그러면 앞사람 이름을 이어받는다.

    날짜: "8/24/26" 형식으로 주면 그 날짜만 골라낸다. None 이면 전부.
    count: 최근 몇 건. 날짜를 준 경우에는 그 날짜 안에서 최근 count 건.
    """
    table, _, _ = _room_parts(name)
    if table is None:
        return []
    rows = _attr(table, A.kAXRowsAttribute) or _children(table)

    out = []
    직전발신자 = None
    for r in rows:
        본문, 시각, 그날, 발신자 = [], None, None, None

        def walk(el, d=0):
            nonlocal 시각, 그날, 발신자
            if d > 8:
                return
            role = _role(el)
            v = _attr(el, A.kAXValueAttribute)
            if role == "AXTextArea" and isinstance(v, str) and v.strip():
                본문.append(v)
            elif role == "AXStaticText" and isinstance(v, str) and v.strip():
                help_ = _attr(el, "AXHelp")
                if help_:                       # AXHelp 가 있으면 시각 줄이다
                    if 시각 is None:
                        시각 = v.split("\n")[-1].strip()   # 앞의 숫자(안 읽은 사람 수)는 버린다
                        그날 = help_
                elif 발신자 is None:
                    발신자 = v
            for c in _children(el):
                walk(c, d + 1)

        walk(r)
        if not 본문:
            continue
        if 발신자:
            직전발신자 = 발신자
        else:
            발신자 = 직전발신자          # 연속 메시지는 앞사람이 보낸 것이다
        if 날짜 and 그날 != 날짜:
            continue
        out.append({"본문": " ".join(본문), "시각": 시각, "날짜": 그날, "발신자": 발신자})

    return out[-count:] if count else out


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
