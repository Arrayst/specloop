"""팩 테스트: aiqe(summary.json → JUnit), qa-xlsx(export·병합·import).

qa-xlsx 는 openpyxl 이 있을 때만 돈다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_specloop import Repo  # noqa: E402

PACKS = Path(__file__).resolve().parent.parent / "skills" / "specloop" / "packs"

try:
    import openpyxl
except ImportError:
    openpyxl = None


def run(repo: Repo, script: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, str(script), *args], cwd=repo.root,
                          capture_output=True, text=True, encoding="utf-8", env=env)


class AiqeTest(unittest.TestCase):
    def test_summary_to_junit_feeds_tc(self):
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
            r.write("qe/runs/add-login-lock/summary.json", json.dumps({
                "schemaVersion": 1, "counts": {"PASS": 1, "FAIL": 1},
                "scenarios": [
                    {"id": "SCN-AUTH-0001", "title": "잠금", "status": "PASS", "report": "SCN-AUTH-0001/index.html"},
                    {"id": "SCN-AUTH-0002", "title": "해제", "status": "FAIL", "reason": "버튼 없음",
                     "report": "SCN-AUTH-0002/index.html"},
                    {"id": "todo-1", "title": "ID 없음", "status": "BLOCKED"},
                ]}, ensure_ascii=False))
            res = run(r, PACKS / "aiqe" / "aiqe_junit.py", "qe/runs/add-login-lock",
                      "--out", ".specloop/results/aiqe-add-login-lock.xml")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("Scenario ID 없음: todo-1", res.stdout)

            out = r.run("tc", "--change", "add-login-lock", "--write").stdout
            self.assertIn("통과 1 · 실패 1", out)
            tc = r.read("openspec/changes/add-login-lock/tc.md")
            self.assertIn("qe/runs/add-login-lock/SCN-AUTH-0002/index.html", tc)
        finally:
            r.close()


@unittest.skipIf(openpyxl is None, "openpyxl 없음")
class QaXlsxTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"))
        loop = "openspec/changes/add-login-lock/loop.md"
        self.r.write(loop, self.r.read(loop).replace(
            "| ID | 표면 | 자동/수동 | 메모 |\n|---|---|---|---|",
            "| ID | 표면 | 자동/수동 | 메모 |\n|---|---|---|---|\n| SCN-AUTH-0002 | server | 수동 | |"))
        self.qa = PACKS / "qa-xlsx" / "qa_xlsx.py"

    def tearDown(self):
        self.r.close()

    def sheet(self) -> dict[str, dict]:
        wb = openpyxl.load_workbook(self.r.root / "qa.xlsx")
        ws = wb["체크리스트"]
        head = [c.value for c in ws[1]]
        return {row[head.index("ID")]: dict(zip(head, row)) for row in ws.iter_rows(min_row=2, values_only=True)}

    def test_export_merge_import(self):
        res = run(self.r, self.qa, "export", "--out", "qa.xlsx", "--change", "add-login-lock")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        rows = self.sheet()
        self.assertEqual(rows["SCN-AUTH-0001"]["결과"], "P")              # 자동은 실행 결과로
        self.assertEqual(rows["SCN-AUTH-0002"]["종류"], "수동")
        self.assertEqual(rows["SCN-AUTH-0002"]["절차"], "30 minutes pass")
        self.assertIn("FRD-AUTH-0001", rows["SCN-AUTH-0002"]["근거"])

        # 사람이 수동 행을 채우고 시트를 하나 더 만든다
        wb = openpyxl.load_workbook(self.r.root / "qa.xlsx")
        ws = wb["체크리스트"]
        head = [c.value for c in ws[1]]
        for row in ws.iter_rows(min_row=2):
            if row[head.index("ID")].value == "SCN-AUTH-0002":
                row[head.index("결과")].value = "F"
                row[head.index("메모·이슈")].value = "30분 뒤에도 잠김"
                row[head.index("흐름")].value = "F01 로그인"
        wb.create_sheet("준비").append(["계정", "A"])
        wb.save(self.r.root / "qa.xlsx")

        # spec 이 바뀐 뒤 다시 뽑아도 사람 칸과 다른 시트는 남는다
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("30 minutes pass", "30 minutes pass\n- **AND** the user logs in again"))
        res = run(self.r, self.qa, "export", "--out", "qa.xlsx", "--change", "add-login-lock")
        self.assertIn("갱신 1", res.stdout)
        rows = self.sheet()
        self.assertEqual(rows["SCN-AUTH-0002"]["결과"], "F")
        self.assertEqual(rows["SCN-AUTH-0002"]["흐름"], "F01 로그인")
        self.assertEqual(rows["SCN-AUTH-0002"]["상태"], "갱신")
        self.assertIn("the user logs in again", rows["SCN-AUTH-0002"]["절차"])
        self.assertIn("준비", openpyxl.load_workbook(self.r.root / "qa.xlsx").sheetnames)

        res = run(self.r, self.qa, "import", "qa.xlsx", "--change", "add-login-lock", "--write")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        loop = self.r.read("openspec/changes/add-login-lock/loop.md")
        self.assertRegex(loop, r"\| SCN-AUTH-0002 \| [^|]*\| F \|")
        self.assertIn("QA F SCN-AUTH-0002", self.r.read("openspec/changes/add-login-lock/review.md"))
        out = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec").stdout
        self.assertIn("G3 SCN-AUTH-0002 수동 확인 실패", out)

        # 다시 가져와도 의견이 겹치지 않는다
        run(self.r, self.qa, "import", "qa.xlsx", "--change", "add-login-lock", "--write")
        self.assertEqual(self.r.read("openspec/changes/add-login-lock/review.md").count("QA F SCN-AUTH-0002"), 1)

    def test_removed_scenario_kept_as_deleted(self):
        run(self.r, self.qa, "export", "--out", "qa.xlsx", "--change", "add-login-lock")
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        t = self.r.read(d)
        self.r.write(d, t[:t.index("#### Scenario: SCN-AUTH-0002")])
        run(self.r, self.qa, "export", "--out", "qa.xlsx", "--change", "add-login-lock")
        self.assertEqual(self.sheet()["SCN-AUTH-0002"]["상태"], "삭제됨")


if __name__ == "__main__":
    unittest.main()
