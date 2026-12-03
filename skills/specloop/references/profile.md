# 프로젝트 프로필 `.specloop/profile.toml`

저장소마다 파일 하나. 공통 규칙(core.md)은 바꾸지 못하고, 경로·명령·숫자만 정한다.
템플릿: `templates/profile.mono.toml`, `templates/profile.multi.toml`.

## 모노레포 vs 멀티레포

| 항목 | 모노레포 (`layout = "mono"`) | 멀티레포 (`layout = "multi"`) |
|---|---|---|
| 표면 | 폴더 (`server/`, `web/`) | 저장소마다 프로필, 그 저장소의 표면만 적는다 |
| 스펙 집 | 이 저장소 `openspec/` | 한 곳(`spec.home`)에 두고, 코드 저장소는 `spec.lock_file`에 스펙 커밋 SHA 고정 |
| CHG 문서 | `.specloop/changes/<KEY>/` | 스펙 집의 `.specloop/changes/<KEY>/` |
| G1 아카이브 | 이 저장소에서 검사 | 스펙 집 저장소에서 검사 (`spec.home = "."`인 곳) |
| G2 | 동작 파일 변경 → 스펙·테스트 변경 필요 | 동작 파일 변경 → 테스트 또는 lock 변경 필요 |
| 닫기 | MR 하나 | CHG에 묶인 모든 MR 머지 + 연계 시험 |

## 항목

```toml
name = "project-name"
layout = "mono"            # mono | multi
strength = "full"          # full | light  (light: G3 결과 파일 없으면 경고만, 가정 상한 5)

[ids]                       # 정규식. 생략하면 기본값
ticket   = '[A-Z][A-Z0-9]+-\d+'
plan     = '(?:FRD|POL|MSG|EVT)-[A-Z0-9]+-\d{3,4}'
scenario = 'SCN-[A-Z0-9]+-\d{3,4}'

[spec]
home = "."                 # 스펙 집 경로. 이 저장소면 "."
openspec_dir = "openspec"
lock_file = ""             # 멀티레포 코드 저장소: ".specloop/spec.lock"

[plan]
root = "docs/plan"         # 기획 정본 경로(상대·절대). render-plan 대상
globs = ["**/*.md"]
priority = ["CHG", "FRD", "POL", "MSG"]   # 충돌 시 우선순위(에이전트 참고용)

[[surfaces]]
name = "server"
root = "server"            # 모노레포 폴더. 멀티레포면 "."
behavior = ["src/main/**/controller/**", "src/main/**/dto/**"]
tests = ["src/test/**"]
build = "./gradlew build -x test"
test = "./gradlew test"
results = ["build/test-results/**/*.xml"]   # JUnit XML

[grades]                    # 표면 root 기준이 아니라 저장소 루트 기준 glob
forbidden = ["**/db/migration/**", "**/security/**"]
human = ["**/messages/**"]
fast = []

[gates]
asm_cap = 3
asm_expiry_days = 5
hotfix_days = 3
base = "origin/develop"    # check 기본 비교 대상

[jira]
cause_field = "원인"        # 버그 원인 칸 이름(참고)

nonfunctional = ["응답 2초 이내", "개인정보 로그 금지"]
```

- glob: `**`는 여러 폴더, `*`는 한 폴더 안. 경로 구분은 `/`.
- `doctor`가 프로필을 읽고 경로가 있는지, 정규식이 맞는지 본다.
