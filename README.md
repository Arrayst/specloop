# specloop

**OpenSpec으로 스펙을 뽑은 뒤, 그 스펙이 코드가 되기까지의 한 바퀴를 돌리는 Claude Code 스킬.**

[OpenSpec](https://github.com/Fission-AI/OpenSpec)은 "무엇을 만들지"를 스펙(change)으로 정리해 줍니다. specloop는 **그다음**을 맡습니다.

```text
 기획 ──(OpenSpec propose)──▶ change ──▶ [ specloop 한 바퀴 ] ──▶ archive · PR
                                          │
                     만든다 ─▶ 보고한다 (review.md) ─▶ 사람이 md에 답·의견
                        ▲                                   │
                        └── 코드·스펙·기획·TC에 반영한다 ◀───┘
```

- **보고는 md 하나로.** 에이전트는 무엇을 만들었고 무엇이 정해지지 않았는지를 `review.md`에 쓰고, 사람은 같은 파일에 답과 의견을 씁니다. 회의도 채팅 스크롤도 필요 없습니다.
- **받은 답은 다시 흘러갑니다.** 코드만이 아니라 OpenSpec 스펙과 기획 문서까지 맞춥니다(기획은 승인받은 것만).
- **스펙이 정본이고 TC는 스펙에서 나옵니다.** 화면이 있는 Scenario는 준비·조작·확인 단계로 구체화한 **TC 문서**(`tc/<ID>.feature`)가 되고, 모든 Scenario는 테스트와 이어집니다. TC 문서는 스펙에 없는 기대값을 만들지 못하고, 스펙이 바뀌면 「낡음」으로 걸립니다. 현황은 `tc.md`가 늘 최신으로 보여 줍니다.
- **누가 이어받아도 됩니다.** 진행 상태가 `loop.md`에 남아서 다른 사람이나 다른 세션이 `/specloop resume`으로 이어 갑니다.
- **어디에나 붙습니다.** GitHub든 GitLab이든, 지라든 GitHub Issues든 트래커가 없든 상관없습니다. 트래커는 [어댑터](skills/specloop/references/integrations.md)로 붙입니다.
- **내 것을 꽂아 씁니다.** 단계 앞뒤에 명령·지시·내 스킬을 훅으로 끼우고, 단계를 통째로 내 스킬로 바꿀 수 있습니다. 무엇을 꽂아도 단계의 끝 조건은 스크립트가 검사합니다. QA 시트(xlsx) 같은 무거운 것은 켜는 사람만 쓰는 [팩](#꽂아-쓰기)입니다.

> 상태: **실험 중 (0.2.0)**. 규칙과 검사는 동작하고 테스트되어 있으며, 실제 프로젝트에서 검증하는 단계입니다. [로드맵](#로드맵)

---

## 한 바퀴

| 단계 | 명령 | 하는 일 | 사람은 |
|---|---|---|---|
| 1 | `/specloop start <change>` | change에 바퀴 기록을 붙이고 Scenario ID·근거 정리, 결정이 필요한 것을 등급별로 분류 | 가정하면 안 되는 결정만 바로 답한다 |
| 2 | `/specloop build <change>` | 스펙대로 구현, 화면 Scenario의 **TC 문서**, **Scenario마다 테스트**, 정해지지 않은 것은 「가정」으로 두고 진행 | — |
| 3 | `/specloop review <change>` | `review.md`에 보고와 질문 | **md에 답·의견을 쓴다** |
| 4 | `/specloop align <change>` | 답·의견을 코드·스펙·기획·TC에 반영, 같은 브랜치에서 archive, 관문 통과 | 기획 변경 제안을 승인한다 |
| 5 | `/specloop close <change>` | PR 본문, 기획의 「현재 동작」 절 갱신, 기록 | PR을 머지한다 |

`/specloop go <change>`는 1→3을 쉬지 않고 돌리고, 사람의 답이 필요한 곳에서만 멈춥니다.

**CI 관문 3개**가 어긋남을 막습니다: G1 archive 누락, G2 스펙 없는 동작 변경, G3 Scenario 테스트 누락·실패.

## 꽂아 쓰기

본체는 그대로 두고 프로필(`.specloop/profile.toml`)에서 꽂습니다.

```toml
[stages.build]
use = "my:apply"                        # build 단계를 내 스킬로

[[hooks]]
on = "after:build"
run = "glab ci run -b {branch}"         # 셸 명령
ask = true                              # 승인 후 실행

[[hooks]]
on = "after:review"
do = "지라 {ref}에 review.md 링크를 댓글로"   # 에이전트에게 주는 지시
ask = true
```

| 팩 | 하는 일 |
|---|---|
| [qa-xlsx](skills/specloop/packs/qa-xlsx/PACK.md) | Scenario·TC 문서 → QA 체크리스트 xlsx. 다시 뽑아도 사람이 쓴 칸은 남고, 수동 결과는 바퀴로 돌아온다 |

팩은 켠 것만 에이전트가 읽어서, 안 쓰면 무게가 없습니다. 직접 만든 팩은 `.specloop/packs/<이름>/PACK.md`에 둡니다. 형식: [profile.md 「꽂아 쓰기」](skills/specloop/references/profile.md#꽂아-쓰기--훅단계-교체팩)

## 빠른 시작

```text
/specloop init                    # 저장소를 보고 .specloop/profile.toml 초안 → 확인
/openspec-propose 로그인 5회 실패 시 잠금   # (OpenSpec) change 만들기 — 이미 있으면 건너뜀
/specloop go add-login-lock       # 1→3. review.md를 내고 멈춤
(review.md에 답·의견 쓰기)
/specloop align add-login-lock    # 반영 → archive → 관문 통과
/specloop close add-login-lock    # PR 본문·기획 갱신 미리보기 → 승인
```

트래커를 쓰면 `/specloop start PROJ-123`처럼 키를 줘도 됩니다. 어댑터가 이슈를 읽어 change를 만듭니다.

인자 없이 `/specloop`만 치면 진행 중인 바퀴와 각 바퀴의 다음 할 일을 보여 줍니다.

## 설치

**요구 사항:** Python 3.11+ (표준 라이브러리만), git, [OpenSpec CLI](https://github.com/Fission-AI/OpenSpec) (`npm i -g @fission-ai/openspec`)

플러그인으로:

```
/plugin marketplace add https://github.com/Arrayst/specloop.git
/plugin install specloop@specloop
```

플러그인으로 설치하면 명령이 `/specloop:specloop …` 형태가 됩니다. 짧게 `/specloop`으로 쓰려면 clone한 뒤 `skills/specloop`를 `~/.claude/skills/specloop`로 링크합니다.

```bash
# macOS·Linux
ln -s "<clone 경로>/skills/specloop" ~/.claude/skills/specloop
```

```powershell
# Windows (관리자 권한 없이 되는 junction)
cmd /c mklink /J "$env:USERPROFILE\.claude\skills\specloop" "<clone 경로>\skills\specloop"
```

## 무엇이 어디에 생기나

바퀴 기록은 OpenSpec change 폴더 안에 둡니다. archive하면 change와 함께 옮겨져서, 나중에도 "이 기능은 어떤 질문과 답을 거쳐 만들어졌나"가 스펙 옆에 남습니다.

```text
<저장소>/
├─ .specloop/
│  ├─ profile.toml                  # 이 저장소의 경로·명령·숫자·어댑터·훅 (커밋)
│  ├─ profile.local.toml            # 내 PC에만 있는 값 (gitignore)
│  ├─ trace-baseline.json           # 도입 시점 기준선 (커밋)
│  └─ results/                      # 팩이 남기는 JUnit 결과 (gitignore)
└─ openspec/
   ├─ specs/                        # 기준본 = 현재 동작의 정본
   └─ changes/
      ├─ add-login-lock/            # 진행 중인 바퀴
      │  ├─ proposal.md · tasks.md · specs/   ← OpenSpec
      │  ├─ loop.md                 # 단계·다음, 결정 필요, 가정, 반영 기록
      │  ├─ review.md               # 에이전트 보고 + 사람 답·의견
      │  ├─ tc/<Scenario ID>.feature   # TC 문서 (스펙에서 뽑은 Given·When·Then)
      │  └─ tc.md                   # Scenario ↔ 테스트 ↔ 결과 (생성물)
      └─ archive/2026-12-03-add-login-lock/   # 끝난 바퀴 (전부 함께)
```

**프로젝트·회사마다 다른 것은 전부 그 저장소의 `.specloop/`에 둡니다.** 이 레포(스킬 본체)에는 특정 프로젝트의 이름·ID·경로·스킬 이름을 넣지 않습니다. `references/profile.md`는 프로필을 쓰는 법을 적은 설명서이고, 실제 설정 파일이 아닙니다. 예시는 `server`·`web`·`FRD-AUTH-0001`처럼 일반 이름만 씁니다.

## 용어

| 말 | 뜻 |
|---|---|
| **바퀴** | OpenSpec change 하나를 코드로 만들어 archive하기까지 |
| **Scenario ID** | `SCN-AUTH-0003` 같은 번호. 스펙 머리줄과 테스트 이름에 같이 적어 둘을 잇는다 |
| **TC** | Scenario ID를 적은 테스트. 따로 TC 문서를 손으로 쓰지 않는다 |
| **가정 (ASM)** | 아직 안 정해진 것을 일단 정해 두고 진행한 것. 코드에 `TODO(ASM-…)` + 되돌리는 법 |
| **결정 등급** | 바뀐 파일 경로로 정한다: 가정 금지 / 사람 결정 / 빠른 길 / 에이전트 결정 |
| **표면** | server·web·app처럼 따로 빌드되는 단위. 모노레포면 폴더, 멀티레포면 저장소 |
| **프로필** | 저장소마다 다른 값을 담은 `.specloop/profile.toml` |
| **어댑터** | 트래커(지라·GitHub·GitLab…)를 붙이는 짧은 md 지침 |

## 한 바퀴 예시: `add-login-lock`

| 단계 | 에이전트 | 파일 |
|---|---|---|
| start | 스펙의 Scenario에 `SCN-AUTH-0001~0002`를 붙인다. "잠금 시간은?"은 `security/`를 건드리므로 **가정 금지** → 바로 묻고 답(30분)을 받는다 | `loop.md` |
| build | 구현. `tc`가 보여 준 WHEN/THEN으로 Scenario마다 테스트. 안내 문구는 미정이라 `ASM-add-login-lock-1`로 가정 | 코드·테스트, `tc.md` |
| review | "무엇을 만들었나 · TC 2/2 통과 · Q1 안내 문구 A/B"를 보고하고 멈춤 | `review.md` |
| (사람) | Q1에 「B」, 의견에 "관리자 해제 경우도 필요" | `review.md` |
| align | 문구를 B로 바꾸고 가정 삭제. 의견 → 스펙에 `SCN-AUTH-0003` 추가 + 테스트, 기획 반영 제안 → 승인 후 기획 수정. archive | 스펙·기획·테스트, `loop.md` 반영 기록 |
| close | PR 본문 (TC 요약, 검토에서 바뀐 것) | PR |

커밋·푸시·PR·트래커 쓰기는 모두 **미리보기를 보여 주고 승인을 받은 뒤**에만 합니다.

## CI

어느 CI든 테스트를 돌려 JUnit XML을 남기고 `specloop.py check`의 종료 코드로 막으면 됩니다. GitHub Actions·GitLab CI 예시: [integrations.md 「CI」](skills/specloop/references/integrations.md#ci)

## 함께 든 스킬

| 스킬 | 언제 | 부르기 |
|---|---|---|
| [test-prune](skills/test-prune/SKILL.md) | 전체 테스트가 느릴 때, AI로 만든 테스트가 많아 불필요한 것을 지울 때. 지키는 동작은 그대로 두고 시간 상위 테스트부터 정리한다. Scenario ID가 적힌 테스트는 지우지 않는다 | `/test-prune` |

## 문서

- [SKILL.md](skills/specloop/SKILL.md): 명령 전체와 에이전트가 반드시 지킬 것
- [core.md](skills/specloop/references/core.md): 공통 규칙 (ID, 결정 등급, 가정, TC, 관문)
- [stages.md](skills/specloop/references/stages.md): 단계별 절차와 끝 조건
- [profile.md](skills/specloop/references/profile.md): 프로필 형식, 모노레포·멀티레포
- [integrations.md](skills/specloop/references/integrations.md): 트래커 어댑터, 호스팅, CI
- [설계 배경](docs/스펙주도_개발구조_정리_v0.3.md): 왜 이렇게 설계했나
- [꽂아 쓰기 설계](docs/꽂아쓰기_설계.md): 본체·훅·팩을 나눈 이유, TC 문서, QA 시트

## 로드맵

- [x] OpenSpec change 위의 한 바퀴, review.md 주고받기, TC 자동 구축·관리
- [x] 트래커 어댑터 (지라·GitHub·GitLab), 호스팅 중립
- [ ] 실제 프로젝트 검증 (모노레포 1, 멀티레포 1)
- [x] 꽂아 쓰기: 끝 조건 검사, 훅(명령·지시·스킬), 단계 교체, 팩 (qa-xlsx) — 다음 릴리스 ([설계](docs/꽂아쓰기_설계.md))
- [x] TC 문서: 스펙 Scenario → 단계별 시나리오(.feature), 근거·지문·막힘 검사 — 다음 릴리스
- [ ] 실제 프로젝트·QA 시트로 TC 문서 검증
- [ ] TC 문서를 E2E 실행기(Playwright·aiQE 등)로 옮기는 팩
- [ ] 트래커 어댑터를 팩으로 정리
- [ ] 요청이 오면: 단계 순서 사용자 정의, 다른 하네스(Codex·Cursor)용 진입 파일
- [ ] **기획 단계**: 기획을 쉽게 쓰고 정리해 OpenSpec change로 넘기는 앞단
- [ ] 관문 추가: 테스트 무력화 감지, 수동 TC 비율 상한, OpenAPI 계약 검증
- [ ] 영어 문서

## 기여

이슈·어댑터·PR 모두 환영합니다. [CONTRIBUTING.md](CONTRIBUTING.md)

실제 프로젝트에서 써 보고 고칠 때도 예시는 일반 이름으로 바꿔 넣습니다. 그 프로젝트의 프로필·기획 ID·경로·수치는 이 레포에 올리지 않습니다.

```bash
python -X utf8 -m unittest discover -s tests -v
```

## 라이선스

[MIT](LICENSE)
