"""오디오 파일을 Vosk 한국어 소형 모델로 받아쓰기 — 마이크 없이 정확도 확인용."""
import sys, json, wave
from vosk import Model, KaldiRecognizer, SetLogLevel
SetLogLevel(-1)
model = Model(sys.argv[1])
for path in sys.argv[2:]:
    wf = wave.open(path, "rb")
    rec = KaldiRecognizer(model, wf.getframerate())
    out = []
    while True:
        data = wf.readframes(4000)
        if not data: break
        if rec.AcceptWaveform(data):
            out.append(json.loads(rec.Result())["text"])
    out.append(json.loads(rec.FinalResult())["text"])
    print(f"{path}: {' '.join(x for x in out if x)!r}")
