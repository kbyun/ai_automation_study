# 항상 켜져 있게 만들기

```bash
# 1) 템플릿의 __프로젝트경로__ 를 실제 경로로 바꿔 설치
sed "s|__프로젝트경로__|$(pwd)|g" launchd/com.kbyun.jarvis.plist.template \
  > ~/Library/LaunchAgents/com.kbyun.jarvis.plist

# 2) 올리기 (로그인할 때마다 자동으로 뜬다)
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.kbyun.jarvis.plist

# 3) 상태 보기 / 로그 보기
launchctl print gui/$(id -u)/com.kbyun.jarvis | grep -E "state|pid"
tail -f logs/jarvis.log

# 4) 멈추기
launchctl bootout gui/$(id -u)/com.kbyun.jarvis
```

## ★자동 실행하면 손쉬운 사용 권한을 다시 받아야 한다★

터미널에서 실행할 때는 터미널 앱의 권한을 물려받지만, 자동 실행은 그렇지 않다.
**권한 주체가 파이썬 실행 파일 자체**가 되기 때문이다. (마이크 권한은 넘어오지만
손쉬운 사용 권한은 넘어오지 않는다 — 실측 확인)

권한이 없으면 로그에 이렇게 찍힌다. **그 경로를 그대로** 시스템 설정 →
개인정보 보호 및 보안 → 손쉬운 사용 목록에 추가하고 스위치를 켜면 된다.

```
★ 손쉬운 사용 권한이 없다. 카카오톡을 조작할 수 없다.
  아래 항목의 스위치를 켜 주세요:
    /opt/homebrew/Cellar/python@3.12/.../bin/python3.12
```

목록에 추가할 때는 Finder 열기 창에서 `Cmd+Shift+G` 를 눌러 경로를 붙여넣으면 찾을 수 있다.
