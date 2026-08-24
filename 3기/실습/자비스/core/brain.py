"""
명령 해석 — 규칙 먼저, 안 되면 AI CLI.

★AI CLI 는 느리다(실측 6~21초).★ 그래서 자주 쓰는 말은 규칙으로 즉시 잡고,
규칙에 안 걸린 문장만 CLI 로 넘긴다. 웨이크워드 응답에는 절대 CLI 를 쓰지 마라.
"""
import json
import os
import re
import shutil
import subprocess

# 규칙 — 받아쓰기가 조금 틀려도 걸리도록 넉넉하게 잡는다
_규칙 = [
    (r"(정리|요약|간추)", "summarize"),          # ★"새로"보다 먼저 봐야 한다★
    (r"(새로|새|안\s*읽|안읽)", "read_new"),
    (r"(방금|마지막|최근|좀\s*전)", "read_last"),
    (r"(답장|답변|보내|전송)", "reply"),
    (r"(취소|아니|그만|됐어)", "cancel"),
]

_CLI_프롬프트 = """너는 한국어 음성비서의 명령 해석기다. 소형 음성인식기가 잘못 받아쓴 문장을 원래 의도로 복원한다.
지원 기능: 새 카톡 메시지 읽어주기 / 마지막 메시지 읽어주기 / 특정 상대에게 답장 보내기 / 취소
아래 문장은 잘못 받아써진 것이다. JSON 한 줄만 출력하라.
형식: {"의도":"read_new|read_last|reply|cancel|unknown","상대":"(있으면)","답장문안":"(reply일 때만)"}
설명·코드펜스 없이 JSON 줄만 출력하라.

문장: """


_기간패턴 = [
    (r"(그저께|그제)", "그제"),
    (r"어제", "어제"),
    (r"(오늘|today)", "오늘"),
    (r"(최근|요즘|며칠)", "최근"),
]


def 기간_뽑기(문장: str) -> str:
    for 패턴, 이름 in _기간패턴:
        if re.search(패턴, 문장):
            return 이름
    return "오늘"


def 방이름_뽑기(문장: str) -> str | None:
    """
    "○○ 방에 어제 올라온 글 정리해줘" 에서 ○○ 를 뽑는다.
    ★못 뽑아도 괜찮다.★ 실패하면 AI 에게 방 목록을 주고 고르게 한다.
    """
    # ★\b(단어 경계)를 쓰면 안 된다.★ "방에" 처럼 뒤에 한글 조사가 붙으면 경계로 치지 않아
    #   "여성회 커머스 방에" 가 통째로 매칭에 실패한다. 조사를 직접 적어 준다.
    m = re.search(r"(.+?)\s*(?:단톡방|채팅방|톡방|방)\s*(?:에서|에게|에|의|은|는|이|가)?\s",
                  문장 + " ")
    if m:
        후보 = m.group(1).strip()
        후보 = re.sub(r"^(자비스|저기|그|이|저)\s*", "", 후보).strip()
        if 후보:
            return 후보
    return None


def 방_고르기_ai(말한이름: str, 방목록: list[str], cli: str = "codex") -> str | None:
    """
    ★"커머스" 와 "Commerce" 는 글자로 이을 수 없다.★ 그래서 AI 에게 고르게 한다.
    반드시 목록 안의 이름을 그대로 돌려주게 하고, 목록에 없으면 버린다.
    """
    번호목록 = "\n".join(f"{i+1}. {n}" for i, n in enumerate(방목록))
    프롬프트 = (
        "아래는 카카오톡 채팅방 목록이다. 사용자가 음성으로 말한 방 이름과 같은 방을 하나 고르라.\n"
        "발음이 비슷하거나 영어를 한글로 읽은 경우도 같은 방으로 본다"
        "(예: '커머스' = 'Commerce', '에이아이' = 'AI').\n"
        "번호 하나만 숫자로 출력하라. 해당하는 방이 없으면 0 만 출력하라. 다른 말은 하지 마라.\n\n"
        f"목록:\n{번호목록}\n\n사용자가 말한 이름: {말한이름}"
    )
    답 = _cli_실행(프롬프트, cli, timeout=30)
    if not 답:
        return None
    m = re.search(r"\d+", 답)
    if not m:
        return None
    n = int(m.group())
    return 방목록[n - 1] if 1 <= n <= len(방목록) else None


def 요약하기(방이름: str, 메시지들: list[dict], 기간: str, cli: str = "codex") -> str | None:
    """읽어줄 요약을 만든다. ★귀로 듣는 글이므로 짧고 문장으로 써야 한다.★"""
    if not 메시지들:
        return None
    대화 = "\n".join(
        f"{m.get('시각') or ''} {m.get('발신자') or '알수없음'}: {m.get('본문','')}"
        for m in 메시지들
    )
    프롬프트 = (
        f"아래는 카카오톡 단체방 '{방이름}' 의 {기간} 대화다. 사람이 귀로 들을 요약을 만들라.\n"
        "규칙:\n"
        "- 한국어 존댓말로 3~6문장. 소리내어 읽을 글이므로 기호·목록·줄표를 쓰지 마라\n"
        "- 누가 무엇을 말했는지, 결정된 것과 해야 할 일을 중심으로 쓰라\n"
        "- 링크 주소는 읽지 말고 '링크를 공유했습니다' 라고만 하라\n"
        "- 요약문만 출력하고 다른 설명은 붙이지 마라\n\n"
        f"대화:\n{대화}"
    )
    return _cli_실행(프롬프트, cli, timeout=90)


# ★자동 실행(launchd)은 PATH 가 /usr/bin:/bin:/usr/sbin:/sbin 뿐이다.★
#  claude·codex 는 보통 여기에 없어서 shutil.which 가 실패한다.
#  터미널에서는 되는데 자동 실행에서만 안 되는 원인이 대부분 이것이다.
_찾아볼_경로 = [
    os.path.expanduser("~/.local/bin"),
    os.path.expanduser("~/.bun/bin"),
    "/opt/homebrew/bin",
    "/usr/local/bin",
]


def _node_경로들() -> list[str]:
    """nvm·homebrew 등으로 설치된 node 의 bin 폴더들."""
    찾음 = []
    뿌리 = os.path.expanduser("~/.nvm/versions/node")
    if os.path.isdir(뿌리):
        for v in sorted(os.listdir(뿌리), reverse=True):
            d = os.path.join(뿌리, v, "bin")
            if os.path.isdir(d):
                찾음.append(d)
    return 찾음


def 보강된_환경() -> dict:
    """
    ★claude 와 codex 는 node 로 도는 프로그램이다.★
      자동 실행(launchd) 환경에는 node 가 PATH 에 없어서
      "env: node: No such file or directory" 로 조용히 실패한다(실측).
      CLI 실행 파일을 찾는 것만으로는 부족하고, node 가 있는 폴더까지 PATH 에 넣어야 한다.
    """
    env = os.environ.copy()
    앞에붙일 = [d for d in (_찾아볼_경로 + _node_경로들()) if os.path.isdir(d)]
    env["PATH"] = ":".join(앞에붙일 + [env.get("PATH", "")])
    return env


def cli_경로(이름: str) -> str | None:
    """CLI 실행 파일의 전체 경로. PATH 에 없으면 흔한 설치 위치를 직접 뒤진다."""
    찾음 = shutil.which(이름)
    if 찾음:
        return 찾음
    for d in _찾아볼_경로:
        후보 = os.path.join(d, 이름)
        if os.path.isfile(후보) and os.access(후보, os.X_OK):
            return 후보
    # nvm 등으로 설치한 경우까지 훑는다
    for 뿌리 in (os.path.expanduser("~/.nvm/versions/node"),):
        if not os.path.isdir(뿌리):
            continue
        for v in sorted(os.listdir(뿌리), reverse=True):
            후보 = os.path.join(뿌리, v, "bin", 이름)
            if os.path.isfile(후보) and os.access(후보, os.X_OK):
                return 후보
    return None


def 사용가능한_cli(선호: str = "codex") -> str | None:
    """쓸 수 있는 CLI 이름을 돌려준다(실행할 때는 cli_경로 로 전체 경로를 쓴다)."""
    후보 = [선호] + [c for c in ("codex", "claude") if c != 선호]
    for c in 후보:
        if cli_경로(c):
            return c
    return None


def _json만_뽑기(s: str) -> dict | None:
    """★AI 가 코드펜스나 설명을 덧붙일 수 있다.★ 첫 { 부터 마지막 } 까지만 잘라낸다."""
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(s[i:j + 1])
    except json.JSONDecodeError:
        return None


def _cli_실행(프롬프트: str, cli: str = "codex", timeout: int = 30) -> str | None:
    """
    AI CLI 를 부른다. ★이미 로그인된 인증을 그대로 쓴다. API 키가 필요 없다.★

    - claude 는 표준입력을 3초 기다리므로 stdin 을 닫아 준다
    - codex 는 --skip-git-repo-check 없이는 신뢰되지 않은 폴더에서 즉시 거부한다
    """
    실행파일 = cli_경로(cli)
    if 실행파일 is None:
        return None
    if cli == "claude":
        cmd = [실행파일, "-p", 프롬프트]
    else:
        cmd = [실행파일, "exec", "--skip-git-repo-check", 프롬프트]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=timeout,
                           env=보강된_환경())
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None                                        # ★영원히 기다리지 마라★
    out = (p.stdout or "").strip()
    if not out:
        err = (p.stderr or "").strip()
        if err:
            print(f"[cli] {cli} 실패(코드 {p.returncode}): {err.splitlines()[0][:120]}")
    return out or None


def ai_해석(문장: str, cli: str = "codex", timeout: int = 25) -> dict | None:
    답 = _cli_실행(_CLI_프롬프트 + 문장, cli, timeout)
    return _json만_뽑기(답) if 답 else None


def 해석(문장: str, cli: str | None = "codex") -> dict:
    """돌려주는 값: {"의도": ..., "답장문안": ..., "경로": "규칙|ai|모름"}"""
    문장 = (문장 or "").strip()
    if not 문장:
        return {"의도": "unknown", "경로": "모름"}

    for 패턴, 의도 in _규칙:
        if re.search(패턴, 문장):
            결과 = {"의도": 의도, "경로": "규칙"}
            if 의도 == "summarize":
                결과["기간"] = 기간_뽑기(문장)
                결과["방이름"] = 방이름_뽑기(문장)
            if 의도 == "reply":
                # "○○라고 답장 보내줘" 에서 ○○ 를 뽑는다
                m = re.search(r"(.+?)\s*(?:라고|이라고)\s*(?:답장|답변|보내)", 문장)
                if m:
                    결과["답장문안"] = m.group(1).strip()
            return 결과

    if cli:
        r = ai_해석(문장, cli)
        if r and r.get("의도"):
            r["경로"] = "ai"
            return r
    return {"의도": "unknown", "경로": "모름"}
