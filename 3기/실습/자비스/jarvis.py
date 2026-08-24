#!/usr/bin/env python3
"""
자비스 — 최소 동작 버전.

  글자로 시키기 :  python jarvis.py --say "방금 온 카톡 알려줘"
  상태 점검     :  python jarvis.py --check

★음성 모드는 이 파일에 아직 없다.★ 프롬프트 6.3 우선순위 A 를 먼저 끝내고 B 에서 붙인다.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import brain, kakao
from core import voice_out

VOSK_모델 = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "models", "vosk-model-small-ko-0.22")

_귀 = None          # 상시 대기 모드일 때만 채워진다


def say(text: str):
    """
    ★비서가 말하는 동안에는 마이크 인식을 멈춘다.★
      그러지 않으면 자기 목소리를 자기가 듣고 무한히 반응한다.
    """
    if _귀 is not None:
        _귀.일시정지 = True
    try:
        voice_out.say(text)
    finally:
        if _귀 is not None:
            # ★say 가 끝나도 스피커 소리가 마이크에 조금 남는다.★
            #  실측: 이 처리가 없으면 비서가 한 "네" 가 다음 명령 앞에 섞여 들어온다.
            time.sleep(0.35)
            _귀.버리기()
            _귀.일시정지 = False

읽어준_방 = None          # "그 문자에 대해 답장해줘" 가 가리키는 대상


def 점검() -> bool:
    막힘 = kakao.blocking_dialog()
    if 막힘:
        say("화면에 권한 창이 떠 있습니다. 응답해 주세요.")
        print("★ 권한 창이 화면을 막고 있다:", 막힘)
        return False
    if not kakao.is_trusted():
        say("손쉬운 사용 권한이 필요합니다.")
        kakao.request_trust()          # 시스템 설정 목록에 자동으로 등록시킨다
        print("★ 손쉬운 사용 권한이 없다. 카카오톡을 조작할 수 없다.")
        print("  시스템 설정 → 개인정보 보호 및 보안 → 손쉬운 사용 에서")
        print(f"  아래 항목의 스위치를 켜 주세요:\n    {kakao.실행중인_실행파일()}")
        return False
    if not kakao.is_running():
        say("카카오톡을 실행해 주세요.")
        print("★ 카카오톡이 실행되어 있지 않다")
        return False
    return True


def _날짜문자열(기간: str) -> str | None:
    """
    카카오톡 화면이 쓰는 날짜 형식(M/D/YY)으로 바꾼다. 예: 8/24/26
    "최근" 은 날짜를 지정하지 않는다는 뜻이다.
    """
    from datetime import date, timedelta
    오늘 = date.today()
    그날 = {"오늘": 오늘,
            "어제": 오늘 - timedelta(days=1),
            "그제": 오늘 - timedelta(days=2)}.get(기간)
    if 그날 is None:
        return None
    return f"{그날.month}/{그날.day}/{그날.strftime('%y')}"


def 정리해주기(말한방이름: str | None, 기간: str, cli: str | None):
    """특정 방의 특정 기간 대화를 요약해서 읽어준다."""
    global 읽어준_방
    if not 말한방이름:
        say("어느 방을 정리할까요?")
        return

    방 = kakao.방_찾기(말한방이름)
    print(f"[방찾기] 말한이름={말한방이름!r} 글자매칭={방!r} cli={cli!r}")
    if 방 is None and cli:
        # ★"커머스"와 "Commerce"는 글자로 이을 수 없다.★ AI에게 목록을 주고 고르게 한다
        say("방을 찾고 있습니다.")
        방 = brain.방_고르기_ai(말한방이름, kakao.방목록_이름만(30), cli)
    if 방 is None:
        print(f"[방찾기] 실패 — {말한방이름!r} 에 해당하는 방 없음"
              + ("" if cli else "  (AI CLI 를 찾지 못해 이름 유추를 못 했다)"))
        say(f"{말한방이름} 이라는 방을 찾지 못했습니다.")
        return

    print(f"[방] {말한방이름!r} → {방!r}")
    if not kakao.open_room(방):
        say(f"{방} 방을 열지 못했습니다.")
        return
    읽어준_방 = 방

    날짜 = _날짜문자열(기간)
    메시지들 = kakao.read_messages(방, count=0, 날짜=날짜)
    print(f"[읽기] {기간}({날짜 or '전체'}) {len(메시지들)}건")
    if not 메시지들:
        say(f"{방} 방에 {기간} 올라온 글이 없습니다.")
        return

    if not cli:
        say(f"{방} 방에 {기간} 글이 {len(메시지들)}건 있습니다. 요약하려면 AI가 필요합니다.")
        return

    say(f"{방} 방 {기간} 대화 {len(메시지들)}건을 정리하고 있습니다.")
    요약 = brain.요약하기(방, 메시지들, 기간, cli)
    if not 요약:
        say("정리하지 못했습니다. 다시 시도해 주세요.")
        return
    print(f"[요약]\n{요약}")
    kakao.우리가_연_방이면_닫기(방)   # ★사용자가 열어 둔 창은 절대 닫지 않는다★
    say(요약)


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
    kakao.우리가_연_방이면_닫기(방이름)   # ★사용자가 열어 둔 창은 절대 닫지 않는다★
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
        if _귀 is not None:
            # 음성 모드 — 말로 승인받는다. ★침묵은 승인이 아니다★
            대답 = _귀.명령_듣기(4.0)
            print(f"[승인 응답] {대답!r}")
            승인 = any(k in 대답 for k in ("응", "네", "보내", "그래", "예"))
        else:
            승인 = input("보낼까요? (y/N) ").strip().lower() == "y"
        if not 승인:
            say("보내지 않았습니다.")
            return
        say("보냈습니다." if kakao.send_message(읽어준_방, 문안) else "보내지 못했습니다.")

    elif 의도 == "summarize":
        정리해주기(결과.get("방이름"), 결과.get("기간", "오늘"), cli)

    elif 의도 == "cancel":
        say("취소했습니다.")
    else:
        say("잘 못 알아들었어요. 다시 말씀해 주세요.")


def 상시대기(cli: str | None, 웨이크워드: str = "자비스", 대답: str = "네"):
    """
    ★이름을 부르면 즉시 대답한다. 여기서 AI 를 부르면 대답이 10초 뒤에 나온다.★
    """
    global _귀
    from core.voice_in import 귀, 마이크_되는지

    if not 마이크_되는지():
        print("★ 마이크가 응답하지 않는다. 권한이 꺼져 있을 가능성이 높다.")
        print("  시스템 설정 → 개인정보 보호 및 보안 → 마이크 에서 터미널 앱을 켜 주세요.")
        print("  (권한 없이도 글자 명령은 쓸 수 있다:  python jarvis.py --say \"...\")")
        return

    print(f"[자비스] AI CLI = {cli or '없음(규칙만 사용)'}"
          + (f" · {brain.cli_경로(cli)}" if cli else ""), flush=True)
    _귀 = 귀(VOSK_모델, 웨이크워드=웨이크워드)
    _귀.시작()
    print(f'[자비스] 대기 중 — "{웨이크워드}" 라고 불러 주세요.  (멈추려면 Ctrl+C)', flush=True)
    try:
        while True:
            if not _귀.이름_기다리기():
                continue
            print("[자비스] 부르셨습니까", flush=True)
            say(대답)                                   # ★AI 호출 없음. 즉시 대답★

            문장 = _귀.명령_듣기(5.0)
            print(f"[들은 말] {문장!r}", flush=True)
            if not 문장.strip():
                say("말씀을 못 들었어요.")
                continue
            try:
                _귀.일시정지 = True          # 처리하는 동안에는 듣지 않는다
                실행(문장, cli)
            except Exception as e:                      # ★한 번 실패해도 죽지 않는다★
                print("[오류]", type(e).__name__, e, flush=True)
                say("처리 중 문제가 생겼어요.")
            finally:
                # ★처리 중(AI 호출로 수십 초) 쌓인 소리를 반드시 버린다.★
                #   그러지 않으면 그 소리가 웨이크워드로 오인식돼 엉뚱한 명령이 실행된다(실측).
                _귀.일시정지 = False
                time.sleep(0.3)
                _귀.버리기()
    except KeyboardInterrupt:
        print("\n[자비스] 종료합니다.")
    finally:
        _귀.정지()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--say", help="글자로 명령을 넣는다 (마이크 없이 테스트할 때)")
    ap.add_argument("--check", action="store_true", help="권한·실행 상태만 점검")
    ap.add_argument("--cli", default="codex", help="codex | claude | none")
    ap.add_argument("--listen", action="store_true", help="이름을 부를 때까지 상시 대기한다")
    ap.add_argument("--name", default="자비스", help="비서를 부르는 이름")
    ap.add_argument("--reply", default="네", help="이름을 불렀을 때 하는 대답")
    a = ap.parse_args()

    _cli = None if a.cli == "none" else brain.사용가능한_cli(a.cli)

    if a.check:
        print("점검 결과:", "정상" if 점검() else "문제 있음")
    elif a.listen:
        상시대기(_cli, a.name, a.reply)
    elif a.say:
        실행(a.say, _cli)
    else:
        ap.print_help()
