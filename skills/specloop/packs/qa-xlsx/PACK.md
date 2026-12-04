# 팩: qa-xlsx — QA 시트 내보내기·가져오기

spec의 Scenario를 사람이 쓰는 QA 체크리스트(xlsx)로 뽑고, 사람이 채운 결과를 다시 바퀴로 가져온다.
**정본은 저장소(spec·loop.md)이고 xlsx는 보기다.** 다시 뽑아도 사람이 쓴 칸은 남는다.

필요: `pip install openpyxl` (이 팩만 쓴다. specloop 본체는 표준 라이브러리만).

## 명령

```bash
QA="<이 스킬 폴더>/packs/qa-xlsx/qa_xlsx.py"
python -X utf8 "$QA" export --out qa/<이름>.xlsx --change <id>     # 이번 change
python -X utf8 "$QA" export --out qa/<이름>.xlsx --all             # 기준본 전체 + 진행 중 바퀴 (회귀 QA)
python -X utf8 "$QA" import qa/<이름>.xlsx --change <id> [--write]  # 사람 결과 → 바퀴
```

## 시트

| 시트 | 누가 | 다시 뽑으면 |
|---|---|---|
| 안내 | 처음 한 번 생성 | 그대로 |
| 요약 | 생성 (흐름별 P·F·B·N/A·남음·진행률 수식) | 다시 만듦 |
| 체크리스트 | spec 칸 + 사람 칸(노란 머리) | spec 칸만 다시, 사람 칸 보존 |
| 그 밖(준비·탐색 세션·글리치 점검…) | 사람 | 그대로 |

체크리스트 칸:

- spec에서 (늘 다시 채움): ID · 영역 · 검증 항목 · 근거(기획 ID·change) · 사전 조건 · 절차 · 기대 결과 · 자동 결과 · 증거 · 테스트 · change
  - 사전 조건·절차·기대 결과는 **TC 문서**(`tc/<ID>.feature`)의 준비·조작·확인 단계. TC 문서가 없거나 낡았으면(스펙이 바뀜) 스펙의 GIVEN·WHEN·THEN. `--all`은 가장 최근 TC 문서(아카이브 포함)
- 사람 (보존): 일정 · 흐름 · 우선순위 · 상세 절차 · 환경 · 종류 · 결과 · 실행일 · 메모·이슈 · 담당
- 생성: 순번 · 상태(신규·갱신·삭제됨)

규칙:
- 종류 `자동`인 행의 「결과」는 실행 결과(통과→P, 실패→F, skip→B)로 채워진다. 사람이 쓰는 건 `수동` 행뿐.
- spec에서 사라진 Scenario는 지우지 않고 상태 `삭제됨`으로 남는다(요약 집계에서는 빠짐).
- 「체크리스트」에 이 팩이 모르는 칸이 있으면 `export`가 거부한다(손으로 만든 기존 시트를 덮지 않게). 기존 시트가 있으면 새 파일로 뽑고, 더 적을 것은 다른 시트에 둔다.

## 가져오기

`import`는 이 change의 Scenario 중 **수동**인 행만 본다.
- 결과(P·F·B·N/A)가 있으면 loop.md 「수동 확인」에 한 행(이미 있으면 바꿈). `tc`·관문이 그걸 결과로 읽는다: F는 관문 실패, B는 대기.
- F면 review.md 「의견」에 `- QA F <ID> <검증 항목>: <메모>`. 다음 align이 다른 의견처럼 반영한다.
- 시트의 「종류」가 loop.md 「Scenario」 표와 다르면 알려 준다. loop.md를 고쳐 맞춘다.
- `--write` 없이는 미리보기만.

## 훅으로 붙이기 (선택)

```toml
[[hooks]]
name = "qa-sheet"
on = "after:build"
pack = "qa-xlsx"
run = "python -X utf8 {skill}/packs/qa-xlsx/qa_xlsx.py export --out qa/{change}.xlsx --change {change}"
```

수동 TC가 있는 바퀴라면 review 단계 보고에 시트 경로를 적고, 사람이 채운 뒤 align 시작 전에 `import --write`.
