"""
명령 해석 — 규칙 먼저, 안 되면 AI CLI.

★AI CLI 는 느리다(실측 6~21초).★ 그래서 자주 쓰는 말은 규칙으로 즉시 잡고,
규칙에 안 걸린 문장만 CLI 로 넘긴다. 웨이크워드 응답에는 절대 CLI 를 쓰지 마라.
"""
import json
import re
import shutil
import subprocess

# 규칙 — 받아쓰기가 조금 틀려도 걸리도록 넉넉하게 잡는다
_규칙 = [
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


def 사용가능한_cli(선호: str = "codex") -> str | None:
    후보 = [선호] + [c for c in ("codex", "claude") if c != 선호]
    for c in 후보:
        if shutil.which(c):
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


def ai_해석(문장: str, cli: str = "codex", timeout: int = 25) -> dict | None:
    """AI CLI 로 의도를 복원한다. ★이미 로그인된 인증을 그대로 쓴다. API 키 불필요.★"""
    if cli == "claude":
        cmd = ["claude", "-p", _CLI_프롬프트 + 문장]        # < /dev/null 대신 stdin=DEVNULL
    else:
        cmd = ["codex", "exec", "--skip-git-repo-check", _CLI_프롬프트 + 문장]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None                                        # ★영원히 기다리지 마라★
    return _json만_뽑기(p.stdout)


def 해석(문장: str, cli: str | None = "codex") -> dict:
    """돌려주는 값: {"의도": ..., "답장문안": ..., "경로": "규칙|ai|모름"}"""
    문장 = (문장 or "").strip()
    if not 문장:
        return {"의도": "unknown", "경로": "모름"}

    for 패턴, 의도 in _규칙:
        if re.search(패턴, 문장):
            결과 = {"의도": 의도, "경로": "규칙"}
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
