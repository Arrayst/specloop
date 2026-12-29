# 단계별 할 일

모든 단계 시작 전: 프로필 확인(`doctor`), core.md 규칙 숙지, 저장소 AGENTS.md·CLAUDE.md 읽기.
트래커 쓰기, 커밋, 푸시, PR은 **미리보기 → 사용자 승인** 후에만.

**모든 단계(1~5)의 시작과 끝**
1. 시작: `hook <id> <단계>` → 실행 주체(`builtin`이면 아래 절차, 아니면 프로필이 가리킨 스킬·문서)와 훅 목록을 본다. `before:` 훅을 먼저 한다. 단계 이름은 `start` 꼴과 `stage` 에 쓰는 `1-start` 꼴 둘 다 된다(`hook <id> 1-start`, `hook <id> before:1-start`, `stage <id> start` 모두 같은 단계).
2. 끝: `after:` 훅을 한다. `run`은 `hook <id> after:<단계> --run`, `do`·`skill`은 수행 후 `--mark <이름> --result 통과|실패|건너뜀`.
3. `stage <id> <단계>` — 스크립트가 아래 「끝 조건」과 반드시 통과할 훅을 검사한다. 거부되면 못 채운 것을 채운다. `--check`는 기록 없이 확인만.
4. 사람이 「넘기자」고 했을 때만 `--force --why "<이유>"`. loop.md 결정 로그에 남는다.

「끝 조건」의 **(검사)** 표시는 `stage`가 기계로 확인하는 것, 나머지는 에이전트가 지킨다.

---

## init — 프로필 만들기

1. 저장소 배치 파악: `git rev-parse --show-toplevel`, 최상위 폴더, `openspec/` 위치, 빌드 파일(gradle·package.json·pnpm-workspace), 기존 테스트 폴더, 기획 문서 위치.
2. 모노/멀티 판단. 형제 폴더에 다른 코드 저장소가 있고 스펙이 한 곳에 없으면 멀티.
3. `templates/profile.<layout>.toml`을 복사해 `.specloop/profile.toml`로. 실제 경로·명령으로 채운다. 모르는 칸은 비우고 TODO 주석.
4. `[grades]`는 실제 파일로 확인한 glob만. 마이그레이션·보안·외부 연동 폴더를 찾아 `forbidden`에.
5. 이슈 트래커를 쓴다고 하면 `[tracker]`를 켠다([integrations.md](integrations.md)). 안 쓰면 그대로 둔다.
6. `openspec/`이 없으면 `openspec init`을 제안(실행은 승인 후). `.gitignore`에 `.specloop/results/` · `.specloop/trace-index.json` · `.specloop/tc-audit.md` · `.specloop/profile.local.toml`을 넣자고 제안한다. PC마다 다른 경로(기획 저장소·결과 폴더)는 `profile.local.toml`로.
7. `doctor` 통과 확인 → 사용자에게 프로필 전문을 보여 준다.
8. 멀티레포면 스펙 집 저장소와 각 코드 저장소에 프로필이 따로 있어야 한다고 알린다.

**끝 조건:** `doctor` 종료 코드 0, 사용자가 프로필 승인.

## 1. start — change에 바퀴 붙이기

1. **change가 없으면 OpenSpec propose 흐름으로 만든다** (`/openspec-propose` 등 저장소에 깔린 OpenSpec 명령, 없으면 `openspec/changes/<id>/`에 `proposal.md`·`tasks.md`·`specs/<영역>/spec.md`). 요청의 출처:
   - 대화·문서로 받은 요청 → 그대로
   - 트래커 키(`PROJ-123`, `#42`)면 → [integrations.md](integrations.md)의 어댑터대로 읽어 온다
2. `new <id> --title "<제목>" [--ref <트래커 키·링크>]`로 바퀴 기록을 붙인다. 브랜치가 없으면 id를 넣은 브랜치 이름을 제안(`feat/<id>` 등 프로젝트 규칙).
3. 기획에서 관련 FRD·POL·MSG를 찾아 loop.md 「근거」에. Requirement마다 `근거: <기획 ID>` 줄.
4. Scenario 머리줄에 ID: `#### Scenario: SCN-<영역>-<번호> <이름>`. 번호는 `trace` 출력의 「영역별 마지막 Scenario 번호」 다음.
   - **기준본 Requirement를 `## MODIFIED`로 옮겼는데 기준본(`openspec/specs/<영역>/spec.md`)의 그 Requirement Scenario 머리줄에 ID가 없으면**, 같은 브랜치에서(프로필 `archive = "after_merge"`면 archive 하는 브랜치에서) 기준본의 그 머리줄도 델타 머리줄과 글자 그대로 같게 고친다(델타에서 붙인 ID를 기준본 머리줄에도 붙인다. 이름을 고쳤으면 그 이름도). OpenSpec archive는 MODIFIED 블록에 기준본 Scenario 이름이 글자 그대로 다 있어야 받는다. 이름 앞에 ID를 붙이는 것도 이름 바꿈이라 기준본 Scenario를 지우는 것으로 보고 「current spec contains scenario(s) not present in the modified block」으로 거부한다. 델타만 고쳐서 되는 길은 없다: `## RENAMED`는 Requirement 이름만 바꾸고 Scenario 이름은 그대로 비교하며, 같은 Requirement를 `## REMOVED`와 `## ADDED`에 함께 두면 archive가 거부한다(`--no-validate`로도. OpenSpec 1.6.0에서 확인). 검사는 없다(에이전트 지침): 빠뜨리면 4. align 6번의 archive가 위 문구로 멈춘다(아무 파일도 바뀌지 않는다).
   - **`## MODIFIED` 블록의 Scenario는 안 바꿨어도 이 change의 Scenario로 센다.** OpenSpec이 Requirement 전체를 옮겨 적게 하고 archive 뒤에는 그 블록이 기준본을 대신하기 때문이다. 그래서 build에서 그 Scenario에도 시험 연결(이름이나 주석의 ID)이 있어야 하고, 기존 시험에 ID가 없으면 시험 이름이나 주석에 ID를 단다(시험 동작은 그대로). 연결이 없는 Scenario가 기준본과 글자까지 같으면 `tc`와 `check`가 「기준본과 같은 Scenario(MODIFIED 로 옮겨 옴)」 안내를 붙인다. 안내만이고 판정은 그대로다(연결 검사는 건너뛰지 않는다). 그 Scenario 를 loop.md 「Scenario」 표에 올리면(화면=예이거나 수동) TC 문서도 필요한데, 채운 문서는 앞 change 의 archive 폴더 `tc/<ID>.feature` 에 있다. `tc --change <id> --scaffold` 가 빈 뼈대 대신 같은 ID 의 가장 최근 archive 문서를 가져오니(머리 주석 경로와 「# 스펙」 주석만 지금 스펙으로, 지문과 단계는 그대로) 손으로 옮겨 붙이지 않는다. 안 바꾼 Scenario 는 지문이 지금 스펙과 같아 바로 쓰고, 바꾼 Scenario 는 `낡음`이라 단계를 다시 맞춘 뒤 `tc --stamp`(core.md 「TC 문서」 만들기).
5. **새 capability를 만드는 델타면 `## Purpose`를 델타 맨 위에 쓴다**(50자 이상, 이 capability가 무엇을 왜 하는지). OpenSpec 1.7.0부터는 archive가 이 절을 새 기준본으로 옮긴다. 1.6.0은 옮기지 않고 기준본 Purpose를 자리표시(`TBD - created by archiving change <id>. …`)로 만든다. 이 절이 없으면 어느 버전이든 자리표시가 남는다. `validate --strict`는 자리표시를 1.10.0까지 통과시키고 1.11.0부터 경고로 실패시킨다. 여기 쓴 문장은 review에서 같이 읽히고, TBD가 남았으면 4. align 6번에서 기준본으로 옮긴다.
6. loop.md 「Scenario」 표에 ID · 표면 · 자동/수동 · 화면(화면 동작이 있으면 `예` → build에서 TC 문서를 쓴다. 화면이 없으면 `아니오`).
7. 스펙으로 옮기지 못한 문장 = 결정 필요. loop.md 「결정 필요」 표에 적고, 각 항목이 건드릴 파일로 `grade` 실행.
8. **`forbidden` 등급 결정이 하나라도 있으면** 여기서 멈추고 A/B로 묻는다. 답을 받기 전엔 2단계로 가지 않는다.
   - 결정이 바퀴 일부(예: 서버 Scenario 만)에만 걸리고 나머지는 상관없으면 **change 를 나눈다.** 바퀴는 change 마다 따로 서므로, 상관없는 몫은 start 를 통과해 먼저 간다. 나눌 때 새 capability 이름이 서로 겹치면 안 된다(둘 다 `## ADDED`로 같은 이름을 만들면 archive 때 충돌하니 이름을 바꾼다). 결정 하나를 Scenario 별로 갈라 막는 칸은 없다.
9. `openspec validate <id> --strict` 통과.

**끝 조건:** (검사) `openspec validate <id> --strict` 통과 · 모든 Scenario에 ID · 「결정 필요」에 등급 forbidden이면서 상태 대기인 행 0. → `stage <id> 1-start`

## 2. build — 구현 + TC 구축

1. `tasks.md` 순서대로 구현. 표면별로 프로필 `build`·`test` 명령 사용. 끝낸 task는 `- [x]`로.
2. **TC 문서:** `tc --change <id> --scaffold` → 화면·수동 Scenario마다 `tc/<ID>.feature` 뼈대(When, Then 은 스펙 문장 초안, Given 은 빈칸. 문서마다 같은 준비면 `--given "<줄>"` 로 Given 빈칸을 한 번에 채운다. 앞 change 의 archive 폴더에 같은 ID 의 채운 문서가 있으면 새 뼈대 대신 그것을 가져온다(같은 ID 를 다른 뜻으로 쓴 Scenario 는 가져오지 않는다). core.md 「TC 문서」 만들기). 스펙 문장을 준비·조작·확인 단계로 구체화한다([core.md](core.md) 「TC 문서」). 스펙에 없는 기대값이 필요하면 `# 근거: 정책 필요`로 두고 review 질문으로.
3. **TC 구축:** `tc --change <id>`로 테스트 없는 Scenario와 그 WHEN/THEN을 본다. Scenario마다 테스트를 쓰고 이름이나 주석에 ID를 적는다. TC 문서가 있으면 그 단계를 따라 쓴다.
   - JUnit `@DisplayName("SCN-AUTH-0003 로그인 5회 실패 시 잠금")`, vitest `it('SCN-AUTH-0003 로그인 5회 실패 시 잠금', …)`, pytest `def test_scn_auth_0003…` + docstring에 ID
   - 시험이 스펙 집과 다른 저장소에 있으면 `tests` glob 이 그 저장소를 못 본다. 그 저장소에 멀티레포 프로필을 두거나 JUnit 결과만 `.specloop/results/` 로 가져온다([profile.md](profile.md) 「시험이 다른 저장소에 있을 때」).
4. 정해지지 않은 것은 가정: 코드 `TODO(ASM-<id>-n): … | 되돌리기: …` + loop.md 가정 표 한 행.
   - 근거가 새로 생겨 Requirement 나 Scenario 를 더하거나 고쳐야 하면 [build 중 스펙을 늘려야 할 때](#build-중-스펙을-늘려야-할-때)로 간다.
5. 내부 구현 선택(agent 등급)은 loop.md 「결정 로그」에 한 줄.
6. 수시로 `asm --change <id>`. 상한 초과·금지 경로 가정이면 즉시 멈추고 review로 넘어간다.
7. 테스트를 돌리고 `tc --change <id> --write` → `check --stage build --change <id>`.
   - 시험을 여러 번에 나눠 돌리면 다음 실행이 앞 결과를 지울 수 있다(예: Gradle 은 결과 폴더를 새로 쓰고, `--outputFile` 이나 `> 파일` 로 같은 이름에 쓰면 덮인다). 그러면 앞 실행의 Scenario 가 「미실행」으로 나온다. 실행마다 결과 XML 을 다른 시험끼리 겹치지 않는 이름으로(Gradle 은 `TEST-<클래스>.xml` 이름 그대로 옮기면 같은 시험은 저절로 같은 이름이 된다) `.specloop/results/` 아래(늘 읽는 곳)에 옮겨 쌓거나, 쌓아 둔 자리를 `--results` 나 프로필 `results` 로 준다. 같은 시험을 다시 돌리면 그 시험의 앞 결과 파일은 지우거나 같은 이름으로 덮는다(앞 실패가 남으면 `tc` 가 그 Scenario 를 실패로 본다). 덮였는지는 `tc` 의 「결과 파일 n개, 시각」 줄로 본다.

**끝 조건:** (검사) 자동 TC가 전부 통과(테스트 없음·실패·미실행·결과 없음 0, 수동은 대기 가능) · 필요한 TC 문서가 다 있고 형식 오류·낡음 0(막힘은 대기 가능) · `asm` 위반 0. `check --stage build` 통과. → `stage <id> 2-build`

### build 중 스펙을 늘려야 할 때

start 를 끝낸 뒤(`loop.md` 단계가 이미 `1-start`) 새 근거가 생겨 Requirement 나 Scenario 를 더하거나 고쳐야 하면, 코드와 테스트보다 스펙이 먼저다([core.md](core.md) §1). 단계를 되돌리지 않고 아래를 한다.

1. 스펙 델타(`openspec/changes/<id>/specs/…/spec.md`)에 Requirement(`근거:` 줄)와 Scenario(`#### Scenario: SCN-… 이름`)를 더한다. 번호는 `trace` 의 「영역별 마지막 Scenario 번호」 다음. 기준본 Requirement 를 `## MODIFIED` 로 옮기면 1단계 4번 아래의 ID 없는 기준본 Scenario 안내도 따른다. 커밋을 스펙과 코드로 나눌지는 저장소 규칙을 따른다(specloop 는 정하지 않는다).
2. **loop.md 「Scenario」 표에 새 행**(ID, 표면, 자동/수동, 화면)을 더한다. 행이 없으면 화면이나 수동 Scenario 라도 TC 문서가 필요한 것으로 세지 않아서 `--scaffold` 가 「뼈대를 만들 Scenario 없음」이라고만 하고 관문도 TC 문서를 요구하지 않는다.
3. 새로 생긴 결정 필요는 「결정 필요」 표에 적고 `grade` 로 등급을 본다. `forbidden` 이면 1단계 8번처럼 멈추고 묻는다.
4. `openspec validate <id> --strict` 와 `stage <id> 1-start --check` 로 start 끝 조건(Scenario ID, validate, 대기 중 forbidden 결정 0)을 다시 확인한다. `--check` 는 기록하지 않아 단계가 `1-start` 에서 움직이지 않는다.
5. 새 Scenario 의 TC 문서: `tc --change <id> --scaffold`(표에서 화면=예이거나 수동인데 문서가 없는 것에만 뼈대. 앞 change 의 archive 폴더에 같은 ID 의 문서가 있으면 새 뼈대 대신 가장 최근 것을 가져온다. 같은 ID 를 다른 뜻으로 쓴 Scenario 면 「가져오지 않음」을 보이고 빈 뼈대를 만들며, 가져온 줄 끝에 「다른 뜻이면 이 문서를 지우고 직접 쓴다」가 붙었으면 그 문서가 이 Scenario 의 것인지 먼저 본다. 이미 있는 TC 문서는 단계를 건드리지 않고 「# 스펙」 주석만 지금 스펙 문장으로 바꾸고, 스펙 델타 파일을 다른 폴더로 옮겼으면 머리 주석 `# 스펙: <경로>` 도 새 경로로 바꾼다). 이미 있던 Scenario 문장을 고쳤으면 그 TC 문서가 `낡음`으로 걸린다. 같은 `--scaffold` 가 바뀐 문장을 전, 지금으로 보여 주니 그것을 보고 단계를 다시 맞춘 뒤 `tc --change <id> --stamp <ID>`(ID 는 여러 개를 이어 줄 수 있다, 한 줄 예시는 core.md 「지문」)(주석이 이미 새 문장이면 `--scaffold` 가 바꿀 주석이 없다고 말한다. 그때는 바로 단계를 맞춘다). TC 문서를 지우고 다시 만들지 않는다(손으로 쓴 Given, When, Then 이 사라진다).
6. 새 Scenario 의 테스트를 쓰고(build 3번) `tc --change <id> --write`. 이어서 build 7번처럼 `check --stage build --change <id>` 를 돌린다.

**archive 까지 끝냈는데 아직 커밋하지 않았을 때**(4. align 6번 뒤에 스펙을 더 늘리라는 지시가 온 경우)는 archive 가 한 일을 먼저 되돌린 뒤 위 1~6번을 한다. `git status --short` 로 archive 가 바꾼 것을 직접 보고 하고, 지우는 명령을 한꺼번에 쓰지 않는다(같은 폴더에 다른 작업 파일이 있을 수 있다).
   - 옮겨진 change 폴더: `openspec/changes/archive/<날짜>-<id>/` 를 `openspec/changes/<id>/` 로 되옮긴다(`mv`). 커밋 전에 고친 loop.md, review.md 도 그대로 따라온다. 이 폴더는 git 으로 복원하지 않는다(커밋 전 편집이 사라진다).
   - 기준본에 합쳐진 것: `openspec/specs/` 아래 ` M` 인 기존 파일은 `git restore <그 파일>` 로 되돌린다. 새 capability 로 생긴 `??` 폴더는 이 change 델타의 `specs/` 아래에 있는 이름(`mv` 로 되옮긴 뒤 `ls openspec/changes/<id>/specs` 로 본다)과 같은 것만 지운다. 기존 파일을 빠뜨리면 다시 archive 할 때, ADDED 내용이 기준본에 남은 것과 달라졌으면 「already exists」로 멈춘다(아무 파일도 바뀌지 않는다). 내용이 같으면 1.6.0 은 그래도 멈추고 1.7.0 부터는 말없이 통과하므로, 멈추지 않았다고 되돌리기가 맞았다고 보지 않는다. **다른 change 도 커밋 전에 archive 했으면 위 두 가지를 그대로 하지 않는다:** `mv` 뒤에도 `git status --short -uall` 에 `openspec/changes/archive/<날짜>-<다른 id>/` 가 `??` 로 남아 있으면(처음 archive 한 저장소는 `--short` 만으로는 `archive/` 한 줄로 접힌다) 그 change 의 기준본 합침이 같은 ` M` 파일, 같은 새 capability 폴더에 섞여 있어 `git restore` 와 폴더 지우기가 그것까지 지우고 archive 폴더와 기준본이 조용히 어긋난다(`git status` 에 경고가 없다). 그 change 도 같이 되돌려(`mv`, 두 change 델타의 `specs/` 아래 새 capability 폴더를 모두 지운다) 다시 archive 하거나(첫째 길), `git restore` 대신 기준본에서 이 change 델타의 Requirement 만 손으로 지운다(둘째 길, 이 change 델타가 `## ADDED` 만 있을 때만 맞다. 같은 새 capability 폴더를 둘이 만들었으면 폴더째 지우지 않는다). 델타에 `## MODIFIED`, `## REMOVED`, `## RENAMED` 가 있으면 둘째 길을 쓰지 않는다: 그 Requirement 는 archive 가 기준본에서 새 문장으로 바꾸거나 없애거나 이름을 바꾼 것이라 손으로 지우면 다시 archive 할 때 `MODIFIED failed … not found`(RENAMED 도 같은 꼴, REMOVED 는 1.6.0 만. 1.7.0 부터는 경고만 내고 이미 지운 것으로 본다)로 멈춘다(아무 파일도 바뀌지 않는다). 첫째 길을 쓰거나, 바뀐 Requirement 의 원래 블록을 `git show HEAD:openspec/specs/<영역>/spec.md` 에서 찾아 기준본에 다시 넣는다.
   - `git status --short` 에 이 change 폴더의 편집만 남으면 되돌린 것이다. 1단계 4번 아래의 기준본 Scenario 머리줄 고침이 커밋 전이었다면 같이 되돌려졌으니 다시 고친다.

스펙을 늘린 뒤 4. align 6번대로 다시 archive 한다. 새 capability 의 기준본은 다시 만들어진다. 자리표시(TBD)가 남았으면(1.6.0 은 델타 Purpose 를 안 옮기고 1.7.0 부터 옮긴다) 그 줄을 바꿔 archive 커밋에 같이 넣는다. 이미 커밋하거나 push 했으면 되돌리지 않고 새 change 로 늘린다. 이 문단은 에이전트 지침이고 검사는 없다.

## 3. review — 보고하고 사람 답 받기

1. 질문 전에 기획을 한 번 더 찾는다. 답이 있으면 질문 대신 인용으로 닫는다.
2. `review.md` 채우기 (템플릿 그대로):
   - 「보고」: 무엇을 만들었나(사용자 눈에 보이는 말로), TC 숫자(`tc` 출력에서), 사람이 직접 확인해 볼 곳
   - **표본 감사:** 「통과」는 ID 연결 + 실행 통과일 뿐이다. `tc --change <id> --audit [N]`으로 (Scenario, 테스트) 쌍을 뽑아 `.specloop/tc-audit.md`에 「그러면」 절과 테스트 단정 줄을 나란히 적고, 판정 칸(맞음 · 약함 · 틀린 연결 · 무의미)을 채운다. `--audit` 은 **부를 때마다 새 표본 N쌍(기본 10)을 표에 더한다**(판정한 줄은 그대로, 원치 않는 새 줄은 표에서 지운다). **같은 시험의 ID 줄은 한 쌍이다**: 설명 주석과 시험 이름 줄, 시험 이름 줄과 본문 주석처럼 한 시험 안에 같은 Scenario ID 가 여러 줄이어도 연결은 줄마다 있지만 표본은 한 쌍으로 뽑고(대표는 시험 안의 첫 ID 줄), 표에 그 시험의 줄이 하나라도 있으면 새로 뽑지 않는다. 옛 판이 한 시험을 두 줄로 올린 표는 지우지 않고 알리기만 하니 같은 시험의 두 줄은 같은 판정으로 적는다. 묶는 것은 시험 시작 줄을 알아본 시험(`it`, `test`, `it.skip`, `it.each`, `test.describe`, `describe`, `group`, `testWidgets`, `@Test`, Python `def test_` 등) 안이고 단정을 읽는 범위(60줄) 안이며 두 ID 줄 사이에서 시험이 닫히지 않았을 때(시험 시작 줄과 같거나 얕게 들여쓴 `});`, `}` 줄이 없을 때)만이라, 파일 머리 주석, 시험이 끝난 뒤의 파일 끝 안내 주석, 시험 시작 줄을 못 알아보는 언어는 줄마다 따로 뽑힌다. 판정을 적은 뒤 집계만 볼 때는 `tc --change <id>` 만 부르고(같은 집계 줄이 나온다), 새 표본 없이 표만 정리할 때는 `--audit 0` 이다. **줄이 밀린 표 줄은 후보가 하나면 옮긴다:** 표 줄의 `파일:줄` 에 그 Scenario 의 ID 가 없고(시험 파일 윗줄이 바뀌어 줄이 밀렸다) 같은 파일에 같은 Scenario 의 지금 연결이 같은 시험 하나뿐이면 `--audit`(`--audit 0` 도) 이 그 줄의 `파일:줄` 을 새 자리로 옮기고 판정과 메모는 그대로 둔다(판정 전 줄도 같다. 옮긴 줄은 출력에 나오고 `tc`, `check` 집계는 옮기기 전에 「옮길 수 있음 k」로 보인다). ID 로만 짝지으니 그 시험 내용이 바뀌었으면(지우고 같은 ID 로 새로 썼다) 옮긴 줄은 다시 판정한다. 후보가 둘 이상이거나 밀린 표 줄이 여럿이거나 새 자리가 이미 표에 있으면(그 자리를 잡은 줄이 빈 줄이어도, 옮길 줄에 판정이 있어도 같다: 같은 파일의 같은 ID 시험 둘 중 하나의 ID 만 지웠을 때 그 판정이 다른 시험으로 넘어가면 안 된다) 안 옮기고 후보 자리를 보이니 같은 시험을 사람이 골라 `파일:줄` 을 고친다(같은 자리가 표에 두 줄이 되면 다음 `--audit` 이 판정한 줄을 남기고 빈 줄만 뺀다. 옛 판이 밀린 시험을 빈 줄로 따로 올려 둔 표도 이 길로 고친다). 그 밖에 `파일:줄` 에 ID 가 없는 줄(시험 주석에서 ID 를 지웠거나 시험 파일을 옮기거나 지웠다)은 판정 전이면 다음 `--audit` 때 표에서 빠지고(`tc`, `check` 집계는 그 전에도 「판정 안 한 것」에 세지 않고 「줄 번호에 ID 없음」으로 따로 보인다), 판정했거나 메모를 적은 줄은 남는다. 이 파일은 저장소 루트 `.specloop/` 하나에 표본이 쌓이는 작업 파일이라 **기본은 커밋하지 않는다**(`.gitignore`에 `.specloop/tc-audit.md`가 없어 git 이 새 파일로 보면 `tc --audit`이 알려 준다. 커밋해 추적 중이면 새로 받은 체크아웃의 `check` 출력에도 집계 줄이 보인다. 근거로 남기는 것은 아래 「보고」의 집계 한 줄). 약함·틀린 연결은 테스트를 고치거나 review 질문으로. 「단정 줄이 안 보이는 연결」(표본 밖 포함)로 나온 것은 ID 를 적은 줄을 보고, 다른 시험을 가리키는 주석이면 그 주석에서 ID 를 지운다. 표본에 있으면 그 파일을 열어 단정이 정말 없을 때만 「틀린 연결」로 판정한다(이 검사가 못 읽는 단정 꼴일 수 있다). 집계는 「보고」에 한 줄로.
   - 「질문」: 무엇을 정하나 · A / B (· C) · 추천과 근거 · 지금 가정 · 영향 Scenario · 등급
   - 「빠른 길 변경」, 「가정 요약」
3. 사용자에게 review.md 경로와 질문 수를 알리고 **멈춘다.** 제시 시각을 loop.md 측정 표에.
4. 트래커 어댑터가 있으면 review.md 링크를 이슈에 남길지 묻는다(승인 후).

**끝 조건:** (검사) review.md 「무엇을 만들었나」가 채워짐 · 질문이 템플릿 그대로가 아님(질문이 없으면 Q 절을 지운다). review.md를 사람에게 제시. → `stage <id> 3-review`. 사람이 답·의견을 쓰고 알려 주면 align.

## 4. align — 답을 코드·스펙·기획·테스트로

1. review.md의 **답과 의견을 전부** 목록으로 뽑는다. 하나도 빠뜨리지 않는다.
2. 각각을 어디에 반영할지 정한다:
   - 코드만 → 고친다. 기각된 가정은 「되돌리는 법」대로 되돌린다
   - 동작이 바뀜 → **스펙 델타를 먼저 고치고**, 테스트, 코드 순서로
   - 기획이 바뀌어야 함 → review.md 「스펙·기획 반영 제안」에 올리고 **승인받은 것만** 반영(기획 저장소가 따로면 그쪽 PR로)
3. 승인된 가정의 `TODO(ASM-…)` 줄 삭제, 가정 표 상태 갱신.
4. loop.md 「반영 기록」에 한 행씩: 받은 것 → 고친 곳. 고친 곳은 파일(과 줄이나 함수), 스펙 Scenario ID, 커밋 제목으로 적는다. 커밋 해시는 push 직전 rebase, squash 병합, amend 에 바뀌어 archive 된 loop.md 가 없는 커밋을 가리키게 되니 적지 않는다(꼭 적으려면 PR 에 올린 뒤의 해시이고, squash 병합이면 그것도 바뀐다). 이 구절은 에이전트 지침이고 검사는 행 수만 센다.
5. Scenario가 바뀌었으면 `tc --change <id> --scaffold`(이미 있는 TC 문서의 「# 스펙」 주석과 머리 주석의 델타 경로만 새로, 바뀐 문장과 경로를 전, 지금으로 보여 줌)로 무엇이 바뀌었나 보고 TC 문서 단계를 다시 맞춘 뒤 `tc --change <id> --stamp <ID>`(ID 여러 개 가능, 한 줄 예시는 core.md 「지문」), 테스트도 바꾸고 실행 → `tc --change <id> --write`.
6. 같은 브랜치에서 `openspec archive <id> --yes`(프로필 `archive = "after_merge"`면 건너뛰고 QA 뒤 따로) → `openspec/specs/` 반영 확인. loop.md·review.md·tc.md·`tc/`도 같이 옮겨진다. 새 capability면 기준본 `## Purpose`를 확인한다. 자리표시(TBD)가 남았으면(OpenSpec 1.6.0이거나 델타에 Purpose가 없었다) 그 줄을 델타 `## Purpose` 문장(1단계 5번, 없었으면 새로 50자 이상)으로 바꿔 archive 커밋에 같이 넣는다(`after_merge`로 따로 archive할 때도 같다). archive가 「current spec contains scenario(s) not present in the modified block」으로 멈추면(아무 파일도 바뀌지 않는다) 1단계 4번 아래 안내대로 기준본 Scenario 머리줄을 델타와 같게 고치고 다시 archive한다. archive 뒤 커밋 전에 스펙을 더 늘려야 하면 [build 중 스펙을 늘려야 할 때](#build-중-스펙을-늘려야-할-때)의 끝 문단대로 되돌린다.
7. `check --change <id> --results <결과 glob>` (merge 기준). 실패하면 고치고 다시. 같은 관문이 3번 연속 실패하면 원인과 함께 보고하고 멈춘다.
8. 쓸데없는 실패(검사가 틀린 경우)는 loop.md 측정 표에 적는다. 검사 스크립트는 고치지 않는다.

**끝 조건:** (검사) 모든 질문에 답 · 「반영 기록」 행 수 ≥ 답·의견 수(의견 한 건 = 들여쓰지 않은 불릿 하나. 그 아래 들여쓴 하위 불릿이 있으면 머리는 묶음 제목이라 세지 않고 하위 불릿을 각각 센다. 불릿 없는 글은 빈 줄로 나뉜 문단 하나. 하위 불릿보다 2칸 이상 더 들여쓴 불릿과 불릿 아닌 이어 쓴 줄은 앞 건에 붙으니 의견마다 불릿(`-`, `*`, `+`, `1.`, `(1)`, `①`, `·`, `•`, `※` 등)이나 빈 줄로 나눈다. `stage`가 센 의견 목록을 한 건씩 보여 주고(10건을 넘으면 앞 10건과 「외 n건」) 불릿 없이 이어진 줄을 한 건으로 셌으면 그 줄 수를 알린다) · 「스펙·기획 반영 제안」 승인 칸이 다 참 · archive 됨(`after_merge`면 빼고) · 이 바퀴의 archive가 만든 기준본 Purpose가 자리표시(TBD) 아님(기준 `[gates] base`에 없던 TBD만 본다. 기준을 못 찾으면 가리지 않고 잡고 주의로 알린다) · 자동 TC 통과. `check` 통과. → `stage <id> 4-align`

## 5. close — 닫기

1. PR 본문을 `templates/PR.md`로 작성: 참조, 근거 ID, TC 요약, 관문 세 칸, 검토에서 바뀐 것, 수동 확인 목록.
2. 기획에 `<!-- SPEC:AUTO … -->` 절이 있으면 `render-plan`으로 미리보기 → 승인 후 `--write`.
3. 멀티레포: 바퀴에 묶인 표면별 PR 목록과 연계 시험 항목을 loop.md 「닫기」에. 모두 머지·통과해야 닫힘.
4. 배포했으면 환경·리비전·시각을 loop.md 「배포 기록」에.
5. 측정 표 마무리. 트래커 어댑터가 있으면 이슈 상태 변경·댓글은 미리보기 → 승인.
6. 커밋·푸시·PR 생성은 사용자 승인 후. 머지는 사람.
7. PR 번호는 PR 을 만든 뒤에야 생긴다. 만든 PR 의 링크나 번호(`!12`, `#12`)를 loop.md 「브랜치·PR」(멀티레포면 「닫기」 관련 PR)에 적고 `stage <id> 5-close` 를 부른다. 이 명령도 loop.md 의 단계·다음 칸을 고치므로 둘을 **커밋 하나로 묶어 같은 PR 브랜치에 push** 한다(머지 전이라 그 PR 에 붙는다). archive 했으면 loop.md 는 `openspec/changes/archive/<날짜>-<id>/` 에 있고 `stage` 가 그 파일을 고친다. push 뒤 커밋을 더하지 않는 저장소 규칙이 있으면 그 규칙을 따른다(specloop 는 정하지 않는다): 그때는 단계를 올리지 않고 `stage <id> 5-close --check` 로 남은 것만 확인한다. loop.md 단계는 4-align 으로 남는다. 이때 PR 칸은 못 채운 것으로 나오는 것이 정상이다(종료 코드 1). PR 번호는 저장소 규칙이 정한 곳(작업 결과 기록 등)에 남기고, 나머지 못 채운 것(반드시 통과할 훅 등)만 본다.

**끝 조건:** (검사) PR 링크·번호가 loop.md 「브랜치·PR」이나 「닫기」에. → `stage <id> 5-close`

## go — 1→3 연속

start → build → review를 이어서 한다. 1단계 8번(가정 금지 결정), 승인 필요 훅, review에서만 멈춘다.

## resume — 이어받기

1. `status`로 진행 중 바퀴를 본다. id가 없으면 하나뿐일 때 그것, 여럿이면 묻는다.
2. 그 바퀴의 loop.md를 다 읽는다: 단계, 다음, 결정 필요, 가정, 반영 기록.
3. 「단계」는 **마지막으로 끝낸 단계**다. 그다음 단계의 절차를 처음부터 따른다. 「다음」에 메모가 있으면 그걸 먼저.
4. review.md에 답이 이미 있으면 align부터.
5. loop.md 「훅 기록」으로 이미 돈 훅을 확인한다. 통과한 `run` 훅은 `--run`이 다시 돌리지 않는다(`--again`으로만).

## hotfix

`hotfix <id>` 실행 → loop.md에 핫픽스 표시와 기한. 기한 안에 start부터 정상 절차로 스펙·archive를 맞춘다.
