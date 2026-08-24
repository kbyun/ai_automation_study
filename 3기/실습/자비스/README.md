# 자비스 — 스터디 3기 실습 자료

이 폴더는 **실습 문서와 조사 도구**만 남아 있습니다. 동작하는 코드는 본성AI v2 로 옮겼습니다.

## 남아 있는 것

| | |
|---|---|
| `자비스_음성비서_macOS_자율완주_프롬프트.md` | 실습 프롬프트(3장에 카카오톡 접근성 제어 설명) |
| `자비스_확장기능_아이디어.md` | 확장 아이디어 |
| `tools/` | 접근성(AX) 트리 덤프·방 열기·파일 받아쓰기 조사 도구 |
| `launchd/` | 상시 실행 템플릿 |

## 옮겨 간 것 (2026-08-25)

| 무엇 | 어디로 | 왜 |
|---|---|---|
| `core/kakao.py` | `~/workspace/bonsung_ai_v2/voice-client/ported/kakao.py` | 카카오톡 제어는 실동작 검증이 끝난 자산이라 버리지 않는다. **아직 아무 데도 안 붙어 있다** — 다음 단계에서 붙인다 |
| `core/brain.py` · `core/voice_in.py` · `core/voice_out.py` · `jarvis.py` | **삭제** | ★고정 5초 녹음 방식의 구버전★이다. 말이 끝났는지를 시간으로 자르면 대화가 아니라 양식 작성이 된다 — 그래서 폐기했다 |

지금 도는 음성 비서는 여기가 아니라 **본성AI v2** 에 있습니다.
켜는 법: `~/workspace/bonsung_ai_v2/voice-client/README.md`
설계: `~/workspace/bonsung_ai_v2/docs/ops/voice-assistant-design.md`
