"""
듣기 — 웨이크워드 상시 감지 + 명령 받아쓰기.

★설계 근거(실측)★
  - 웨이크워드는 "받아쓰기"가 아니라 어휘를 제한한 "골라내기"로 잡는다.
    그냥 받아쓰면 공기를 통과하는 순간 "자비스" 가 "차기 스" 가 된다.
  - 어휘에 웨이크워드만 넣으면 아무 말이나 웨이크워드로 인식한다(이 모델은 [unk] 미지원).
    명령에 쓸 단어를 함께 넣어야 다른 말이 그쪽으로 빠진다.
  - 긴 명령은 Vosk 로 못 알아듣는다. faster-whisper 로 받는다.
"""
import json
import queue
import sys
import time

import numpy as np
import sounddevice as sd
from vosk import KaldiRecognizer, Model, SetLogLevel

SetLogLevel(-1)

SR = 16000
BLOCK = 4000

# ★웨이크워드만 넣지 마라. 명령 단어를 함께 넣어야 오작동이 사라진다★
기본어휘 = ["자비스", "카톡", "문자", "메시지", "알려줘", "답장", "새로", "방금", "취소"]


class 귀:
    def __init__(self, vosk_모델경로: str, 웨이크워드: str = "자비스",
                 whisper_크기: str = "small", 신뢰도: float = 0.8):
        self.웨이크워드 = 웨이크워드
        self.신뢰도 = 신뢰도

        t0 = time.time()
        self.vosk = Model(vosk_모델경로)
        어휘 = list(dict.fromkeys([웨이크워드] + 기본어휘))
        self.어휘 = json.dumps(어휘, ensure_ascii=False)

        self.whisper = None
        try:
            from faster_whisper import WhisperModel
            self.whisper = WhisperModel(whisper_크기, device="cpu", compute_type="int8")
            self.받아쓰기_등급 = f"faster-whisper {whisper_크기}"
        except Exception as e:                      # ★설치 실패해도 멈추지 않는다★
            self.받아쓰기_등급 = f"Vosk 소형 (whisper 사용 불가: {type(e).__name__})"
        print(f"[귀] 모델 로드 {time.time()-t0:.1f}초 · 받아쓰기 = {self.받아쓰기_등급}",
              flush=True)

        self._q = queue.Queue()
        self._stream = None
        self.일시정지 = False                        # 비서가 말하는 동안 True 로 둔다

    # ── 마이크 스트림 ──────────────────────────────────────────────
    def _cb(self, indata, frames, t, status):
        if not self.일시정지:
            self._q.put(bytes(indata))

    def 시작(self):
        self._stream = sd.RawInputStream(samplerate=SR, blocksize=BLOCK, dtype="int16",
                                         channels=1, callback=self._cb)
        self._stream.start()

    def 정지(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def 버리기(self):
        """비서가 말하는 동안 쌓인 소리를 버린다. 자기 목소리에 자기가 반응하지 않도록."""
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

    # ── 웨이크워드 ────────────────────────────────────────────────
    def 이름_기다리기(self, 타임아웃: float | None = None) -> bool:
        """웨이크워드가 들릴 때까지 기다린다. 들리면 True."""
        인식기 = KaldiRecognizer(self.vosk, SR, self.어휘)
        인식기.SetWords(True)
        시작시각 = time.time()
        while True:
            if 타임아웃 and time.time() - 시작시각 > 타임아웃:
                return False
            try:
                data = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            완성 = 인식기.AcceptWaveform(data)
            결과 = json.loads(인식기.Result() if 완성 else 인식기.PartialResult())
            낱말 = 결과.get("result", [])
            if any(w["word"] == self.웨이크워드 and w["conf"] >= self.신뢰도 for w in 낱말):
                return True
            if 완성:
                인식기 = KaldiRecognizer(self.vosk, SR, self.어휘)
                인식기.SetWords(True)

    # ── 명령 받아쓰기 ──────────────────────────────────────────────
    def 명령_듣기(self, 초: float = 5.0) -> str:
        """웨이크워드 뒤 몇 초간의 말을 받아쓴다."""
        self.버리기()
        모은것, 끝 = [], time.time() + 초
        while time.time() < 끝:
            try:
                모은것.append(self._q.get(timeout=0.5))
            except queue.Empty:
                continue
        if not 모은것:
            return ""
        raw = b"".join(모은것)

        if self.whisper is not None:
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            segs, _ = self.whisper.transcribe(audio, language="ko", beam_size=1)
            return _앞머리_정리("".join(s.text for s in segs).strip())

        인식기 = KaldiRecognizer(self.vosk, SR)      # 강등: 어휘 제한 없이 Vosk
        인식기.AcceptWaveform(raw)
        return _앞머리_정리(json.loads(인식기.FinalResult()).get("text", ""))


_되들어오는_말 = ("네.", "네,", "네 ", "예.", "예,", "응.", "자비스.", "자비스,", "자비스 ")


def _앞머리_정리(문장: str) -> str:
    """
    비서가 방금 한 대답이나 웨이크워드가 명령 앞에 붙어 들어오면 떼어낸다.
    ★답장 문안에 "네." 가 섞이면 그대로 상대에게 전송된다.★
    """
    s = (문장 or "").strip()
    for _ in range(3):
        for 군더더기 in _되들어오는_말:
            if s.startswith(군더더기):
                s = s[len(군더더기):].strip()
                break
        else:
            break
    return s


def 마이크_되는지(초: float = 1.0) -> bool:
    """
    ★마이크 권한이 없으면 오류 없이 영원히 멈춘다.★ 그래서 타임아웃으로 판정한다.
    """
    import threading
    결과 = {"ok": False}

    def 시도():
        try:
            a = sd.rec(int(초 * SR), samplerate=SR, channels=1, dtype="int16")
            sd.wait()
            결과["ok"] = len(a) > 0
        except Exception:
            결과["ok"] = False

    t = threading.Thread(target=시도, daemon=True)
    t.start()
    t.join(timeout=초 + 3.0)
    return 결과["ok"]
