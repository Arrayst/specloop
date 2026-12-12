---
name: specloop
description: OpenSpec change 하나를 구현→보고(review.md)→사람 답·의견 반영→스펙·기획 갱신→TC 자동 구축·관리→아카이브까지 한 바퀴 돌린다. 이슈 트래커(지라·GitHub·GitLab)와 저장소 호스팅은 무엇이든 붙여 쓴다. "/specloop init", "/specloop start add-login-lock", "스펙 한 바퀴 돌려줘", "검토 문서 만들어줘", "TC 정리해줘", "스펙 관문 검사", "가정 몇 건이야", "바퀴 이어서 해줘", "닫자" 요청 시 사용.
---

# specloop — OpenSpec 위의 한 바퀴

**목표:** OpenSpec change 하나가 코드가 되기까지, 에이전트는 만들고 보고하고 사람은 md 파일 하나로 답한다. 답은 코드·스펙·기획·테스트로 다시 흘러가고, TC는 스펙에서 자동으로 만들어지고 관리된다.

- **한 바퀴 = OpenSpec change 하나** (`openspec/changes/<change-id>/`). 바퀴 기록 `loop.md` · `review.md` · `tc.md` 는 그 폴더 안에 두고, archive 때 change와 함께 옮겨진다.
- **앞단(기획 → OpenSpec change)은 OpenSpec의 propose 흐름을 그대로 쓴다.** specloop는 그 뒤를 맡는다.
- 이슈 트래커는 선택. 쓰면 프로필 `[tracker]`로 어댑터를 붙인다: [references/integrations.md](references/integrations.md).
- 공통 규칙: [references/core.md](references/core.md). **작업 전에 반드시 읽는다.**
- 저장소마다 다른 것: `.specloop/profile.toml`. 형식: [references/profile.md](references/profile.md).
- 단계별 할 일과 끝 조건: [references/stages.md](references/stages.md).
- 꽂아 쓰기: 프로필 `[[hooks]]`(단계 앞뒤에 명령·지시·스킬)와 `[stages.<단계>] use`(단계를 내 스킬로 교체), 기능 묶음은 **팩**(`packs/<이름>/PACK.md`, 켠 것만 읽는다). 형식: [references/profile.md](references/profile.md) 「꽂아 쓰기」.
- 기계 검사: `scripts/specloop.py` (Python 3.11+, 표준 라이브러리만). OpenSpec CLI 필수.

스크립트는 **이 스킬 폴더**(스킬을 불렀을 때 알려 주는 Base directory) 아래 `scripts/specloop.py`다.

```bash
SL="<이 스킬 폴더>/scripts/specloop.py"
python -X utf8 "$SL" <명령> ...      # Windows 에서 python 이 안 잡히면 py -3.11
# python 이 3.11 미만이면(우분투 22.04 는 3.10) 스크립트가 종료 코드 2 로 안내한다. uv 가 있으면:
uv run --python 3.11 python -X utf8 "$SL" <명령> ...
```

## 명령

| 사용자 입력 | 단계 | 하는 일 | 멈추는 곳 |
|---|---|---|---|
| `/specloop init` | 준비 | 저장소를 보고 `.specloop/profile.toml` 초안, `doctor`로 확인 | 프로필 초안을 보여 주고 승인 |
| `/specloop start <change-id \| 요청>` | 1 | change가 없으면 OpenSpec propose로 만든다. 바퀴 기록 붙이기, Scenario ID·근거 정리, 결정 필요·등급 판정 | **가정 금지 등급 결정이 있으면 질문하고 멈춤** |
| `/specloop build <id>` | 2 | 스펙대로 구현 + 화면·수동 Scenario의 **TC 문서**(`tc/<ID>.feature`) + **Scenario마다 테스트** + `tc --write` | 가정 상한 초과·금지 경로 가정 → 멈춤 |
| `/specloop review <id>` | 3 | `review.md`에 보고(무엇을 만들었나·TC 현황)와 질문을 쓰고 사람에게 제시 | **사람 답 대기** |
| `/specloop align <id>` | 4 | review.md 답·의견을 코드·스펙·기획·테스트에 반영, 같은 브랜치에서 archive, `check` 통과 | 기획 변경은 미리보기 → 승인. 관문 3회 연속 실패면 보고하고 멈춤 |
| `/specloop close <id>` | 5 | PR 본문, 기획 「현재 동작」 절 갱신, 배포·측정 기록 | 커밋·푸시·PR은 사용자 승인 후 |
| `/specloop go <id \| 요청>` | 1→3 | start + build + review를 이어서 | 가정 금지 결정, review |
| `/specloop resume [id]` | — | `loop.md`의 단계·다음을 읽고 거기서 이어 간다 | 그 단계의 멈추는 곳 |
| `/specloop hotfix <id>` | — | 절차를 건너뛴 수정을 등록, 사후 정리 기한 기록 | — |
| `/specloop tc [id]` | — | TC 표(`tc.md`) 다시 생성, 테스트·TC 문서 없는 Scenario 목록. `--audit`이면 표본 감사 표 | — |
| `/specloop check` | — | CI 관문 3개를 지금 브랜치에 실행 | — |
| `/specloop hook <id> [단계]` | — | 그 단계의 실행 주체·훅 목록과 상태, `--run`으로 명령 훅 실행 | 승인 필요 훅 |
| `/specloop status` | — | 진행 중 바퀴 보드(단계·다음 할 일), 만료 가정, 밀린 핫픽스 | — |
| `/specloop trace [plan-gaps \| baseline \| id-candidates \| impact <ID>]` | — | `trace-index.json` 생성, 고아 목록·아무도 맡지 않은 기획 Scenario·도입 기준선·ID 없는 테스트의 후보·영향 질의 | — |

인자 없이 `/specloop`만 오면 `status`를 보여 주고 다음 할 일을 제안한다.

## 스크립트 명령 (사람·CI·에이전트 공용)

```text
specloop.py doctor                          프로필·OpenSpec·경로·정규식 확인
specloop.py new <change-id> [--title T] [--ref 이슈]
                                            change 폴더에 loop.md·review.md 붙이기
specloop.py stage <change-id> <단계> [--check] [--force --why 이유] [--next 메모]
                                            끝 조건 검사 → 채웠으면 loop.md 단계·다음 갱신. 못 채웠으면 거부(1)
specloop.py hook <change-id> <단계|before:단계|after:단계> [--run [--yes] [--again]]
                 [--mark 이름 --result 통과|실패|건너뜀 [--note 메모]]
                                            훅 목록·실행·기록 (loop.md 「훅 기록」)
                                            명령 인자의 단계 이름은 hook, stage 모두 start 꼴과 1-start 꼴 둘 다 된다
specloop.py hotfix <change-id> [--days N]   핫픽스 등록(사후 정리 기한)
specloop.py grade [--base REF] [파일…]      바뀐 파일을 결정 등급으로 분류
specloop.py asm [--change ID]               코드 속 TODO(ASM) ↔ loop.md 가정 표 대조
specloop.py tc [--change ID] [--results GLOB…] [--write] [--scaffold [--given 줄…]] [--stamp ID…] [--audit [N] [--seed S]]
                                            Scenario ↔ TC 문서 ↔ 테스트 ↔ 결과 표, tc.md 생성
                                            --scaffold TC 문서 뼈대(앞서 archive 된 change 에 같은 ID 의 채운 문서가 있으면 가장 최근 것을 가져옴(같은 ID 를 다른 뜻으로 쓴 Scenario 는 가져오지 않고 빈 뼈대), 이미 있는 문서는 「# 스펙」 주석과 머리 주석의 델타 경로만 갱신) · --given 문서마다 같은 준비를 새 뼈대와 Given 이 빈칸인 문서에 한 번에(--scaffold 와 같이, 줄을 여러 번 주면 Given, And, 사람이 채운 Given 은 그대로) · --stamp 다시 맞춘 TC 문서에 스펙 지문(ID 여러 개 가능, 한 줄 예시는 core.md 「지문」)
                                            --audit [N] 표본 N쌍(기본 10)을 호출마다 더한다. 집계만 볼 때는 tc 만, 새 표본 없이 표만 정리는 --audit 0
specloop.py check [--base REF] [--change ID] [--results GLOB…] [--stage build|merge]
                                            CI 관문 3개(아카이브 누락 · 스펙 없는 동작 변경 · 시나리오 실행)
specloop.py render-plan [--write]           기획 문서 <!-- SPEC:AUTO … --> 절을 스펙에서 다시 생성
specloop.py trace [orphans | plan-gaps [접두] | baseline | id-candidates [경로] | impact <ID>] [--all]
                                            trace-index.json 생성·질의
specloop.py status                          바퀴 보드
```

종료 코드: `0` 통과 · `1` 규칙 위반 · `2` 사용법 오류·판정 불가(OpenSpec CLI 없음 포함).

## 반드시 지킬 것

1. **경로 판정이 에이전트 판단을 이긴다.** 등급은 `grade` 결과를 따른다. 내가 「사소하다」고 봐도 가정 금지 경로면 가정 금지다.
2. **가정은 바퀴당 3건까지**(프로필로 조정). 가정마다 「되돌리는 법」 한 줄. 못 적으면 사람 결정으로 올린다.
3. **archive는 코드와 같은 브랜치·같은 PR에서.** 머지 뒤로 미루지 않는다. (프로필 `[gates] archive = "after_merge"`인 팀만 머지·QA 뒤 따로)
4. **TC는 스펙에서 나온다.** TC 문서(`tc/<ID>.feature`)는 스펙 Scenario를 단계로 구체화할 뿐 스펙에 없는 기대값을 만들지 않는다(필요하면 질문 → 스펙 먼저). 테스트에는 Scenario ID를 적는다. `tc.md`는 `tc --write`가 생성한다.
5. **「100%」라고 보고하지 않는다.** 결과는 세 칸: 연결 누락 / 실행 통과·실패·미실행 / 사람 승인.
6. **사람의 말은 review.md로 받는다.** 받은 것과 고친 곳을 loop.md 「반영 기록」에 남긴다.
7. **커밋·푸시·PR·트래커 쓰기는 사용자 승인 후.** 미리보기를 먼저 보여 준다. 저장소 AGENTS.md가 더 엄격하면 그쪽을 따른다.
8. **기획 문서는 승인 없이 고치지 않는다.** `<!-- SPEC:AUTO -->` 절은 `render-plan`으로, 그 밖은 review.md 「스펙·기획 반영 제안」에 올려 승인받은 것만.
9. **단계 시작에 `hook <id> <단계>`, 끝에 after 훅을 다 하고 `stage`.** `stage`가 끝 조건 미충족으로 거부하면 채운다. `--force --why`는 사람이 넘기라고 했을 때만.
   - `run` 훅은 `hook … --run`(승인 필요 훅은 미리보기 → 승인 → `--yes`), `do`·`skill` 훅은 내가 수행하고 `--mark`로 기록한다.
   - `[stages.<단계>] use`가 있으면 그 단계 절차는 그 스킬·문서를 따른다. 끝 조건·기록·승인 규칙은 그대로다.
10. 프로필이 없으면 다른 명령을 하지 말고 `init`부터 제안한다.

## 매 단계 끝 보고 형식

```
[specloop] <change-id> 단계 n 완료 — 다음: <명령>
- 스펙: Requirement +a ~b, Scenario +c ~d
- TC: 통과 p · 실패 f · 미실행 u · 테스트 없음 m
- 가정: n/3 (승인 대기 m)   결정 필요: k (가정 금지 j)
- 관문: 아카이브 ○/× · 스펙 없는 변경 ○/× · 시나리오 실행 ○/×
- 걸린 시간: 에이전트 …, 사람 대기 …
```

숫자는 스크립트 출력에서 옮긴다. 손으로 세지 않는다.
