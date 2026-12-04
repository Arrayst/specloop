# 팩: aiqe — 실제 화면 E2E 검증

[aiQE](https://github.com/Arrayst/aiQE)로 Scenario를 실제 웹(Playwright)·Android(Appium) 화면에서 돌리고, 블록별 증거(화면·영상·관찰값)를 바퀴에 붙인다.
aiQE는 별도 저장소·별도 설치 그대로 둔다. specloop는 aiQE CLI만 부른다.

| 누가 | 무엇 |
|---|---|
| 에이전트 (AI) | Scenario → aiQE Gherkin 번역, 맞는 binding이 없을 때 추가안, 실패 증거를 보고 원인 가설 |
| aiQE CLI (AI 없음) | `aiqe run` · `--replay` 실행, 증거·`summary.json` |
| `aiqe_junit.py` | `summary.json` → JUnit XML (`.specloop/results/`) |
| specloop | TC 표·관문이 그 JUnit을 Scenario 결과·증거로 읽음 |

## 켜기

프로필에 붙여 넣고 경로만 바꾼다. 경로에 공백이 있으면 안 된다(훅 명령에 그대로 들어간다).

```toml
[[hooks]]
name = "aiqe-prepare"
on = "after:build"
pack = "aiqe"
do = "packs/aiqe/PACK.md 「준비」대로 이 change의 E2E Scenario를 aiQE .feature 로 옮기고 왕복 검사를 통과시킨다"
must_pass = true

[[hooks]]
name = "aiqe-run"
on = "after:build"
pack = "aiqe"
run = "python -m aiqe run --project ../my-app-qe --workspace ../my-app-qe-work --output runs/{change} && python {skill}/packs/aiqe/aiqe_junit.py ../my-app-qe-work/runs/{change} --out .specloop/results/aiqe-{change}.xml"
must_pass = true
```

- `.specloop/results/`는 specloop가 늘 결과로 읽는 곳이다. `.gitignore`에 넣는다.
- aiQE 출력 폴더 위치는 aiQE 설정을 따른다. 위 `runs/{change}`가 실제로 생기는 곳에 맞춰 `aiqe_junit.py` 인자를 고친다.
- 두 번째부터는 AI 없이 같은 블록으로: `--output` 뒤에 `--replay`를 붙인 훅을 따로 두거나, 사람이 `hook <id> build --run --again` 전에 명령을 바꾼다.

## 어떤 Scenario를 E2E로

loop.md 「Scenario」 표 메모에 `E2E`라고 적은 것만. 「자동/수동」은 `자동`으로 둔다(실행기가 돌리므로).
화면에 드러나지 않는 규칙(계산·권한 내부 판단)은 단위 테스트로 충분하다. 사람 눈으로만 판단할 것은 `수동`.

## 준비 (aiqe-prepare)

1. 대상: 이번 change 델타의 Scenario 중 메모에 `E2E`인 것 (`tc --change <id>`로 WHEN/THEN 확인).
2. aiQE 프로젝트 `scenarios/specloop-<change>/`에 Scenario마다 `.feature` 하나.
   - Feature 이름: change id. Scenario 이름: `<SCN ID> <제목>`. 태그 `@SCN-…`.
   - manifest `id`에 **SCN ID를 그대로**. `aiqe_junit.py`가 이 ID로 결과를 잇는다.
3. 문장은 `gherkin/bindings.json`에 **정확히 하나만** 맞게 쓴다. spec의 WHEN/THEN을 그대로 옮기지 말고 화면 동작으로 구체화한다.
   - 맞는 binding이 없으면 새로 만들지 말고 binding·라이브러리 추가안을 review.md 「보고」에 적고, 그 Scenario는 `runnable=false` + `blockedBy`로 둔다(결과는 막힘 → 관문에서 보임).
4. aiQE 가져오기·왕복 검사(`ROUNDTRIP_MISMATCH` 없음)를 통과하면 `hook <id> after:build --mark aiqe-prepare --result 통과`.

## 결과가 가는 곳

| aiQE | JUnit | specloop TC | 다음 |
|---|---|---|---|
| PASS | 통과 | 통과 | — |
| FAIL · ERROR | failure | 실패 | review.md 「보고」에 Scenario·증거 경로·원인 가설(증거를 보고). 원인이 코드면 build로, 기획이면 질문으로 |
| BLOCKED | skipped | skip → 관문 실패 | 환경·데이터 문제인지 review.md 질문 |
| REVIEW_REQUIRED | skipped | skip | 그 Scenario를 「자동/수동」 `수동`으로 바꾸고 「수동 확인」에 증거 경로와 함께 |
| NOT_RUN · COMPILED | skipped | skip | 실행이 안 된 것. 다시 돌린다 |

증거 경로는 `tc.md` 「증거」 칸에 자동으로 들어간다. review.md와 PR 본문에는 실패한 것과 대표 증거만 옮긴다.

## 하지 않는 것

- aiQE 저장소·프로젝트 설정을 이 바퀴에서 고치지 않는다(binding 추가는 제안만).
- 실패를 「통과로 보이게」 바꾸지 않는다. skip·BLOCKED도 관문에서 실패로 남는다.
- 실서버·현장 대상 실행은 하지 않는다. 그건 사람이 정하는 별도 훅(`ask = true`)으로.
