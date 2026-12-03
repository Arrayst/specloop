# 단계별 할 일

모든 단계 시작 전: 프로필 확인(`doctor`), core.md 규칙 숙지, 저장소 AGENTS.md·CLAUDE.md 읽기.
지라 상태 변경·댓글, 커밋, 푸시, MR은 **미리보기 → 사용자 승인** 후에만.

---

## init — 프로필 만들기

1. 저장소 배치 파악: `git rev-parse --show-toplevel`, 최상위 폴더, `openspec/` 위치, 빌드 파일(gradle·package.json·pnpm-workspace), 기존 테스트 폴더, 기획 문서 위치.
2. 모노/멀티 판단. 형제 폴더에 다른 코드 저장소가 있고 스펙이 한 곳에 없으면 멀티.
3. `templates/profile.<layout>.toml`을 복사해 `.specloop/profile.toml`로. 실제 경로·명령으로 채운다. 모르는 칸은 비우고 TODO 주석.
4. `[grades]`는 실제 파일로 확인한 glob만. 마이그레이션·보안·외부 연동 폴더를 찾아 `forbidden`에.
5. `openspec/`이 없으면 `openspec init`을 제안(실행은 승인 후).
6. `python -X utf8 "$SL" doctor` 통과 확인 → 사용자에게 프로필 전문을 보여 준다.
7. 멀티레포면 스펙 집 저장소와 각 코드 저장소에 프로필이 따로 있어야 한다고 알린다.

## 1. start — 기획·스펙

1. `new <KEY> --title "<티켓 제목>"`으로 CHG 폴더 생성. 브랜치가 없으면 브랜치 이름을 제안(`feat/<KEY>-요약` 등 프로젝트 규칙).
2. 지라 티켓 읽기(본문·댓글·첨부·연결 티켓). 기획 정본에서 관련 FRD·POL·MSG·CHG를 찾는다. 찾은 문서 ID를 CHG.md 「근거」에.
3. OpenSpec 변경 만들기: `openspec/changes/<key-소문자-요약>/` 에 `proposal.md`, `tasks.md`, `specs/<영역>/spec.md` (ADDED/MODIFIED/REMOVED).
   - Requirement마다 `근거: <기획 ID>` 줄.
   - Scenario 머리줄에 ID: `#### Scenario: SCN-<영역>-<번호> <이름>`. 번호는 기존 최대값 다음(`trace`로 확인).
   - CHG.md 「Scenario」 표에 ID · 표면 · 자동/수동을 적는다.
4. 스펙으로 옮기지 못한 문장 = 결정 필요. CHG.md 「결정 필요」 표에 적고, 각 항목이 건드릴 파일로 `grade` 실행.
5. **`forbidden` 등급 결정이 하나라도 있으면** 여기서 멈추고 사용자에게 A/B로 묻는다. 답을 받기 전엔 2단계로 가지 않는다.
6. `openspec validate <change> --strict` 통과.
7. 보고: Requirement·Scenario 수, 결정 필요(등급별), 다음 명령.

## 2. build — 코딩

1. `tasks.md` 순서대로 구현. 표면별로 프로필 `build`·`test` 명령 사용.
2. 테스트 이름이나 주석에 Scenario ID. 예: JUnit `@DisplayName("SCN-AUTH-0003 로그인 5회 실패 시 잠금")`, vitest `it('SCN-AUTH-0003 로그인 5회 실패 시 잠금', …)`.
3. 정해지지 않은 것은 가정: 코드 `TODO(ASM-<KEY>-n): … | 되돌리기: …` + CHG.md 가정 표 한 행.
4. 내부 구현 선택(agent 등급)은 CHG.md 「결정 로그」에 한 줄.
5. 수시로 `asm --key <KEY>`. 상한 초과·금지 경로 가정이면 즉시 멈추고 review로 넘어간다.
6. 끝나면 `check --stage build --key <KEY>`(결과 파일이 있으면 `--results`).

## 3. review — 사람 결정

1. 질문 전에 기획 정본을 한 번 더 찾는다. 답이 있으면 질문 대신 인용으로 닫는다.
2. `REVIEW.md` 채우기 (템플릿 그대로):
   - 질문마다: 무엇을 정하나 · A / B (· C) · 추천과 근거 · 지금 가정 · 영향 Scenario · 등급
   - `fast` 등급 변경 목록(사후 확인용)
   - 가정 표 요약
3. 사용자에게 REVIEW.md 경로와 질문 수를 알리고 **멈춘다.** 제시 시각을 CHG.md 측정 표에.
4. 답이 오면 REVIEW.md 「답」 칸과 CHG.md 가정 표 상태(승인/기각)를 갱신하고 받은 시각을 적는다.

## 4. align — 맞춤

1. 답대로 스펙·코드 수정. 기각된 가정은 「되돌리는 법」대로 되돌린다.
2. 승인된 가정의 `TODO(ASM-…)` 줄 삭제.
3. 같은 브랜치에서 아카이브: `openspec archive <change> --yes` → `openspec/specs/` 반영 확인.
4. 테스트 실행 후 `check --key <KEY> --results <결과 glob>` (merge 단계 기준).
5. 실패하면 고치고 다시. 같은 관문이 3번 연속 실패하면 원인과 함께 보고하고 멈춘다.
6. 쓸데없는 실패(검사가 틀린 경우)는 CHG.md 측정 표에 적는다. 검사 스크립트는 고치지 않는다.

## 5. close — 닫기

1. MR 본문을 `templates/MR.md`로 작성: CHG, 근거 ID, Scenario 표, 관문 세 칸, 가정 0건 확인, 수동 확인 목록.
2. 기획 저장소에 `<!-- SPEC:AUTO … -->` 절이 있으면 `render-plan`으로 미리보기 → 승인 후 `--write`, 기획 저장소 쪽 변경은 별도 MR.
3. 멀티레포: CHG에 묶인 표면별 MR 목록과 연계 시험 항목을 CHG.md 「닫기」에. 모두 머지·통과해야 닫힘.
4. 배포했으면 환경·리비전·시각을 CHG.md 「배포 기록」에.
5. 측정 표 마무리, 지라 상태 변경은 미리보기 → 승인.
6. 커밋·푸시·MR 생성은 사용자 승인 후. 머지는 사람.

## go — 1→3 연속

start → build → review를 이어서 한다. 1단계 5번(가정 금지 결정)에서만 중간에 멈춘다.

## hotfix

`hotfix <KEY>` 실행 → CHG.md에 핫픽스 표시와 기한. 기한 안에 start부터 정상 절차로 스펙·아카이브를 맞춘다.
