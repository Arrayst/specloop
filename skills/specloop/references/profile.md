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

[spec]
home = "."                 # 스펙 집 경로. 이 저장소면 "."
openspec_dir = "openspec"
lock_file = ""             # 멀티레포 코드 저장소: ".specloop/spec.lock"

[plan]                      # 선택. 기획 문서가 있으면
root = "docs/plan"         # 기획 경로(상대·절대). render-plan 대상
globs = ["**/*.md"]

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

[grades]
forbidden = ["**/db/migration/**", "**/security/**"]
human = ["**/messages/**"]
fast = []

[gates]
asm_cap = 3
asm_expiry_days = 5
hotfix_days = 3
base = "origin/main"       # check 기본 비교 대상
```

- **모든 glob(`behavior`·`tests`·`results`·`[grades]`)과 명령은 저장소 루트 기준이다.** 표면 `root`는 그 표면의 폴더를 알려 주는 값일 뿐, glob 앞에 붙지 않는다. 모노레포면 glob에 `server/`처럼 폴더를 직접 쓴다.
- TOML에서는 `[표]` 머리줄 아래에 쓴 키가 그 표에 들어간다. 최상위 키(`name`·`layout`·`strength`·`nonfunctional`)는 맨 위에 둔다.
- 테스트 결과는 **JUnit XML**로 읽는다. 대부분의 러너가 낼 수 있다 (Gradle·Maven 기본, vitest `--reporter=junit`, jest `jest-junit`, pytest `--junitxml`, go `gotestsum --junitfile`).
- glob: `**`는 여러 폴더, `*`는 한 폴더 안. 경로 구분은 `/`.
- `.specloop/results/**/*.xml`은 `results`에 안 적어도 늘 결과로 읽는다. 팩(E2E 실행기 등)이 JUnit을 여기에 둔다. `.gitignore`에 넣는다.
- `doctor`가 프로필을 읽고 OpenSpec CLI·경로·정규식·어댑터 파일·훅의 팩을 본다.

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
pack = "aiqe"              # 팩 지침(packs/aiqe/PACK.md)을 따르는 훅. doctor 가 팩이 있는지 본다
skill = "my:e2e-video"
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
| [aiqe](../packs/aiqe/PACK.md) | aiQE로 Scenario를 실제 웹·Android 화면에서 돌리고 증거를 TC에 붙인다 |
| [qa-xlsx](../packs/qa-xlsx/PACK.md) | Scenario → QA 체크리스트 xlsx, 사람이 채운 수동 결과 → 바퀴 |

트래커(지라·GitHub·GitLab)는 아직 `[tracker]` 어댑터([integrations.md](integrations.md))로 붙인다.
