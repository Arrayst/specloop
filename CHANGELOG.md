# 변경 기록

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르고, 버전은 [SemVer](https://semver.org/lang/ko/)를 따릅니다. 1.0 전에는 마이너 버전에서도 호환이 깨질 수 있습니다.

## 다음

본체는 작게(끝 조건 검사 + 훅), 무거운 것은 켜는 사람만 쓰는 **팩**으로.

### 추가
- `stage`가 **끝 조건을 검사**한다. 못 채우면 단계를 올리지 않는다. `--check`(확인만), `--force --why`(사람이 넘길 때, 결정 로그에 남음)
- **훅** `[[hooks]]`: 단계 앞뒤(`before:`·`after:`)에 `run`(셸) · `do`(지시) · `skill`(스킬)을 꽂는다. `ask`(승인 후 실행), `must_pass`(통과해야 단계 끝). `hook` 명령으로 목록·실행·기록, loop.md 「훅 기록」
- **단계 교체** `[stages.<단계>] use`: 단계를 내 스킬·문서로 실행. 끝 조건 검사는 그대로
- **팩** `packs/<이름>/PACK.md`: `aiqe`(aiQE로 실제 화면 E2E + 증거), `qa-xlsx`(Scenario ↔ QA 체크리스트 xlsx, 사람 칸 보존, 수동 결과 가져오기)
- `.specloop/results/**/*.xml`을 늘 결과로 읽는다. 테스트 파일에 ID가 없어도 결과 이름에 ID가 있으면 TC로 잇는다(E2E). `<property name="evidence">` → `tc.md` 「증거」 칸
- 수동 확인 결과 `P`·`F`·`B`·`N/A`. `F`는 G3 실패

### 바뀜
- `stage`가 끝 조건 미충족이면 종료 코드 1 (전에는 무조건 기록)

## 0.2.0 — 2026-12-03

한 바퀴의 단위를 지라 티켓에서 **OpenSpec change**로 바꿨습니다. 트래커·호스팅은 붙여 쓰는 것이 됐습니다.

### 바뀜 (호환 깨짐)
- 바퀴 = OpenSpec change 하나. 바퀴 기록이 `.specloop/changes/<KEY>/CHG.md·REVIEW.md`에서 `openspec/changes/<id>/loop.md·review.md`로 옮겨졌고 archive 때 함께 옮겨진다
- 가정 ID: `ASM-<KEY>-n` → `ASM-<change-id>-n`
- 스크립트 옵션 `--key` → `--change`. `new`는 change id(kebab-case)를 받는다. 티켓 키는 `--ref`로
- 프로필: `[ids] ticket`·`[jira]` 삭제, `[tracker]` 추가, `gates.base` 기본값 `origin/main`
- OpenSpec CLI 필수. 없으면 `doctor` 실패, `check`는 판정 불가(종료 코드 2)
- MR 템플릿 → `PR.md` (호스팅 중립)

### 추가
- `tc` 명령: change 델타의 Scenario ↔ 테스트 ↔ JUnit 결과 표를 `tc.md`로 생성. 테스트 없는 Scenario의 WHEN/THEN을 보여 준다
- `stage` 명령과 loop.md `단계`·`다음` 칸, `/specloop resume`: 다른 사람·세션이 이어받기
- review.md 「보고」·「의견」·「스펙·기획 반영 제안」, loop.md 「반영 기록」
- 트래커 어댑터 계약과 내장 어댑터 `jira`·`github`·`gitlab` (`references/integrations.md`)
- 단계별 끝 조건 (`references/stages.md`)
- 새 capability 델타에 `## Purpose`를 쓰라는 규칙 (없으면 archive 뒤 `validate --strict` 실패)
- LICENSE(MIT), CONTRIBUTING, 이슈·PR 템플릿, GitHub Actions 테스트
- 실제 OpenSpec CLI로 change → archive → check까지 도는 통합 테스트
- `trace`가 영역별 마지막 Scenario 번호를 보여 준다

### 고침
- Windows에서 `render-plan --write`가 CRLF 기획 문서를 `\r\r\n`으로 망가뜨리던 문제
- Scenario ID를 부분 문자열로 찾아 `SCN-AUTH-001`이 `SCN-AUTH-0012` 테스트에 맞던 문제
- 프로필 템플릿의 `nonfunctional`이 `[gates]` 표 안으로 들어가던 문제
- `profile.md` 예시 glob이 저장소 루트 기준이 아니던 문제

## 0.1.0 — 2026-12-03

첫 공개.
