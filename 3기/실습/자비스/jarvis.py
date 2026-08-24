#!/usr/bin/env python3
"""
자비스 — 최소 동작 버전.

  글자로 시키기 :  python jarvis.py --say "방금 온 카톡 알려줘"
  상태 점검     :  python jarvis.py --check

★음성 모드는 이 파일에 아직 없다.★ 프롬프트 6.3 우선순위 A 를 먼저 끝내고 B 에서 붙인다.
"""
import argparse
import sys

sys.path.insert(0, ".")
from core import brain, kakao
from core.voice_out import say

읽어준_방 = None          # "그 문자에 대해 답장해줘" 가 가리키는 대상


def 점검() -> bool:
    막힘 = kakao.blocking_dialog()
    if 막힘:
        say("화면에 권한 창이 떠 있습니다. 응답해 주세요.")
        print("★ 권한 창이 화면을 막고 있다:", 막힘)
        return False
    if not kakao.is_trusted():
        say("손쉬운 사용 권한이 필요합니다.")
        print("★ 시스템 설정 → 개인정보 보호 및 보안 → 손쉬운 사용 에서 터미널 앱을 켜 주세요")
        return False
    if not kakao.is_running():
        say("카카오톡을 실행해 주세요.")
        print("★ 카카오톡이 실행되어 있지 않다")
        return False
    return True


def 읽어주기(방이름: str, 개수: int = 2):
    global 읽어준_방
    print(f"[열기] {방이름}")
    if not kakao.open_room(방이름):
        say(f"{방이름} 방을 열지 못했습니다.")
        print("[열기] 실패")
        return
    읽어준_방 = 방이름
    msgs = kakao.read_messages(방이름, 개수)
    print(f"[읽기] {len(msgs)}건")
    if not msgs:
        say(f"{방이름} 방에 읽을 메시지가 없습니다.")
        return
    say(f"{방이름} 님의 메시지입니다.")
    for m in msgs:
        본문 = m["본문"]
        # ★긴 주소를 그대로 읽으면 한참 걸린다. 사람은 이런 걸 듣고 싶어하지 않는다★
        if 본문.startswith("http"):
            본문 = "링크가 하나 왔습니다."
        print("   ", 본문[:60])
        say(본문[:200])


def 실행(문장: str, cli: str | None):
    if not 점검():
        return
    결과 = brain.해석(문장, cli)
    의도 = 결과["의도"]
    print(f"[해석] {의도}  (경로: {결과['경로']})")

    if 의도 == "read_new":
        방들 = kakao.unread_rooms(15)
        if not 방들:
            say("새로 온 메시지가 없습니다.")
            return
        say(f"안 읽은 방이 {len(방들)}개 있습니다.")
        읽어주기(방들[0]["이름"])

    elif 의도 == "read_last":
        방들 = kakao.list_rooms(1)
        if not 방들:
            say("채팅 목록을 읽지 못했습니다.")
            return
        읽어주기(방들[0]["이름"])

    elif 의도 == "reply":
        if not 읽어준_방:
            say("어느 분께 보낼까요?")          # ★기억이 없으면 아무 방에나 보내지 않는다★
            return
        문안 = 결과.get("답장문안")
        if not 문안:
            say("어떤 내용으로 보낼까요?")
            return
        # ★7장 안전장치 — 보내기 전에 사람에게 확인한다★
        say(f"{읽어준_방} 님께 {문안} 라고 보낼까요?")
        답 = input("보낼까요? (y/N) ").strip().lower()
        if 답 != "y":
            say("보내지 않았습니다.")
            return
        say("보냈습니다." if kakao.send_message(읽어준_방, 문안) else "보내지 못했습니다.")

    elif 의도 == "cancel":
        say("취소했습니다.")
    else:
        say("잘 못 알아들었어요. 다시 말씀해 주세요.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--say", help="글자로 명령을 넣는다 (마이크 없이 테스트할 때)")
    ap.add_argument("--check", action="store_true", help="권한·실행 상태만 점검")
    ap.add_argument("--cli", default="codex", help="codex | claude | none")
    a = ap.parse_args()

    if a.check:
        print("점검 결과:", "정상" if 점검() else "문제 있음")
    elif a.say:
        실행(a.say, None if a.cli == "none" else brain.사용가능한_cli(a.cli))
    else:
        ap.print_help()
