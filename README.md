# specloop

스펙 주도 한 바퀴(티켓 하나)를 기획→스펙→코딩→사람 결정→맞춤→닫기까지 돌리는 Claude Code 스킬. 공통 핵심 규칙 + 프로젝트 프로필(모노레포·멀티레포)로 어느 저장소에서나 쓴다. **실험 중** (0.1.0).

- 스킬 본문: [skills/specloop/SKILL.md](skills/specloop/SKILL.md)
- 설계 배경: [docs/스펙주도_개발구조_정리_v0.3.md](docs/스펙주도_개발구조_정리_v0.3.md)

## 함께 든 스킬

| 스킬 | 언제 | 부르기 |
|---|---|---|
| [test-prune](skills/test-prune/SKILL.md) | 전체 테스트가 느려 병목일 때. 지키는 동작은 그대로 두고 시간 상위 테스트부터 정리 | `/test-prune` |
| [meeting-notes](skills/meeting-notes/SKILL.md) | 회의 STT로 결정/할 일/미정 중심 회의록 작성 | `/meeting-notes` |
| [review-meeting-notes](skills/review-meeting-notes/SKILL.md) | meeting-notes 6단계에서 새 서브에이전트가 STT와 대조 리뷰 | meeting-notes가 부름 |

meeting-notes의 `stt-glossary.md`(STT 오인식 사전)는 예시 한 줄만 들어 있다. 팀마다 채운다.

## 설치

플러그인으로:

```
/plugin marketplace add https://github.com/Arrayst/specloop.git
/plugin install specloop@specloop
```

플러그인으로 깔면 명령은 `/specloop:specloop start PROJ-123` 형태가 된다. 짧게 `/specloop`으로 쓰려면 clone한 뒤 `skills/specloop` 폴더를 `~/.claude/skills/specloop`으로 링크한다.

```powershell
# Windows (관리자 권한 불필요한 junction)
cmd /c mklink /J "$env:USERPROFILE\.claude\skills\specloop" "<clone 경로>\skills\specloop"
```

## 요구 사항

- Python 3.11+ (표준 라이브러리만), git
- OpenSpec CLI (`npm i -g @fission-ai/openspec`) — 없으면 validate 검사만 건너뜀

## 시작

1. 적용할 저장소에서 `/specloop init` → `.specloop/profile.toml` 생성
2. `/specloop start <티켓 키>` 부터 한 바퀴

## 규칙

- 동작이 바뀌면 `.claude-plugin/plugin.json` 의 `version`을 올린다
- 파일은 UTF-8(BOM 없음)
