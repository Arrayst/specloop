# 변경 기록

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르고, 버전은 [SemVer](https://semver.org/lang/ko/)를 따릅니다. 1.0 전에는 마이너 버전에서도 호환이 깨질 수 있습니다.

## 다음

본체는 작게(끝 조건 검사 + 훅), 무거운 것은 켜는 사람만 쓰는 **팩**으로.

### 추가
- **test-prune** 스킬: 지키는 동작은 그대로 두고 전체 테스트 시간을 줄인다(시간 상위부터, 변이 검사로 확인). Scenario ID가 적힌 테스트는 지우지 않는다
- `stage`가 **끝 조건을 검사**한다. 못 채우면 단계를 올리지 않는다. `--check`(확인만), `--force --why`(사람이 넘길 때, 결정 로그에 남음)
- **훅** `[[hooks]]`: 단계 앞뒤(`before:`·`after:`)에 `run`(셸) · `do`(지시) · `skill`(스킬)을 꽂는다. `ask`(승인 후 실행), `must_pass`(통과해야 단계 끝). `hook` 명령으로 목록·실행·기록, loop.md 「훅 기록」
- **단계 교체** `[stages.<단계>] use`: 단계를 내 스킬·문서로 실행. 끝 조건 검사는 그대로
- **TC 문서** `openspec/changes/<id>/tc/<Scenario ID>.feature`: 화면·수동 Scenario를 준비·조작·확인(Given·When·Then) 단계로 구체화한 시나리오. 스펙에서 나오고 스펙을 넘지 못한다
  - 확인 단계마다 근거(`# 근거: THEN n`·`화면`). `정책 필요`(스펙에 없는 기대값)는 관문 실패, 스펙의 THEN을 빠뜨려도 실패
  - 원본 Scenario 지문 `@spec-<해시>`: 스펙이 바뀌면 「낡음」으로 관문 실패. `tc --stamp`로 다시 맞춘다
  - `@막힘` + 이유: build·align은 대기, merge 관문은 실패. 스펙에 없는 Scenario의 TC 문서도 실패
  - `tc --scaffold`(뼈대), loop.md 「Scenario」 표 `화면` 칸, `tc.md` 「TC 문서」 칸, archive 때 함께 옮겨짐
- **팩** `packs/<이름>/PACK.md`: `qa-xlsx`(Scenario ↔ QA 체크리스트 xlsx, 사람 칸 보존, 수동 결과 가져오기. 사전 조건·절차·기대 결과는 낡지 않은 TC 문서에서)
- `.specloop/results/**/*.xml`을 늘 결과로 읽는다. 테스트 파일에 ID가 없어도 결과 이름에 ID가 있으면 TC로 잇는다(E2E). `<property name="evidence">` → `tc.md` 「증거」 칸
- 수동 확인 결과 `P`·`F`·`B`·`N/A`. `F`는 G3 실패

- 프로필 덮어쓰기: `.specloop/profile.local.toml`(PC마다 다른 경로, 커밋 안 함), 환경 변수 `SPECLOOP_PLAN_ROOT`
- Scenario 정본 위치 `[plan] scenario_source = spec | plan | both`, 기획 문서 Scenario 키워드 `scenario_keywords`(다른 언어 Gherkin), 태그 줄 `@ID`에서도 ID를 찾는다
- 기획이 별도 git 저장소면 `[plan] ref`: 체크아웃 상태와 상관없이 정본 브랜치를 읽는다. `doctor`가 기획 체크아웃 HEAD를 보여 준다
- `[gates] archive = same_pr | after_merge`(머지·QA 뒤 따로 아카이브하는 팀), `archive_days`. after_merge면 G1·align이 archive를 요구하지 않고 `status`가 닫혔는데 아카이브 안 된 바퀴를 알린다
- `check --change a,b,c`: 한 브랜치가 여러 바퀴를 고칠 때(머지 뒤 QA 수정 묶음)
- G1 래칫(`[gates] validate_ratchet`, 기본 켬): 기준 커밋에서도 같은 대상을 validate해 새로 생긴 오류·경고만 실패로. 기존 경고 때문에 설계 한 줄 고친 PR이 막히지 않는다
- `status`가 바퀴가 아닌(loop.md 없는) 진행 중 change 수와 가장 오래 손 안 댄 것을 한 줄로
- `check`가 바뀐 테스트의 Scenario ID로 이번 브랜치가 고친 change를 추정해 알린다(스펙은 안 고친 QA·버그 수정)
- `doctor`·`tc`: 표면별 「Scenario ID를 적은 테스트 파일 수」, 0인 표면 경고(그 표면 Scenario가 전부 「테스트 없음」인 원인)
- 결과 glob이 절대 경로(드라이브·UNC·`/`)면 저장소 밖에서도 읽는다(WSL·CI 산출물)
- **표본 감사** `tc --audit [N] [--seed S]`: 연결된 (Scenario, 테스트) 쌍을 무작위로 뽑아 `.specloop/tc-audit.md`에 「그러면」 절 ↔ 테스트 단정 줄과 판정 칸(맞음 · 약함 · 틀린 연결 · 무의미). 판정은 사람·에이전트, `tc`·`check`가 집계해 「맞음이 아닌 비율」을 보여 준다. 다시 뽑아도 판정한 줄은 남는다
- `[plan] step_keywords`: 다른 언어 Gherkin 단계 말(그러면·그리고 …). 「그리고」는 바로 앞 단계를 따른다. 기획 Scenario 본문은 코드 펜스(```) 앞에서 끝난다. 표본 감사·TC 문서가 기획 문서의 「그러면」을 읽는다(정본이 plan이면 기획 문서에서, both면 둘 다)
- `[plan] merged_pattern`: 본문이 「…로 합쳤다」뿐인 기획 Scenario는 빈칸이 아니다. `plan-gaps`에 따로 묶고 TC 표에서 뺀다
- `trace baseline`(`.specloop/trace-baseline.json`, 커밋): 도입 시점의 고아·빈칸을 기준선으로. 이후 `orphans`·`plan-gaps`는 새로 생긴 것만 나열(`--all`이면 전부)
- `trace id-candidates [경로]`: ID 없는 테스트 파일마다 git 기록상 같은 커밋에 바뀐 change와 그 Scenario 후보(이름 맞추기 없음, 확정은 사람)
- `check` 결과 줄이 실패 중 「Scenario ID를 적은 테스트가 0인 표면」 탓인 것을 가른다(「실패 7개 모두 ID 0 표면(mobile) 것」). 통과로 바꾸지는 않는다. loop.md 「표면」 칸이 없는 change는 `[[surfaces]] scenario_hint`(정규식 목록, 선택)로 표면을 추정한다
- `check --guess line|file`: 고친 바퀴 추정을 바뀐 테스트 줄(기본)·파일 전체의 ID로. 복사용 `--change a,b,c` 줄
- `trace plan-gaps [접두]`: 기획 Scenario 중 어떤 change·스펙·테스트에도 걸리지 않은 것
- `[ids] scenario_required = false`: ID 없는 Scenario를 관문 실패 대신 한 줄 안내로
- 「수동 확인」 표가 `○`·`×`·`범위 밖`, `ID`·`판정`·`캡처` 칸 이름도 읽는다. 증거가 `tc.md`에 들어간다. 테스트 없이 사람이 본 자동 Scenario는 「사람 확인」으로 따로 센다(테스트를 대신하지 않음)
- `doctor`: Python 버전, 덮어쓰기, 모르는 키·표 안으로 잘못 들어간 최상위 키, 등급별 동작 파일 비율(절반 넘게 forbidden이면 경고)
- `tc`: 결과 파일 수·시각(일부만 다시 돌려 덮인 것 가리기), 결과가 없으면 프로필 `test` 명령 안내

### 바뀜
- G1 `openspec validate`가 이번 diff가 건드린 change·spec만 검사한다(남의 change 오류로 막히지 않게). 전체는 `[gates] validate = "all"`
- ID 없는 Scenario 문제를 한 줄로 묶어 보여 준다
- `--results`가 프로필 `results`를 대신하지 않고 더한다. 대신하려면 `--only-results`
- `stage`가 끝 조건 미충족이면 종료 코드 1 (전에는 무조건 기록)
- loop.md 「Scenario」 표에 `화면` 칸 (`| ID | 표면 | 자동/수동 | 화면 | 메모 |`). 칸이 없는 기존 표는 TC 문서를 요구하지 않는다(수동 제외)

### 고침
- OpenSpec 1.7.0 부터 archive 가 델타 `## Purpose` 를 기준본으로 옮겨, 옛 동작을 전제한 안내와 시험이 최신 버전에서 틀리던 것: 안내를 버전에 따라 갈리게 고치고, 시험은 실제 결과를 보고 판정하며, CI 에 OpenSpec 1.6.0 한 칸을 더했다(CI 의 node 는 22). 래칫 시험은 1.12.0 까지 change 검사에 없는 긴 문장 경고 대신, 모든 버전에서 `--strict` 를 실패시키는 문제(SHALL, MUST 없음. 1.7.0 까지 ERROR, 1.8.0 부터 WARNING)로 확인한다
- 기준본 Requirement 를 `## MODIFIED` 로 옮기면 안 바꾼 Scenario 도 이 change 의 Scenario 로 세어 `tc` 가 「테스트 없음」, `check` 가 「G3 … 를 적은 테스트가 없다」를 내는데 기존 시험 이름에 ID 가 없을 때 무엇을 하면 되는지 알 길이 없던 것: stages.md 1단계 4번 아래와 core.md 구축 줄에 「MODIFIED 블록의 Scenario 는 안 바꿔도 센다, 기존 시험에 ID 를 단다」 안내를 넣고, 연결이 없는 Scenario 가 기준본의 같은 Requirement 에 글자까지 같은 것이면(진행 중 change 만, archive 뒤는 기준본이 이미 합쳐져 뺌) `tc` 출력과 `check` G3 줄에 「기준본과 같은 Scenario(MODIFIED 로 옮겨 옴)」 안내를 붙인다. 판정, 종료 코드, `tc.md` 표 형식은 그대로(안 바꾼 Scenario 를 연결 검사에서 빼지 않음) + 시험 4건
- archive 까지 끝낸 뒤 커밋하기 전에 스펙을 더 늘려야 할 때(예: 조정자가 같은 change 에 Scenario 를 더 달라고 함) 되돌리는 안내가 없어 archive 폴더를 손으로 옮기고 기준본 폴더를 지우다 기존 기준본 파일에 합쳐진 변경을 빠뜨리기 쉽던 것: stages.md 「build 중 스펙을 늘려야 할 때」 끝 문단(옮겨진 change 폴더는 `mv` 로 되옮기고, 기준본의 바뀐 기존 파일은 `git restore`, 새 capability 폴더는 델타에 있는 이름만 지우고 위 1~6번 뒤 다시 archive, 커밋이나 push 를 했으면 새 change)과 4. align 6번의 한 줄 링크. 같은 작업 폴더에서 다른 change 도 커밋 전에 archive 했으면 `git restore` 가 그 change 의 기준본 합침까지 지우니 그 change 도 같이 되돌려 다시 archive 하거나 기준본에서 이 change 델타의 Requirement 만 손으로 지운다(리뷰 7회차 7-1, 지울 이름은 `mv` 뒤 `ls openspec/changes/<id>/specs` 로 본다는 7-2 한 구절). 그 둘째 길은 델타가 `## ADDED` 만 있을 때만 맞고 `## MODIFIED`, `## REMOVED`, `## RENAMED` 가 있으면 지운 Requirement 때문에 다시 archive 가 「MODIFIED failed … not found」로 멈추니(openspec 1.6.0 에서 셋 다 확인) 첫째 길을 쓰거나 `git show HEAD:openspec/specs/<영역>/spec.md` 의 원래 블록을 다시 넣게 했고, 첫째 길은 두 change 델타의 새 capability 폴더를 모두 지우게 했다(리뷰 8회차 2-1, 2-2). 문서만 고침(검사는 에이전트 지침이라 그대로). 스크래치 저장소에서 `openspec archive` 뒤 되돌려 Scenario 를 더하고 다시 archive 해 확인
- `stage <id> 4-align` 이 review.md 「의견」을 줄마다 한 건으로 세어, 지적을 묶는 머리 불릿(`- 지적 4건:` 아래 들여쓴 불릿 4개)이나 한 의견을 두 줄로 이어 쓴 글까지 따로 세 「반영 기록 4행 < 5건」으로 멈추던 것: 한 건 = 들여쓰지 않은 불릿 하나(하위 불릿이 있으면 하위 각각, 머리는 안 셈), 불릿 없는 글은 빈 줄로 나뉜 문단 하나로 세고, 멈출 때도 통과할 때도 「의견으로 센 것 n건: 「…」」을 주의 줄로 보여 준다. stages.md 4단계 끝 조건과 review.md 템플릿 의견 안내에 세는 법을 적음
- Scenario 가 많은 change 에서 `tc --stamp` 에 ID 를 손으로 나열해야 한다는 제보: 전부 찍는 옵션은 만들지 않았다(도구는 사람이 단계를 다시 맞췄는지 볼 수 없어 옵션이 있고 없고가 그 점검을 지키지 못하고, 한 줄 예시도 폴더 전체를 한 번에 찍는다. 그래서 옵션 대신 「모든 문서의 단계를 맞춘 뒤에만 찍는다」는 검사 없는 에이전트 지침과 한 줄 예시를 둔다. `--scaffold` 뼈대는 처음부터 지문이 들어 있어 스펙이 안 바뀌었으면 stamp 가 필요 없다). 대신 `--stamp` 가 ID 여러 개를 받는다는 것과 파일 이름에서 ID 를 뽑아 넘기는 한 줄 예시(bash 에서, 스펙 폴더 기준)를 core.md 「지문」, stages.md, SKILL.md, 도움말에 적었다. 동작은 그대로
- 표본 감사 표를 다시 부를 때 헷갈리던 것: 시험 주석에서 ID 를 지우거나 시험 파일 윗줄을 고쳐 표 줄의 `파일:줄` 에 그 ID 가 없어진 줄(ID 를 지웠거나 줄이 밀렸다)이 판정 전 빈 항목으로 표와 「판정 안 한 것」에 남고, 판정을 적은 뒤 집계만 보려고 N 없이 `tc --audit` 를 다시 부르면 새 표본 10쌍이 더해져 「판정 안 한 것」이 늘었다. 그 줄 번호에 ID 가 없는 판정 전 줄은 다음 `--audit` 때 표에서 빠지고(`tc`, `check` 집계는 그 전에도 「줄 번호에 ID 없음」으로 따로 센다), 판정했거나 메모를 적은 줄은 남는다. 줄이 밀린 것이면 같은 파일에 있는 같은 Scenario 의 지금 연결 자리를 같이 보인다(후보가 하나면 표 줄의 `파일:줄` 을 새 자리로 옮기는 것은 아래 「줄이 밀린 표 줄은 후보가 하나면 옮긴다」 항목). `--audit` 은 표에 더할 때 더했다고, 집계만 볼 때는 `tc` 만, 표만 정리할 때는 `--audit 0`, 원치 않으면 표에서 새 줄을 지우라고 알리고 도움말, stages.md, SKILL.md 에도 적었다. 판정과 종료 코드는 그대로
- `tc --audit` 이 만드는 `.specloop/tc-audit.md`(판정 칸을 채우는 작업 파일)가 stages.md 1단계 6번 `.gitignore` 제안 목록에 없어 worktree 의 `git status` 에 계속 `??` 로 보이고 `git add -A` 에 커밋으로 딸려 갈 수 있던 것: 목록과 profile.md, 표본 감사 줄에 「커밋하지 않는 작업 파일」로 적고, `tc --audit` 이 이 파일을 git 이 새 파일로 볼 때(제외 안 됨, 추적 중 아님) 만든 자리에서 `.gitignore` 한 줄을 알린다(이미 init 한 저장소는 1단계 안내를 다시 안 읽어서). 시험 2건
- 스펙 Scenario 문장을 고치면 TC 문서 머리의 「# 스펙 WHEN, THEN」 주석(스펙 사본)을 새 문장으로 바꿀 길이 없어 문서를 지우고 다시 만들거나 손으로 고쳐야 했고, `tc --stamp` 뒤에도 주석이 옛 문장으로 남던 것: `tc --scaffold` 가 이미 있는 TC 문서의 그 주석만 지금 스펙으로 바꾸고(단계, 지문은 그대로라 `낡음` 관문은 남는다) 바뀐 문장을 전, 지금으로 보여 준다. `tc --stamp` 도 주석을 같이 맞추고 같은 전, 지금을 보여 준다. `낡음` 메시지가 이 순서를 알려 준다(바꿀 주석이 없으면 `--scaffold` 는 「뼈대 없음」이 아니라 「바꿀 주석이 없다(주석 줄이 없거나 있는 종류는 이미 지금 스펙이다)」고 하며 단계를 맞춘 뒤 `--stamp` 하라고 말한다). 지문이 지금 스펙과 같은(낡지 않은) 문서에서 주석 문장이 모두 지금 스펙 문장 중 하나이면 모양이 달라도(다른 줄 위로 옮김, 전각 콜론) 사람이 줄 일부를 지웠어도 다시 쓰지 않고(낡음이거나 옛 문장이 남은 문서는 있는 종류의 주석을 모두 지금 스펙 문장으로 다시 쓴다), 사람이 지운 종류의 주석은 되살리지 않으며, LF 위주에 CRLF 가 섞인 문서도 주석 밖 줄은 바이트 그대로 두고 다시 쓰는 주석 줄은 첫 주석 줄의 끝 문자를 따라 갱신한다(지문 태그가 없는 CRLF 문서에 처음 찍을 때 태그 줄 끝이 깨지던 것도 같이 고침)
- `hook` 은 `start` 꼴, `stage` 는 `1-start` 꼴 단계 이름만 받아 같은 단계를 두 꼴로 외워야 하던 것: 둘 다 두 꼴(`hook <id> 1-start`, `before:1-start`, `stage <id> start`)을 받는다. 훅 기록과 loop.md 단계 칸에 남는 이름은 그대로
- 결과 파일이 비었거나(앞 명령이 실패해도 빈 파일이 남는다) XML 로 안 읽히거나 testcase 가 0개면 아무 말 없이 건너뛰어 「결과 없음」만 보이던 것: `tc`, `stage`, `check` 가 그 파일 경로와 이유를 경고로 보인다(JUnit 이 아닌 XML 은 「JUnit 결과가 아님」, results glob 을 좁히라고). 통과, 실패 판정은 그대로
- 새 capability 를 archive 하면 기준본 Purpose 가 OpenSpec 자리표시(TBD)로 남는데(델타에 Purpose 가 없을 때. 1.6.0 은 있어도 안 옮기고 1.7.0 부터 옮긴다. 1.10.0 까지는 `validate --strict` 도 통과시키고 1.11.0 부터 경고로 실패시킨다) stages.md 1단계 5번이 「델타에 쓰면 된다」고 안내하고 검사도 조용히 넘기던 것: 1단계 5번 설명을 바로잡고, 4. align 6번에 기준본으로 옮기라는 안내, `stage <id> 4-align` 끝 조건과 `check` G1 이 이번에 archive 한 change 가 남긴 자리표시 Purpose 를 잡는다(기준판에 없던 자리표시만. 다른 change 가 남긴 옛 자리표시, 옛 archive 폴더만 고친 PR, 같은 change id 의 둘째 archive 는 안 잡음)
- archive 커밋, push, PR 생성 뒤 `stage <id> 5-close` 가 PR 번호가 없다며 막힐 때 무엇을 할지 안내가 없던 것: stages.md 5. close 7번(PR 을 만든 뒤 번호를 적고 stage 를 부르며, 단계 기록과 함께 커밋 하나로 같은 PR 브랜치에 push, push 뒤 커밋을 막는 저장소는 `--check` 로 확인만)과 끝 조건 메시지에 같은 안내. 검사는 그대로
- 화면이 없는 수동 Scenario(채점 스크립트, 명령줄 도구)의 TC 문서를 Given/When/Then 으로 억지로 맞춰야 하던 것: 규칙은 이미 허용했는데 안내가 화면 말뿐이었다. core.md 「TC 문서」에 시험자가 터미널에서 하는 일을 조작으로 쓰라고 적고, `tc --scaffold` 뼈대가 그 Scenario(`수동` + 화면 칸이 `아니오` 같은 부정값)에는 터미널 명령이나 장비 조작을 쓰라고 안내한다. 화면 칸이 비었거나 칸 없는 옛 표의 수동은 전과 같이 화면 안내. 검사는 그대로
- start 를 끝낸 뒤 build 중에 스펙을 늘려야 할 때(Requirement, Scenario 추가나 수정) 절차 안내가 없던 것: stages.md 「build 중 스펙을 늘려야 할 때」(build 4번 아래에서도 가리킨다). 스펙 델타, loop.md 「Scenario」 표 행(없으면 TC 문서가 필요한 것으로 안 셈), `stage <id> 1-start --check`, `tc --scaffold`, `tc --stamp` 순서
- 시험이 스펙 집과 다른 저장소에 있을 때: 표면 `tests`, `behavior` glob 이 `../` 나 절대 경로로 저장소 밖을 가리키거나 `results` glob 이 `../` 로 시작하면 조용히 0건이던 것을 `doctor`가 경고하고, 가는 길(시험 저장소에 멀티레포 프로필 / JUnit 결과만 `.specloop/results/`로)을 profile.md 「시험이 다른 저장소에 있을 때」에 적었다
- 시험을 여러 번에 나눠 돌리면 러너가 앞 결과를 지워(Gradle 은 결과 폴더를 새로 씀, 같은 이름 파일은 덮임) 앞 Scenario 가 「미실행」으로 나오는데 피하는 길 안내가 없던 것: stages.md build 7번과 profile.md 결과 설명에 실행마다 결과를 `.specloop/results/` 아래로 옮겨 쌓되 같은 시험을 다시 돌리면 앞 결과 파일은 지우거나 덮으라는 안내(앞 실패가 남으면 「실패」로 센다). 검사는 그대로
- start 끝 조건(모든 Scenario 에 ID)대로 ID 없는 기준본 Requirement 를 `## MODIFIED` 로 옮기며 Scenario 이름 앞에 ID 를 붙이면 OpenSpec archive 가 기준본 Scenario 를 지운 것으로 보고 거부하는데 길 안내가 없던 것: stages.md 1단계 4번에 같은 브랜치에서 기준본 머리줄도 델타와 같게 고치라는 안내(RENAMED 는 Requirement 이름만, 같은 이름 REMOVED+ADDED 는 archive 거부, OpenSpec 1.6.0 확인), align 6번과 「build 중 스펙을 늘려야 할 때」 1번에서 가리킴. 검사는 그대로(에이전트 지침)
- 큰 저장소에서 `trace`·`asm`이 분 단위로 느리던 문제: 가정 찾기를 `git grep`으로 (큰 모노레포에서 117초 → 3초)
- 화면 Scenario 가 많은 change 에서 `tc --scaffold` 뼈대가 빈칸뿐이라 스펙 WHEN, THEN 을 TC 문서마다 다시 옮겨 쓰던 것: 뼈대가 스펙 WHEN, THEN 문장을 When, Then 칸에 초안으로 넣는다(Given 은 빈칸 그대로). When, Then 이 모두 스펙 문장 그대로면 `tc`, `stage`, `check` 가 「스펙 문장 그대로」 주의를 내고 `tc.md` 에 「스펙 그대로」로 보인다(관문은 통과)
- 다른 시험이 맡는 Scenario ID 를 시험 파일 주석(파일 머리 등)에 적으면 그 파일도 그 Scenario 의 시험으로 이어져 표본 감사에 단정 없는 파일이 뽑히던 것: 연결과 판정은 그대로 두고, `tc --audit` 가 단정 줄이 안 보이는 연결을 표본 밖까지 따로 알리고(표본 메모 칸 「단정 줄 없음」) 표본마다 ID 를 적은 줄을 보여 준다. core.md 5절에 「다른 시험을 가리키는 주석에는 ID 를 적지 않는다」
- 파일 머리 주석에 ID 를 적고 바로 아래 `import { expect } …`, `import static …assertThat`, `from … import assert_…` 가 오면 import 줄을 단정으로 세어 단정 없는 연결 알림이 안 나던 것: 줄머리 import 꼴(`import …`, `from … import …`), 여러 줄로 접힌 import(`import {` … `} from '…'`, `from … import (` … `)`)의 안쪽 줄, 줄 전체가 모듈 가져오기인 `require('…')` 줄(`const { expect } = require('chai')` 등)은 단정으로 세지 않는다(조건을 받는 `require(cond)` 와 단정 안에 든 `expect(() => require('./x')).toThrow()` 는 그대로 센다)
- 표본 감사가 같은 시험 안의 ID 줄(설명 주석과 시험 이름 줄, 시험 이름 줄과 본문 주석)을 두 쌍으로 따로 뽑아 표본 12쌍 중 2쌍이 같은 시험이던 것: 연결과 `tc`, `check` 판정은 줄마다 그대로 두고 `tc --audit` 이 시험 안의 ID 줄을 한 쌍으로 묶어 뽑는다(대표는 시험 안의 첫 ID 줄, 「단정 줄이 안 보이는 연결」도 같은 시험을 한 번만 센다). 표에 그 시험의 줄이 하나라도 있으면 새로 뽑지 않고 옛 판이 두 줄로 올린 표는 지우지 않고 알린다. 시험 시작 줄을 알아본 시험 안이고 60줄 안일 때만 묶어 파일 머리, 파일 끝 주석과 알아보지 못하는 언어는 그대로 줄마다 뽑는다. 표 형식과 종료 코드는 그대로
- 시험 파일 윗줄을 고치면(버그 고치기에서 흔함) 판정해 둔 표본 감사 줄의 `파일:줄` 이 밀려 「줄 번호에 ID 없음」으로 남고 사람이 표를 손으로 고쳐야 하던 것, 줄이 밀린 표 줄은 후보가 하나면 옮긴다: 표 줄의 `파일:줄` 에 ID 가 없고 같은 파일에 같은 Scenario 의 지금 연결이 같은 시험 하나뿐이면 `tc --audit`(`--audit 0` 도)이 그 줄을 새 자리로 옮기고 판정과 메모는 그대로 둔다(판정 전 줄도 같다). 옮긴 줄은 새 ID 줄과 함께 알리고, ID 로만 짝지으니 시험 내용이 바뀌었으면 다시 판정하라고 한다. 후보가 둘 이상이거나 밀린 표 줄이 여럿이거나 새 자리가 이미 표에 있으면 안 옮기고 후보 자리(줄 번호순 3곳, 「외 n」)만 보인다(리뷰 7회차 1-1: 새 자리를 잡은 줄이 빈 줄이어도, 옮길 줄에 판정이 있어도 안 옮긴다. 같은 파일의 같은 ID 시험 둘 중 하나의 ID 만 지웠을 때 그 판정이 다른 시험으로 넘어가 한 번도 판정 안 한 시험이 「맞음」이 되던 것). `tc`, `check` 집계는 옮기기 전에 「옮길 수 있음 k」로 보인다(파일은 안 건드림). 손으로 고쳐 같은 키 두 줄이 된 표(옛 판이 밀린 시험을 빈 줄로 따로 올려 둔 표 포함)는 판정한 줄을 버리지 않고 빈 줄만 뺀다(둘 다 판정했으면 둘 다 남기고 알림). 판정한 채 남은 줄이 10줄을 넘으면 「… 외 n」, 「ID 를 지웠거나 줄이 밀렸다」에 「파일을 옮기거나 지웠다」를 더했다. 표 형식(칸, 머리, 키)과 판정, 종료 코드는 그대로
- 표본 감사가 같은 시험 안의 ID 줄을 묶는 기준(시험 시작 줄)을 못 알아보는 시험 줄이 앞 시험의 몸통으로 합쳐져 서로 다른 시험이 한 쌍으로 가려지던 것(리뷰 6회차 3-1, 3-3): `it.skip`, `it.only`, `it.each(…)(`, `test.describe`, `describe.each` 와 Dart `group(` 도 시험 시작 줄로 보고(묶기용 정규식만 넓히고 단정 읽는 범위는 그대로), 두 ID 줄 사이에 시험이 닫힌 표시(시험 시작 줄과 같거나 얕게 들여쓴 `});`, `}`)가 있으면 묶지 않는다(시험 뒤에 붙은 파일 끝 안내 주석이 앞 시험과 한 쌍이 되어 「단정 줄이 안 보이는 연결」 알림이 빠지던 것도 같이 풀림). 시험 안에서 닫히는 더 깊은 블록과 Dart `) async {`, Java `void lock() {`, Python `):` 줄은 닫힘으로 보지 않는다. `group(` 줄이 앞 시험에 합쳐져 「단정 줄이 안 보이는 연결」 알림에서 빠지던 것도 돌아온다. 연결, 판정, 종료 코드, 표 형식은 그대로. Kotlin `@Test` 와 `fun` 이 두 시작 줄이라 묶이지 않는 것(3-2)은 이 레포에 영향이 없어 그대로 둔다
- `stage <id> 4-align` 의 의견 세기가 한국어 입력에 흔한 불릿과 섞인 들여쓰기에서 옛 판보다 덜 세어 반영 기록이 모자라도 통과하던 것(리뷰 6회차 4-1~4-4): `·`, `•`, `ㆍ`, `‣`, `▪`, `◦`, `○`, `※`, `(1)`, `①` 도 불릿으로 알아본다(`**굵게**`, `-1` 같은 글과 가르려고 `-`, `*`, `+`, `1.` 은 뒤에 공백이 있을 때만 불릿이다). 들여쓰기는 탭을 4칸으로 펴 비교하고 하위 불릿의 수준은 첫 하위 불릿이 정해, 한 칸 어긋나거나 탭과 공백이 섞이거나 4칸과 2칸이 섞인 하위 불릿은 형제로 세고 2칸 이상 더 들여쓴 것만 앞 건에 붙는다. 불릿 없이 빈 줄 없이 이어진 줄을 한 건으로 셌으면 `주의:` 로 그 줄 수와 나누는 법을 알린다. 센 의견 목록은 한 줄에 잇지 않고 번호를 붙여 한 건씩 보이고 10건을 넘으면 「… 외 n건 (전부는 review.md 「의견」)」. stages.md 4. align 끝 조건과 review.md 템플릿 의견 주석(주석 안이라 값으로 읽히지 않는다)에 「더 깊은 불릿과 이어 쓴 줄은 앞 건에 붙는다, 의견마다 불릿이나 빈 줄로 나눈다, 알아보는 불릿」을 적음. 공백 없는 대시(`-A`)는 불릿으로 받지 않는다. 판정과 종료 코드, 끝 조건(반영 기록 행 수 ≥ 답·의견 수)은 그대로
- `tc --scaffold` 가 지문이 지금 스펙과 같은(낡지 않은) TC 문서의 옛 문장 주석을 다시 쓸 때도 「단계를 다시 맞춘 뒤 tc --stamp <ID>」를 붙이던 것(리뷰 6회차 2-1): 지문이 지금 스펙과 같으면 「단계, 지문은 그대로(지문이 지금 스펙이라 stamp 필요 없음)」로 말하고, 지문이 낡았거나 없는 문서에만 stamp 안내를 붙인다. tc 상태가 아니라 지문 값으로 가른다(새 뼈대는 빈칸이 남아 상태가 「형식 오류」여도 지문이 낡았을 수 있다). core.md 「지문」에 같은 말을 적음. 주석을 고치는 조건과 결과 파일, 종료 코드는 그대로
- loop.md 「반영 기록」 「고친 곳」에 커밋 해시를 적으면 push 직전 rebase, squash 병합, amend 뒤 archive 된 loop.md 가 없는 커밋을 가리키던 것: 무엇을 적는지 안내가 없어 해시를 적기 쉬웠다. 템플릿 「반영 기록」 위 주석과 stages.md 4. align 4번에 「파일, Scenario ID, 커밋 제목으로 적고 해시는 적지 않는다」를 더했다(에이전트 지침, 검사는 그대로 행 수만 센다)
- 화면 Scenario 가 많은 change 에서 `tc --scaffold` 뼈대의 Given 빈칸을 같은 준비(계정, 시작 화면)로 문서마다 손으로 채워야 하던 것(15개 문서가 모두 「빈칸이 남았다」, 스크립트로 우회하다 중간에 멈춰 일부 문서만 바뀐 채 남음): `tc --scaffold --given "<줄>"`(여러 번 주면 Given, And 줄)이 새 뼈대와 이미 있는 TC 문서 중 Given 이 괄호 빈칸 그대로인 것을 그 문장으로 채우고 채운 문서와 건너뛴 문서 수를 보인다. 사람이 채운 Given, 지문, When, Then, 주석은 건드리지 않고 `--given` 없이 부르면 전과 같다. 검사와 TC 문서 형식은 그대로(채운 문장이 화면 말인지는 지금처럼 안 본다). `--scaffold` 가 모든 문서를 읽고 바꿀 내용을 다 만든 뒤에 써서 만들다 멈춰도 일부 문서만 남지 않는다
- 스펙 델타 파일을 다른 capability 폴더로 옮긴 뒤 `tc --scaffold` 가 「뼈대를 만들 Scenario 없음」만 말하고 TC 문서 머리 주석 `# 스펙: <델타 경로>` 의 옛 경로를 그대로 두던 것(문서 3개를 sed 로 고침): `tc --scaffold` 가 이미 있는 TC 문서의 그 줄을 지금 Scenario 가 있는 델타 경로로 바꾸고 「스펙 경로」 전, 지금을 보여 준다. 그 줄만 바꾸고 지문, 단계, 그 밖 줄은 바이트 그대로이며 줄 끝 문자(LF, CRLF)를 지킨다. 지문은 안 바뀌니 stamp 안내는 없고 `--stamp` 는 경로를 바꾸지 않는다. 경로가 이미 같으면 파일을 쓰지 않고, 머리에 그 줄이 없는 문서(사람이 지운 문서)에는 새로 넣지 않는다. 검사, 판정, 종료 코드, TC 문서 형식은 그대로(이 줄은 검사도 다른 명령도 읽지 않는 안내 줄이다)
- 앞서 archive 된 change 가 만든 Requirement 를 `## MODIFIED` 로 옮겨 loop.md 「Scenario」 표에 올리면 `tc --scaffold` 가 채운 TC 문서가 있는데도 Given 빈칸 뼈대를 새로 만들어 archive 문서의 Given 이하를 손으로 옮겨 붙이던 것: TC 문서가 없는 Scenario 에 뼈대를 만들 때 앞서 archive 된 change 의 `tc/<ID>.feature` 중 가장 최근 것(archive 폴더 이름의 날짜 순)이 있으면 그것을 가져온다. 머리 주석 경로와 「# 스펙」 주석만 지금 스펙으로 맞추고 지문과 단계는 그대로라, 안 바뀐 Scenario 는 지문이 지금 스펙과 같아 바로 쓰고 바뀐 Scenario 는 `낡음` 으로 단계를 다시 맞춘 뒤 stamp 한다. 「가져옴: <archive 경로> → <새 경로> (지문 지금 | 낡음)」을 보이고, 진행 중인 다른 change 의 `tc/` 는 가져오지 않으며 후보가 없으면 빈 뼈대 그대로다. `--given` 은 가져온 문서의 Given 이 채워져 있으면 건드리지 않는다. 검사, 판정, 종료 코드, TC 문서 형식, 옵션은 그대로
- `tc --scaffold` 가 앞 change 의 같은 ID TC 문서를 ID 만 보고 가져와, 같은 ID 를 다른 뜻으로 쓴 Scenario(병렬 change 둘이 같은 다음 번호를 쓴 꼴)에도 앞 change 의 Given 과 단계가 따라오고 문서를 지워도 다시 가져와 빈 뼈대로 돌아갈 길이 없던 것(리뷰 8회차 4-1, 제보 39번 반영의 보완): 가져올 문서의 지문이 지금 스펙과 다르고(낡음) 그 문서의 옛 「# 스펙 WHEN, THEN」 주석 문장(가져오기 전 사본)이 지금 Scenario 의 WHEN, THEN 문장과 하나도 겹치지 않으면 가져오지 않고 빈 뼈대를 만들며 「가져오지 않음: <archive 경로>(문장이 하나도 안 겹쳐 다른 Scenario 로 봄)」을 보인다. 한 문장이라도 겹치면(THEN 만 바뀐 제보 39번 꼴) 지금처럼 가져오고, 「# 스펙」 주석이 없는 옛 문서는 가릴 문장이 없어 지금처럼 가져오되 지문이 낡았으면 가져온 줄 끝에 「다른 뜻이면 이 문서를 지우고 직접 쓴다」를 붙인다. 가장 최근 후보가 빈 파일(공백뿐인 것 포함)이면 곧바로 빈 뼈대로 가지 않고 그보다 앞선 후보로 내려간다(리뷰 8회차 4-3). 판정, 종료 코드, TC 문서 형식, 옵션은 그대로 + 시험 10건(옛 판에서 5건 실패, 5건은 보호)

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
