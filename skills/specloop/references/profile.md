# 프로젝트 프로필 `.specloop/profile.toml`

저장소마다 파일 하나. 공통 규칙(core.md)은 바꾸지 못하고, 경로·명령·숫자·어댑터만 정한다.
템플릿: `templates/profile.mono.toml`, `templates/profile.multi.toml`.

## 모노레포 vs 멀티레포

| 항목 | 모노레포 (`layout = "mono"`) | 멀티레포 (`layout = "multi"`) |
|---|---|---|
| 표면 | 폴더 (`server/`, `web/`) | 저장소마다 프로필, 그 저장소의 표면만 적는다 |
| 스펙 집 | 이 저장소 `openspec/` | 한 곳(`spec.home`)에 두고, 코드 저장소는 `spec.lock_file`에 스펙 커밋 SHA 고정 |
| 바퀴 기록 | `openspec/changes/<id>/loop.md` … | 스펙 집의 `openspec/changes/<id>/` |
| G1 아카이브 | 이 저장소에서 검사 | 스펙 집 저장소에서 검사 (`spec.home = "."`인 곳) |
| G2 | 동작 파일 변경 → 스펙·테스트 변경 필요 | 동작 파일 변경 → 테스트 또는 lock 변경 필요 |
| G3 | change 델타의 Scenario 전부 | loop.md 「Scenario」 표에서 이 저장소 표면 것만 |
| 닫기 | PR 하나 | 바퀴에 묶인 모든 PR 머지 + 연계 시험 |

## 항목

```toml
name = "project-name"
layout = "mono"            # mono | multi
strength = "full"          # full | light  (light: G3 결과 파일 없으면 경고만, 가정 상한 5)
nonfunctional = ["응답 2초 이내", "개인정보 로그 금지"]   # 비기능 체크리스트

[ids]                       # 정규식. 생략하면 기본값
plan     = '(?:FRD|POL|MSG|EVT)-[A-Z0-9]+-\d{3,4}'
scenario = 'SCN-[A-Z0-9]+-\d{3,4}'
scenario_required = true   # false: ID 없는 Scenario 는 관문 실패 대신 「TC 표에서 빠졌다」 한 줄

[spec]
home = "."                 # 스펙 집 경로. 이 저장소면 "."
openspec_dir = "openspec"
lock_file = ""             # 멀티레포 코드 저장소: ".specloop/spec.lock"

[plan]                      # 선택. 기획 문서가 있으면
root = "docs/plan"         # 기획 경로(상대·절대). render-plan 대상
ref = ""                   # 기획이 별도 git 저장소면 정본 브랜치(예: "origin/main"). 체크아웃 상태와 상관없이 그 ref 를 읽는다
globs = ["**/*.md"]
scenario_source = "spec"   # Scenario 정본: spec(기본, 스펙이 곧 정본) | plan(기획 문서) | both
scenario_keywords = ["Scenario"]   # 기획 문서에서 Scenario 줄을 알아보는 말 (다른 언어 Gherkin 이면 추가)
step_keywords = {}         # 선택: 다른 언어 Gherkin 단계 말. 영어(Given·When·Then·And·But)에 더한다. 예: { given = ["조건"], when = ["만일"], then = ["그러면"], and = ["그리고"] }
merged_pattern = ""        # 선택: 본문이 「S16 으로 합쳤다」뿐인 기획 Scenario 를 빈칸이 아니라 「합침·없앰」으로 (예: '합쳤다|merged into')

[tracker]                   # 선택. 이슈 트래커를 붙일 때 (integrations.md)
kind = "jira"              # jira | github | gitlab | 직접 만든 이름
adapter = ""               # 직접 만든 어댑터 파일 (예: ".specloop/adapters/linear.md")

[[surfaces]]
name = "server"
root = "server"            # 모노레포 폴더. 멀티레포면 "."
behavior = ["server/src/main/**/controller/**", "server/src/main/**/dto/**"]   # 저장소 루트 기준
tests = ["server/src/test/**"]
build = "cd server && ./gradlew build -x test"   # 저장소 루트에서 실행
test = "cd server && ./gradlew test"
results = ["server/build/test-results/**/*.xml"]   # JUnit XML
# scenario_hint = ["FRD-SRV-\\d+"]   # 선택: loop.md 「표면」 칸이 없는 change 에서 Scenario ID 로 이 표면을 추정 (check 결과 줄의 「ID 0 표면」 구분용)

[grades]
forbidden = ["**/db/migration/**", "**/security/**"]
human = ["**/messages/**"]
fast = []

[gates]
asm_cap = 3
asm_expiry_days = 5
hotfix_days = 3
base = "origin/main"       # check 기본 비교 대상
validate = "touched"       # G1 openspec validate 범위: touched(이번 diff 가 건드린 change·spec) | all
validate_ratchet = true    # 기준(base)에도 있던 validate 문제는 빼고 이번에 새로 생긴 것만 실패
archive = "same_pr"        # same_pr(코드와 같은 PR 에서 archive) | after_merge(머지·QA 뒤 따로 몰아서)
archive_days = 14          # after_merge: 닫힌 뒤 아카이브 안 된 바퀴가 시작부터 이 영업일을 넘으면 status 가 알린다
legacy_changes = []        # 스펙을 openspec/specs/ 가 아니라 아직 안 닫은 change 안에 두는 저장소: 그 change 이름 glob (예: ["old-*"])
```

- **모든 glob(`behavior`·`tests`·`results`·`[grades]`)과 명령은 저장소 루트 기준이다.** 표면 `root`는 그 표면의 폴더를 알려 주는 값일 뿐, glob 앞에 붙지 않는다. 모노레포면 glob에 `server/`처럼 폴더를 직접 쓴다.
- TOML에서는 `[표]` 머리줄 아래에 쓴 키가 그 표에 들어간다. 최상위 키(`name`·`layout`·`strength`·`nonfunctional`)는 맨 위에 둔다.
- 테스트 결과는 **JUnit XML**로 읽는다. 대부분의 러너가 낼 수 있다 (Gradle·Maven 기본, vitest `--reporter=junit`, jest `jest-junit`, pytest `--junitxml`, go `gotestsum --junitfile`). JUnit을 바로 못 내는 러너는 변환기를 끼운다(Flutter `flutter test --machine | tojunit`, Dart `junitreport`). `test` 명령에 그 변환까지 적는다.
- `--results`는 프로필 `results`에 **더한다**(`--only-results`면 대신한다).
- `results`(와 `--results`)는 저장소 루트 기준 glob이지만, **절대 경로**(`C:/…`, `//host/…` UNC, `/…`)면 그대로 읽는다. 저장소 밖(WSL 홈·CI 산출물)에 결과가 생기면 절대 경로로, PC마다 다르면 `profile.local.toml`에.
- glob: `**`는 여러 폴더, `*`는 한 폴더 안. 경로 구분은 `/`.
- `.specloop/results/**/*.xml`은 `results`에 안 적어도 늘 결과로 읽는다. E2E 실행기·팩이 JUnit을 여기에 둔다. `.gitignore`에 넣는다.
- `doctor`가 프로필을 읽고 Python·OpenSpec CLI·경로·정규식·어댑터 파일·훅의 팩을 본다. 모르는 키와 표 안으로 잘못 들어간 최상위 키(`[tracker]` 아래 `nonfunctional` 등 — 읽히지 않는다)도 알린다. 등급별로 동작 파일의 몇 %인지 보여 주고, 절반 넘게 `forbidden`이면 경고한다.
- `build`·`test`는 사람·에이전트가 읽는 참고 명령이다. 스크립트가 실행하지 않는다. WSL·컨테이너처럼 환경이 필요하면 그대로 적는다(`bash scripts/run-tests-in-wsl.sh`).
- Python 3.11 이상. Windows에서 `python`이 스토어 바로가기로 걸리면 `py -3.11`로 실행한다.
- `.specloop/trace-index.json`은 `trace`가 만드는 생성물이다. `.gitignore`에 넣는다.

### 이미 코드가 많은 저장소에 들일 때 — 기준선과 ID 후보

- `trace baseline`: 지금의 고아(테스트 없는 Scenario, 근거 없는 Requirement, 아무도 맡지 않은 기획 Scenario…)를 `.specloop/trace-baseline.json`에 적는다. **커밋해서 팀이 같이 쓴다.** 그 뒤 `trace orphans`·`plan-gaps`는 기준선 이후 새로 생긴 것만 나열하고 도입 전 빚은 숫자로만 보여 준다(`--all`이면 전부). 관문(G3)은 원래 이번 바퀴의 Scenario만 보므로 기준선과 상관없다.
- `trace id-candidates [경로]`: Scenario ID가 없는 테스트 파일마다, git 기록에서 **같은 커밋에 함께 바뀐 change**와 그 Scenario를 후보로 보여 준다. change가 Scenario ID 대신 기획 문서 ID만 적었으면 그 문서의 Scenario를 보여 준다. 이름 문자열은 맞추지 않는다(틀린 연결을 만든다). 확정은 사람이 한다: 맞는 ID를 테스트 이름·주석에 적는다.

### PC마다 다른 값 — `profile.local.toml`

`.specloop/profile.local.toml`(커밋하지 않는다, `.gitignore`)이 있으면 프로필 위에 덮는다. 표는 키별로, `[[surfaces]]`는 `name`이 같은 것끼리, 나머지 배열은 통째로 바뀐다. 환경 변수 `SPECLOOP_PLAN_ROOT`는 `[plan] root`를 덮는다.

```toml
# .specloop/profile.local.toml — 이 PC에서만
[plan]
root = "D:/work/plan-repo"
[[surfaces]]
name = "server"
results = ["//wsl.localhost/Ubuntu/home/me/build/test-results/**/*.xml"]
```

### 아카이브 시점 — `archive`

기본(`same_pr`)은 코드와 같은 PR에서 archive한다. 스펙 기준본이 코드와 늘 같이 움직여서 가장 단순하다.
머지 뒤 QA(로컬·개발 서버 손 확인, 버그 수정)가 같은 change에 계속 붙는 팀은 `after_merge`로 둔다.
- G1이 「아카이브 안 됨」·「기준본 반영 없음」을 묻지 않는다(validate는 그대로). align 끝 조건에서도 archive를 빼고, QA가 끝나면 따로 archive한다.
- `status`가 닫혔는데(5-close) 아카이브 안 된 바퀴와 가장 오래된 것을 보여 주고, `archive_days`를 넘으면 알린다.
- 머지 뒤 QA 수정처럼 **한 브랜치가 여러 바퀴를 고치면** `check --change a,b,c`로 그 바퀴들의 Scenario를 함께 본다. 스펙은 안 고치고 코드·테스트만 고친 바퀴는 `check`가 「바뀐 테스트의 Scenario ID로 추정한 change」로 알려 준다(확정은 `--change`).

### 스펙이 진행 중 change 안에 사는 저장소 — `legacy_changes`

출시 전까지 스펙을 `openspec/specs/` 가 아니라 아직 안 닫은 change 안에 두고, 그 change 의 `spec.md` 를 그 자리에서 고치는 저장소가 있다(델타로는 「기존 문장을 고침」을 못 쓴다).
이때 G1 이 diff 가 건드린 change 를 모두 「이번에 닫아야 할 바퀴」로 봐서, 내 바퀴가 아닌 옛 change 가 「아카이브되지 않았다」로 걸린다.
`[gates] legacy_changes = ["이름-glob", ...]` 에 그 옛 change 이름을 적으면 G1 의 「아카이브 누락」·「기준본 반영 없음」 계산에서 뺀다. 이번 바퀴 change 는 그대로 닫아야 한다.
- validate 는 그대로 한다(기준에도 있던 문제는 래칫이 빼므로, 고치다 새로 깨뜨린 것만 걸린다).
- glob 은 change 폴더 이름에만 맞춘다(경로 아님). `archive/` 아래는 해당 없음.

### Scenario ID — 기존 체계를 그대로

`[ids] scenario`는 정규식이고 Scenario 줄 **어디에 있어도** 찾는다(맨 앞일 필요 없다). 기존 저장소가 `#### Scenario: 이름 (@REQ-12-S3)`처럼 쓰고 있으면 정규식만 그 표기로 바꾼다. 테스트에는 같은 ID를 적는다.

### Scenario 정본이 기획 문서일 때 — `scenario_source`

| 값 | 쓰는 곳 | TC 표의 Scenario |
|---|---|---|
| `spec` (기본) | 스펙이 곧 정본. 대부분의 저장소 | change 델타의 Scenario |
| `plan` | 기획 문서(PRD·FRD·`.feature`)에 Scenario와 ID가 있고, 스펙은 그 ID를 인용한다 | change 폴더 md(델타·loop.md 「Scenario」 표 등)가 적은 기획 Scenario ID. 델타 Scenario에 ID가 없어도 된다 |
| `both` | 둘 다 | 둘을 합친다 |

기획 문서에서 Scenario는 `Scenario:`(키워드는 `scenario_keywords`) 줄로 찾고, ID는 그 줄이나 바로 위 태그 줄(`@ID`)에서 찾는다. 마크다운 제목(`#### Scenario:`)도 Gherkin(`Scenario:` + 위 태그)도 된다.

`trace plan-gaps [ID 접두·경로]`는 `scenario_source`와 상관없이 기획 문서 Scenario 중 **어떤 change·스펙에도, 어떤 테스트에도 걸리지 않은 것**을 보여 준다(아무도 맡지 않은 기획).

예 — 기획 저장소가 따로 있고 한국어 Gherkin으로 쓰는 경우:

```toml
[ids]
scenario = '(?:FRD|POL)-[A-Z0-9]+-\d{4}-S\d+'
[plan]
root = "../plan-repo"                      # PC마다 다르면 profile.local.toml·SPECLOOP_PLAN_ROOT
ref = "origin/develop"                     # 기획 정본 브랜치 (작업 트리가 다른 브랜치여도)
scenario_source = "plan"
scenario_keywords = ["Scenario", "시나리오"]
```

## 꽂아 쓰기 — 훅·단계 교체·팩

본체(단계 순서, loop.md·review.md·tc.md, ID, 끝 조건, 관문, 승인 규칙)는 그대로 두고, 그 사이에 내 것을 꽂는다.

```toml
[stages.build]
use = "my:apply"           # 이 단계를 내 스킬(또는 md 경로)로 실행. 끝 조건 검사는 그대로

[[hooks]]
name = "gitlab-ci"         # 생략하면 "after:build#1" 같은 이름
on = "after:build"         # before:<단계> | after:<단계>   단계: start build review align close
run = "glab ci run -b {branch}"    # run(셸 명령) · do(에이전트에게 주는 지시 한 줄) · skill(스킬 이름) 중 하나
ask = true                 # 실행 전 사용자 승인 (기본 false). 밖으로 나가는 것은 true
must_pass = true           # 통과(또는 --mark 통과)해야 그 단계를 끝낼 수 있다 (기본 false)

[[hooks]]
on = "after:review"
do = "지라 {ref}에 review.md 링크와 질문 수를 댓글로 단다"
ask = true

[[hooks]]
on = "after:build"
pack = "qa-xlsx"           # 팩 지침(packs/qa-xlsx/PACK.md)을 따르는 훅. doctor 가 팩이 있는지 본다
run = "python -X utf8 {skill}/packs/qa-xlsx/qa_xlsx.py export --out qa/{change}.xlsx --change {change}"
```

| 항목 | 뜻 |
|---|---|
| 시점 | `before:<단계>`는 그 단계 절차 전에, `after:<단계>`는 절차를 마치고 `stage` 전에 |
| `run` | `hook <id> <시점> --run`이 저장소 루트에서 실행하고 결과를 loop.md 「훅 기록」에 남긴다. 이미 통과한 것은 다시 안 돈다(`--again`) |
| `do` · `skill` | 에이전트가 수행하고 `hook <id> <시점> --mark <이름> --result 통과\|실패\|건너뜀 [--note …]` |
| 치환 | `{change}` `{branch}` `{ref}`(loop.md 참조) `{dir}`(change 폴더) `{root}` `{skill}`(스킬 폴더). `run`에 넣을 때 공백·특수문자가 든 값은 거부한다 |
| `must_pass` | 마지막 기록이 통과가 아니면 `stage`가 거부. 건너뜀으로 기록할 수 없다 |
| `ask` | `--run`은 `--yes` 없이는 실행하지 않는다. 에이전트는 명령을 보여 주고 승인을 받은 뒤 `--yes` |

**팩**은 훅·지침·스크립트를 묶은 것이다. `packs/<이름>/PACK.md`(스킬에 든 것) 또는 `.specloop/packs/<이름>/PACK.md`(저장소에 직접 만든 것). 켜는 법은 PACK.md의 프로필 조각을 붙여 넣는 것이고, 에이전트는 **켠 팩의 PACK.md만** 읽는다.

| 팩 | 하는 일 |
|---|---|
| [qa-xlsx](../packs/qa-xlsx/PACK.md) | Scenario → QA 체크리스트 xlsx, 사람이 채운 수동 결과 → 바퀴 |

트래커(지라·GitHub·GitLab)는 아직 `[tracker]` 어댑터([integrations.md](integrations.md))로 붙인다.
