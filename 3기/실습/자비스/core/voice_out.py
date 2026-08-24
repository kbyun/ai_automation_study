"""말하기 — macOS 내장 음성 합성. 설치·인터넷·API 키가 필요 없다."""
import subprocess

_VOICE = "Yuna"


def set_voice(name: str):
    global _VOICE
    _VOICE = name


def say(text: str, wait: bool = True):
    """
    ★말하는 동안에는 마이크 인식을 멈춰라.★
      그러지 않으면 자기 목소리를 자기가 듣고 무한히 반응한다.
    """
    if not text:
        return
    cmd = ["say", "-v", _VOICE, text]
    (subprocess.run if wait else subprocess.Popen)(cmd)
