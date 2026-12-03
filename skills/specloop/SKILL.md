---
name: specloop
description: 스펙 주도 한 바퀴(티켓 하나)를 기획→스펙→코딩→사람 결정→맞춤→닫기까지 돌린다. 공통 핵심 규칙 + 프로젝트 프로필(모노레포·멀티레포)로 어느 저장소에서나 쓴다. "/specloop init", "/specloop start PROJ-123", "스펙 한 바퀴 돌려줘", "검토 문서 만들어줘", "스펙 관문 검사", "가정 몇 건이야", "티켓 닫자" 요청 시 사용.
---

# specloop — 스펙 한 바퀴

**목표:** 스펙을 동작의 정본으로 두고, 코드·스펙·아카이브를 한 MR에 묶어 CI가 어긋남을 막고, 사람은 티켓당 한 번 결정한다.

- 한 바퀴 = 지라 티켓(CHG) 하나. 기획 전체를 먼저 다 빼지 않는다.
- 공통 규칙은 [references/core.md](references/core.md). **작업 전에 반드시 읽는다.**
- 프로젝트마다 다른 것(표면·경로·명령·스펙 위치)은 저장소의 `.specloop/profile.toml`. 형식은 [references/profile.md](references/profile.md).
- 단계별 할 일은 [references/stages.md](references/stages.md).
- 기계 검사는 `scripts/specloop.py` (Python 3.11+, 표준 라이브러리만).

스크립트는 **이 스킬 폴더**(스킬을 불렀을 때 알려 주는 Base directory) 아래 `scripts/specloop.py`다. 플러그인으로 깔았든 `~/.claude/skills/specloop`에 직접 뒀든 그 경로를 쓴다.

```bash
SL="<이 스킬 폴더>/scripts/specloop.py"
python -X utf8 "$SL" <명령> ...
```

## 명령

| 사용자 입력 | 단계 | 하는 일 | 멈추는 곳 |
|---|---|---|---|
| `/specloop init` | 준비 | 저장소 배치를 보고 `.specloop/profile.toml` 초안 작성, `doctor`로 확인 | 프로필 초안을 사용자에게 보여 주고 승인 |
| `/specloop start <KEY>` | 1 | 지라·기획 읽기 → CHG 생성 → 스펙 변경분(Requirement·Scenario) 초안 → 결정 필요 목록, 등급 판정 | **가정 금지 등급 결정이 있으면 여기서 질문하고 멈춤** |
| `/specloop build <KEY>` | 2 | 스펙대로 구현, 테스트에 Scenario ID, 미정은 `TODO(ASM-…)` | 가정 상한 초과·가정 금지 경로에 가정 → 멈춤 |
| `/specloop review <KEY>` | 3 | 검토 문서 `REVIEW.md` 1개 생성 후 사용자에게 제시 | **사람 답변 대기** |
| `/specloop align <KEY>` | 4 | 답변대로 스펙·코드 수정, 같은 브랜치에서 아카이브, `check` 통과까지 | 관문 실패가 3번 반복되면 보고하고 멈춤 |
| `/specloop close <KEY>` | 5 | MR 본문, 기획 「현재 동작」 절 갱신, 배포 기록, 측정값 기록 | 커밋·푸시·MR은 사용자 승인 후 |
| `/specloop go <KEY>` | 1→3 | start + build + review를 쉬지 않고. 1단계에서 가정 금지 결정이 나오면 그때 멈춤 | review |
| `/specloop hotfix <KEY>` | — | 절차를 건너뛴 수정을 등록, 사후 정리 기한(기본 3영업일) 기록 | — |
| `/specloop check` | — | CI 관문 3개를 지금 브랜치에 실행 | — |
| `/specloop status` | — | 진행 중 CHG 보드, 만료 임박 가정, 밀린 핫픽스 | — |
| `/specloop trace [impact <ID>]` | — | `trace-index.json` 생성, 고아 목록·영향 질의 | — |

인자 없이 `/specloop`만 오면 `status`를 보여 주고 다음 할 일을 제안한다.

## 스크립트 명령 (사람·CI·에이전트 공용)

```text
specloop.py doctor                       프로필 읽기·경로 존재·ID 정규식 확인
specloop.py new <KEY> [--title T]        .specloop/changes/<KEY>/CHG.md, REVIEW.md 생성
specloop.py hotfix <KEY> [--days N]      핫픽스 등록(사후 정리 기한)
specloop.py grade [--base REF] [파일…]   바뀐 파일을 결정 등급으로 분류
specloop.py asm [--key KEY]              코드 속 TODO(ASM) ↔ CHG 가정 표 대조, 상한·만료·금지 경로
specloop.py check [--base REF] [--key KEY] [--results GLOB…] [--stage build|merge]
                                         CI 관문 3개(아카이브 누락 · 스펙 없는 동작 변경 · 시나리오 실행)
specloop.py render-plan [--write]        기획 문서 <!-- SPEC:AUTO … --> 절을 스펙에서 다시 생성
specloop.py trace [orphans | impact <ID>]  trace-index.json 생성·질의
specloop.py status                       CHG 보드
```

종료 코드: `0` 통과 · `1` 규칙 위반 · `2` 사용법 오류·판정 불가.

## 반드시 지킬 것

1. **경로 판정이 에이전트 판단을 이긴다.** 등급은 `grade` 결과를 따른다. 내가 「사소하다」고 봐도 가정 금지 경로면 가정 금지다.
2. **가정은 CHG당 3건까지**(프로필로 조정). 가정마다 「되돌리는 법」 한 줄. 못 적으면 사람 결정으로 올린다.
3. **아카이브는 코드와 같은 브랜치·같은 MR에서.** 머지 뒤로 미루지 않는다.
4. **테스트에 Scenario ID를 적는다.** 별도 TC 문서를 만들지 않는다.
5. **「100%」라고 보고하지 않는다.** 결과는 세 칸: 연결 누락 / 실행 통과·실패·미실행 / 사람 승인.
6. **커밋·푸시·MR·지라 쓰기는 사용자 승인 후.** 미리보기를 먼저 보여 준다. 저장소 AGENTS.md가 더 엄격하면 그쪽을 따른다.
7. **기획 저장소의 정본 문서는 내가 직접 고치지 않는다.** 예외는 `<!-- SPEC:AUTO -->` 절 재생성(`render-plan`)뿐이고, 그것도 사용자 승인 후.
8. 프로필이 없으면 다른 명령을 하지 말고 `init`부터 제안한다.

## 매 단계 끝 보고 형식

```
[specloop] <KEY> 단계 n 완료 — 다음: <명령>
- 스펙: Requirement +a ~b, Scenario +c ~d
- 가정: n/3 (승인 대기 m)   결정 필요: k (가정 금지 j)
- 관문: 아카이브 ○/× · 스펙 없는 변경 ○/× · 시나리오 실행 통과 p / 실패 f / 미실행 u
- 걸린 시간: 에이전트 …, 사람 대기 …
```

숫자는 스크립트 출력에서 옮긴다. 손으로 세지 않는다.
