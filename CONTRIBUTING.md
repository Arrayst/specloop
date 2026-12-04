# 기여하기

specloop에 관심 가져 주셔서 고맙습니다. 이슈, 어댑터, 문서 수정, 코드 모두 환영합니다.

## 어디에 무엇을

| 하고 싶은 것 | 어디로 |
|---|---|
| 버그 신고 | [Issues → 버그](../../issues/new?template=bug_report.yml) |
| 기능·규칙 제안 | [Issues → 제안](../../issues/new?template=feature_request.yml) |
| 트래커 어댑터 추가 (Linear, Redmine…) | [Issues → 어댑터](../../issues/new?template=adapter.yml) 또는 바로 PR |
| 팩 추가 (다른 E2E 도구, 보고서 형식…) | 바로 PR. `skills/specloop/packs/<이름>/PACK.md` + 필요하면 스크립트·테스트 |
| 질문·사용 경험 공유 | Discussions (켜져 있으면) 또는 Issues |

## 무엇이 어디에 있나

```text
skills/specloop/
├─ SKILL.md              # 에이전트가 읽는 본문 (명령·반드시 지킬 것)
├─ references/
│  ├─ core.md            # 공통 규칙 — 프로필로 끌 수 없는 것
│  ├─ stages.md          # 단계별 절차와 끝 조건
│  ├─ profile.md         # 프로필 형식
│  └─ integrations.md    # 트래커 어댑터·호스팅·CI
├─ scripts/specloop.py   # 기계 검사 (Python 3.11+, 표준 라이브러리만)
├─ packs/<이름>/         # 켜는 사람만 쓰는 묶음: PACK.md(지침·프로필 조각) + 선택 스크립트
└─ templates/            # loop·review·PR·프로필 템플릿
tests/                   # specloop.py · 팩 테스트
docs/                    # 설계 배경
```

## 바꿀 때 원칙

1. **핵심은 OpenSpec과 git만 안다.** 특정 트래커·호스팅·언어·도구에 묶이는 것은 어댑터·프로필·**팩**으로 뺀다. 본체에 넣을지 망설여지면 팩이다.
2. **규칙(core.md)과 검사(specloop.py)는 같이 바뀐다.** 규칙을 바꾸면 검사도, 검사를 바꾸면 규칙도 맞춘다. 문서에만 있고 검사가 없는 규칙은 「에이전트 지침」이라고 분명히 적는다.
3. **본체 스크립트는 표준 라이브러리만.** 외부 패키지가 필요하면 팩 스크립트로 두고, 없을 때 설치 안내를 내며 테스트는 건너뛰게 한다. 본체가 필요로 하는 외부 도구는 OpenSpec CLI와 git뿐이다.
4. **파일은 UTF-8(BOM 없음).** 스크립트가 파일을 쓸 때는 `write_utf8`을 쓴다(줄바꿈을 건드리지 않는다).
5. **절차를 늘리는 변경은 근거를 같이.** 사람이 들이는 시간이 늘어나는 규칙은 무엇을 막는지, 그 비용이 얼마인지 PR에 적는다(core.md §9 멈출 기준).

## 개발

```bash
git clone https://github.com/Arrayst/specloop.git
cd specloop
npm i -g @fission-ai/openspec          # 없으면 OpenSpec 통합 테스트만 건너뜀
python -X utf8 -m unittest discover -s tests -v
```

스킬을 바로 써 보려면 `skills/specloop`를 `~/.claude/skills/specloop`로 링크한다(README 「설치」).

## PR

- 하나의 PR에는 하나의 이야기. 리팩터와 동작 변경은 나눈다.
- 동작이 바뀌면 테스트를 같이 넣는다. 버그 수정은 그 버그를 재현하는 테스트부터.
- `CHANGELOG.md`의 `## 다음` 아래에 한 줄.
- 버전은 메인테이너가 릴리스 때 올린다(`.claude-plugin/plugin.json` + 태그 `vX.Y.Z`).

## 릴리스 (메인테이너)

1. `CHANGELOG.md`의 `## 다음`을 `## X.Y.Z — 날짜`로
2. `.claude-plugin/plugin.json`의 `version`
3. 태그 `vX.Y.Z` push → CI 예시들이 이 태그로 스크립트를 받는다

## 행동 규범

서로 존중합니다. 사람이 아니라 코드와 규칙을 비판합니다. 문제가 생기면 메인테이너에게 알려 주세요.
