"""specloop.py 회귀 테스트. 표준 라이브러리만.

실행: python -X utf8 -m unittest discover -s tests -v
OpenSpec CLI 가 있으면 실제 archive 까지 도는 통합 테스트도 돈다.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "specloop" / "scripts" / "specloop.py"

sys.path.insert(0, str(SCRIPT.parent))
import specloop  # noqa: E402

HAS_OPENSPEC = shutil.which("openspec") is not None

PROFILE = textwrap.dedent("""\
    name = "t"
    [plan]
    root = "docs/plan"
    [[surfaces]]
    name = "server"
    root = "server"
    behavior = ["server/src/main/**"]
    tests = ["server/src/test/**"]
    results = ["server/build/*.xml"]
    [grades]
    forbidden = ["server/src/main/security/**"]
    [gates]
    base = "main"
    """)

DELTA = textwrap.dedent("""\
    ## Purpose
    Protect user accounts from password guessing by locking them after repeated failures.

    ## ADDED Requirements
    ### Requirement: Account lock
    The system SHALL lock the account after 5 failed logins.
    근거: FRD-AUTH-0001

    #### Scenario: SCN-AUTH-0001 lock after five failures
    - **WHEN** a user fails login 5 times
    - **THEN** the account is locked

    #### Scenario: SCN-AUTH-0002 unlock after timeout
    - **WHEN** 30 minutes pass
    - **THEN** the account is unlocked
    """)

PROPOSAL = "## Why\nBrute force.\n\n## What Changes\n- Lock account after 5 failures.\n"
TASKS = "## 1. Impl\n- [x] 1.1 lock\n"


class Repo:
    """임시 git 저장소. 파일은 바이트 그대로 쓴다(줄바꿈 변환 없음)."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")
        self.write(".specloop/profile.toml", PROFILE)
        self.write("openspec/specs/.gitkeep", "")
        self.write("openspec/changes/archive/.gitkeep", "")
        self.write("README.md", "x\n")
        self.commit()
        self.git("checkout", "-q", "-b", "feature")

    def close(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=self.root, check=True, capture_output=True)

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p

    def read(self, rel: str) -> str:
        return (self.root / rel).read_bytes().decode("utf-8")

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", "c")

    def run(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONUTF8": "1"}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root,
                              capture_output=True, text=True, encoding="utf-8", env=env)

    def change(self, cid: str = "add-login-lock") -> None:
        """OpenSpec propose 가 만든 것처럼 change 를 만들고 바퀴를 붙인다."""
        d = f"openspec/changes/{cid}"
        self.write(f"{d}/proposal.md", PROPOSAL)
        self.write(f"{d}/tasks.md", TASKS)
        self.write(f"{d}/specs/auth/spec.md", DELTA)
        r = self.run("new", cid, "--title", "로그인 잠금", "--ref", "PROJ-1")
        assert r.returncode == 0, r.stdout + r.stderr

    def junit(self, *cases: tuple[str, str]) -> None:
        body = "".join(
            f'<testcase name="{n}" classname="LockTest">' + ("<failure/>" if s == "fail" else "") + "</testcase>"
            for n, s in cases)
        self.write("server/build/TEST-lock.xml", f'<testsuite>{body}</testsuite>')


# ---------------------------------------------------------------- 단위

class UnitTest(unittest.TestCase):
    def test_has_id_whole_only(self):
        self.assertTrue(specloop.has_id('it("SCN-AUTH-001 잠금")', "SCN-AUTH-001"))
        self.assertTrue(specloop.has_id("SCN-AUTH-001로그인", "SCN-AUTH-001"))
        self.assertFalse(specloop.has_id("SCN-AUTH-0012", "SCN-AUTH-001"))
        self.assertFalse(specloop.has_id("XSCN-AUTH-001", "SCN-AUTH-001"))

    def test_glob(self):
        m = specloop.match_any
        self.assertTrue(m("server/src/main/a/controller/X.java", ["server/src/main/**/controller/**"]))
        self.assertTrue(m("UserDto.java", ["**/*Dto.java"]))
        self.assertFalse(m("src/main/a/controller/X.java", ["server/src/main/**/controller/**"]))
        self.assertFalse(m("a/b/c.java", ["a/*.java"]))

    def test_asm_id(self):
        m = specloop.ASM_RE.search("// TODO(ASM-fix-v2-3): x | 되돌리기: y")
        self.assertEqual((m[1], m[2]), ("fix-v2", "3"))
        m = specloop.ASM_RE.search("# TODO(ASM-add-login-lock-1): x")
        self.assertEqual((m[1], m[2]), ("add-login-lock", "1"))


# ---------------------------------------------------------------- 바퀴 = OpenSpec change

class LoopTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()

    def tearDown(self):
        self.r.close()

    def test_new_inside_change(self):
        self.r.change()
        loop = self.r.read("openspec/changes/add-login-lock/loop.md")
        self.assertIn("- 참조: PROJ-1", loop)
        self.assertIn("- 단계: 0-new", loop)
        self.assertIn("- 다음: /specloop start add-login-lock", loop)
        self.assertNotIn("\r", loop)
        self.assertTrue((self.r.root / "openspec/changes/add-login-lock/review.md").exists())

    def test_new_rejects_non_kebab(self):
        self.assertEqual(self.r.run("new", "PROJ-1").returncode, 2)

    def test_stage_and_status(self):
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        res = self.r.run("stage", "add-login-lock", "2-build")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        out = self.r.run("status").stdout
        self.assertIn("| add-login-lock | 2-build |", out)
        self.assertIn("/specloop review add-login-lock", out)
        self.assertIn("PROJ-1", out)

    def test_hotfix_keeps_crlf(self):
        self.r.change()
        p = self.r.root / "openspec/changes/add-login-lock/loop.md"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.r.run("hotfix", "add-login-lock", "--days", "3").returncode, 0)
        raw = p.read_bytes()
        self.assertNotIn(b"\r\r\n", raw)
        self.assertIn("- 핫픽스: 예, 사후 정리 기한 ".encode("utf-8"), raw)


class TcTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java",
                     '@DisplayName("SCN-AUTH-0001 잠금") void a(){}\n// SCN-AUTH-00021 다른 것\n')

    def tearDown(self):
        self.r.close()

    def test_tc_finds_scenarios_from_delta(self):
        out = self.r.run("tc", "--change", "add-login-lock", "--write").stdout
        self.assertIn("Scenario 2", out)
        self.assertIn("테스트 없음\tSCN-AUTH-0002", out)      # 00021 에 걸리지 않는다
        self.assertIn("**WHEN** 30 minutes pass", out)       # 테스트를 쓸 재료를 보여 준다
        tc = self.r.read("openspec/changes/add-login-lock/tc.md")
        self.assertIn("| SCN-AUTH-0001 |", tc)
        self.assertIn("server/src/test/LockTest.java:1", tc)

    def test_tc_results(self):
        self.r.junit(("SCN-AUTH-0001 잠금", "pass"))
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertIn("통과 1", out)

    def test_check_g3(self):
        self.r.junit(("SCN-AUTH-0001 잠금", "fail"))
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)
        self.assertIn("G3 SCN-AUTH-0001 실패", res.stdout)
        self.assertIn("G3 SCN-AUTH-0002 를 적은 테스트가 없다", res.stdout)

    def test_check_resolves_change_from_diff(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        res = self.r.run("check", "--stage", "build", "--no-openspec")
        self.assertIn("· add-login-lock ·", res.stdout)
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_removed_scenarios_need_no_test(self):
        self.r.write("openspec/changes/add-login-lock/specs/auth/spec.md",
                     DELTA + "\n## REMOVED Requirements\n### Requirement: Old\n#### Scenario: SCN-AUTH-0009 old\n")
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertNotIn("SCN-AUTH-0009", out)


    def test_manual_fail_blocks_g3(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"))
        p = "openspec/changes/add-login-lock/loop.md"
        t = self.r.read(p).replace("| ID | 표면 | 자동/수동 | 메모 |\n|---|---|---|---|",
                                   "| ID | 표면 | 자동/수동 | 메모 |\n|---|---|---|---|\n| SCN-AUTH-0002 | server | 수동 | |")
        t = t.replace("| Scenario | 확인 방법 | 결과 | 날짜·확인자 |\n|---|---|---|---|",
                      "| Scenario | 확인 방법 | 결과 | 날짜·확인자 |\n|---|---|---|---|\n| SCN-AUTH-0002 | 30분 대기 | F | |")
        self.r.write(p, t)
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)
        self.assertIn("G3 SCN-AUTH-0002 수동 확인 실패", res.stdout)

    def test_e2e_result_without_test_file_and_evidence(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.write(".specloop/results/aiqe.xml",
                     '<testsuite><testcase name="SCN-AUTH-0001 x" classname="LockTest"/>'
                     '<testcase name="SCN-AUTH-0002 unlock" classname="aiqe"><properties>'
                     '<property name="evidence" value="qe/runs/0002/report.html"/></properties></testcase></testsuite>')
        out = self.r.run("tc", "--change", "add-login-lock", "--write").stdout
        self.assertIn("통과 2", out)
        tc = self.r.read("openspec/changes/add-login-lock/tc.md")
        self.assertIn("증거", tc)
        self.assertIn("qe/runs/0002/report.html", tc)
        self.assertIn("(결과) .specloop/results/aiqe.xml", tc)


HOOKS = textwrap.dedent("""\
    [stages.build]
    use = "my:apply"

    [[hooks]]
    name = "ver"
    on = "after:build"
    run = "git --version"
    must_pass = true

    [[hooks]]
    name = "notify"
    on = "after:build"
    run = "git --version"
    ask = true

    [[hooks]]
    name = "e2e"
    on = "after:build"
    skill = "my:e2e {change}"
    must_pass = true

    [[hooks]]
    name = "ref"
    on = "before:close"
    run = "echo {ref}"
    """)


class HookStageTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.write(".specloop/profile.toml", PROFILE + "\n" + HOOKS)
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        self.loop = "openspec/changes/add-login-lock/loop.md"

    def tearDown(self):
        self.r.close()

    def test_list_run_mark_then_stage(self):
        out = self.r.run("hook", "add-login-lock", "build").stdout
        self.assertIn("실행: my:apply", out)
        self.assertIn("skill: my:e2e add-login-lock", out)

        res = self.r.run("stage", "add-login-lock", "2-build")
        self.assertEqual(res.returncode, 1)
        self.assertIn("반드시 통과할 훅 ver: 기록 없음", res.stdout)
        self.assertIn("- 단계: 0-new", self.r.read(self.loop))           # 올리지 않았다

        res = self.r.run("hook", "add-login-lock", "after:build", "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("승인 필요", res.stdout)                              # ask 훅은 --yes 전엔 안 돈다
        loop = self.r.read(self.loop)
        self.assertRegex(loop, r"\| ver \| 통과 \| exit 0 \|")
        self.assertNotIn("| notify |", loop)

        self.assertEqual(self.r.run("hook", "add-login-lock", "after:build", "--mark", "e2e",
                                    "--result", "건너뜀").returncode, 2)     # must_pass 는 건너뛸 수 없다
        self.assertEqual(self.r.run("hook", "add-login-lock", "after:build", "--mark", "e2e",
                                    "--result", "통과", "--note", "영상 3개").returncode, 0)
        res = self.r.run("stage", "add-login-lock", "2-build")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("- 단계: 2-build", self.r.read(self.loop))

    def test_force_needs_why_and_logs(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"))
        self.assertEqual(self.r.run("stage", "add-login-lock", "2-build", "--check").returncode, 1)
        self.assertEqual(self.r.run("stage", "add-login-lock", "2-build", "--force").returncode, 2)
        res = self.r.run("stage", "add-login-lock", "2-build", "--force", "--why", "E2E 로 대신 확인")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        loop = self.r.read(self.loop)
        self.assertIn("2-build 끝 조건 넘김: E2E 로 대신 확인", loop)
        self.assertIn("TC SCN-AUTH-0002: 테스트 없음", loop)

    def test_unsafe_value_not_put_in_shell(self):
        loop = self.r.read(self.loop).replace("- 참조: PROJ-1", "- 참조: a b; rm -rf x")
        self.r.write(self.loop, loop)
        res = self.r.run("hook", "add-login-lock", "before:close", "--run")
        self.assertEqual(res.returncode, 2)
        self.assertIn("셸 명령에 넣을 수 없다", res.stderr)

    def test_bad_hook_rejected(self):
        self.r.write(".specloop/profile.toml", PROFILE + '\n[[hooks]]\non = "after:deploy"\nrun = "x"\n')
        res = self.r.run("status")
        self.assertEqual(res.returncode, 2)
        self.assertIn("before:<단계> 또는 after:<단계>", res.stderr)

    def test_align_needs_every_answer_recorded(self):
        d = "openspec/changes/add-login-lock"
        rv = self.r.read(f"{d}/review.md").replace("- **답:** ", "- **답:** B").replace(
            "<!-- 사람이 자유롭게.", "- 관리자 해제도 필요\n<!-- 사람이 자유롭게.")
        self.r.write(f"{d}/review.md", rv)
        res = self.r.run("stage", "add-login-lock", "4-align", "--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("「반영 기록」 0행 < 받은 답·의견 2건", res.stdout)
        self.assertIn("아직 archive 안 됨", res.stdout)


class AsmTest(unittest.TestCase):
    def test_forbidden_and_missing_row(self):
        r = Repo()
        try:
            r.change()
            r.write("server/src/main/security/A.java", "// TODO(ASM-add-login-lock-1): 30분 | 되돌리기: A.min\n")
            res = r.run("asm", "--change", "add-login-lock")
            self.assertEqual(res.returncode, 1)
            self.assertIn("가정 금지 경로에 가정", res.stdout)
            self.assertIn("loop.md 가정 표에 없음", res.stdout)
        finally:
            r.close()


class RenderPlanTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.write("openspec/specs/auth/spec.md",
                     "## Requirements\n### Requirement: Lock\n근거: FRD-AUTH-0001\n"
                     "#### Scenario: SCN-AUTH-0001 잠금\n")

    def tearDown(self):
        self.r.close()

    def _render(self, eol: str) -> bytes:
        body = eol.join(["# Auth", "<!-- SPEC:AUTO FRD-AUTH-0001 -->", "old",
                         "<!-- /SPEC:AUTO -->", "end", ""])
        p = self.r.write("docs/plan/a.md", body)
        res = self.r.run("render-plan", "--write")
        self.assertEqual(res.returncode, 0, res.stderr)
        return p.read_bytes()

    def test_crlf_kept(self):
        out = self._render("\r\n")
        self.assertNotIn(b"\r\r\n", out)
        self.assertEqual(out.count(b"\n"), out.count(b"\r\n"))
        self.assertIn("SCN-AUTH-0001 잠금".encode("utf-8"), out)

    def test_lf_kept_and_idempotent(self):
        out = self._render("\n")
        self.assertNotIn(b"\r", out)
        self.assertIn("바뀐 기획 문서 0개", self.r.run("render-plan").stdout)


class TraceTest(unittest.TestCase):
    def test_last_number(self):
        r = Repo()
        try:
            r.write("openspec/specs/auth/spec.md",
                    "## Requirements\n### Requirement: Lock\n근거: FRD-AUTH-0001\n"
                    "#### Scenario: SCN-AUTH-0002 a\n#### Scenario: SCN-AUTH-0010 b\n")
            out = r.run("trace").stdout.split("영역별 마지막")[1]
            self.assertIn("SCN-AUTH-0010", out)
        finally:
            r.close()


# ---------------------------------------------------------------- 실제 OpenSpec

@unittest.skipUnless(HAS_OPENSPEC, "openspec CLI 없음")
class OpenSpecTest(unittest.TestCase):
    def test_full_loop_archive(self):
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
            v = subprocess.run("openspec validate add-login-lock --strict --no-interactive", shell=True,
                               cwd=r.root, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)   # loop.md·review.md 가 있어도 통과

            res = r.run("check", "--change", "add-login-lock")
            self.assertEqual(res.returncode, 1)
            self.assertIn("아카이브되지 않았다", res.stdout)

            a = subprocess.run("openspec archive add-login-lock --yes", shell=True,
                               cwd=r.root, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(a.returncode, 0, a.stdout + a.stderr)
            archived = list((r.root / "openspec/changes/archive").glob("*-add-login-lock/loop.md"))
            self.assertEqual(len(archived), 1, "loop.md 가 change 와 함께 아카이브돼야 한다")

            res = r.run("check")                                  # 바퀴를 diff 에서 찾는다 (아카이브 쪽)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("· add-login-lock ·", res.stdout)
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
