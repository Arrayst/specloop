#!/usr/bin/env python3
"""QA 시트(xlsx) ↔ spec Scenario.

    python qa_xlsx.py export --out qa.xlsx [--change <id> | --all] [--results GLOB…]
    python qa_xlsx.py import qa.xlsx --change <id> [--write]

export: Scenario 를 「체크리스트」 시트로. 파일이 이미 있으면 사람 칸(일정·흐름·우선순위·상세 절차·환경·종류·
        결과·실행일·메모·담당)은 ID 로 맞춰 그대로 두고 spec 에서 오는 칸만 다시 채운다. 사라진 Scenario 는
        지우지 않고 「삭제됨」. 다른 시트(안내·준비 등 사람이 만든 것)는 건드리지 않는다.
import: 사람이 채운 수동 TC 결과를 loop.md 「수동 확인」으로, F 는 review.md 「의견」으로. --write 없으면 미리보기.

저장소 루트에서 실행한다. openpyxl 필요 (pip install openpyxl). specloop 본체는 계속 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import specloop as sl  # noqa: E402

try:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:          # export/import 를 부를 때 알린다
    openpyxl = None

SHEET, SUMMARY = "체크리스트", "요약"
# (머리, 출처, 너비)  spec = 늘 spec·결과에서 다시 채움 · human = 사람 칸(보존) · gen = 생성
COLS = [
    ("순번", "gen", 6), ("일정", "human", 8), ("흐름", "human", 14), ("우선순위", "human", 9),
    ("ID", "spec", 16), ("영역", "spec", 10), ("검증 항목", "spec", 30), ("근거", "spec", 20),
    ("사전 조건", "spec", 30), ("절차", "spec", 38), ("기대 결과", "spec", 38), ("상세 절차", "human", 38),
    ("환경", "human", 10), ("종류", "human", 8), ("자동 결과", "spec", 10), ("결과", "human", 7),
    ("실행일", "human", 11), ("메모·이슈", "human", 26), ("담당", "human", 8),
    ("증거", "spec", 26), ("테스트", "spec", 26), ("change", "spec", 18), ("상태", "gen", 9),
]
HEAD = [c[0] for c in COLS]
LISTS = {"결과": "P,F,B,N/A", "종류": "자동,수동", "담당": "AI,사람,함께,N/A,보류", "우선순위": "필수,가능하면,여유"}
AUTO_TO_PF = {"통과": "P", "실패": "F", "skip": "B"}


def need_openpyxl() -> None:
    if openpyxl is None:
        raise sl.UsageError("openpyxl 이 없다 — pip install openpyxl (이 팩만 쓴다)")


def gwt(body: list[str]) -> tuple[str, str, str]:
    """Scenario 본문 → (사전 조건, 절차, 기대 결과). AND·BUT 은 바로 앞 칸에 붙인다."""
    parts: dict[str, list[str]] = {"GIVEN": [], "WHEN": [], "THEN": []}
    cur = "WHEN"
    for b in body:
        t = re.sub(r"^[-*+]\s+", "", b.strip())
        m = re.match(r"\*\*(GIVEN|WHEN|THEN|AND|BUT)\*\*\s*(.*)", t, re.I)
        if m:
            if m[1].upper() in parts:
                cur = m[1].upper()
            t = m[2]
        parts[cur].append(t.replace("**", "").strip())
    when = parts["WHEN"]
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(when, 1)) if len(when) > 1 else "".join(when)
    return "\n".join(parts["GIVEN"]), steps, "\n".join(parts["THEN"])


def feature_gwt(steps: list[dict]) -> tuple[str, str, str]:
    """TC 문서 단계 → (사전 조건, 절차, 기대 결과). 스펙과 맞는(낡지 않은) TC 문서만 쓴다."""
    by = {"준비": [], "조작": [], "확인": []}
    for s in steps:
        by[s["kind"]].append(s["text"])
    when = by["조작"]
    proc = "\n".join(f"{i}. {s}" for i, s in enumerate(when, 1)) if len(when) > 1 else "".join(when)
    return "\n".join(by["준비"]), proc, "\n".join(by["확인"])


def apply_feature(row: dict, tc: dict | None) -> None:
    if tc and tc["state"] in ("정상", "막힘"):
        row["사전 조건"], row["절차"], row["기대 결과"] = feature_gwt(tc["steps"])


def spec_rows(prof: sl.Profile, files: list[Path], cid: str) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for f in files:
        for r in sl.parse_spec(prof, f):
            if r["op"] == "REMOVED":
                continue
            for s in r["scenarios"]:
                if not s["id"]:
                    continue
                pre, steps, exp = gwt(s["body"])
                rows[s["id"]] = {
                    "ID": s["id"], "영역": f.parent.name, "검증 항목": s["title"].replace(s["id"], "").strip(),
                    "근거": " / ".join(sorted(r["plan"]) + ([cid] if cid else [])),
                    "사전 조건": pre, "절차": steps, "기대 결과": exp, "change": cid, "kind": "자동", "body": s["body"],
                }
    return rows


def collect(prof: sl.Profile, a) -> dict[str, dict]:
    """Scenario ID → 행 (spec 칸 + 자동 결과·테스트·증거)."""
    out: dict[str, dict] = {}
    if a.all:
        base = sorted((prof.openspec / "specs").rglob("spec.md")) if (prof.openspec / "specs").exists() else []
        rows = spec_rows(prof, base, "")
        feats = sl.latest_features(prof)
        for sid, r in rows.items():
            if sid in feats:
                scn = {"id": sid, "title": f"{sid} {r['검증 항목']}", "body": r["body"]}
                apply_feature(r, sl.parse_feature(sl.read_text(feats[sid]) or "", sid, scn))
        sl.link_tests(prof, rows, sl.all_result_globs(prof, a.results))
        out.update(rows)
    cids = [a.change] if a.change else ([d.name for d in sl.active_loops(prof)] if a.all else [])
    if not cids and not a.all:
        loops = sl.active_loops(prof)
        if len(loops) != 1:
            raise sl.UsageError("--change <id> 또는 --all")
        cids = [loops[0].name]
    for cid in cids:
        d, _ = sl.change_dir(prof, cid)
        if not d:
            raise sl.UsageError(f"change 가 없다: {cid}")
        rows = spec_rows(prof, sorted(d.glob("specs/**/spec.md")), cid)
        tc, _, _ = sl.tc_matrix(prof, cid, a.results)
        for t in tc:
            if t["id"] in rows:
                rows[t["id"]].update(kind=t["kind"], tests=t["tests"], evidence=t.get("evidence", []), result=t["result"])
                apply_feature(rows[t["id"]], t.get("tc"))
        out.update(rows)
    for r in out.values():
        r["자동 결과"] = "-" if r["kind"] == "수동" else r.get("result", "")
        r["테스트"] = "\n".join(r.get("tests", [])[:3])
        r["증거"] = "\n".join(r.get("evidence", [])[:3])
    return out


def read_sheet(ws) -> tuple[dict[str, dict], list[str], list[str]]:
    head = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    rows, order = {}, []
    for vals in ws.iter_rows(min_row=2, values_only=True):
        d = {h: v for h, v in zip(head, vals) if h}
        i = str(d.get("ID") or "").strip()
        if i and i not in rows:
            rows[i] = d
            order.append(i)
    return rows, order, [h for h in head if h and h not in HEAD]


def merge(new: dict[str, dict], old: dict[str, dict], order: list[str]) -> tuple[list[dict], dict]:
    stat = {"신규": 0, "갱신": 0, "그대로": 0, "삭제됨": 0}
    ids = [i for i in order if i in new] + sorted(i for i in new if i not in old)
    out = []
    for i in ids:
        n, o = new[i], old.get(i, {})
        row = {h: o.get(h) for h, src, _ in COLS if src == "human"}
        row.update({h: n.get(h, "") for h, src, _ in COLS if src == "spec"})
        if not row.get("종류"):
            row["종류"] = n["kind"]
        if row["종류"] != "수동":
            row["결과"] = AUTO_TO_PF.get(n.get("자동 결과", ""), "")   # 자동 TC 의 결과는 실행 결과가 정한다
        if not o:
            row["상태"] = "신규"
        else:
            changed = any(str(o.get(h) or "") != str(row.get(h) or "") for h, src, _ in COLS
                          if src == "spec" and h not in ("자동 결과", "증거", "테스트"))
            row["상태"] = "갱신" if changed else ""
        stat[row["상태"] or "그대로"] += 1
        out.append(row)
    for i in order:
        if i not in new:
            row = {h: old[i].get(h) for h in HEAD}
            row["상태"] = "삭제됨"
            stat["삭제됨"] += 1
            out.append(row)
    for n, row in enumerate(out, 1):
        row["순번"] = n
    return out, stat


def write_sheet(wb, rows: list[dict]) -> None:
    idx = wb.sheetnames.index(SHEET) if SHEET in wb.sheetnames else len(wb.sheetnames)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET, idx)
    ws.append(HEAD)
    for r in rows:
        ws.append([r.get(h) if r.get(h) is not None else None for h in HEAD])
    bold, fill = Font(bold=True), PatternFill("solid", fgColor="DDE6F0")
    wrap = Alignment(wrap_text=True, vertical="top")
    for i, (h, src, w) in enumerate(COLS, 1):
        col = get_column_letter(i)
        ws.column_dimensions[col].width = w
        c = ws.cell(row=1, column=i)
        c.font, c.fill = bold, fill
        if src == "human":
            c.fill = PatternFill("solid", fgColor="FFF2CC")    # 사람이 쓰는 칸
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = wrap
    last = max(ws.max_row, 2)
    ws.freeze_panes = "F2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLS))}{last}"
    for h, opts in LISTS.items():
        col = get_column_letter(HEAD.index(h) + 1)
        dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{col}2:{col}{max(last, 500)}")


def write_summary(wb, rows: list[dict]) -> None:
    if SUMMARY in wb.sheetnames:
        idx = wb.sheetnames.index(SUMMARY)
        del wb[SUMMARY]
    else:
        idx = wb.sheetnames.index(SHEET)
    ws = wb.create_sheet(SUMMARY, idx)
    col = {h: get_column_letter(HEAD.index(h) + 1) for h in ("흐름", "결과", "ID", "상태")}
    rng = {k: f"'{SHEET}'!${v}$2:${v}$2000" for k, v in col.items()}
    ws.append(["흐름", "전체", "P", "F", "B", "N/A", "남음", "진행률"])
    flows = sorted({str(r.get("흐름") or "") for r in rows if r.get("상태") != "삭제됨"})
    for n, fl in enumerate(flows, 2):
        crit = f'{rng["흐름"]},"{fl}",{rng["ID"]},"<>",{rng["상태"]},"<>삭제됨"'
        ws.append([fl or "(흐름 미정)", f"=COUNTIFS({crit})"]
                  + [f'=COUNTIFS({crit},{rng["결과"]},"{v}")' for v in ("P", "F", "B", "N/A")]
                  + [f"=B{n}-SUM(C{n}:F{n})", f"=IF(B{n}=0,0,(B{n}-G{n})/B{n})"])
        ws.cell(row=n, column=8).number_format = "0%"
    t = len(flows) + 2
    ws.append(["합계"] + [f"=SUM({get_column_letter(c)}2:{get_column_letter(c)}{t - 1})" for c in range(2, 8)]
              + [f"=IF(B{t}=0,0,(B{t}-G{t})/B{t})"])
    ws.cell(row=t, column=8).number_format = "0%"
    for c in ws[1] + ws[t]:
        c.font = Font(bold=True)
    ws.column_dimensions["A"].width = 22


def guide_sheet(wb, prof: sl.Profile, scope: str) -> None:
    ws = wb.active
    ws.title = "안내"
    for r in [
        (f"{prof.name} QA 체크리스트", ""),
        ("생성", f"{dt.date.today().isoformat()} · specloop qa-xlsx · 범위 {scope}"),
        ("하는 법", "「체크리스트」의 노란 칸만 쓴다. 결과는 P 통과 · F 실패 · B 막힘 · N/A 제외."),
        ("자동 TC", "종류가 「자동」인 행의 결과는 테스트 실행 결과로 채워진다. 손으로 쓰지 않는다."),
        ("다시 뽑기", "spec 이 바뀌면 다시 export 한다. 노란 칸과 다른 시트는 그대로 남는다. 상태: 신규·갱신·삭제됨."),
        ("돌려보내기", "수동 TC 결과는 qa_xlsx.py import 로 바퀴(loop.md·review.md)에 들어간다. F 는 다음 반영 단계에서 처리된다."),
    ]:
        ws.append(list(r))
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 100


def cmd_export(prof: sl.Profile, a) -> int:
    need_openpyxl()
    new = collect(prof, a)
    out = Path(a.out)
    if out.exists():
        wb = openpyxl.load_workbook(out)
        old, order, extra = read_sheet(wb[SHEET]) if SHEET in wb.sheetnames else ({}, [], [])
        if extra and not a.force:
            raise sl.UsageError(f"「{SHEET}」에 이 팩이 모르는 칸이 있다 — {', '.join(extra)}. 다시 뽑으면 빠진다. "
                                "손으로 만든 시트라면 새 파일로 뽑는다 (정말 덮으려면 --force)")
    else:
        wb = openpyxl.Workbook()
        guide_sheet(wb, prof, "전체" if a.all else (a.change or "진행 중 바퀴"))
        old, order = {}, []
    rows, stat = merge(new, old, order)
    write_sheet(wb, rows)
    write_summary(wb, rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"썼다: {out} · Scenario {len(new)} · " + " · ".join(f"{k} {v}" for k, v in stat.items() if v))
    return 0


def cmd_import(prof: sl.Profile, a) -> int:
    need_openpyxl()
    wb = openpyxl.load_workbook(a.xlsx, data_only=True)
    if SHEET not in wb.sheetnames:
        raise sl.UsageError(f"「{SHEET}」 시트가 없다")
    rows, _, _ = read_sheet(wb[SHEET])
    cid = a.change
    d, _ = sl.change_dir(prof, cid)
    if not d or not (d / sl.LOOP).exists():
        raise sl.UsageError(f"바퀴 기록이 없다: {cid}")
    loop_p, rev_p = d / sl.LOOP, d / sl.REVIEW
    loop, rev = sl.read_text(loop_p) or "", sl.read_text(rev_p) or ""
    kinds = {}
    for r in sl.parse_table(loop, "Scenario"):
        m = prof.re_scn.search(r.get("ID", ""))
        if m:
            kinds[m.group(0)] = "수동" if "수동" in r.get("자동/수동", "") else "자동"
    ids = {s["id"] for s in sl.change_scenarios(prof, d) if s["id"]} | set(kinds)
    done, opinions = [], []
    for sid in sorted(ids):
        r = rows.get(sid)
        if not r:
            continue
        res = str(r.get("결과") or "").strip()
        xk = str(r.get("종류") or "").strip()
        if xk and kinds.get(sid, "자동") != xk:
            print(f"주의: {sid} 종류가 다르다 — loop.md {kinds.get(sid, '자동')} · 시트 {xk} (loop.md 「Scenario」 표를 고친다)")
        if not res or (kinds.get(sid) != "수동" and xk != "수동"):
            continue
        how = str(r.get("상세 절차") or r.get("절차") or "").split("\n")[0][:60].replace("|", "/")
        when = r.get("실행일")
        when = when.date().isoformat() if isinstance(when, dt.datetime) else str(when or "")
        who = " ".join(x for x in (when, str(r.get("담당") or "")) if x)
        done.append((sid, f"| {sid} | {how} | {res} | {who} |"))
        if sl.manual_result(res)[0] == "수동 실패":
            memo = str(r.get("메모·이슈") or "").replace("\n", " ")
            line = f"- QA F {sid} {r.get('검증 항목') or ''}: {memo}".rstrip(": ")
            if f"QA F {sid}" not in rev:
                opinions.append(line)
    for sid, line in done:
        print(f"수동 확인 ← {line}")
        pat = re.compile(rf"^\|\s*{re.escape(sid)}\s*\|[^\r\n]*", re.M)
        sec = sl.section(loop, "수동 확인")
        if pat.search(sec):
            start = loop.find("## 수동 확인")
            loop = loop[:start] + pat.sub(line.replace("\\", "\\\\"), loop[start:], count=1)
        else:
            loop = sl.add_to_section(loop, "수동 확인", line, ["Scenario", "확인 방법", "결과", "날짜·확인자"])
    for o in opinions:
        print(f"review.md 의견 ← {o}")
        rev = sl.add_to_section(rev, "의견", o)
    if not done and not opinions:
        print("가져올 수동 결과가 없다")
        return 0
    if a.write:
        sl.write_utf8(loop_p, loop)
        if opinions:
            sl.write_utf8(rev_p, rev)
        print(f"썼다: {loop_p}" + (f", {rev_p}" if opinions else ""))
    else:
        print("미리보기 — --write 로 쓴다")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="qa_xlsx", description="QA 시트(xlsx) ↔ spec Scenario")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export"); p.add_argument("--out", required=True)
    p.add_argument("--change"); p.add_argument("--all", action="store_true"); p.add_argument("--results", nargs="*")
    p.add_argument("--force", action="store_true", help="모르는 칸이 있는 체크리스트도 덮는다")
    p = sub.add_parser("import"); p.add_argument("xlsx"); p.add_argument("--change", required=True)
    p.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    try:
        prof = sl.Profile(sl.repo_root(Path.cwd()))
        return {"export": cmd_export, "import": cmd_import}[a.cmd](prof, a)
    except sl.UsageError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
