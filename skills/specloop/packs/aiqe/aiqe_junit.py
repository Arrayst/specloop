#!/usr/bin/env python3
"""aiQE 실행 요약(summary.json) → JUnit XML. specloop 가 Scenario 결과·증거로 읽는다.

    python aiqe_junit.py <aiQE 출력 폴더 또는 summary.json> --out .specloop/results/aiqe-<change>.xml

- testcase 이름 = "<Scenario ID> <제목>". ID 는 aiQE manifest 의 id, 없으면 제목에서 찾는다.
- PASS → 통과 · FAIL/ERROR → failure · 그 밖(BLOCKED·REVIEW_REQUIRED·NOT_RUN·COMPILED) → skipped(이유 포함)
- 증거(블록·화면·영상 보고서)는 <property name="evidence"> 로 남긴다.

종료 코드: 0 변환함 · 2 입력 오류. 결과의 통과·실패는 specloop 가 판정한다.
Python 3.10+, 표준 라이브러리만.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCN = r"SCN-[A-Z0-9]+-\d{3,4}"


def rel_path(p: Path) -> str:
    """실행 위치(보통 저장소 루트) 기준 상대 경로. 드라이브가 다르면 절대 경로."""
    try:
        return Path(os.path.relpath(p, Path.cwd())).as_posix()
    except ValueError:
        return p.as_posix()


def convert(summary: dict, base: Path, scn_re: re.Pattern) -> tuple[ET.Element, list[str]]:
    suite = ET.Element("testsuite", name="aiqe", tests="0")
    warns: list[str] = []
    rows = summary.get("scenarios") or []
    for row in rows:
        rid, title, status = str(row.get("id", "")), str(row.get("title", "")), str(row.get("status", "ERROR"))
        m = scn_re.search(rid) or scn_re.search(title)
        if not m:
            warns.append(f"Scenario ID 없음: {rid} {title} — manifest id 나 제목에 SCN ID 를 넣는다")
        name = f"{m.group(0)} {title}".strip() if m else f"{rid} {title}".strip()
        tc = ET.SubElement(suite, "testcase", name=name, classname="aiqe")
        report = row.get("report") or row.get("reportJson")
        if report:
            props = ET.SubElement(tc, "properties")
            ET.SubElement(props, "property", name="evidence", value=rel_path(base / report))
        reason = str(row.get("reason") or "")
        if status == "PASS":
            pass
        elif status in ("FAIL", "ERROR"):
            ET.SubElement(tc, "failure", message=f"{status} {reason}".strip())
        else:
            ET.SubElement(tc, "skipped", message=f"{status} {reason}".strip())
    suite.set("tests", str(len(rows)))
    return suite, warns


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="aiQE summary.json → JUnit XML")
    ap.add_argument("summary", help="aiQE 출력 폴더 또는 summary.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenario-re", default=SCN, help=f"Scenario ID 정규식 (기본 {SCN})")
    a = ap.parse_args(argv)
    src = Path(a.summary)
    if src.is_dir():
        src = src / "summary.json"
    try:
        summary = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"오류: summary.json 을 읽지 못했다: {src} ({e})", file=sys.stderr)
        return 2
    if not isinstance(summary, dict):
        print("오류: summary.json 형식이 아니다", file=sys.stderr)
        return 2
    suite, warns = convert(summary, src.parent.resolve(), re.compile(a.scenario_re))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n")
    counts = summary.get("counts") or {}
    print(f"aiQE → JUnit: {out} · " + " · ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for w in warns:
        print(f"주의: {w}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(main())
