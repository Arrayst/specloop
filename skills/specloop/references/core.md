# 공통 핵심 규칙 (모든 프로젝트 고정)

프로젝트마다 다른 값은 `.specloop/profile.toml`에 둔다. 여기 있는 규칙은 프로필로 끄지 못한다(숫자만 조정 가능).

## 0. 바퀴의 단위

- **한 바퀴 = OpenSpec change 하나.** id는 OpenSpec과 같은 kebab-case (`add-login-lock`).
- 바퀴 기록은 change 폴더 안에 둔다. archive 때 change와 함께 `openspec/changes/archive/<날짜>-<id>/`로 옮겨진다.

| 파일 | 누가 쓰나 | 내용 |
|---|---|---|
| `proposal.md` · `tasks.md` · `design.md` · `specs/` | OpenSpec (propose) | change 본문 |
| `loop.md` | 에이전트 | 단계·다음, 근거, Scenario, 결정 필요, 가정, 반영 기록, 수동 확인, 훅 기록, 측정 |
| `review.md` | 에이전트가 보고, **사람이 답** | 보고, 질문, 자유 의견, 스펙·기획 반영 제안 |
| `tc.md` | `specloop tc --write` (생성물) | Scenario ↔ 테스트 ↔ 실행 결과 표 |

- 이슈 트래커(지라·GitHub·GitLab…)의 키·링크는 `loop.md`의 `참조:`에 적을 뿐, 규칙은 트래커를 모른다. 붙이는 법은 [integrations.md](integrations.md).

## 1. 정본 — 사실 종류별 한 방향

| 사실 | 정본 | 반대쪽 |
|---|---|---|
| 목적·사용자·화면 흐름·정책 근거 | 기획 (사람) | 스펙은 기획 ID만 적는다 |
| 문구(MSG)·정책 값 | 기획 / 표 데이터 | 스펙·코드는 ID로 참조 |
| 동작 (Requirement·Scenario) | **스펙** (사람 승인 순간부터) | 기획의 「현재 동작」 절은 `render-plan`으로 생성. 손으로 안 고친다 |
| 시험 (TC) | **Scenario ID를 적은 테스트** | `tc.md`는 생성물 |
| API 계약 | 코드에서 생성한 OpenAPI | 웹 타입·클라이언트·목업은 생성물 |
| 화면 디자인 | 디자인 파일 + 버전 | Scenario에 화면 상태 ID |

기획과 스펙이 어긋나면: 승인 전이면 기획이 이긴다. 승인 뒤 동작은 스펙이 이기고, 기획 쪽은 `render-plan`이나 승인받은 반영 제안으로 따라온다. 기획의 목적·정책 근거와 스펙이 충돌하면 고치지 말고 결정 필요로 올린다.

## 2. ID 문법

| 종류 | 형식 (기본값, 프로필에서 정규식 변경 가능) | 어디에 |
|---|---|---|
| 바퀴 | OpenSpec change id `add-login-lock` | change 폴더, 브랜치 이름(권장), 가정 ID |
| 기획 | `FRD-AUTH-0001`, `POL-…`, `MSG-…` | 기획 문서, Requirement 본문 `근거:` 줄 |
| Requirement | OpenSpec `### Requirement: <이름>` | 스펙 |
| Scenario | `SCN-<영역>-<번호>` 예: `SCN-AUTH-0003` | `#### Scenario: SCN-AUTH-0003 로그인 5회 실패 시 잠금` 머리줄, 테스트 이름·주석 |
| 가정 | `ASM-<change-id>-<n>` 예: `ASM-add-login-lock-1` | 코드 `TODO(ASM-add-login-lock-1)`, loop.md 가정 표 |

Requirement 본문에는 `근거: FRD-…, POL-…` 한 줄을 둔다. 연결은 **기획 ID ↔ Requirement**까지만 손으로 잇고, Scenario ↔ 테스트는 테스트에 ID를 적어서 잇는다.

## 3. 결정 등급 — 파일 경로로 판정

| 등급 | 기본 대상 (프로필 `[grades]`) | 처리 |
|---|---|---|
| `forbidden` 가정 금지 | DB 마이그레이션, API 요청·응답·오류 코드, 권한·인증, 외부 연동, 금액·법적 문구, 개인정보 | 1단계에서 사람이 확정하기 전엔 그 경로를 고치지 않는다 |
| `human` 사람 결정 | 화면 동작, 사용자가 보는 문구, 검증 규칙 | 가정으로 진행 가능. 미승인 가정이 남으면 merge 관문 실패 |
| `fast` 빠른 길 | 화이트리스트(문구 표 오타, 검증용 설정, 내부 상수) | 검토 문서에 묶어 사후 확인 |
| `agent` 에이전트 결정 | 그 밖 (밖에서 보이는 결과가 같은 내부 구현) | loop.md 결정 로그에만 기록 |

- 한 파일이 여러 등급에 걸리면 무거운 쪽(forbidden > human > fast > agent).
- 에이전트가 붙인 등급보다 `grade` 결과가 이긴다.

## 4. 가정 (ASM)

코드에 한 줄:

```
// TODO(ASM-add-login-lock-1): 잠금 시간 30분으로 가정 | 되돌리기: AuthProperties.lockMinutes
```

loop.md 가정 표에 같은 ID로 한 행: `ID | 무엇을 가정 | 되돌리는 법 | 영향 Scenario | 상태(대기/승인/기각) | 날짜`.

- 바퀴당 상한 `gates.asm_cap`(기본 3). 넘으면 멈추고 검토 문서를 먼저 낸다.
- `forbidden` 경로 파일에 `TODO(ASM` 이 있으면 실패.
- 「되돌리기:」가 없으면 실패. 못 적으면 사람 결정 등급으로 올린다.
- 만료 `gates.asm_expiry_days`(기본 5영업일). 지나면 `status`가 경고하고 새 바퀴 시작 전에 먼저 처리.
- 다른 바퀴는 미승인 가정에 기대지 못한다.
- 승인되면 코드의 `TODO(ASM-…)` 줄을 지우고 가정 표 상태를 `승인`으로.

## 5. TC — 자동 구축과 관리

- **구축:** build 단계에서 change 델타의 Scenario(ADDED·MODIFIED)마다 테스트를 하나 이상 쓴다. 테스트 이름이나 주석에 Scenario ID를 적는다. WHEN/THEN이 테스트의 재료다(`tc`가 테스트 없는 Scenario의 WHEN/THEN을 보여 준다).
- **관리:** `tc --write`가 `tc.md`를 다시 만든다. 손으로 고치지 않는다. Scenario가 바뀌면(align) 테스트도 같이 고치고 `tc.md`를 다시 만든다.
- **E2E·외부 실행기:** 테스트 파일에 ID가 없어도 JUnit 결과의 testcase 이름에 Scenario ID가 있으면 그 Scenario의 TC로 본다. 팩(aiqe 등)은 결과를 `.specloop/results/`에 두고, `<property name="evidence">`의 증거 경로가 `tc.md` 「증거」 칸에 들어간다.
- **수동 TC:** 기계가 못 보는 것만(실서버, 휴대폰 문자, 소리, 현장 장비). loop.md 「Scenario」 표에 `수동`으로 표시하고 「수동 확인」 표 결과에 `P`(통과) · `F`(실패, 관문 실패) · `B`(막힘, 대기) · `N/A`(제외)를 남긴다. QA 시트를 쓰면 qa-xlsx 팩이 이 표를 채운다.
- REMOVED된 Scenario는 TC가 필요 없다. 그 ID를 적은 테스트는 지우거나 고친다(`trace`가 「스펙에 없는 Scenario ID를 적은 테스트」로 보여 준다).
- 비기능(성능·보안·접근성·로그)은 Scenario로 떨어지지 않으므로 프로필 `nonfunctional` 체크리스트로.

## 6. CI 관문 — 처음엔 셋

| 관문 | 실패 조건 |
|---|---|
| G1 아카이브 누락 | 진행 중 change(`openspec/changes/<id>/`)가 브랜치에 남아 있다. 스펙 변경분이 있는데 기준본(`openspec/specs/`) 반영이 없다. `openspec validate --all --strict` 실패 |
| G2 스펙 없는 동작 변경 | 프로필의 동작 파일(`behavior`)이 바뀌었는데 스펙·테스트·스펙 lock 변경이 0 |
| G3 시나리오 실행 | 바퀴의 Scenario에 테스트가 없음 / 결과 파일에서 실패·skip·미실행 / 수동 확인 F / merge 단계에 미승인 가정 |

`--stage build`는 G1·미승인 가정·수동 대기·막힘을 경고로만, `--stage merge`(기본)는 실패로 친다.
OpenSpec CLI가 없으면 판정 불가(종료 코드 2). 검사 스크립트와 프로필의 `[gates]`는 구현 에이전트가 같은 PR에서 고치지 않는다(CODEOWNERS 권장).

나중에 수치 보고 추가: 테스트 무력화 감지, 「수동」 비율 상한, OpenAPI 계약 행동 검증, 문구 일치, 다른 모델의 교차 감사.

## 7. 사람과 주고받기 — review.md 하나

- 에이전트는 review.md에 **보고**(무엇을 만들었나, TC 현황, 확인해 볼 곳)와 **질문**(A/B, 추천과 근거, 지금 가정, 영향 Scenario)을 쓴다.
- 사람은 같은 파일의 「답」 칸과 「의견」 칸에 쓴다. 의견은 질문 밖의 무엇이든 된다.
- align은 답·의견을 하나도 빠짐없이 처리한다. 반영한 것은 loop.md 「반영 기록」에, 스펙·기획 변경이 필요한 것은 review.md 「스펙·기획 반영 제안」에 올린다.
- 질문 전에 기획을 다시 찾는다. 답이 이미 있으면 질문하지 말고 인용한다.
- 사람은 하루 한 번 정해진 시간에 답하는 것을 권한다. 기다린 시간을 loop.md 측정 표에 적는다.

## 8. 자가개선

버그의 원인 값: `스펙 빠짐` / `에이전트 오독` / `코드 실수` / `현장·환경` / `미분류·복합`.
같은 원인이 반복되면 버그가 아니라 원인을 만든 장치를 고친다: 1단계 체크 항목, 스킬·AGENTS.md, Scenario·테스트, 배포 체크리스트.
트래커를 쓰면 원인 칸을 거기 두고 집계한다(어댑터 몫).

## 9. 측정과 멈출 기준

loop.md 측정 표: 에이전트 시간, 사람 검토·기록 시간, 승인 대기, 가정 수, 재작업 횟수, 관문이 잡은 어긋남, 쓸데없는 관문 실패.
절차 비용이 개발 시간의 20%를 넘거나 관문 실패의 절반 이상이 쓸데없는 실패면 규칙을 줄인다.

## 10. 핫픽스

절차를 건너뛰어도 된다. `hotfix <change-id>`로 등록하고 기한(기본 3영업일) 안에 스펙·archive로 정리. 기한이 지나면 `status`가 새 바퀴 시작을 막으라고 보고한다.
