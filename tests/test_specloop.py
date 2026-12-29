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

    def scenario_row(self, row: str, cid: str = "add-login-lock") -> None:
        """loop.md 「Scenario」 표에 한 행 (| ID | 표면 | 자동/수동 | 화면 | 메모 |)."""
        p = f"openspec/changes/{cid}/loop.md"
        head = "| ID | 표면 | 자동/수동 | 화면 | 메모 |\n|---|---|---|---|---|"
        t = self.read(p)
        assert head in t, "loop.md 「Scenario」 표 머리가 바뀌었다"
        self.write(p, t.replace(head, head + "\n" + row, 1))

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
        self.r.scenario_row("| SCN-AUTH-0002 | server | 수동 | | |")
        t = self.r.read(p)
        t = t.replace("| Scenario | 확인 방법 | 결과 | 날짜·확인자 |\n|---|---|---|---|",
                      "| Scenario | 확인 방법 | 결과 | 날짜·확인자 |\n|---|---|---|---|\n| SCN-AUTH-0002 | 30분 대기 | F | |")
        self.r.write(p, t)
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)
        self.assertIn("G3 SCN-AUTH-0002 수동 확인 실패", res.stdout)

    def test_e2e_result_without_test_file_and_evidence(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.write(".specloop/results/e2e.xml",
                     '<testsuite><testcase name="SCN-AUTH-0001 x" classname="LockTest"/>'
                     '<testcase name="SCN-AUTH-0002 unlock" classname="e2e"><properties>'
                     '<property name="evidence" value="qe/runs/0002/report.html"/></properties></testcase></testsuite>')
        out = self.r.run("tc", "--change", "add-login-lock", "--write").stdout
        self.assertIn("통과 2", out)
        tc = self.r.read("openspec/changes/add-login-lock/tc.md")
        self.assertIn("증거", tc)
        self.assertIn("qe/runs/0002/report.html", tc)
        self.assertIn("(결과) .specloop/results/e2e.xml", tc)


BASE_AUTH = textwrap.dedent("""\
    # auth Specification

    ## Purpose
    Protect user accounts from password guessing by locking them after repeated failures.

    ## Requirements
    ### Requirement: Account lock
    The system SHALL lock the account after 5 failed logins.
    근거: FRD-AUTH-0001

    #### Scenario: SCN-AUTH-0001 lock after five failures
    - **WHEN** a user fails login 5 times
    - **THEN** the account is locked

    #### Scenario: SCN-AUTH-0002 unlock after timeout
    - **WHEN** 30 minutes pass
    - **THEN** the account is unlocked

    #### Scenario: SCN-AUTH-0003 lock message
    - **WHEN** a locked user logs in
    - **THEN** a lock message is shown
    """)

# 기준본 Requirement 를 그대로 옮기되 0001 의 THEN 만 바꾼 MODIFIED 델타 (0002, 0003 은 안 바꿈)
MODIFIED_DELTA = ("## MODIFIED Requirements\n" + BASE_AUTH.split("## Requirements\n")[1]).replace(
    "- **THEN** the account is locked\n", "- **THEN** the account is locked for 30 minutes\n")

SAME_AS_BASE = "기준본과 같은 Scenario(MODIFIED 로 옮겨 옴)"


class ModifiedUnchangedScenarioTest(unittest.TestCase):
    """기준본 Requirement 를 MODIFIED 로 옮기면 안 바꾼 Scenario 도 이 change 의 Scenario 로 센다.
    시험 연결이 없을 때 그 Scenario 가 기준본과 같으면 무엇을 하면 되는지 알려 준다(판정은 그대로)."""

    def setUp(self):
        self.r = Repo()
        self.r.write("openspec/specs/auth/spec.md", BASE_AUTH)
        self.r.commit()
        self.r.change()
        self.r.write("openspec/changes/add-login-lock/specs/auth/spec.md", MODIFIED_DELTA)

    def tearDown(self):
        self.r.close()

    def test_unchanged_scenario_without_test_gets_hint_in_tc_and_check(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')    # 바꾼 것만 시험이 있다
        self.r.junit(("SCN-AUTH-0001", "pass"))
        out = self.r.run("tc", "--change", "add-login-lock", "--write")
        self.assertEqual(out.returncode, 0)
        self.assertIn("테스트 없음 2", out.stdout)                                  # 판정과 숫자는 그대로
        self.assertIn("테스트 없음\tSCN-AUTH-0002", out.stdout)
        self.assertEqual(out.stdout.count(SAME_AS_BASE), 2, out.stdout)           # 0002, 0003 에 한 번씩
        self.assertIn("기존 시험", out.stdout)
        self.assertNotIn(SAME_AS_BASE, self.r.read("openspec/changes/add-login-lock/tc.md"))   # 표 형식은 그대로
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)                                       # 종료 코드는 그대로
        self.assertIn("G3 SCN-AUTH-0002 를 적은 테스트가 없다", res.stdout)
        self.assertIn("G3 SCN-AUTH-0003 를 적은 테스트가 없다", res.stdout)
        self.assertEqual(res.stdout.count(SAME_AS_BASE), 2, res.stdout)

    def test_changed_scenario_without_test_gets_no_hint(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0002") b("SCN-AUTH-0003")\n')   # 바꾼 0001 만 시험이 없다
        self.r.junit(("SCN-AUTH-0002", "pass"), ("SCN-AUTH-0003", "pass"))
        out = self.r.run("tc", "--change", "add-login-lock")
        self.assertIn("테스트 없음\tSCN-AUTH-0001", out.stdout)
        self.assertNotIn(SAME_AS_BASE, out.stdout)
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)
        self.assertIn("G3 SCN-AUTH-0001 를 적은 테스트가 없다", res.stdout)
        self.assertNotIn(SAME_AS_BASE, res.stdout)

    def test_unchanged_scenario_with_id_in_test_needs_no_hint_and_passes(self):
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002") c("SCN-AUTH-0003")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"), ("SCN-AUTH-0003", "pass"))
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertNotIn(SAME_AS_BASE, res.stdout)
        self.assertNotIn("를 적은 테스트가 없다", res.stdout)

    def test_archived_change_gets_no_hint(self):
        # archive 뒤에는 기준본이 델타를 이미 합친 것이라 늘 같다: 바꾼 Scenario 에 거짓 안내가 붙으면 안 된다
        self.r.write("openspec/specs/auth/spec.md", MODIFIED_DELTA.replace(
            "## MODIFIED Requirements\n", "## Requirements\n"))
        src = self.r.root / "openspec/changes/add-login-lock"
        dst = self.r.root / "openspec/changes/archive/2026-12-01-add-login-lock"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        out = self.r.run("tc", "--change", "add-login-lock")
        self.assertIn("테스트 없음\tSCN-AUTH-0001", out.stdout)
        self.assertNotIn(SAME_AS_BASE, out.stdout)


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


FEATURE = textwrap.dedent("""\
    # specloop TC 문서
    @SCN-AUTH-0001 {stamp}
    Feature: add-login-lock

      Scenario: SCN-AUTH-0001 lock after five failures
        # 스펙 WHEN: a user fails login 5 times
        Given 잠기지 않은 계정 "lock01"이 있다
        And 관리자 로그인 화면이 열려 있다
        When "lock01"에 틀린 비밀번호를 5번 입력한다
        # 근거: THEN 1
        Then "계정이 잠겼습니다" 안내가 보인다
        # 근거: 화면
        And 로그인 버튼이 비활성이다
    """)


class TcDocTest(unittest.TestCase):
    """TC 문서: 스펙 Scenario → 단계별 시나리오(.feature). 스펙이 정본이다."""

    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        self.r.scenario_row("| SCN-AUTH-0001 | server | 자동 | 예 | |")
        self.feat = "openspec/changes/add-login-lock/tc/SCN-AUTH-0001.feature"

    def tearDown(self):
        self.r.close()

    def stage_check(self) -> subprocess.CompletedProcess:
        return self.r.run("stage", "add-login-lock", "2-build", "--check")

    def test_needed_doc_missing_then_scaffold(self):
        res = self.stage_check()
        self.assertEqual(res.returncode, 1)
        self.assertIn("SCN-AUTH-0001 TC 문서 없음", res.stdout)

        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertIn("뼈대: " + self.feat, out)
        sk = self.r.read(self.feat)
        self.assertRegex(sk, r"@SCN-AUTH-0001 @spec-[0-9a-f]{8}")
        self.assertIn("# 스펙 THEN: the account is locked", sk)
        res = self.stage_check()
        self.assertEqual(res.returncode, 1)                      # 빈칸이 남은 뼈대는 통과하지 않는다
        self.assertIn("빈칸이 남았다", res.stdout)
        self.assertNotIn("SCN-AUTH-0002", self.r.read(self.feat))
        self.assertFalse((self.r.root / "openspec/changes/add-login-lock/tc/SCN-AUTH-0002.feature").exists())

    def test_skeleton_prefills_spec_when_then_but_not_given(self):
        """뼈대는 스펙 WHEN, THEN 문장을 When, Then 칸에 초안으로 넣는다. 준비(Given)는 스펙에 없는 몫이라 빈칸이다."""
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("- **THEN** the account is locked",
                                               "- **THEN** the account is locked\n- **AND** a notice email is sent"))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        lines = [l.strip() for l in self.r.read(self.feat).split("\n")]
        self.assertIn("When a user fails login 5 times", lines)
        i = lines.index("Then the account is locked")
        self.assertEqual(lines[i - 1], "# 근거: THEN 1")
        j = lines.index("And a notice email is sent")
        self.assertEqual(lines[j - 1], "# 근거: THEN 2")
        given = next(l for l in lines if l.startswith("Given"))
        self.assertRegex(given, r"^Given \(.*\)$")              # 준비는 여전히 빈칸
        out = self.stage_check().stdout
        self.assertEqual(out.count("SCN-AUTH-0001 TC 문서"), 1, out)   # 남은 빈칸은 Given 하나
        self.assertIn("빈칸이 남았다 (준비", out)

    def test_skeleton_keeps_blank_when_spec_has_no_when(self):
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("- **WHEN** a user fails login 5 times\n", ""))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        when = next(l.strip() for l in self.r.read(self.feat).split("\n") if l.strip().startswith("When"))
        self.assertRegex(when, r"^When \(.*\)$")

    def test_untouched_spec_copy_warns_but_passes(self):
        """When, Then 이 스펙 문장 그대로면 TC 문서가 스펙 이상을 주지 않는다(qa-xlsx 도 스펙 문장으로 채운다). 막지 않고 주의."""
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        text = self.r.read(self.feat)
        given = next(l for l in text.split("\n") if l.strip().startswith("Given"))
        self.r.write(self.feat, text.replace(given, '    Given 잠기지 않은 계정 "lock01"이 있다'))
        res = self.stage_check()
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("주의: SCN-AUTH-0001 TC 문서 When, Then 이 스펙 문장 그대로다", res.stdout)
        out = self.r.run("tc", "--change", "add-login-lock", "--write").stdout
        self.assertIn("스펙 문장 그대로", out)
        self.assertIn("· 스펙 그대로", self.r.read("openspec/changes/add-login-lock/tc.md"))
        res = self.r.run("check", "--change", "add-login-lock", "--no-openspec")
        self.assertIn("주의: G3 SCN-AUTH-0001 TC 문서 When, Then 이 스펙 문장 그대로다", res.stdout)
        self.assertNotIn("실패: G3 SCN-AUTH-0001 TC 문서", res.stdout)
        self.r.write(self.feat, self.r.read(self.feat).replace(
            "Then the account is locked", 'Then "계정이 잠겼습니다" 안내가 보인다'))
        self.assertNotIn("스펙 문장 그대로", self.stage_check().stdout)   # 한 단계라도 다듬으면 주의 없음

    def test_filled_doc_passes_and_shows_in_tc(self):
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000"))
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res = self.stage_check()
        self.assertEqual(res.returncode, 0, res.stdout)
        self.r.run("tc", "--change", "add-login-lock", "--write")
        tc = self.r.read("openspec/changes/add-login-lock/tc.md")
        self.assertIn("`tc/SCN-AUTH-0001.feature` 5단계", tc)

    def test_spec_change_makes_doc_stale(self):
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000"))
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("a user fails login 5 times", "a user fails login 3 times"))
        res = self.stage_check()
        self.assertEqual(res.returncode, 1)
        self.assertIn("SCN-AUTH-0001 스펙 Scenario 가 바뀌었다", res.stdout)
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(self.stage_check().returncode, 0)

    def spec_notes(self) -> list[str]:
        return [l.strip() for l in self.r.read(self.feat).split("\n") if l.strip().startswith("# 스펙 ")]

    def stale_doc(self) -> None:
        """다시 맞춰 지문을 찍은 TC 문서가 있고, 그 뒤 스펙 WHEN 문장이 바뀐 상태. 주석은 WHEN, THEN 둘 다 있다."""
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000").replace(
            "    # 스펙 WHEN: a user fails login 5 times\n",
            "    # 스펙 WHEN: a user fails login 5 times\n    # 스펙 THEN: the account is locked\n"))
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("a user fails login 5 times", "a user fails login 3 times"))

    def test_scaffold_refreshes_spec_notes_but_keeps_steps_and_stale_check(self):
        """스펙 문장이 바뀌면 --scaffold 가 「# 스펙」 주석(스펙 사본)만 새 문장으로. 단계와 지문은 그대로라 낡음 점검은 남는다."""
        self.stale_doc()
        before = [l for l in self.r.read(self.feat).split("\n") if not l.strip().startswith("# 스펙 ")]
        res = self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        self.assertIn("스펙 주석: " + self.feat, res.stdout)
        self.assertIn("전: a user fails login 5 times", res.stdout)
        self.assertIn("지금: a user fails login 3 times", res.stdout)
        self.assertEqual(self.spec_notes(), ["# 스펙 WHEN: a user fails login 3 times",
                                             "# 스펙 THEN: the account is locked"])
        after = [l for l in self.r.read(self.feat).split("\n") if not l.strip().startswith("# 스펙 ")]
        self.assertEqual(after, before)                          # 단계, 태그, 지문은 그대로
        res = self.stage_check()
        self.assertEqual(res.returncode, 1)                      # 사람이 단계를 다시 맞췄다는 표시(stamp)는 아직
        self.assertIn("SCN-AUTH-0001 스펙 Scenario 가 바뀌었다", res.stdout)
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(self.stage_check().returncode, 0)

    def test_scaffold_leaves_current_notes_and_docs_without_notes(self):
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        text = self.r.read(self.feat)
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertNotIn("스펙 주석:", out)
        self.assertEqual(self.r.read(self.feat), text)
        bare = FEATURE.format(stamp="@spec-00000000").replace("    # 스펙 WHEN: a user fails login 5 times\n", "")
        self.r.write(self.feat, bare)                            # 주석 줄이 없는 문서에는 새로 넣지 않는다
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        self.assertEqual(self.r.read(self.feat), bare)

    def test_stamp_also_refreshes_spec_notes(self):
        """지문을 찍으면 주석도 지금 스펙으로. 지문은 새것인데 주석만 옛 문장으로 남지 않게."""
        self.stale_doc()
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertIn("# 스펙 WHEN: a user fails login 3 times", self.spec_notes())
        self.assertNotIn("# 스펙 WHEN: a user fails login 5 times", self.spec_notes())
        self.assertEqual(self.stage_check().returncode, 0)

    def test_stale_message_points_to_scaffold_then_stamp(self):
        self.stale_doc()
        out = self.stage_check().stdout
        self.assertIn("--scaffold 로 「# 스펙」 주석을 새 문장으로", out)
        self.assertIn("tc --stamp SCN-AUTH-0001", out)
        self.assertIn("주석이 옛 문장이면", out)                  # 주석이 이미 새 문장이면 --scaffold 는 할 일이 없다

    def test_scaffold_with_nothing_to_change_says_so_when_doc_is_stale(self):
        """주석이 이미 지금 스펙인데 낡음이 남은 문서: 「뼈대 없음」이 아니라 다음 할 일(단계 맞추고 stamp)을 말한다."""
        self.stale_doc()
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")                      # 주석 갱신
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout        # 바뀔 것 없음, 낡음은 남음
        self.assertNotIn("뼈대를 만들 Scenario 없음", out)
        self.assertIn("바꿀 주석이 없다(주석 줄이 없거나 있는 종류는 이미 지금 스펙이다)", out)
        self.assertIn("tc --stamp SCN-AUTH-0001", out)
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout        # 낡음도 없으면 전과 같은 말
        self.assertIn("뼈대를 만들 Scenario 없음", out)

    def test_stamp_shows_which_note_sentences_changed(self):
        """--stamp 가 주석을 바꾸면 --scaffold 와 같이 전, 지금을 보인다. 주석이 이미 맞으면 지문 줄만."""
        self.stale_doc()
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("지문: " + self.feat + " @spec-", res.stdout)
        self.assertIn("스펙 주석: " + self.feat, res.stdout)
        self.assertIn("전: a user fails login 5 times", res.stdout)
        self.assertIn("지금: a user fails login 3 times", res.stdout)
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 0)
        self.assertIn("지문: ", res.stdout)
        self.assertNotIn("스펙 주석:", res.stdout)

    def test_scaffold_refreshes_notes_in_mixed_line_endings(self):
        """LF 위주 문서에 CRLF 줄이 섞여도 주석이 바뀌고, 주석 밖 줄은 줄마다 끝 문자가 그대로다. 다시 쓰는 주석 줄은 첫 주석 줄의 끝 문자를 따른다."""
        self.stale_doc()
        text = self.r.read(self.feat)
        first_note = "    # 스펙 WHEN: a user fails login 5 times\n"
        given = "    And 관리자 로그인 화면이 열려 있다\n"
        self.assertIn(first_note, text)
        self.assertIn(given, text)
        mixed = text.replace(first_note, first_note[:-1] + "\r\n").replace(given, given[:-1] + "\r\n")
        self.r.write(self.feat, mixed)
        res = self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        self.assertIn("스펙 주석: " + self.feat, res.stdout)
        self.assertEqual(self.spec_notes(), ["# 스펙 WHEN: a user fails login 3 times",
                                             "# 스펙 THEN: the account is locked"])
        after = self.r.read(self.feat)
        self.assertEqual(after.count("\r\n"), 3)                 # Given 줄 + 첫 주석 줄을 따른 새 주석 둘
        self.assertIn("# 스펙 THEN: the account is locked\r\n", after)
        rest = lambda t: [l for l in t.splitlines(keepends=True) if "# 스펙 " not in l]
        self.assertEqual(rest(after), rest(mixed))               # 주석 말고는 줄마다 바이트 그대로

    def test_scaffold_and_stamp_keep_crlf_documents_crlf(self):
        self.stale_doc()
        self.r.write(self.feat, self.r.read(self.feat).replace("\n", "\r\n"))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        after = self.r.read(self.feat)
        self.assertIn("# 스펙 WHEN: a user fails login 3 times\r\n", after)
        self.assertNotRegex(after, r"(?<!\r)\n")                 # 맨 LF 줄이 생기지 않는다
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertNotRegex(self.r.read(self.feat), r"(?<!\r)\n")
        self.assertEqual(self.stage_check().returncode, 0)
        # 지문 태그가 아직 없는 CRLF 문서에 처음 찍어도 태그 줄의 끝 문자(\r\n)가 깨지지 않는다
        self.r.write(self.feat, FEATURE.format(stamp="").replace("\n", "\r\n"))
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        text = self.r.read(self.feat)
        self.assertRegex(text, r"@SCN-AUTH-0001 +@spec-[0-9a-f]{8}\r\n")
        self.assertNotRegex(text, r"\r(?!\n)")                   # CR 이 줄 가운데에 남지 않는다
        self.assertEqual(self.stage_check().returncode, 0)

    def test_scaffold_leaves_docs_alone_whose_notes_already_match(self):
        """주석 문장이 지금 스펙과 같으면 모양이 달라도(다른 줄 위로 옮김, 전각 콜론) 파일을 쓰지 않는다. 바이트 그대로."""
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")        # 뼈대: WHEN, THEN 주석
        text = self.r.read(self.feat)
        then_note = "    # 스펙 THEN: the account is locked\n"
        self.assertIn(then_note, text)
        odd = text.replace(then_note, "").replace(
            "    # 근거: THEN 1\n", "    # 근거: THEN 1\n    # 스펙 THEN：the account is locked\n", 1)
        self.assertNotEqual(odd, text)
        self.r.write(self.feat, odd)
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertNotIn("스펙 주석:", out)
        self.assertEqual(self.r.read(self.feat), odd)

    def test_scaffold_does_not_bring_back_note_kinds_the_user_removed(self):
        """사람이 일부러 지운 종류(THEN 주석)는 스펙이 바뀌어도 되살리지 않는다. 있는 주석(WHEN)만 새 문장으로."""
        self.stale_doc()
        self.r.write(self.feat, self.r.read(self.feat).replace("    # 스펙 THEN: the account is locked\n", ""))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        self.assertEqual(self.spec_notes(), ["# 스펙 WHEN: a user fails login 3 times"])
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(self.spec_notes(), ["# 스펙 WHEN: a user fails login 3 times"])

    def test_scaffold_leaves_current_doc_alone_when_user_removed_a_note_line_but_fixes_old_sentences(self):
        """지문이 지금 스펙과 같은(낡지 않은) 문서에서 사람이 주석 줄 일부를 지웠으면 같은 종류여도 되살리지 않고 stamp 안내도 없다.
        주석에 지금 스펙에 없는 문장(옛 문장)이 남았으면 지문이 새것이어도 고친다. 스펙 문장이 바뀐 문서는 지금처럼 갱신한다."""
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("- **THEN** the account is locked",
                                               "- **THEN** the account is locked\n- **AND** a notice email is sent"))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")                        # 뼈대: THEN 주석 둘, 지문은 지금 스펙
        text = self.r.read(self.feat)
        second = "    # 스펙 THEN: a notice email is sent\n"
        self.assertIn(second, text)
        cut = text.replace(second, "")
        self.r.write(self.feat, cut)
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertNotIn("스펙 주석:", out)
        self.assertNotIn("tc --stamp", out)                                                # 낡지 않은 문서에 다시 stamp 하라고 하지 않는다
        self.assertEqual(self.r.read(self.feat), cut)                                      # 바이트 그대로
        old_sentence = cut.replace("# 스펙 WHEN: a user fails login 5 times", "# 스펙 WHEN: a user fails login 9 times")
        self.r.write(self.feat, old_sentence)                                              # 지문은 새것인데 주석이 옛 문장
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertIn("지금: a user fails login 5 times", out)
        self.assertIn("# 스펙 WHEN: a user fails login 5 times", self.spec_notes())
        self.r.write(self.feat, cut)
        self.r.write(d, self.r.read(d).replace("a user fails login 5 times", "a user fails login 3 times"))
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout           # 스펙 문장이 바뀐 문서: 지금처럼 갱신
        self.assertIn("전: a user fails login 5 times", out)
        self.assertIn("지금: a user fails login 3 times", out)
        self.assertIn("# 스펙 WHEN: a user fails login 3 times", self.spec_notes())

    def test_scaffold_message_does_not_call_notes_current_when_a_new_kind_has_no_note(self):
        """스펙에 새로 생긴 종류(GIVEN)가 문서 주석에 없는 낡은 문서: 「주석은 이미 지금 스펙이다」는 사실이 아니라서 그렇게 말하지 않는다."""
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000"))                      # 주석은 WHEN 하나뿐
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("- **WHEN** a user fails login 5 times",
                                               "- **GIVEN** a registered account\n- **WHEN** a user fails login 5 times"))
        before = self.r.read(self.feat)
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertIn("바꿀 주석이 없다(주석 줄이 없거나 있는 종류는 이미 지금 스펙이다)", out)
        self.assertNotIn("주석은 이미 지금 스펙이다", out)
        self.assertIn("tc --stamp SCN-AUTH-0001", out)
        self.assertEqual(self.r.read(self.feat), before)                                   # 새 종류를 되살리지 않는다

    def test_scaffold_does_not_ask_for_stamp_when_the_fingerprint_is_current(self):
        """리뷰 6회차 2-1: 지문이 지금 스펙과 같은 문서의 옛 문장만 고칠 때는 「단계를 다시 맞춘 뒤 tc --stamp」 안내를 붙이지 않고 stamp 가 필요 없다고 한다.
        스펙이 바뀌어 지문이 낡은 문서는 뼈대의 빈칸이 남은 형식 오류 상태여도 지문만 보고 안내를 붙인다(tc 상태가 「형식 오류」여도 낡음이다)."""
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("- **THEN** the account is locked",
                                               "- **THEN** the account is locked\n- **AND** a notice email is sent"))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")                        # 뼈대: 지문은 지금 스펙, 빈칸이 남아 형식 오류
        self.r.write(self.feat, self.r.read(self.feat).replace("# 스펙 THEN: a notice email is sent", "# 스펙 THEN: (메일 발송)"))
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout          # 지문은 새것인데 주석만 옛 문장
        self.assertIn("전: (메일 발송)", out)
        self.assertIn("지금: a notice email is sent", out)
        self.assertNotIn("tc --stamp", out)
        self.assertIn("단계, 지문은 그대로(지문이 지금 스펙이라 stamp 필요 없음)", out)
        self.r.write(d, self.r.read(d).replace("a user fails login 5 times", "a user fails login 3 times"))     # 스펙 문장이 바뀜: 지문이 낡음
        out = self.r.run("tc", "--change", "add-login-lock", "--scaffold").stdout
        self.assertIn("지금: a user fails login 3 times", out)
        self.assertIn("단계, 지문은 그대로. 단계를 다시 맞춘 뒤 tc --stamp SCN-AUTH-0001", out)

    UNLOCK_DOC = textwrap.dedent("""\
        # specloop TC 문서
        @SCN-AUTH-0002 @spec-00000000
        Feature: add-login-lock

          Scenario: SCN-AUTH-0002 unlock after timeout
            # 스펙 WHEN: 30 minutes pass
            Given 잠긴 계정 "lock02"가 있다
            When 30분이 지난다
            # 근거: THEN 1
            Then "잠금이 풀렸습니다" 안내가 보인다
        """)

    def test_stamp_takes_several_ids_at_once(self):
        """`--stamp` 는 ID 를 여러 개 이어 받는다(core.md 「지문」 한 줄 예시가 하는 일)."""
        self.r.scenario_row("| SCN-AUTH-0002 | server | 자동 | 예 | |")
        other = "openspec/changes/add-login-lock/tc/SCN-AUTH-0002.feature"
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000"))
        self.r.write(other, self.UNLOCK_DOC)
        self.assertEqual(self.stage_check().returncode, 1)                                 # 둘 다 낡음
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001", "SCN-AUTH-0002")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("지문: " + self.feat + " @spec-", res.stdout)
        self.assertIn("지문: " + other + " @spec-", res.stdout)
        for p in (self.feat, other):
            self.assertRegex(self.r.read(p), r"@spec-(?!00000000)[0-9a-f]{8}")
        self.assertEqual(self.stage_check().returncode, 0)

    def test_stamp_stops_at_a_doc_with_format_errors_and_keeps_earlier_ones_stamped(self):
        """ID 목록 중간에 형식 오류 문서가 있으면 거기서 멈추고(종료 2), 앞에서 찍은 것은 남고, 뒤는 안 찍는다."""
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d) + "\n#### Scenario: SCN-AUTH-0003 lock notice\n- **WHEN** an account is locked\n"
                                         "- **THEN** a notice is shown\n")
        tc = "openspec/changes/add-login-lock/tc/"
        third = self.UNLOCK_DOC.replace("0002", "0003").replace("30 minutes pass", "an account is locked")
        broken = self.UNLOCK_DOC.replace("    # 근거: THEN 1\n", "")                         # 확인 단계의 근거 줄이 없다
        self.r.write(tc + "SCN-AUTH-0001.feature", FEATURE.format(stamp="@spec-00000000"))
        self.r.write(tc + "SCN-AUTH-0002.feature", broken)
        self.r.write(tc + "SCN-AUTH-0003.feature", third)
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001", "SCN-AUTH-0002", "SCN-AUTH-0003")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("SCN-AUTH-0002: 형식 오류가 있어 지문을 찍지 않는다", res.stdout + res.stderr)
        self.assertRegex(self.r.read(tc + "SCN-AUTH-0001.feature"), r"@spec-(?!00000000)[0-9a-f]{8}")   # 앞은 찍혔고
        self.assertEqual(self.r.read(tc + "SCN-AUTH-0002.feature"), broken)                            # 오류 문서는 그대로
        self.assertEqual(self.r.read(tc + "SCN-AUTH-0003.feature"), third)                             # 뒤는 안 찍었다

    def test_doc_cannot_go_beyond_spec(self):
        bad = FEATURE.format(stamp="").replace("# 근거: 화면", "# 근거: 정책 필요").replace("# 근거: THEN 1\n", "")
        self.r.write(self.feat, bad)
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 2)                      # 형식 오류면 지문을 찍지 않는다
        out = self.stage_check().stdout
        self.assertIn("정책 필요", out)
        self.assertIn("스펙 THEN 1 을 확인하는 단계가 없다", out)
        self.assertIn("확인 단계 바로 위에", out)

    def test_orphan_and_blocked(self):
        self.r.write("openspec/changes/add-login-lock/tc/SCN-AUTH-0009.feature", "@SCN-AUTH-0009\n")
        self.r.write(self.feat, FEATURE.format(stamp="@spec-00000000 @막힘")
                     .replace("# specloop TC 문서", "# 막힘: 테스트 계정을 만들 API 가 없다"))
        self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        res = self.stage_check()
        self.assertIn("스펙에 없는 Scenario 의 TC 문서", res.stdout)
        self.assertNotIn("TC 문서 막힘", res.stdout)            # 막힘은 build 에서 기다릴 수 있다
        self.r.write("openspec/changes/add-login-lock/tc/SCN-AUTH-0009.feature", "")
        (self.r.root / "openspec/changes/add-login-lock/tc/SCN-AUTH-0009.feature").unlink()
        self.assertEqual(self.stage_check().returncode, 0)
        res = self.r.run("check", "--change", "add-login-lock", "--no-openspec")
        self.assertIn("실패: G3 SCN-AUTH-0001 TC 문서 막힘: 테스트 계정을 만들 API 가 없다", res.stdout)


class SpecPathHeaderTcDocTest(unittest.TestCase):
    """TC 문서 머리 주석 「# 스펙: <델타 경로>」(뼈대가 쓴다): 스펙 델타 파일을 다른 capability 폴더로 옮기면 --scaffold 가 새 경로로 맞춘다.

    검사도 다른 명령도 이 줄을 읽지 않는 안내 줄이다. 그 줄만 바꾸고 지문, 단계, 그 밖 줄은 바이트 그대로 둔다.
    """
    CID = "add-login-lock"
    BASE = f"openspec/changes/{CID}"
    OLD = f"{BASE}/specs/auth/spec.md"
    NEW = f"{BASE}/specs/account/spec.md"

    def setUp(self):
        self.r = Repo()
        self.r.change(self.CID)
        self.r.scenario_row("| SCN-AUTH-0001 | server | 자동 | 예 | |", self.CID)
        self.r.scenario_row("| SCN-AUTH-0002 | server | 자동 | 예 | |", self.CID)
        self.scaffold()                                       # TC 문서 둘, 머리 주석이 OLD 를 가리킨다

    def tearDown(self):
        self.r.close()

    def feat(self, sid: str = "SCN-AUTH-0001") -> str:
        return f"{self.BASE}/tc/{sid}.feature"

    def scaffold(self) -> subprocess.CompletedProcess:
        res = self.r.run("tc", "--change", self.CID, "--scaffold")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def move_delta(self) -> None:
        (self.r.root / self.BASE / "specs/auth").rename(self.r.root / self.BASE / "specs/account")

    def header(self, sid: str = "SCN-AUTH-0001") -> str:
        return next(l for l in self.r.read(self.feat(sid)).split("\n") if l.startswith("# 스펙:"))

    def test_skeleton_header_points_to_the_delta_it_came_from(self):
        self.assertEqual(self.header(), f"# 스펙: {self.OLD}")

    def test_scaffold_follows_a_moved_delta_and_changes_only_that_line(self):
        before = {s: self.r.read(self.feat(s)) for s in ("SCN-AUTH-0001", "SCN-AUTH-0002")}
        self.move_delta()
        res = self.scaffold()
        for sid, old in before.items():
            self.assertEqual(self.r.read(self.feat(sid)), old.replace(f"# 스펙: {self.OLD}", f"# 스펙: {self.NEW}"), sid)
            self.assertIn("스펙 경로: " + self.feat(sid), res.stdout)
        self.assertIn(f"전: {self.OLD}", res.stdout)
        self.assertIn(f"지금: {self.NEW}", res.stdout)
        self.assertNotIn("--stamp", res.stdout)               # 지문과 단계는 그대로라 stamp 안내가 필요 없다
        self.assertNotIn("뼈대를 만들 Scenario 없음", res.stdout)

    def test_scaffold_leaves_docs_alone_when_the_path_is_already_current(self):
        before = {s: self.r.read(self.feat(s)) for s in ("SCN-AUTH-0001", "SCN-AUTH-0002")}
        stale = 1_000_000_000_000_000_000                     # 2001년. 다시 쓰면 수정 시각이 바뀐다
        for s in before:
            os.utime(self.r.root / self.feat(s), ns=(stale, stale))
        res = self.scaffold()
        self.assertNotIn("스펙 경로:", res.stdout)
        for s, text in before.items():
            self.assertEqual(self.r.read(self.feat(s)), text)
            self.assertEqual((self.r.root / self.feat(s)).stat().st_mtime_ns, stale, s)     # 파일을 쓰지 않았다
        self.move_delta()
        self.scaffold()
        text = self.r.read(self.feat())
        os.utime(self.r.root / self.feat(), ns=(stale, stale))
        self.assertNotIn("스펙 경로:", self.scaffold().stdout)        # 한 번 맞춘 뒤 다시 불러도 그대로
        self.assertEqual(self.r.read(self.feat()), text)
        self.assertEqual((self.r.root / self.feat()).stat().st_mtime_ns, stale)

    def test_scaffold_does_not_add_a_header_path_to_a_doc_without_one(self):
        """사람이 지운 문서, 머리 밖(Feature 줄 뒤)에 같은 꼴 줄이 있는 문서는 건드리지 않는다."""
        text = self.r.read(self.feat())
        gone = text.replace(f"# 스펙: {self.OLD}\n", "")
        below = gone.replace("Feature: " + self.CID + "\n", "Feature: " + self.CID + f"\n# 스펙: {self.OLD}\n")
        self.assertNotEqual(gone, text)
        self.assertNotEqual(below, gone)
        self.move_delta()
        for name, doc in (("지운 문서", gone), ("머리 밖 줄", below)):
            with self.subTest(name):
                self.r.write(self.feat(), doc)
                res = self.scaffold()
                self.assertEqual(self.r.read(self.feat()), doc)
                self.assertNotIn("스펙 경로: " + self.feat(), res.stdout)

    def test_scaffold_keeps_line_endings_of_the_header_line(self):
        self.move_delta()
        text = self.r.read(self.feat())
        crlf = text.replace("\n", "\r\n")
        self.r.write(self.feat(), crlf)
        self.scaffold()
        self.assertEqual(self.r.read(self.feat()), crlf.replace(f"# 스펙: {self.OLD}", f"# 스펙: {self.NEW}"))
        self.assertNotRegex(self.r.read(self.feat()), r"(?<!\r)\n")
        # 섞인 문서(머리 줄만 LF): 그 줄은 제 끝 문자를 지킨다
        mixed = crlf.replace(f"# 스펙: {self.OLD}\r\n", f"# 스펙: {self.OLD}\n")
        self.r.write(self.feat(), mixed)
        self.scaffold()
        self.assertEqual(self.r.read(self.feat()), mixed.replace(f"# 스펙: {self.OLD}", f"# 스펙: {self.NEW}"))

    def test_scaffold_fixes_header_path_and_spec_notes_in_one_call(self):
        """델타를 옮기면서 문장도 고친 경우: 둘 다 맞추고 각각 전, 지금을 보인다. stamp 안내는 문장 쪽에만 붙는다."""
        self.move_delta()
        self.r.write(self.NEW, self.r.read(self.NEW).replace("a user fails login 5 times", "a user fails login 3 times"))
        res = self.scaffold()
        text = self.r.read(self.feat())
        self.assertIn(f"# 스펙: {self.NEW}", text)
        self.assertIn("# 스펙 WHEN: a user fails login 3 times", text)
        self.assertIn("스펙 경로: " + self.feat(), res.stdout)
        self.assertIn("스펙 주석: " + self.feat(), res.stdout)
        self.assertIn("tc --stamp SCN-AUTH-0001", res.stdout)         # 문장이 바뀐 문서라 단계를 맞춘 뒤 stamp

    def test_stamp_does_not_touch_the_header_path(self):
        """지문은 경로와 상관없는 표시다. 경로는 --scaffold 가 맞춘다."""
        text = self.r.read(self.feat())
        given = next(l for l in text.split("\n") if l.strip().startswith("Given"))
        self.r.write(self.feat(), text.replace(given, '    Given 잠기지 않은 계정 "lock01"이 있다'))      # 빈칸이 있으면 stamp 가 멈춘다
        self.move_delta()
        res = self.r.run("tc", "--change", self.CID, "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("지문: " + self.feat(), res.stdout)
        self.assertNotIn("스펙 경로:", res.stdout)
        self.assertEqual(self.header(), f"# 스펙: {self.OLD}")

    def test_header_path_helpers(self):
        """스크립트 안 함수: 줄 하나만, 머리(빈 줄, 주석, 태그 줄)에서만, 같으면 같은 글을 돌려준다."""
        f = specloop.refresh_spec_path
        doc = "# 제목\n# 스펙: a/spec.md\n# 스펙 WHEN: x\n@SCN-X-0001\nFeature: c\n"
        self.assertEqual(f(doc, "b/spec.md"), doc.replace("a/spec.md", "b/spec.md"))
        self.assertEqual(f(doc, "a/spec.md"), doc)
        self.assertEqual(f(doc.replace("# 스펙: a/spec.md\n", ""), "b/spec.md"), doc.replace("# 스펙: a/spec.md\n", ""))
        self.assertEqual(f("# 스펙：a/spec.md  \nFeature: c", "b/spec.md"), "# 스펙：b/spec.md\nFeature: c")      # 전각 콜론, 줄 끝 공백
        self.assertEqual(f("# 스펙:\nFeature: c\n", "b/spec.md"), "# 스펙:\nFeature: c\n")                   # 경로가 빈 줄은 건드리지 않는다
        self.assertEqual(f("", "b/spec.md"), "")
        self.assertEqual(specloop.spec_path_of(doc), "a/spec.md")
        self.assertIsNone(specloop.spec_path_of("Feature: c\n# 스펙: a/spec.md\n"))


class ArchivedTcDocImportTest(unittest.TestCase):
    """`tc --scaffold` 가 TC 문서가 없는 Scenario 의 뼈대를 만들 때, 같은 ID 의 TC 문서가 앞서 archive 된 change 에 있으면 그것을 가져온다.

    앞 change 가 만든 Requirement 를 `## MODIFIED` 로 옮기면 안 바뀐 Scenario 까지 이 change 의 Scenario 라 빈 뼈대가 새로 생겼다(채운 문서는 archive 에만 있었다).
    가져올 때 머리 주석 경로와 「# 스펙」 주석만 지금 스펙으로 맞추고 지문은 그대로 둔다: 안 바뀐 Scenario 는 지문이 지금 스펙과 같고, 바뀐 것은 낡음이다.
    """
    CID = "add-login-lock"
    BASE = f"openspec/changes/{CID}"
    NEW_SPEC = f"{BASE}/specs/auth/spec.md"

    def setUp(self):
        self.r = Repo()
        self.r.write("openspec/specs/auth/spec.md", BASE_AUTH)
        self.r.commit()
        self.archive("prior", "2026-12-01", {"SCN-AUTH-0001": 'g1 "lock01" 계정', "SCN-AUTH-0002": 'g2 "unlock01" 계정'})
        self.r.change(self.CID)
        self.r.write(self.NEW_SPEC, MODIFIED_DELTA)             # 0001 의 THEN 만 바꾼 MODIFIED, 0002 와 0003 은 안 바꿈
        for n in (1, 2, 3):
            self.r.scenario_row(f"| SCN-AUTH-000{n} | server | 자동 | 예 | |", self.CID)

    def tearDown(self):
        self.r.close()

    def archive(self, cid: str, date: str, givens: dict[str, str | None]) -> None:
        """앞 change 가 TC 문서를 채워 archive 된 상태: 진짜 --scaffold 로 뼈대를 만들고 Given 을 채운 뒤(None 이면 빈칸 그대로) archive 폴더로 옮긴다."""
        self.r.change(cid)
        for sid in givens:
            self.r.scenario_row(f"| {sid} | server | 자동 | 예 | |", cid)
        res = self.r.run("tc", "--change", cid, "--scaffold")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for sid, g in givens.items():          # 앞선 archive 에 같은 문서가 있으면 --scaffold 가 가져오므로, Given 은 늘 줄 하나를 직접 정한다
            p = f"openspec/changes/{cid}/tc/{sid}.feature"
            text = self.r.read(p)
            given = next(l for l in text.split("\n") if l.strip().startswith("Given"))
            self.r.write(p, text.replace(given, "    Given " + (g if g is not None else "(준비할 상태와 데이터 — 계정·값을 따옴표로 구체적으로)")))
        dest = self.r.root / "openspec/changes/archive" / f"{date}-{cid}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(self.r.root / f"openspec/changes/{cid}"), str(dest))

    def arch_feat(self, sid: str, cid: str = "prior", date: str = "2026-12-01") -> str:
        return f"openspec/changes/archive/{date}-{cid}/tc/{sid}.feature"

    def feat(self, sid: str) -> str:
        return f"{self.BASE}/tc/{sid}.feature"

    def scaffold(self, *extra: str) -> str:
        res = self.r.run("tc", "--change", self.CID, "--scaffold", *extra)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def test_unchanged_scenario_gets_the_archived_doc_and_is_usable_right_away(self):
        before = self.r.read(self.arch_feat("SCN-AUTH-0002"))
        out = self.scaffold()
        want = before.replace("# 스펙: openspec/changes/prior/specs/auth/spec.md", f"# 스펙: {self.NEW_SPEC}")
        self.assertNotEqual(want, before)                                          # 시험이 맞는 걸 본다: 머리 경로는 옛 change 것이었다
        self.assertEqual(self.r.read(self.feat("SCN-AUTH-0002")), want)            # 머리 경로만 지금 델타로, 나머지는 바이트 그대로
        self.assertIn('Given g2 "unlock01" 계정', self.r.read(self.feat("SCN-AUTH-0002")))
        self.assertIn(f"가져옴: {self.arch_feat('SCN-AUTH-0002')} → {self.feat('SCN-AUTH-0002')} (지문 지금)", out)
        self.assertNotIn("뼈대: " + self.feat("SCN-AUTH-0002"), out)
        self.assertEqual(self.r.read(self.arch_feat("SCN-AUTH-0002")), before)     # archive 문서는 건드리지 않는다
        tc = self.r.run("tc", "--change", self.CID).stdout
        self.assertNotIn("TC 문서: SCN-AUTH-0002", tc)                              # 낡음도 형식 오류도 막힘도 아니다(스펙 문장 그대로라는 주의만 나온다)

    def test_changed_scenario_gets_the_archived_doc_but_stays_stale_with_notes_of_the_new_spec(self):
        before = self.r.read(self.arch_feat("SCN-AUTH-0001"))
        out = self.scaffold()
        doc = self.r.read(self.feat("SCN-AUTH-0001"))
        self.assertIn(f"가져옴: {self.arch_feat('SCN-AUTH-0001')} → {self.feat('SCN-AUTH-0001')} (지문 낡음", out)
        self.assertIn("tc --stamp SCN-AUTH-0001", out)
        self.assertIn("# 스펙 THEN: the account is locked for 30 minutes", doc)    # 주석은 지금 스펙 문장
        self.assertNotIn("# 스펙 THEN: the account is locked\n", doc)
        self.assertIn("      전: the account is locked", out)                      # 바뀐 문장을 전, 지금으로 보인다
        self.assertIn("      지금: the account is locked for 30 minutes", out)
        stamp = lambda t: next(w for w in t.split() if w.startswith("@spec-"))
        self.assertEqual(stamp(doc), stamp(before))                                # 지문은 가져온 그대로
        self.assertIn('Given g1 "lock01" 계정', doc)                                # 단계도 그대로(사람이 다시 맞춘다)
        self.assertIn("Then the account is locked\n", doc)
        tc = self.r.run("tc", "--change", self.CID).stdout
        self.assertIn("SCN-AUTH-0001 스펙 Scenario 가 바뀌었다", tc)                  # 낡음 점검은 그대로 남는다

    def test_scenario_without_an_archived_doc_still_gets_the_blank_skeleton(self):
        out = self.scaffold()
        doc = self.r.read(self.feat("SCN-AUTH-0003"))
        self.assertIn("뼈대: " + self.feat("SCN-AUTH-0003"), out)
        self.assertNotIn("가져옴: " + self.arch_feat("SCN-AUTH-0003"), out)
        self.assertRegex(doc, r"(?m)^    Given \(.*\)$")
        self.assertTrue(doc.startswith("# specloop TC 문서"))

    def test_no_archive_folder_at_all_still_gets_skeletons(self):
        shutil.rmtree(self.r.root / "openspec/changes/archive")
        out = self.scaffold()
        for n in (1, 2, 3):
            self.assertIn("뼈대: " + self.feat(f"SCN-AUTH-000{n}"), out)
        self.assertNotIn("가져옴", out)

    def test_two_archived_candidates_use_the_most_recent_by_folder_date(self):
        self.archive("older", "2026-11-01", {"SCN-AUTH-0002": "OLDER 준비"})       # 나중에 만들었지만 날짜는 앞선 archive
        out = self.scaffold()
        doc = self.r.read(self.feat("SCN-AUTH-0002"))
        self.assertIn('Given g2 "unlock01" 계정', doc)
        self.assertNotIn("OLDER", doc)
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0002"), out)
        self.archive("newest", "2026-12-20", {"SCN-AUTH-0002": "NEWEST 준비"})
        self.r.run("tc", "--change", self.CID, "--scaffold")                        # 이미 문서가 있으니 안 바뀐다
        self.assertIn('Given g2 "unlock01" 계정', self.r.read(self.feat("SCN-AUTH-0002")))
        (self.r.root / self.feat("SCN-AUTH-0002")).unlink()
        out = self.scaffold()
        self.assertIn("NEWEST", self.r.read(self.feat("SCN-AUTH-0002")))            # 문서를 지우고 다시 하면 이제 가장 최근 것
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0002", "newest", "2026-12-20"), out)

    def test_other_active_changes_tc_docs_are_not_imported(self):
        self.r.write("openspec/changes/other-change/tc/SCN-AUTH-0003.feature", "Given FROM-OTHER\n")    # 아직 정해지지 않은 문서
        out = self.scaffold()
        self.assertNotIn("FROM-OTHER", self.r.read(self.feat("SCN-AUTH-0003")))
        self.assertIn("뼈대: " + self.feat("SCN-AUTH-0003"), out)

    def test_existing_doc_is_not_replaced_by_the_archived_one(self):
        mine = self.r.read(self.arch_feat("SCN-AUTH-0002")).replace("# 스펙: openspec/changes/prior/specs/auth/spec.md",
                                                                      f"# 스펙: {self.NEW_SPEC}").replace("g2 \"unlock01\"", "MINE")
        self.r.write(self.feat("SCN-AUTH-0002"), mine)
        out = self.scaffold()
        self.assertEqual(self.r.read(self.feat("SCN-AUTH-0002")), mine)
        self.assertNotIn("가져옴: " + self.arch_feat("SCN-AUTH-0002"), out)
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0001"), out)           # 문서가 없는 것만 가져온다

    def test_given_option_keeps_filled_given_of_imported_docs_and_fills_blank_ones(self):
        out = self.scaffold("--given", "공통 준비")
        self.assertIn('Given g2 "unlock01" 계정', self.r.read(self.feat("SCN-AUTH-0002")))
        self.assertNotIn("공통 준비", self.r.read(self.feat("SCN-AUTH-0002")))
        self.assertIn("Given 공통 준비", self.r.read(self.feat("SCN-AUTH-0003")))    # 새 뼈대는 지금처럼
        self.assertIn("채움 1개, 건너뜀 2개", out)                                  # 가져온 둘은 Given 이 이미 채워져 있다
        self.archive("blank", "2026-12-05", {"SCN-AUTH-0002": None})               # Given 이 빈칸인 채 archive 된 문서는 --given 으로 채운다
        (self.r.root / self.feat("SCN-AUTH-0002")).unlink()
        out = self.scaffold("--given", "공통 준비")
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0002", "blank", "2026-12-05"), out)
        self.assertIn("준비 채움: " + self.feat("SCN-AUTH-0002"), out)
        self.assertIn("Given 공통 준비", self.r.read(self.feat("SCN-AUTH-0002")))

    def test_crlf_archived_doc_stays_crlf(self):
        for n in (1, 2):
            p = self.arch_feat(f"SCN-AUTH-000{n}")
            self.r.write(p, self.r.read(p).replace("\n", "\r\n"))
        self.scaffold()
        doc = self.r.read(self.feat("SCN-AUTH-0002"))
        self.assertEqual(doc.count("\n"), doc.count("\r\n"), repr(doc))
        self.assertIn(f"# 스펙: {self.NEW_SPEC}\r\n", doc)
        doc = self.r.read(self.feat("SCN-AUTH-0001"))                              # 낡은 문서의 주석을 다시 써도 줄 끝은 CRLF
        self.assertEqual(doc.count("\n"), doc.count("\r\n"), repr(doc))

    def test_scaffold_on_an_archived_change_only_looks_at_older_archives(self):
        self.r.change("late")
        self.r.scenario_row("| SCN-AUTH-0001 | server | 자동 | 예 | |", "late")
        shutil.move(str(self.r.root / "openspec/changes/late"), str(self.r.root / "openspec/changes/archive/2026-12-02-late"))
        self.archive("later", "2026-12-09", {"SCN-AUTH-0001": "LATER 준비"})        # 이 change 보다 뒤에 archive 된 문서
        res = self.r.run("tc", "--change", "late", "--scaffold")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        doc = self.r.read("openspec/changes/archive/2026-12-02-late/tc/SCN-AUTH-0001.feature")
        self.assertIn('Given g1 "lock01" 계정', doc)
        self.assertNotIn("LATER", doc)

    # ---- 같은 ID 를 다른 뜻으로 다시 쓴 Scenario(리뷰 8회차 4-1)와 가져올 문서를 고르는 법(4-3) ----

    OTHER_0002 = ("#### Scenario: SCN-AUTH-0002 rate limit per ip\n- **WHEN** one ip sends 100 requests in a minute\n"
                  "- **THEN** the ip is blocked for an hour")

    def reuse_0002_for_another_scenario(self, scenario: str | None = None) -> None:
        """새 change 가 앞 change 와 같은 ID SCN-AUTH-0002 를 전혀 다른 Scenario 에 쓴다(병렬 change 둘이 같은 다음 번호를 쓴 꼴)."""
        spec = self.r.read(self.NEW_SPEC)
        old = "#### Scenario: SCN-AUTH-0002 unlock after timeout\n- **WHEN** 30 minutes pass\n- **THEN** the account is unlocked"
        self.assertIn(old, spec)
        self.r.write(self.NEW_SPEC, spec.replace(old, scenario or self.OTHER_0002))

    def not_imported(self, sid: str = "SCN-AUTH-0002") -> str:
        return f"가져오지 않음: {self.arch_feat(sid)}(문장이 하나도 안 겹쳐 다른 Scenario 로 봄)"

    def test_id_reused_for_another_scenario_gets_a_blank_skeleton_and_says_why(self):
        archived = self.r.read(self.arch_feat("SCN-AUTH-0002"))
        self.reuse_0002_for_another_scenario()
        out = self.scaffold()
        doc = self.r.read(self.feat("SCN-AUTH-0002"))
        self.assertIn(self.not_imported(), out)
        self.assertIn("뼈대: " + self.feat("SCN-AUTH-0002"), out)
        self.assertNotIn("가져옴: " + self.arch_feat("SCN-AUTH-0002"), out)
        self.assertNotIn("unlock01", doc)                                           # 앞 change 의 Given 이 안 따라온다
        self.assertRegex(doc, r"(?m)^    Given \(.*\)$")
        self.assertTrue(doc.startswith("# specloop TC 문서"))
        self.assertIn("# 스펙 WHEN: one ip sends 100 requests in a minute", doc)    # 새 뼈대는 지금 스펙 문장
        self.assertEqual(self.r.read(self.arch_feat("SCN-AUTH-0002")), archived)    # archive 문서는 건드리지 않는다
        (self.r.root / self.feat("SCN-AUTH-0002")).unlink()                         # 지우고 다시 해도 빈 뼈대로 돌아온다(전에는 같은 문서를 또 가져왔다)
        out = self.scaffold()
        self.assertIn(self.not_imported(), out)
        self.assertNotIn("unlock01", self.r.read(self.feat("SCN-AUTH-0002")))

    def test_other_scenario_does_not_stop_the_others_from_being_imported(self):
        self.reuse_0002_for_another_scenario()
        out = self.scaffold()
        self.assertIn(f"가져옴: {self.arch_feat('SCN-AUTH-0001')} → {self.feat('SCN-AUTH-0001')} (지문 낡음", out)    # 제보 39번 꼴: THEN 만 바뀐 것은 WHEN 이 겹쳐 그대로 가져온다
        self.assertIn('Given g1 "lock01" 계정', self.r.read(self.feat("SCN-AUTH-0001")))
        self.assertIn("뼈대: " + self.feat("SCN-AUTH-0003"), out)                   # 앞 change 에 문서가 없는 것은 늘 빈 뼈대
        self.assertNotIn("가져오지 않음: " + self.arch_feat("SCN-AUTH-0001"), out)
        self.assertNotIn("가져오지 않음: " + self.arch_feat("SCN-AUTH-0003"), out)

    def test_one_shared_sentence_is_enough_to_keep_importing_a_changed_scenario(self):
        self.reuse_0002_for_another_scenario("#### Scenario: SCN-AUTH-0002 unlock after an hour\n"
                                             "- **WHEN** 60 minutes pass\n- **THEN** the account is unlocked")      # WHEN 은 달라지고 THEN 은 그대로
        out = self.scaffold()
        self.assertIn(f"가져옴: {self.arch_feat('SCN-AUTH-0002')} → {self.feat('SCN-AUTH-0002')} (지문 낡음", out)
        self.assertNotIn("가져오지 않음", out)
        self.assertIn('Given g2 "unlock01" 계정', self.r.read(self.feat("SCN-AUTH-0002")))
        self.assertIn("# 스펙 WHEN: 60 minutes pass", self.r.read(self.feat("SCN-AUTH-0002")))

    def test_sentences_are_compared_ignoring_spacing(self):
        self.reuse_0002_for_another_scenario("#### Scenario: SCN-AUTH-0002 unlock after timeout again\n"
                                             "- **WHEN** one ip sends 100 requests\n- **THEN**   the account   is  unlocked")
        out = self.scaffold()
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0002"), out)
        self.assertNotIn("가져오지 않음", out)

    def test_other_scenario_check_reads_crlf_notes_and_skeleton_takes_given(self):
        p = self.arch_feat("SCN-AUTH-0002")
        self.r.write(p, self.r.read(p).replace("\n", "\r\n"))
        self.reuse_0002_for_another_scenario()
        out = self.scaffold("--given", "공통 준비")
        self.assertIn(self.not_imported(), out)
        doc = self.r.read(self.feat("SCN-AUTH-0002"))
        self.assertIn("Given 공통 준비", doc)                                        # 새 뼈대는 --given 을 받는다
        self.assertNotIn("\r", doc)
        self.assertNotIn("unlock01", doc)

    def strip_spec_notes(self, sid: str) -> None:
        """「# 스펙 WHEN/THEN」 주석이 없던 옛 판 TC 문서로 만든다."""
        p = self.arch_feat(sid)
        text = self.r.read(p)
        old = "".join(l for l in text.splitlines(keepends=True) if not l.strip().startswith("# 스펙 "))
        self.assertNotEqual(old, text)
        self.r.write(p, old)

    def test_old_doc_without_spec_notes_is_imported_and_a_stale_one_gets_a_hint(self):
        for sid in ("SCN-AUTH-0001", "SCN-AUTH-0002"):
            self.strip_spec_notes(sid)
        out = self.scaffold()
        hint = "다른 뜻이면 이 문서를 지우고 직접 쓴다"
        line = lambda sid: next(l for l in out.split("\n") if l.startswith(f"  가져옴: {self.arch_feat(sid)}"))
        self.assertIn("(지문 낡음", line("SCN-AUTH-0001"))                           # 주석이 없어 같은 뜻인지 못 가리니 지금처럼 가져오고
        self.assertIn(hint, line("SCN-AUTH-0001"))                                  # 가져온 줄 끝에 안내
        self.assertIn("(지문 지금)", line("SCN-AUTH-0002"))
        self.assertNotIn(hint, line("SCN-AUTH-0002"))                               # 지문이 지금 스펙과 같으면 같은 뜻이라 안내가 필요 없다
        self.assertNotIn("가져오지 않음", out)

    def test_old_doc_without_spec_notes_is_imported_even_when_the_id_was_reused(self):
        self.strip_spec_notes("SCN-AUTH-0002")
        self.reuse_0002_for_another_scenario()
        out = self.scaffold()
        self.assertIn("가져옴: " + self.arch_feat("SCN-AUTH-0002"), out)            # 같은 뜻인지 가릴 문장이 없다: 안내만
        self.assertIn("다른 뜻이면 이 문서를 지우고 직접 쓴다", out)
        self.assertNotIn("가져오지 않음", out)

    def test_stale_doc_with_notes_that_share_a_sentence_has_no_hint(self):
        out = self.scaffold()
        self.assertIn("(지문 낡음", out)
        self.assertNotIn("다른 뜻이면 이 문서를 지우고", out)

    def test_empty_latest_candidate_falls_back_to_an_older_readable_doc(self):
        self.r.write(self.arch_feat("SCN-AUTH-0002", "emptydoc", "2026-12-02"), "")           # 가장 최근 후보가 빈 파일
        self.r.write(self.arch_feat("SCN-AUTH-0002", "spaces", "2026-12-03"), "\n  \n")      # 공백뿐인 파일도 문서가 아니다
        out = self.scaffold()
        self.assertIn(f"가져옴: {self.arch_feat('SCN-AUTH-0002')} → {self.feat('SCN-AUTH-0002')} (지문 지금)", out)
        self.assertIn('Given g2 "unlock01" 계정', self.r.read(self.feat("SCN-AUTH-0002")))
        self.assertNotIn("뼈대: " + self.feat("SCN-AUTH-0002"), out)

    def test_only_empty_candidates_still_get_the_blank_skeleton(self):
        (self.r.root / self.arch_feat("SCN-AUTH-0002")).unlink()
        self.r.write(self.arch_feat("SCN-AUTH-0002", "emptydoc", "2026-12-02"), "")
        out = self.scaffold()
        self.assertIn("뼈대: " + self.feat("SCN-AUTH-0002"), out)
        self.assertNotIn("가져옴: " + self.arch_feat("SCN-AUTH-0002", "emptydoc", "2026-12-02"), out)
        self.assertNotIn("가져오지 않음", out)


class ScreenlessManualTcDocTest(unittest.TestCase):
    """화면 없는 수동 Scenario(채점 스크립트, 명령줄 도구): TC 문서 조작은 시험자가 터미널에서 하는 일로 쓴다.

    검사는 단계 낱말(Given, When, Then)과 근거 줄만 보고 조작의 말투는 보지 않는다. 뼈대가 화면 말만 안내하던 것을 고쳤다.
    """

    FEAT = "openspec/changes/add-login-lock/tc/SCN-AUTH-0001.feature"
    TERMINAL = textwrap.dedent("""\
        @SCN-AUTH-0001 {stamp}
        Feature: add-login-lock

          Scenario: SCN-AUTH-0001 lock after five failures
            Given 영상 "walk_1.mp4" 와 정답 파일 "answers.json" 이 있다
            When 터미널에서 "python score.py --split tune" 을 돌린다
            # 근거: THEN 1
            Then 출력의 통과 개수가 합격선 이상이다
        """)

    def setUp(self):
        self.r = Repo()
        self.r.change()

    def tearDown(self):
        self.r.close()

    def scaffold(self, row: str) -> str:
        self.r.scenario_row(row)
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        return self.r.read(self.FEAT)

    def test_skeleton_for_screenless_manual_points_to_terminal(self):
        sk = self.scaffold("| SCN-AUTH-0001 | server | 수동 | 아니오 | |")
        when = next(l for l in sk.split("\n") if l.strip().startswith("# When"))   # 안내는 스펙 초안 위 주석
        self.assertIn("터미널", when)
        self.assertIn("시험자", when)
        out = self.r.run("stage", "add-login-lock", "2-build", "--check").stdout
        self.assertIn("빈칸이 남았다", out)                      # 힌트 문구도 채우기 전에는 통과하지 않는다

    def test_skeleton_for_screen_scenario_unchanged(self):
        self.assertNotIn("터미널", self.scaffold("| SCN-AUTH-0001 | server | 수동 | 예 | |"))

    def test_blank_screen_cell_manual_keeps_screen_guidance(self):
        """화면 칸이 비었으면 화면이 있는 수동으로 안내한다(화면을 손으로 보는 수동이 가장 흔하다)."""
        sk = self.scaffold("| SCN-AUTH-0001 | server | 수동 | | |")
        self.assertNotIn("터미널", sk)
        self.assertIn("화면에서 누르고", sk)

    def test_old_table_without_screen_column_manual_keeps_screen_guidance(self):
        p = "openspec/changes/add-login-lock/loop.md"
        head = "| ID | 표면 | 자동/수동 | 화면 | 메모 |\n|---|---|---|---|---|"
        text = self.r.read(p)
        self.assertIn(head, text)
        self.r.write(p, text.replace(head, "| ID | 표면 | 자동/수동 | 메모 |\n|---|---|---|---|\n"
                                           "| SCN-AUTH-0001 | server | 수동 | |", 1))
        self.r.run("tc", "--change", "add-login-lock", "--scaffold")
        sk = self.r.read(self.FEAT)
        self.assertNotIn("터미널", sk)
        self.assertIn("화면에서 누르고", sk)

    def test_explicit_negative_screen_values_point_to_terminal(self):
        """화면 없음은 YES 집합과 짝인 부정값(아니오, X, N 등. 대소문자 무관)을 적었을 때만."""
        for value in ("아니요", "X", "n"):
            with self.subTest(value):
                r = Repo()
                try:
                    r.change()
                    r.scenario_row(f"| SCN-AUTH-0001 | server | 수동 | {value} | |")
                    r.run("tc", "--change", "add-login-lock", "--scaffold")
                    self.assertIn("터미널", r.read(self.FEAT))
                finally:
                    r.close()

    def test_skeleton_screenless_when_mentions_equipment(self):
        sk = self.scaffold("| SCN-AUTH-0001 | server | 수동 | 아니오 | |")
        when = next(l for l in sk.split("\n") if l.strip().startswith("# When"))   # 안내는 스펙 초안 위 주석
        self.assertIn("장비", when)

    def test_terminal_command_steps_are_accepted(self):
        self.scaffold("| SCN-AUTH-0001 | server | 수동 | 아니오 | |")
        self.r.write(self.FEAT, self.TERMINAL.format(stamp="@spec-00000000"))
        res = self.r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        out = self.r.run("stage", "add-login-lock", "2-build", "--check").stdout
        self.assertNotIn("TC 문서", out)


class SharedGivenTcDocTest(unittest.TestCase):
    """제보 32: Scenario 가 많은 change 에서 같은 준비(Given)를 문서마다 손으로 채워야 하던 것.

    `tc --scaffold --given "<줄>"` 이 새 뼈대와, 이미 있는 TC 문서 중 Given 이 괄호 빈칸 그대로인 것에 공통 준비를 한 번에 넣는다.
    사람이 이미 채운 Given, 지문, When, Then, 주석은 건드리지 않고, `--given` 없이 부르면 전과 같다.
    """

    CID = "add-login-lock"
    IDS = ("SCN-AUTH-0001", "SCN-AUTH-0002")
    COMMON = '계정 "kid01" 로 로그인한 홈 화면이다'
    BLANK_RE = r"^\s*Given \(.*\)$"

    def setUp(self):
        self.r = Repo()
        self.r.change()
        for sid in self.IDS:
            self.r.scenario_row(f"| {sid} | server | 수동 | 예 | |")

    def tearDown(self):
        self.r.close()

    def feat(self, sid: str) -> str:
        return f"openspec/changes/{self.CID}/tc/{sid}.feature"

    def scaffold(self, *given: str) -> subprocess.CompletedProcess:
        args = ["tc", "--change", self.CID, "--scaffold"]
        for g in given:
            args += ["--given", g]
        return self.r.run(*args)

    def prep_lines(self, sid: str) -> list[str]:
        """Given 줄부터 다음 주석, When 앞까지(준비 단계)."""
        out: list[str] = []
        on = False
        for l in (s.strip() for s in self.r.read(self.feat(sid)).split("\n")):
            if l.startswith("Given"):
                on = True
            elif l.startswith("#") or l.startswith("When"):
                on = False
            if on:
                out.append(l)
        return out

    def given_line(self, sid: str) -> str:
        return next(l for l in self.r.read(self.feat(sid)).split("\n") if l.strip().startswith("Given"))

    def test_given_fills_every_new_skeleton(self):
        """뼈대를 새로 만들 때 공통 준비가 Given 으로 들어가 「빈칸이 남았다」 주의가 문서마다 나지 않는다."""
        res = self.scaffold(self.COMMON)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for sid in self.IDS:
            self.assertEqual(self.prep_lines(sid), [f"Given {self.COMMON}"])
            self.assertIn("뼈대: " + self.feat(sid), res.stdout)
        self.assertIn("공통 준비(Given): 채움 2개, 건너뜀 0개", res.stdout)
        out = self.r.run("tc", "--change", self.CID).stdout
        self.assertNotIn("빈칸이 남았다", out)
        self.assertNotIn("  TC 문서: ", out)                # 형식 오류, 막힘 없이 통과(When, Then 이 스펙 문장 그대로라는 주의만)

    def test_given_fills_only_the_blank_given_of_existing_docs(self):
        """이미 있는 문서는 Given 줄만 바뀐다. 지문, When, Then, 주석 줄은 바이트 그대로다."""
        self.scaffold()
        before = {sid: self.r.read(self.feat(sid)) for sid in self.IDS}
        for sid in self.IDS:
            self.assertRegex(self.given_line(sid), self.BLANK_RE)
        res = self.scaffold(self.COMMON)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for sid in self.IDS:
            old_line = next(l for l in before[sid].split("\n") if l.strip().startswith("Given"))
            self.assertEqual(self.r.read(self.feat(sid)), before[sid].replace(old_line, f"    Given {self.COMMON}"))
            self.assertIn("준비 채움: " + self.feat(sid), res.stdout)
        self.assertIn("공통 준비(Given): 채움 2개, 건너뜀 0개", res.stdout)
        self.assertNotIn("뼈대: ", res.stdout)
        self.assertNotIn("빈칸이 남았다", self.r.run("tc", "--change", self.CID).stdout)

    def test_given_leaves_a_human_filled_given_alone(self):
        self.scaffold()
        first, second = self.IDS
        hand = self.r.read(self.feat(first)).replace(self.given_line(first), '    Given 잠기지 않은 계정 "lock01"이 있다')
        self.r.write(self.feat(first), hand)
        res = self.scaffold(self.COMMON)
        self.assertEqual(self.r.read(self.feat(first)), hand)                  # 사람이 채운 것은 그대로
        self.assertEqual(self.prep_lines(second), [f"Given {self.COMMON}"])    # 빈칸이던 것만 채움
        self.assertIn("공통 준비(Given): 채움 1개, 건너뜀 1개", res.stdout)
        self.assertNotIn("준비 채움: " + self.feat(first), res.stdout)

    def test_given_twice_changes_nothing_the_second_time(self):
        self.scaffold(self.COMMON)
        before = {sid: self.r.read(self.feat(sid)) for sid in self.IDS}
        res = self.scaffold("다른 준비")
        self.assertEqual({sid: self.r.read(self.feat(sid)) for sid in self.IDS}, before)
        self.assertIn("공통 준비(Given): 채움 0개, 건너뜀 2개", res.stdout)

    def test_several_given_lines_become_given_then_and(self):
        self.scaffold("계정 a", "시작 화면은 홈")                                # 새 뼈대
        for sid in self.IDS:
            self.assertEqual(self.prep_lines(sid), ["Given 계정 a", "And 시작 화면은 홈"])
        r2 = Repo()
        try:
            r2.change()
            r2.scenario_row("| SCN-AUTH-0001 | server | 수동 | 예 | |")
            r2.run("tc", "--change", self.CID, "--scaffold")                    # 빈칸 뼈대에 나중에
            r2.run("tc", "--change", self.CID, "--scaffold", "--given", "계정 a", "--given", "시작 화면은 홈")
            lines = [l.strip() for l in r2.read(self.feat("SCN-AUTH-0001")).split("\n")]
            i = lines.index("Given 계정 a")
            self.assertEqual(lines[i + 1], "And 시작 화면은 홈")
        finally:
            r2.close()

    def test_without_given_everything_is_as_before(self):
        res = self.scaffold()
        self.assertNotIn("공통 준비", res.stdout)
        for sid in self.IDS:
            self.assertRegex(self.given_line(sid), self.BLANK_RE)
        out = self.r.run("tc", "--change", self.CID).stdout
        self.assertEqual(out.count("빈칸이 남았다"), 2)
        again = self.scaffold().stdout
        self.assertNotIn("공통 준비", again)
        self.assertIn("뼈대를 만들 Scenario 없음", again)

    def test_given_keeps_crlf_documents_crlf(self):
        self.scaffold()
        sid = self.IDS[0]
        crlf = self.r.read(self.feat(sid)).replace("\n", "\r\n")
        self.r.write(self.feat(sid), crlf)
        self.scaffold("계정 a", "시작 화면은 홈")
        text = self.r.read(self.feat(sid))
        self.assertIn("    Given 계정 a\r\n    And 시작 화면은 홈\r\n", text)
        self.assertNotRegex(text, r"(?<!\r)\n")

    def test_given_ignores_given_looking_lines_inside_a_docstring(self):
        self.scaffold()
        sid = self.IDS[0]
        text = self.r.read(self.feat(sid))
        blank = self.given_line(sid)
        text = text.replace(blank, '    """\n    Given (예시 문장)\n    """\n' + blank, 1)     # 가짜 Given 이 진짜 빈칸 앞에 온다
        self.r.write(self.feat(sid), text)
        self.scaffold(self.COMMON)
        self.assertEqual(self.r.read(self.feat(sid)), text.replace(blank, f"    Given {self.COMMON}"))   # 따옴표 세 개 안은 그대로

    def test_given_needs_scaffold_and_writes_nothing(self):
        res = self.r.run("tc", "--change", self.CID, "--given", self.COMMON)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("--scaffold", res.stderr)
        self.assertFalse((self.r.root / f"openspec/changes/{self.CID}/tc").exists())

    def test_unusable_given_is_refused_before_anything_is_written(self):
        for bad in ("", "   ", "(계정)", "줄1\n줄2"):
            with self.subTest(bad=bad):
                res = self.scaffold(bad)
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertFalse((self.r.root / f"openspec/changes/{self.CID}/tc").exists())

    def test_scaffold_writes_no_document_when_a_later_one_cannot_be_built(self):
        """대상을 모두 읽고 바꿀 내용을 다 만든 뒤에 쓴다: 둘째 문서를 만들다 멈춰도 첫째 문서만 반쯤 남지 않는다."""
        from unittest import mock
        real, calls = specloop.feature_skeleton, []

        def flaky(*a, **kw):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("둘째 문서를 만들다 멈춤")
            return real(*a, **kw)

        cwd = os.getcwd()
        os.chdir(self.r.root)
        try:
            with mock.patch.object(specloop, "feature_skeleton", flaky), \
                    mock.patch("sys.stdout"), self.assertRaises(RuntimeError):
                specloop.main(["tc", "--change", self.CID, "--scaffold"])
        finally:
            os.chdir(cwd)
        self.assertEqual(len(calls), 2)
        self.assertFalse((self.r.root / f"openspec/changes/{self.CID}/tc").exists())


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

    def test_hook_and_stage_take_both_stage_names(self):
        # hook 은 stage 와 같은 1-start 꼴도, stage 는 hook 과 같은 start 꼴도 받는다 (기록 이름은 그대로)
        out = self.r.run("hook", "add-login-lock", "2-build")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("실행: my:apply", out.stdout)
        self.assertIn("after:build: 3", out.stdout)
        res = self.r.run("hook", "add-login-lock", "after:2-build", "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(self.r.read(self.loop), r"\| ver \| 통과 \| exit 0 \|")
        self.assertEqual(self.r.run("hook", "add-login-lock", "after:2-build", "--mark", "e2e",
                                    "--result", "통과").returncode, 0)
        self.assertEqual(self.r.run("hook", "add-login-lock", "before:5-close").returncode, 0)
        res = self.r.run("stage", "add-login-lock", "build")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("- 단계: 2-build", self.r.read(self.loop))        # 기록은 번호 붙은 꼴
        for bad in ("2-start", "before:9-build", "after:deploy"):
            res = self.r.run("hook", "add-login-lock", bad)
            self.assertEqual(res.returncode, 2, bad)
            self.assertIn("1-start", res.stderr)                            # 두 꼴을 다 보여 준다
        res = self.r.run("stage", "add-login-lock", "deploy")
        self.assertEqual(res.returncode, 2)
        self.assertIn("build", res.stderr)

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

    def test_align_counts_sub_bullets_not_group_head(self):
        # 묶음 머리 불릿 아래 하위 불릿 2개 = 의견 2건. 반영 기록이 모자라면 여전히 멈추고, 센 의견을 보여 준다
        d = "openspec/changes/add-login-lock"
        rv = self.r.read(f"{d}/review.md").replace(
            "<!-- 사람이 자유롭게.", "- 지적 2건:\n  - 잠금 문구가 딱딱함\n  - 관리자 해제도 필요\n<!-- 사람이 자유롭게.")
        self.r.write(f"{d}/review.md", rv)
        row = "| 2026-12-12 | 잠금 문구 | 문구 고침 |\n"
        loop = self.r.read(self.loop).replace("|---|---|---|\n\n## 수동 확인", "|---|---|---|\n" + row + "\n## 수동 확인")
        self.r.write(self.loop, loop)
        res = self.r.run("stage", "add-login-lock", "4-align", "--check")
        self.assertIn("「반영 기록」 1행 < 받은 답·의견 2건", res.stdout)
        self.assertIn("의견으로 센 것 2건", res.stdout)
        self.assertIn("「관리자 해제도 필요」", res.stdout)
        self.assertNotIn("「지적 2건:」", res.stdout)
        self.r.write(self.loop, loop.replace(row, row + "| 2026-12-12 | 관리자 해제 | 해제 API |\n"))
        res = self.r.run("stage", "add-login-lock", "4-align", "--check")
        self.assertNotIn("「반영 기록」", res.stdout)                       # 2행 = 2건이라 이 조건은 채움
        self.assertIn("의견으로 센 것 2건", res.stdout)                    # 통과해도 보여 준다

    def _align_out(self, opinions: str) -> str:
        """review.md 의견 절에 opinions 를 넣고 「반영 기록」 1행만 있는 바퀴의 `stage 4-align --check` 출력."""
        d = "openspec/changes/add-login-lock"
        self.r.write(f"{d}/review.md", self.r.read(f"{d}/review.md").replace("<!-- 사람이 자유롭게.", opinions + "<!-- 사람이 자유롭게."))
        row = "| 2026-12-12 | 잠금 문구 | 문구 고침 |\n"
        self.r.write(self.loop, self.r.read(self.loop).replace("|---|---|---|\n\n## 수동 확인", "|---|---|---|\n" + row + "\n## 수동 확인"))
        return self.r.run("stage", "add-login-lock", "4-align", "--check").stdout

    def test_align_counts_middle_dot_bullets_one_each(self):
        """리뷰 6회차 4-1: `·` 불릿 3줄은 3건이다. 옛 판은 불릿 없는 글로 보아 1건이라 반영 기록 1행으로 이 조건이 통과했다."""
        out = self._align_out("· 잠금 문구가 딱딱함\n· 관리자 해제도 필요\n· 영문 문구 확인\n")
        self.assertIn("「반영 기록」 1행 < 받은 답·의견 3건", out)
        self.assertIn("의견으로 센 것 3건", out)
        self.assertNotIn("불릿 없이 이어진", out)

    def test_align_warns_when_lines_without_bullet_were_counted_as_one(self):
        """리뷰 6회차 4-1(나): 불릿 없이 빈 줄 없이 이어진 줄 여럿은 한 건으로 세고 그 줄 수와 나누는 법을 주의로 알린다(멈추지는 않는다)."""
        out = self._align_out("잠금 문구가 딱딱함\n관리자 해제도 필요\n")
        self.assertIn("의견으로 센 것 1건", out)
        self.assertIn("주의: 불릿 없이 이어진 줄 2개를 한 건으로 셌다(의견마다 불릿이나 빈 줄로 나눈다)", out)
        self.assertNotIn("「반영 기록」", out)

    def test_align_lists_counted_opinions_one_per_line(self):
        """리뷰 6회차 4-4: 센 의견을 한 줄에 다 잇지 않고 번호를 붙여 한 건씩 보여 준다(반영 기록과 하나씩 맞춰 보게)."""
        out = self._align_out("- 잠금 문구가 딱딱함\n- 관리자 해제도 필요\n")
        self.assertIn("의견으로 센 것 2건", out)
        self.assertIn("\n  1. 「잠금 문구가 딱딱함」\n", out)
        self.assertIn("\n  2. 「관리자 해제도 필요」\n", out)
        self.assertNotIn("… 외", out)

    def test_align_cuts_opinion_list_after_ten(self):
        """리뷰 6회차 4-4: 10건을 넘으면 앞 10건만 보이고 나머지는 「… 외 n건 (전부는 review.md 「의견」)」."""
        out = self._align_out("".join(f"- 의견 {i} 번\n" for i in range(1, 13)))
        self.assertIn("의견으로 센 것 12건", out)
        self.assertIn("\n  10. 「의견 10 번」\n", out)
        self.assertNotIn("11. 「", out)
        self.assertIn("\n  … 외 2건 (전부는 review.md 「의견」)", out)


PLAN_DOC = textwrap.dedent("""\
    # FRD-AUTH-0001 로그인 잠금

    ## 시나리오

    @FRD-AUTH-0001-S1
    시나리오: 다섯 번 틀리면 잠김
      만일 비밀번호를 5번 틀리면
      그러면 계정이 잠긴다

    @FRD-AUTH-0001-S2 @추가
    시나리오: 30분 뒤 풀림
      그러면 30분 뒤 다시 로그인할 수 있다

    #### Scenario: 아무도 맡지 않은 것 (@FRD-AUTH-0001-S3)
    - **WHEN** 관리자가 잠금을 푼다
    """)


class ProfileTest(unittest.TestCase):
    """프로필: PC별 덮어쓰기, 잘못 들어간 키, 선택 옵션."""

    def setUp(self):
        self.r = Repo()

    def tearDown(self):
        self.r.close()

    def test_local_override_and_env(self):
        self.r.write(".specloop/profile.local.toml",
                     '[[surfaces]]\nname = "server"\nresults = ["//wsl/build/*.xml"]\n[gates]\nbase = "develop"\n')
        p = specloop.Profile(self.r.root)
        self.assertEqual(p.surfaces[0]["results"], ["//wsl/build/*.xml"])
        self.assertEqual(p.surfaces[0]["tests"], ["server/src/test/**"])          # 나머지 키는 그대로
        self.assertEqual(p.base, "develop")
        os.environ["SPECLOOP_PLAN_ROOT"] = str(self.r.root / "elsewhere")
        try:
            p = specloop.Profile(self.r.root)
            self.assertEqual(p.plan_root, (self.r.root / "elsewhere").resolve())
            self.assertIn("SPECLOOP_PLAN_ROOT", p.overrides)
        finally:
            del os.environ["SPECLOOP_PLAN_ROOT"]

    def test_misplaced_and_unknown_keys(self):
        self.r.write(".specloop/profile.toml", PROFILE + 'typo = 1\n[tracker]\nkind = "jira"\nnonfunctional = ["x"]\n')
        out = self.r.run("doctor").stdout
        self.assertIn("[tracker] 안에 최상위 키 nonfunctional 가 들어가 읽히지 않는다", out)
        self.assertIn("[gates] 의 알 수 없는 키 typo", out)
        self.assertNotIn("최상위 키 name", out)                    # [[surfaces]] name 은 제자리

    def test_scenario_id_optional(self):
        self.r.write(".specloop/profile.toml", PROFILE.replace("[plan]", "[ids]\nscenario_required = false\n[plan]"))
        self.r.change()
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d) + "\n#### Scenario: no id here\n- **WHEN** x\n- **THEN** y\n")
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertNotIn("문제:", out)
        self.assertIn("ID 없는 Scenario 1개는 TC 표에서 빠졌다", out)

    def test_id_required_folds_to_one_line(self):
        self.r.change()
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, self.r.read(d) + "".join(f"\n#### Scenario: no id {i}\n- **WHEN** x\n- **THEN** y\n"
                                                 for i in range(5)))
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertEqual(out.count("Scenario 머리줄에 ID 없음"), 1)
        self.assertIn("ID 없음 5개", out)


class PlanScenarioTest(unittest.TestCase):
    """Scenario 정본이 기획 문서일 때 (태그 줄 + 다른 언어 키워드)."""

    def setUp(self):
        self.r = Repo()
        self.r.write(".specloop/profile.toml", PROFILE.replace(
            '[plan]\nroot = "docs/plan"',
            '[ids]\nscenario = \'FRD-[A-Z]+-\\d{4}-S\\d+\'\n[plan]\nroot = "docs/plan"\n'
            'scenario_source = "plan"\nscenario_keywords = ["Scenario", "시나리오"]'))
        self.r.write("docs/plan/FRD-AUTH-0001.md", PLAN_DOC)
        self.r.change()
        d = "openspec/changes/add-login-lock/specs/auth/spec.md"
        self.r.write(d, DELTA.replace("SCN-AUTH-0001 lock after five failures", "lock after five failures (FRD-AUTH-0001-S1)")
                     .replace("SCN-AUTH-0002 unlock after timeout", "unlock after timeout"))
        self.r.write("server/src/test/LockTest.java", 'a("FRD-AUTH-0001-S1") b("FRD-AUTH-0001-S2")\n')

    def tearDown(self):
        self.r.close()

    def test_plan_scenarios_parsed(self):
        p = specloop.Profile(self.r.root)
        plan = specloop.plan_scenarios(p)
        self.assertEqual(sorted(plan), ["FRD-AUTH-0001-S1", "FRD-AUTH-0001-S2", "FRD-AUTH-0001-S3"])
        self.assertEqual(plan["FRD-AUTH-0001-S1"]["title"], "다섯 번 틀리면 잠김")
        self.assertEqual(plan["FRD-AUTH-0001-S1"]["body"], ["만일 비밀번호를 5번 틀리면", "그러면 계정이 잠긴다"])
        self.assertEqual(plan["FRD-AUTH-0001-S3"]["body"], ["- **WHEN** 관리자가 잠금을 푼다"])

    def test_change_rows_come_from_cited_plan_ids(self):
        self.r.scenario_row("| FRD-AUTH-0001-S2 | server | 자동 | | |")      # loop.md 에 적어도 맡는다
        out = self.r.run("tc", "--change", "add-login-lock", "--write").stdout
        self.assertIn("Scenario 2", out)
        self.assertNotIn("ID 없음", out)                       # 정본이 기획이면 델타 Scenario 에 ID 가 없어도 된다
        tc = self.r.read("openspec/changes/add-login-lock/tc.md")
        self.assertIn("30분 뒤 풀림", tc)

    def test_plan_gaps(self):
        out = self.r.run("trace", "plan-gaps").stdout
        self.assertIn("기획 Scenario 3", out)
        self.assertRegex(out, r"change·스펙도 테스트도 없음 1\n  FRD-AUTH-0001.md\n    FRD-AUTH-0001-S3")
        self.assertRegex(out, r"테스트만 있고 스펙에 없음 1\n  FRD-AUTH-0001.md\n    FRD-AUTH-0001-S2")
        self.assertIn("기획 Scenario 1 ", self.r.run("trace", "plan-gaps", "FRD-AUTH-0001-S3").stdout)

    def test_audit_reads_then_from_plan_in_other_language(self):
        prof = self.r.read(".specloop/profile.toml")
        self.r.write(".specloop/profile.toml", prof.replace('scenario_source = "plan"',
                     'scenario_source = "plan"\nstep_keywords = { when = ["만일"], then = ["그러면"], and = ["그리고"] }'))
        self.r.write("docs/plan/FRD-AUTH-0001.md", PLAN_DOC.replace(
            "  그러면 계정이 잠긴다", "  그러면 계정이 잠긴다\n  그리고 알림이 간다\n  ```json\n  {}\n  ```"))   # 코드 펜스에서 본문이 끝난다
        self.assertNotIn("step_keywords", self.r.run("doctor").stdout)
        self.r.run("tc", "--change", "add-login-lock", "--audit", "5")
        doc = self.r.read(".specloop/tc-audit.md")
        s1 = doc.split("### FRD-AUTH-0001-S1")[1].split("단정:")[0]
        self.assertIn("- 계정이 잠긴다\n- 알림이 간다", s1)              # 그러면 뒤 그리고 = 그러면
        self.assertNotIn("비밀번호를 5번", s1)                               # 만일 = WHEN
        self.assertNotIn("```", s1)
        self.assertNotIn("스펙 본문에 THEN 없음", s1)

    def test_merged_scenario_is_not_a_gap(self):
        prof = self.r.read(".specloop/profile.toml")
        self.r.write(".specloop/profile.toml", prof.replace('scenario_source = "plan"',
                     'scenario_source = "plan"\nmerged_pattern = \'합쳤다|merged into\''))
        self.r.write("docs/plan/FRD-AUTH-0001.md", PLAN_DOC + "\n@FRD-AUTH-0001-S4\n시나리오: 옛 잠금 해제\n  (합침) S2 로 합쳤다\n")
        d = "openspec/changes/add-login-lock/proposal.md"
        self.r.write(d, self.r.read(d) + "\n근거: FRD-AUTH-0001-S4\n")
        out = self.r.run("trace", "plan-gaps").stdout
        self.assertIn("합치거나 없앤 Scenario (빈칸 아님) 1", out)
        self.assertIn("FRD-AUTH-0001-S4  옛 잠금 해제  :", out)
        self.assertIn("— (합침) S2 로 합쳤다", out)
        self.assertIn("change·스펙도 테스트도 없음 1\n", out)              # S3 만 — S4 는 빈칸이 아니다
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertIn("합치거나 없앤 기획 Scenario 1개는 TC 표에서 뺐다", out)
        self.assertNotIn("FRD-AUTH-0001-S4", out)


class HumanCheckTest(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"))
        p = "openspec/changes/add-login-lock/loop.md"
        self.r.write(p, self.r.read(p).replace(
            "| Scenario | 확인 방법 | 결과 | 날짜·확인자 |\n|---|---|---|---|",
            "| ID | 확인 방법 | 판정 | 캡처 |\n|---|---|---|---|\n| SCN-AUTH-0002 | 화면 | ○ | shots/0002.png |"))

    def tearDown(self):
        self.r.close()

    def test_human_check_counted_apart_from_tests(self):
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(res.returncode, 1)                     # 사람 확인이 테스트를 대신하지 않는다
        self.assertIn("SCN-AUTH-0002 를 적은 테스트가 없다 · 사람 확인 ○", res.stdout)
        self.assertIn("테스트 없이 사람 확인 1", res.stdout)
        self.r.scenario_row("| SCN-AUTH-0002 | server | 수동 | | |")   # 수동으로 정하면 통과로 센다
        res = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertNotIn("SCN-AUTH-0002 를 적은 테스트가 없다", res.stdout)
        self.assertNotIn("SCN-AUTH-0002 수동", res.stdout)            # ○ = 수동 통과 (TC 문서는 따로 요구)
        self.r.run("tc", "--change", "add-login-lock", "--write")
        self.assertIn("shots/0002.png", self.r.read("openspec/changes/add-login-lock/tc.md"))


@unittest.skipUnless(HAS_OPENSPEC, "openspec CLI 없음")
class G1ScopeTest(unittest.TestCase):
    def test_only_touched_changes_validated(self):
        r = Repo()
        try:
            r.write("openspec/changes/someone-else/proposal.md", "broken\n")   # 남의 change: validate 실패
            r.write("openspec/changes/someone-else/specs/x/spec.md", "## ADDED Requirements\n### Requirement: X\nno\n")
            r.commit()
            r.git("checkout", "-q", "-b", "mine")
            r.change()
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
            out = r.run("check", "--change", "add-login-lock", "--stage", "build", "--base", "feature").stdout
            self.assertNotIn("someone-else", out)
            self.assertNotIn("validate", out.split("결과:")[0])
            r.write(".specloop/profile.toml", PROFILE.replace('base = "main"', 'base = "main"\nvalidate = "all"'))
            out = r.run("check", "--change", "add-login-lock", "--stage", "build", "--base", "feature").stdout
            self.assertIn("G1 openspec validate --all --strict 실패", out)
        finally:
            r.close()


class ResultsPathTest(unittest.TestCase):
    def test_absolute_results_glob_outside_repo(self):
        r = Repo()
        out_dir = tempfile.TemporaryDirectory()
        try:
            r.change()
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
            Path(out_dir.name, "TEST-lock.xml").write_text(
                '<testsuite><testcase name="SCN-AUTH-0001" classname="LockTest"/>'
                '<testcase name="SCN-AUTH-0002" classname="LockTest"/></testsuite>', encoding="utf-8")
            g = Path(out_dir.name).as_posix() + "/*.xml"            # 저장소 밖 절대 경로 (WSL·CI 산출물)
            out = r.run("tc", "--change", "add-login-lock", "--results", g).stdout
            self.assertIn("통과 2", out)
            r.write(".specloop/profile.local.toml", f'[[surfaces]]\nname = "server"\nresults = ["{g}"]\n')
            self.assertIn("통과 2", r.run("tc", "--change", "add-login-lock").stdout)
        finally:
            r.close(); out_dir.cleanup()


class UnreadableResultsTest(unittest.TestCase):
    """결과 파일이 비었거나, XML 로 안 읽히거나, testcase 가 0개면 읽지 않고 건너뛰되 그 파일과 이유를 경고로 보인다.
    판정(결과 없음, 미실행, 종료 코드)은 그 파일이 없을 때와 같다."""

    BAD = {"빈 파일": "", "XML 로 읽히지 않음": "<testsuite><testcase name=", "testcase 0개": "<testsuite tests=\"0\"/>"}

    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')

    def tearDown(self):
        self.r.close()

    def bad(self, body: str) -> str:
        self.r.write("server/build/TEST-lock.xml", body)
        return "server/build/TEST-lock.xml"

    def test_tc_warns_each_unreadable_file_with_reason(self):
        for reason, body in self.BAD.items():
            with self.subTest(reason=reason):
                f = self.bad(body)
                res = self.r.run("tc", "--change", "add-login-lock", "--write")
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn(f"결과 파일 {f}: {reason}", res.stdout)
                self.assertIn("결과를 만든 명령의 출력을 확인", res.stdout)
                self.assertIn("결과 없음\tSCN-AUTH-0001", res.stdout)     # 판정은 그대로

    def test_non_junit_xml_says_narrow_glob(self):
        f = self.bad('<report name="jacoco"><counter type="LINE"/></report>')    # results glob 이 잡은 커버리지 보고서
        res = self.r.run("tc", "--change", "add-login-lock", "--write")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"결과 파일 {f}: JUnit 결과가 아님 (뿌리 요소 <report>)", res.stdout)
        self.assertIn("results glob 을 좁힌다", res.stdout)
        self.assertNotIn("testcase 0개", res.stdout)
        self.assertIn("결과 없음\tSCN-AUTH-0001", res.stdout)                    # 판정은 그대로

    def test_good_file_still_read_next_to_bad_one(self):
        self.r.write(".specloop/results/broken.xml", "")
        self.r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        out = self.r.run("tc", "--change", "add-login-lock").stdout
        self.assertIn("통과 2", out)
        self.assertIn("결과 파일 .specloop/results/broken.xml: 빈 파일", out)

    def test_absolute_results_glob_bad_file_warns(self):
        out_dir = tempfile.TemporaryDirectory()
        try:
            Path(out_dir.name, "TEST-lock.xml").write_text("", encoding="utf-8")
            g = Path(out_dir.name).as_posix() + "/*.xml"
            out = self.r.run("tc", "--change", "add-login-lock", "--results", g).stdout
            self.assertIn(f"결과 파일 {Path(out_dir.name).as_posix()}/TEST-lock.xml: 빈 파일", out)
        finally:
            out_dir.cleanup()

    def test_stage_and_check_warn_without_changing_verdict(self):
        loop = "openspec/changes/add-login-lock/loop.md"
        self.r.write(loop, self.r.read(loop).replace("- 단계: 0-new", "- 단계: 1-start"))
        before_stage = self.r.run("stage", "add-login-lock", "2-build", "--check")
        before_check = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        f = self.bad("")
        stage = self.r.run("stage", "add-login-lock", "2-build", "--check")
        self.assertEqual(stage.returncode, before_stage.returncode)
        self.assertIn(f"주의: 결과 파일 {f}: 빈 파일", stage.stdout)
        self.assertEqual(stage.stdout.replace(f"주의: 결과 파일 {f}: 빈 파일", "").count("\n  - "),
                         before_stage.stdout.count("\n  - "))                # 못 채운 것 수는 그대로
        check = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec")
        self.assertEqual(check.returncode, before_check.returncode)
        self.assertIn(f"주의: G3 결과 파일 {f}: 빈 파일", check.stdout)
        self.assertNotIn(f"위반: G3 결과 파일", check.stdout)


class OutsideRepoGlobTest(unittest.TestCase):
    """표면 tests, behavior glob 은 저장소 안 파일만 본다. 밖(`../` 나 절대 경로)을 가리키면 조용히 0건이 되므로 doctor 가 알린다.
    results 는 절대 경로는 읽지만 `../` 로 시작하는 상대 glob 은 0건이라 같이 알린다(절대 경로는 정상이라 알리지 않는다)."""

    def doctor(self, glob: str, key: str = "tests") -> str:
        fields = {"behavior": "[]", "tests": "[]", "results": "[]", key: f'["{glob}"]'}
        surface = ('\n[[surfaces]]\nname = "other-repo"\nroot = "../app-tests"\n'
                   + "".join(f"{k} = {v}\n" for k, v in fields.items()))
        r = Repo()
        try:
            r.write(".specloop/profile.toml", PROFILE + surface)
            return r.run("doctor").stdout
        finally:
            r.close()

    def test_relative_outside_glob_warned(self):
        out = self.doctor("../app-tests/test/**")
        self.assertIn("표면 other-repo: tests glob '../app-tests/test/**' 는 저장소 밖", out)
        self.assertIn("시험이 다른 저장소에 있을 때", out)          # 가는 길을 가리킨다

    def test_absolute_outside_glob_warned(self):
        self.assertIn("표면 other-repo: tests glob '/srv/app-tests/test/**' 는 저장소 밖",
                      self.doctor("/srv/app-tests/test/**"))

    def test_inside_glob_not_warned(self):
        self.assertNotIn("저장소 밖", self.doctor("app/test/**"))

    def test_relative_results_glob_warned_with_absolute_path_hint(self):
        out = self.doctor("../app-tests/out/*.xml", key="results")
        self.assertIn("표면 other-repo: results glob '../app-tests/out/*.xml' 는 저장소 밖", out)
        self.assertIn("절대 경로", out)

    def test_absolute_results_glob_not_warned(self):
        self.assertNotIn("저장소 밖", self.doctor("/srv/app-tests/out/*.xml", key="results"))


class PlanRefTest(unittest.TestCase):
    def test_plan_read_from_ref_not_checkout(self):
        r = Repo()
        try:
            r.write(".specloop/profile.toml", PROFILE.replace(
                '[plan]\nroot = "docs/plan"',
                '[ids]\nscenario = \'FRD-[A-Z]+-\\d{4}-S\\d+\'\n[plan]\nroot = "plan"\nref = "main"\n'
                'scenario_keywords = ["Scenario", "시나리오"]'))
            plan = r.root / "plan"
            plan.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=plan, check=True)
            (plan / "FRD-AUTH-0001.md").write_text(PLAN_DOC, encoding="utf-8")
            for c in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"],
                      ["checkout", "-q", "-b", "old"]):
                subprocess.run(["git", *c], cwd=plan, check=True)
            (plan / "FRD-AUTH-0001.md").write_text("# 옛 브랜치: Scenario 없음\n", encoding="utf-8")
            p = specloop.Profile(r.root)
            self.assertEqual(len(specloop.plan_scenarios(p)), 3)          # 체크아웃(old)이 아니라 main
            self.assertIn("기획: main", r.run("doctor").stdout)
        finally:
            r.close()


class ArchiveAfterMergeTest(unittest.TestCase):
    """머지 뒤 QA 를 거쳐 아카이브하는 팀: 한 브랜치가 여러 바퀴를 고친다."""

    def test_multi_change_and_after_merge(self):
        r = Repo()
        try:
            r.change("add-login-lock")
            r.change("add-audit-log")
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
            out = r.run("check", "--stage", "build", "--no-openspec").stdout
            self.assertIn("--change a,b,c", out)                         # 둘 다 건드려 하나를 못 고름
            out = r.run("check", "--change", "add-login-lock,add-audit-log", "--stage", "merge",
                        "--no-openspec").stdout
            self.assertIn("· add-login-lock,add-audit-log ·", out)
            self.assertIn("Scenario 4개", out)
            self.assertIn("아카이브되지 않았다", out)                    # 기본 same_pr
            r.write(".specloop/profile.toml", PROFILE.replace('base = "main"', 'base = "main"\narchive = "after_merge"'))
            res = r.run("check", "--change", "add-login-lock,add-audit-log", "--stage", "merge", "--no-openspec")
            self.assertNotIn("아카이브되지 않았다", res.stdout)
            self.assertEqual(res.returncode, 0, res.stdout)
            r.run("stage", "add-login-lock", "5-close", "--force", "--why", "test")
            self.assertIn("닫혔지만 아카이브 안 된 바퀴 1", r.run("status").stdout)
        finally:
            r.close()


class CloseAfterArchiveTest(unittest.TestCase):
    """archive 커밋, push, PR 생성 뒤 close: PR 번호는 PR 을 만든 뒤에야 생긴다."""

    def test_close_needs_pr_written_after_pr_and_one_more_commit(self):
        r = Repo()
        try:
            r.change("add-login-lock")
            r.commit()
            (r.root / "openspec/changes/add-login-lock").rename(
                r.root / "openspec/changes/archive/2026-12-11-add-login-lock")
            r.commit()                                                   # archive 커밋 뒤 push, PR 생성
            res = r.run("stage", "add-login-lock", "5-close")
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("PR 링크·번호가 loop.md", res.stdout)
            self.assertIn("PR 을 만든 뒤", res.stdout)                   # 무엇을 하면 되는지 안내
            self.assertIn("커밋 하나", res.stdout)
            p = "openspec/changes/archive/2026-12-11-add-login-lock/loop.md"
            r.write(p, r.read(p).replace("- 브랜치·PR: ", "- 브랜치·PR: feature !12"))
            res = r.run("stage", "add-login-lock", "5-close")
            self.assertEqual(res.returncode, 0, res.stdout)
            self.assertIn("- 단계: 5-close", r.read(p))                  # archive 된 loop.md 를 고친다
            st = subprocess.run(["git", "status", "--short"], cwd=r.root, capture_output=True, text=True).stdout
            self.assertIn("loop.md", st)                                 # 닫기는 PR 브랜치에 커밋 하나 더
        finally:
            r.close()


SKELETON = ("# auth Specification\n\n## Purpose\nTBD - created by archiving change {cid}. Update Purpose after archive.\n\n"
            "## Requirements\n### Requirement: Account lock\nThe system SHALL lock the account after 5 failed logins.\n")


class ArchivedPurposeTest(unittest.TestCase):
    """새 capability 기준본에 남은 OpenSpec 자리표시(TBD)를 잡는다. 델타에 Purpose 가 없으면 남고, 있으면 1.6.0 은 남기고 1.7.0 부터 옮긴다."""

    def archived(self, r: Repo, cid: str = "add-login-lock") -> str:
        r.change(cid)
        r.commit()
        (r.root / f"openspec/changes/{cid}").rename(r.root / f"openspec/changes/archive/2026-12-11-{cid}")
        r.write("openspec/specs/auth/spec.md", SKELETON.format(cid=cid))
        return "openspec/specs/auth/spec.md"

    def test_align_and_check_flag_placeholder_purpose_until_replaced(self):
        r = Repo()
        try:
            base = self.archived(r)
            res = r.run("stage", "add-login-lock", "4-align", "--check")
            self.assertIn("openspec/specs/auth/spec.md 의 Purpose 가 OpenSpec 자리표시(TBD)", res.stdout)
            self.assertIn("4. align 6번", res.stdout)                    # 무엇을 하면 되는지 안내
            res = r.run("check", "--stage", "build", "--no-openspec")
            self.assertIn("G1 기준본 openspec/specs/auth/spec.md 의 Purpose 가 OpenSpec 자리표시(TBD)", res.stdout)
            r.write(base, r.read(base).replace(
                "TBD - created by archiving change add-login-lock. Update Purpose after archive.",
                "Protect user accounts from password guessing by locking them after repeated failures."))
            self.assertNotIn("자리표시", r.run("stage", "add-login-lock", "4-align", "--check").stdout)
            self.assertNotIn("자리표시", r.run("check", "--stage", "build", "--no-openspec").stdout)
        finally:
            r.close()

    def test_old_placeholder_from_other_change_not_flagged(self):
        r = Repo()
        try:
            r.write("openspec/specs/auth/spec.md", SKELETON.format(cid="old-auth"))   # 옛 바퀴가 남긴 것
            r.commit()
            r.git("checkout", "-q", "main"); r.git("merge", "-q", "feature"); r.git("checkout", "-q", "feature")
            r.change("add-login-lock")
            r.commit()
            (r.root / "openspec/changes/add-login-lock").rename(
                r.root / "openspec/changes/archive/2026-12-11-add-login-lock")
            r.write("openspec/specs/auth/spec.md", r.read("openspec/specs/auth/spec.md") + "\n<!-- 고침 -->\n")
            self.assertNotIn("자리표시", r.run("stage", "add-login-lock", "4-align", "--check").stdout)
            self.assertNotIn("자리표시", r.run("check", "--stage", "build", "--no-openspec").stdout)
        finally:
            r.close()

    def on_main_archived(self, r: Repo, cid: str, date: str) -> None:
        """앞 바퀴가 main 에 남긴 것: archive 폴더와 그 바퀴의 자리표시 기준본."""
        r.git("checkout", "-q", "main")
        r.change(cid)
        (r.root / f"openspec/changes/{cid}").rename(r.root / f"openspec/changes/archive/{date}-{cid}")
        r.write("openspec/specs/auth/spec.md", SKELETON.format(cid=cid))
        r.commit()
        r.git("checkout", "-q", "feature"); r.git("merge", "-q", "main")

    def test_editing_old_archive_folder_does_not_flag_old_placeholder(self):
        r = Repo()
        try:
            self.on_main_archived(r, "old-auth", "2026-01-01")
            p = "openspec/changes/archive/2026-01-01-old-auth/loop.md"
            r.write(p, r.read(p) + "\n오타 고침\n")                       # 이번 PR 은 아무것도 archive 하지 않는다
            r.write("openspec/specs/auth/spec.md", r.read("openspec/specs/auth/spec.md") + "\n<!-- 고침 -->\n")
            r.commit()
            out = r.run("check", "--stage", "merge", "--no-openspec").stdout
            self.assertNotIn("자리표시", out)
            self.assertNotIn("실패: G1", out)
        finally:
            r.close()

    def test_second_archive_of_same_change_id_does_not_flag_old_placeholder(self):
        r = Repo()
        try:
            self.on_main_archived(r, "add-login-lock", "2026-01-01")    # 첫 바퀴가 새 capability 와 TBD 를 남김
            r.change("add-login-lock")                                  # 같은 id 둘째 바퀴: 요구사항만 더함
            r.commit()
            (r.root / "openspec/changes/add-login-lock").rename(
                r.root / "openspec/changes/archive/2026-12-11-add-login-lock")
            r.write("openspec/specs/auth/spec.md", r.read("openspec/specs/auth/spec.md")
                    + "\n### Requirement: Unlock\nThe system SHALL unlock the account after 30 minutes.\n")
            self.assertNotIn("자리표시", r.run("stage", "add-login-lock", "4-align", "--check").stdout)
            self.assertNotIn("자리표시", r.run("check", "--stage", "merge", "--no-openspec").stdout)
        finally:
            r.close()

    def test_stage_without_base_still_flags_and_says_why(self):
        r = Repo()
        try:
            self.on_main_archived(r, "add-login-lock", "2026-01-01")
            r.write(".specloop/profile.toml", PROFILE.replace('base = "main"', 'base = "no-such-base"'))
            res = r.run("stage", "add-login-lock", "4-align", "--check")
            self.assertIn("Purpose 가 OpenSpec 자리표시(TBD)", res.stdout)   # 기준을 못 정하면 놓치지 않고 잡는다
            self.assertIn("기준(no-such-base)을 못 찾아", res.stdout)
        finally:
            r.close()

    def real_archive(self, r: Repo, delta: str) -> str:
        r.change()
        r.write("openspec/changes/add-login-lock/specs/auth/spec.md", delta)
        a = subprocess.run("openspec archive add-login-lock --yes", shell=True,
                           cwd=r.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(a.returncode, 0, a.stdout + a.stderr)
        return r.read("openspec/specs/auth/spec.md")

    @unittest.skipUnless(HAS_OPENSPEC, "openspec CLI 없음")
    def test_real_archive_without_delta_purpose_leaves_placeholder(self):
        r = Repo()
        try:
            spec = self.real_archive(r, DELTA[DELTA.index("## ADDED"):])
            self.assertIn("TBD - created by archiving change add-login-lock", spec)
            res = r.run("stage", "add-login-lock", "4-align", "--check")
            self.assertIn("Purpose 가 OpenSpec 자리표시(TBD)", res.stdout)
        finally:
            r.close()

    @unittest.skipUnless(HAS_OPENSPEC, "openspec CLI 없음")
    def test_real_archive_with_delta_purpose_carries_it_or_is_flagged(self):
        r = Repo()
        try:
            spec = self.real_archive(r, DELTA)                          # DELTA 맨 위에 ## Purpose 가 있다
            res = r.run("stage", "add-login-lock", "4-align", "--check")
            if specloop.placeholder_purpose(spec):                      # 1.6.0: 안 옮긴다
                self.assertIn("Purpose 가 OpenSpec 자리표시(TBD)", res.stdout)
            else:                                                       # 1.7.0 부터: 옮긴다
                self.assertIn("Protect user accounts from password guessing", specloop.section(spec, "Purpose"))
                self.assertNotIn("자리표시", res.stdout)
        finally:
            r.close()


class LegacyChangesTest(unittest.TestCase):
    """스펙이 진행 중 change 안에 사는 저장소: 옛 change 를 고쳐도 G1 아카이브 누락에 안 걸린다."""

    def test_legacy_change_edit_not_flagged(self):
        r = Repo()
        try:
            d = "openspec/changes/old-station"
            r.write(f"{d}/proposal.md", PROPOSAL)
            r.write(f"{d}/tasks.md", TASKS)
            r.write(f"{d}/specs/rec/spec.md", "## ADDED Requirements\n### Requirement: Rec\nold\n")
            r.commit()
            r.git("checkout", "-q", "-b", "mine")
            r.change()
            r.write(f"{d}/specs/rec/spec.md", "## ADDED Requirements\n### Requirement: Rec\nnew\n")   # 제자리 수정
            r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
            args = ("check", "--change", "add-login-lock", "--stage", "build", "--base", "main", "--no-openspec")
            self.assertIn("'old-station' 가 아카이브되지 않았다", r.run(*args).stdout)
            r.write(".specloop/profile.toml", PROFILE.replace('base = "main"', 'base = "main"\nlegacy_changes = ["old-*"]'))
            out = r.run(*args).stdout
            self.assertNotIn("old-station", out)
            self.assertIn("'add-login-lock' 가 아카이브되지 않았다", out)   # 이번 바퀴는 그대로 닫아야 한다
        finally:
            r.close()


# SHALL, MUST 가 없는 요구 문장: 모든 OpenSpec 버전에서 --strict 를 실패시킨다 (1.7.0 까지 ERROR, 1.8.0 부터 WARNING).
# 긴 문장 경고는 1.12.0 까지 change 검사에 없어 쓰지 않는다
NO_SHALL = "The system keeps the record."


@unittest.skipUnless(HAS_OPENSPEC, "openspec CLI 없음")
class G1RatchetTest(unittest.TestCase):
    """기준에도 있던 validate 문제는 이번 PR 탓이 아니다 — 새로 생긴 문제만 실패."""

    def test_old_warnings_pass_new_ones_fail(self):
        r = Repo()
        try:
            d = "openspec/changes/old-one"
            r.write(f"{d}/proposal.md", PROPOSAL)
            r.write(f"{d}/tasks.md", TASKS)
            r.write(f"{d}/specs/rec/spec.md", "## Purpose\nKeep records of account events for later audit by staff.\n\n"
                    "## ADDED Requirements\n### Requirement: Record\n" + NO_SHALL + "\n\n"
                    "#### Scenario: SCN-REC-0001 kept\n- **WHEN** x\n- **THEN** y\n")
            r.git("checkout", "-q", "main"); r.commit(); r.git("checkout", "-q", "-b", "qa-fix")
            r.write(f"{d}/design.md", "## Decision\nsmall fix\n")              # 설계 한 줄만 고친 QA 수정
            res = r.run("check", "--base", "main", "--change", "old-one", "--stage", "build")
            self.assertNotIn("G1 openspec validate", res.stdout.split("결과:")[0].replace("주의: G1 openspec", ""))
            self.assertIn("기준(main)에도 있던 문제 1개뿐이라 통과 (래칫)", res.stdout)

            t = r.read(f"{d}/specs/rec/spec.md")
            r.write(f"{d}/specs/rec/spec.md", t + "\n### Requirement: Second\n" + NO_SHALL + "\n\n"
                    "#### Scenario: SCN-REC-0002 two\n- **WHEN** x\n- **THEN** y\n")
            res = r.run("check", "--base", "main", "--change", "old-one", "--stage", "build")
            self.assertIn("새 문제 1개 (기준에도 있던 문제 1개는 제외)", res.stdout)

            r.write(".specloop/profile.toml", PROFILE.replace('base = "main"', 'base = "main"\nvalidate_ratchet = false'))
            res = r.run("check", "--base", "main", "--change", "old-one", "--stage", "build")
            self.assertIn("--strict 실패", res.stdout)
            self.assertIn("바퀴가 아닌 진행 중 change 1개", r.run("status").stdout)
        finally:
            r.close()


class RealUseTest(unittest.TestCase):
    """실사용에서 걸린 것: --results 더하기, 테스트로 바퀴 추정, ID 없는 표면."""

    def setUp(self):
        self.r = Repo()
        self.r.change()
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001") b("SCN-AUTH-0002")\n')
        self.r.junit(("SCN-AUTH-0001", "pass"))                       # 프로필 results 에 0001
        self.r.write("e2e/out/e2e.xml", '<testsuite><testcase name="SCN-AUTH-0002" classname="E2E"/></testsuite>')

    def tearDown(self):
        self.r.close()

    def test_results_option_adds_to_profile(self):
        out = self.r.run("tc", "--change", "add-login-lock", "--results", "e2e/out/*.xml").stdout
        self.assertIn("통과 2", out)                                     # 프로필 것 + 더한 것
        out = self.r.run("tc", "--change", "add-login-lock", "--results", "e2e/out/*.xml", "--only-results").stdout
        self.assertIn("통과 1", out)

    def test_changes_guessed_from_test_ids(self):
        self.r.commit()
        self.r.git("checkout", "-q", "-b", "qa-fix")
        self.r.change("add-audit-log")
        d = "openspec/changes/add-audit-log/specs/auth/spec.md"
        self.r.write(d, self.r.read(d).replace("SCN-AUTH-0001", "SCN-AUTH-0101").replace("SCN-AUTH-0002", "SCN-AUTH-0102"))
        self.r.write("server/src/test/AuditTest.java", 'x("SCN-AUTH-0101")\ny("SCN-AUTH-0102")\n')
        self.r.commit()
        self.r.git("checkout", "-q", "-b", "qa-fix2")
        self.r.write("server/src/test/AuditTest.java", 'x("SCN-AUTH-0101")\ny("SCN-AUTH-0102") // fixed\n')
        out = self.r.run("check", "--base", "qa-fix", "--stage", "build", "--no-openspec").stdout
        self.assertIn("바뀐 테스트 줄의 Scenario ID 로 추정한 change 1개", out)
        self.assertIn("    --change add-audit-log\n", out)               # 바꾼 줄(0102)만 — 0001 쪽은 안 끌려온다
        self.r.write("server/src/test/AuditTest.java", 'x("SCN-AUTH-0101") z("SCN-AUTH-0001")\ny("SCN-AUTH-0102")\n')
        out = self.r.run("check", "--base", "qa-fix", "--stage", "build", "--no-openspec", "--guess", "file").stdout
        self.assertIn("바뀐 테스트 파일의 Scenario ID 로 추정한 change 2개", out)

    def test_surface_without_any_id(self):
        self.r.write(".specloop/profile.toml", PROFILE + '[[surfaces]]\nname = "mobile"\nroot = "mobile"\n'
                     'tests = ["mobile/test/**"]\n')
        self.r.write("mobile/test/a_test.dart", "test('잠금', () {});\n")
        out = self.r.run("doctor").stdout
        self.assertIn("표면 mobile: Scenario ID 를 적은 테스트가 0", out)
        self.assertIn("표면 server: 테스트 파일 1 · Scenario ID 를 적은 파일 1", out)

    def test_check_failure_blamed_on_dead_surface(self):
        self.r.write(".specloop/profile.toml", PROFILE + '[[surfaces]]\nname = "mobile"\nroot = "mobile"\n'
                     'tests = ["mobile/test/**"]\n')
        self.r.write("mobile/test/a_test.dart", "test('잠금', () {});\n")
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        self.r.scenario_row("| SCN-AUTH-0002 | mobile | 자동 | 아니오 | |")
        out = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec").stdout
        self.assertIn("결과: 실패 — 실패 1개 모두 ID 0 표면(mobile) 것", out)
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-9999")\n')   # 우리 표면에도 빈칸 → 일부만
        (self.r.root / "server/build/TEST-lock.xml").unlink()
        out = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec").stdout
        self.assertIn("결과: 실패 — 실패 2개 중 1개는 ID 0 표면(mobile) 것", out)

    def test_dead_surface_from_scenario_hint(self):
        """loop.md 표면 칸이 없는 일반 change: 프로필 scenario_hint 로 표면 추정."""
        self.r.write(".specloop/profile.toml", PROFILE + '[[surfaces]]\nname = "mobile"\nroot = "mobile"\n'
                     'tests = ["mobile/test/**"]\nscenario_hint = ["AUTH-000[2-9]"]\n')
        self.r.write("mobile/test/a_test.dart", "test('잠금', () {});\n")
        self.r.write("server/src/test/LockTest.java", 'a("SCN-AUTH-0001")\n')
        out = self.r.run("check", "--change", "add-login-lock", "--stage", "build", "--no-openspec").stdout
        self.assertIn("결과: 실패 — 실패 1개 모두 ID 0 표면(mobile) 것 (그중 1개는 표면을 scenario_hint 로 추정)", out)
        self.assertNotIn("scenario_hint", self.r.run("doctor").stdout)       # 아는 키 — 경고 없음


class AuditTest(unittest.TestCase):
    """표본 감사: 연결 + 통과 ≠ 검증. 판정은 사람이, 집계는 tc·check 가."""

    def test_audit_sample_and_summary(self):
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java",
                    '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n'
                    '@Test\nvoid unlock() { // SCN-AUTH-0002\n  verify(clock).tick();\n}\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "5", "--seed", "1").stdout
            self.assertIn("새 표본 2 (연결 쌍 2 · 이미 표에 0)", out)
            doc = r.read(".specloop/tc-audit.md")
            self.assertIn("| SCN-AUTH-0001 | `server/src/test/LockTest.java:2` |  |  |", doc)
            self.assertIn("- `4: assertThat(locked()).isTrue();`", doc)
            self.assertNotIn("verify(clock)", doc.split("### SCN-AUTH-0002")[0])     # 다음 테스트의 단정은 안 섞인다
            r.write(".specloop/tc-audit.md", doc
                    .replace("| SCN-AUTH-0001 | `server/src/test/LockTest.java:2` |  |  |",
                             "| SCN-AUTH-0001 | `server/src/test/LockTest.java:2` | 맞음 |  |")
                    .replace("| SCN-AUTH-0002 | `server/src/test/LockTest.java:7` |  |  |",
                             "| SCN-AUTH-0002 | `server/src/test/LockTest.java:7` | 약함 | mock 호출만 |"))
            out = r.run("tc", "--change", "add-login-lock").stdout
            self.assertIn("표본 감사 2 · 판정 2 (맞음 1 · 약함 1 · 틀린 연결 0 · 무의미 0) — 맞음이 아닌 비율 50%", out)
            out = r.run("tc", "--change", "add-login-lock", "--audit").stdout          # 다시 뽑아도 판정은 남는다
            self.assertIn("새 표본 0 (연결 쌍 2 · 이미 표에 2)", out)
            self.assertIn("| 약함 | mock 호출만 |", r.read(".specloop/tc-audit.md"))
        finally:
            r.close()

    AUDIT_FILE = ".specloop/tc-audit.md"
    LOCK_ROW = "| SCN-AUTH-0001 | `server/src/test/LockTest.java:2` |"
    SPEC_ROW = "| SCN-AUTH-0001 | `server/src/test/web/lock.spec.js:1` |"

    def _two_links_repo(self) -> "Repo":
        """LockTest 가 진짜 단정으로 잇고, web/lock.spec.js 는 머리 주석에 ID 를 적어 이어진 두 번째 시험. 연결 쌍 2."""
        r = Repo()
        r.change()
        r.write("server/src/test/LockTest.java",
                '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n')
        r.write("server/src/test/web/lock.spec.js",
                "// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\ntest('잠금 화면', async () => {\n  await expect(a).toBe(1);\n});\n")
        r.junit(("SCN-AUTH-0001", "pass"))
        return r

    def _judge(self, r: "Repo", **verdicts: str) -> None:
        """LOCK, SPEC 키로 판정 칸을 채운다."""
        doc = r.read(self.AUDIT_FILE)
        for key, verdict in verdicts.items():
            row = {"LOCK": self.LOCK_ROW, "SPEC": self.SPEC_ROW}[key]
            assert f"{row}  |" in doc, doc
            doc = doc.replace(f"{row}  |", f"{row} {verdict} |", 1)
        r.write(self.AUDIT_FILE, doc)

    def _drop_spec_id(self, r: "Repo") -> None:
        """시험 머리 주석에서 Scenario ID 를 지운다(제보 28)."""
        r.write("server/src/test/web/lock.spec.js",
                "// 서버가 잠금을 맡는다(LockTest)\ntest('잠금 화면', async () => {\n  await expect(a).toBe(1);\n});\n")

    def test_audit_drops_unjudged_rows_whose_link_is_gone(self):
        """ID 를 지워 그 줄 번호에 ID 가 없는 줄은 판정 전이면 표에서 빠진다(빈 항목이 「판정 안 한 것」에 남지 않는다)."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1")
            self._judge(r, LOCK="맞음")
            self._drop_spec_id(r)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            table = r.read(self.AUDIT_FILE).split("## 내용")[0]
            self.assertIn(self.LOCK_ROW + " 맞음 |", table)
            self.assertNotIn("lock.spec.js:1", table)
            self.assertNotIn("lock.spec.js:1", r.read(self.AUDIT_FILE))          # 내용 절에도 빈 항목이 없다
            self.assertIn("그 줄 번호에 ID 가 없어 표에서 뺀 줄 1", out)
            self.assertIn("표본 감사 1 · 판정 1 (맞음 1", out)
            self.assertNotIn("판정 안 한 것", out)
        finally:
            r.close()

    def test_audit_keeps_judged_rows_whose_link_is_gone(self):
        """판정한 줄은 그 줄 번호에 ID 가 없어도 지우지 않는다. 집계에도 그대로 세고, 내용 절에 그 말을 적는다."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1")
            self._judge(r, LOCK="맞음", SPEC="틀린 연결")
            self._drop_spec_id(r)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            doc = r.read(self.AUDIT_FILE)
            self.assertIn(self.SPEC_ROW + " 틀린 연결 |", doc.split("## 내용")[0])
            self.assertIn("### SCN-AUTH-0001 — `server/src/test/web/lock.spec.js:1` (그 줄 번호에 ID 가 없다)", doc)
            self.assertIn("표본 감사 2 · 판정 2 (맞음 1 · 약함 0 · 틀린 연결 1", out)
            self.assertNotIn("표에서 뺀 줄", out)
        finally:
            r.close()

    def test_audit_note_sets_aside_unjudged_rows_whose_link_is_gone(self):
        """`--audit` 을 다시 부르기 전에도 tc, check 의 집계가 연결 없는 판정 전 줄을 「판정 안 한 것」에 세지 않는다."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1")
            self._judge(r, LOCK="약함")
            self._drop_spec_id(r)
            before = r.read(self.AUDIT_FILE)
            for cmd in (("tc", "--change", "add-login-lock"), ("check", "--change", "add-login-lock")):
                out = r.run(*cmd).stdout
                self.assertIn("표본 감사 1 · 판정 1 (맞음 0 · 약함 1", out)
                self.assertIn("줄 번호에 ID 없음 1 (판정 전, ID 를 지웠거나 줄이 밀렸거나 파일을 옮기거나 지웠다", out)
                self.assertNotIn("판정 안 한 것", out)
            self.assertEqual(before, r.read(self.AUDIT_FILE))                       # 집계만 읽고 파일은 안 건드린다
        finally:
            r.close()

    def test_audit_keeps_rows_of_other_changes_whose_link_is_alive(self):
        """표는 저장소에 하나라 다른 change 의 표본이 들어 있다. 그 change 를 안 부른 호출이 그 줄을 「줄 번호에 ID 없음」으로 빼면 안 된다."""
        r = self._two_links_repo()
        try:
            d = "openspec/changes/other-change"
            r.write(f"{d}/proposal.md", PROPOSAL)
            r.write(f"{d}/tasks.md", TASKS)
            r.write(f"{d}/specs/auth/spec.md", DELTA.replace("SCN-AUTH-0001", "SCN-OTH-0001").replace("SCN-AUTH-0002", "SCN-OTH-0002"))
            res = r.run("new", "other-change", "--title", "다른 것", "--ref", "PROJ-2")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            r.write("server/src/test/OtherTest.java",
                    '@Test\nvoid other() { // SCN-OTH-0001\n  assertThat(x()).isTrue();\n}\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-OTH-0001", "pass"))
            r.run("tc", "--change", "other-change", "--audit", "9", "--seed", "1")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn("| SCN-OTH-0001 | `server/src/test/OtherTest.java:2` |", r.read(self.AUDIT_FILE).split("## 내용")[0])
            self.assertNotIn("그 줄 번호에 ID 가 없어", out)
            self.assertNotIn("줄 번호에 ID 없음", out)
        finally:
            r.close()

    # ---- 줄이 밀린 표 줄은 후보가 하나면 새 자리로 옮긴다 (제보 31)

    SHIFT_F = "server/src/test/web/shift.spec.js"
    SHIFT_BODY = ("test('잠금 SCN-AUTH-0001', () => {\n  expect(locked()).toBe(true);\n});\n"
                  "test('해제 SCN-AUTH-0002', () => {\n  expect(unlocked()).toBe(true);\n});\n")

    def _shift_repo(self, body: str | None = None, n: str = "9") -> "Repo":
        """shift.spec.js 의 시험 둘(SCN-AUTH-0001 :1, SCN-AUTH-0002 :4)로 표본 감사 표를 만든 저장소."""
        r = Repo()
        r.change()
        r.write(self.SHIFT_F, body or self.SHIFT_BODY)
        r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"))
        r.run("tc", "--change", "add-login-lock", "--audit", n, "--seed", "1")
        return r

    def _set_row(self, r: "Repo", sid: str, loc: str, verdict: str = "", memo: str = "") -> None:
        """표에서 아직 빈 줄 하나의 판정, 메모 칸을 채운다."""
        doc = r.read(self.AUDIT_FILE)
        row = f"| {sid} | `{loc}` |  |  |"
        assert row in doc, doc
        r.write(self.AUDIT_FILE, doc.replace(row, f"| {sid} | `{loc}` | {verdict} | {memo} |", 1))

    def _table_rows(self, r: "Repo") -> list[str]:
        return [l for l in r.read(self.AUDIT_FILE).split("## 내용")[0].splitlines() if l.startswith("| SCN-")]

    def _push_down(self, r: "Repo", lines: int = 1) -> None:
        """시험 파일 윗줄에 상수를 더한다(ID 는 그대로, 줄 번호만 밀린다)."""
        r.write(self.SHIFT_F, "const LIMIT = 5;\n" * lines + r.read(self.SHIFT_F))

    def test_audit_moves_judged_rows_to_the_new_line_when_the_file_shifted(self):
        """제보 31: 시험 파일 윗줄에 상수를 더해 판정한 표 줄의 줄 번호가 밀렸다. 같은 파일에 같은 시험이 하나뿐이면 표 줄의 파일:줄 을
        새 자리로 옮기고 판정과 메모는 그대로 둔다. 옮긴 줄을 알리고, 시험 내용이 바뀌었으면 다시 판정하라고 한다."""
        r = self._shift_repo()
        try:
            self._set_row(r, "SCN-AUTH-0001", f"{self.SHIFT_F}:1", "맞음", "내가 읽음")
            self._set_row(r, "SCN-AUTH-0002", f"{self.SHIFT_F}:4", "약함")
            self._push_down(r)
            note = r.run("tc", "--change", "add-login-lock").stdout
            self.assertIn("옮길 수 있음 2", note)                                     # 집계도 옮기기 전에 알린다
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [
                f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` | 맞음 | 내가 읽음 |", f"| SCN-AUTH-0002 | `{self.SHIFT_F}:5` | 약함 |  |"])
            self.assertIn("줄이 밀린 표 줄 2 의 파일:줄 을 지금 자리로 옮겼다", out)
            self.assertIn(f"  SCN-AUTH-0001 `{self.SHIFT_F}:1` → `{self.SHIFT_F}:2`", out)
            self.assertIn("2: test('잠금 SCN-AUTH-0001'", out)                        # 새 ID 줄 원문을 보여 준다
            self.assertIn("시험 내용이 바뀌었으면 그 줄은 다시 판정한다", out)
            self.assertNotIn("표에서 뺀", out)
            self.assertNotIn("그 줄 번호에 ID 가 없는 줄", out)
            self.assertIn("표본 감사 2 · 판정 2 (맞음 1 · 약함 1", out)
            self.assertNotIn("줄 번호에 ID 없음", out)
            doc = r.read(self.AUDIT_FILE)
            self.assertNotIn("그 줄 번호에 ID 가 없다", doc)                          # 내용 절도 새 자리로 읽는다
            self.assertIn("- `3: expect(locked()).toBe(true);`", doc)
            # 옮긴 뒤 새 표본을 더해도 같은 시험을 또 뽑지 않는다
            out = r.run("tc", "--change", "add-login-lock", "--audit", "12", "--seed", "3").stdout
            self.assertIn("새 표본 0 (연결 쌍 2 · 이미 표에 2)", out)
            self.assertEqual(len(self._table_rows(r)), 2)
            self.assertNotIn("지금 자리로 옮겼다", out)                                # 이미 옮겼으니 다시 알리지 않는다
        finally:
            r.close()

    def test_audit_moves_unjudged_rows_too_instead_of_dropping_them(self):
        """판정 전 줄도 같은 규칙이다: 지우고 다시 뽑게 하지 않고 새 자리로 옮긴다."""
        r = self._shift_repo()
        try:
            self._set_row(r, "SCN-AUTH-0001", f"{self.SHIFT_F}:1", "맞음")            # 0002 줄은 판정 전
            self._push_down(r, 3)
            note = r.run("tc", "--change", "add-login-lock").stdout
            self.assertIn("표본 감사 2 · 판정 1", note)
            self.assertIn("판정 안 한 것 1", note)                                    # 옮길 수 있는 줄은 지워질 줄이 아니라 판정 전 줄로 센다
            self.assertIn("옮길 수 있음 2", note)
            self.assertNotIn("줄 번호에 ID 없음", note)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [
                f"| SCN-AUTH-0001 | `{self.SHIFT_F}:4` | 맞음 |  |", f"| SCN-AUTH-0002 | `{self.SHIFT_F}:7` |  |  |"])
            self.assertIn("줄이 밀린 표 줄 2 의 파일:줄 을 지금 자리로 옮겼다", out)
            self.assertNotIn("표에서 뺀 줄", out)
            self.assertIn("표본 감사 2 · 판정 1", out)
            self.assertIn("판정 안 한 것 1", out)
        finally:
            r.close()

    def test_audit_does_not_move_when_the_file_has_two_tests_for_the_scenario(self):
        """후보가 둘 이상이면(같은 파일에 같은 Scenario 의 시험이 둘) 어느 시험인지 모르니 옮기지 않는다. 지금처럼 후보 자리를 숫자순으로 보인다."""
        two = ("test('잠금 SCN-AUTH-0001 5회', () => {\n  expect(lock(5)).toBe(true);\n});\n"
               "test('잠금 SCN-AUTH-0001 4회', () => {\n  expect(lock(4)).toBe(false);\n});\n")
        r = self._shift_repo(two, "0")
        try:
            r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |\n\n## 내용\n\n")
            self._push_down(r)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |"])
            self.assertNotIn("지금 자리로 옮겼다", out)
            self.assertIn("그 줄 번호에 ID 가 없는 줄 1 은 판정했거나 메모를 적은 것이라 표에 남겼다", out)
            self.assertIn(f"  SCN-AUTH-0001 `{self.SHIFT_F}:1` → 같은 파일의 지금 연결 `{self.SHIFT_F}:2`, `{self.SHIFT_F}:5`", out)
            self.assertIn("후보가 둘 이상이라 안 옮겼다", out)
        finally:
            r.close()

    def test_audit_does_not_move_when_several_table_rows_are_shifted_for_one_candidate(self):
        """같은 파일 같은 Scenario 로 밀린 표 줄이 둘인데 지금 시험이 하나면 어느 줄이 그 시험인지 모른다(한 시험이 없어졌거나 새로 썼다). 안 옮긴다."""
        r = self._shift_repo(n="0")
        try:
            r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |\n| SCN-AUTH-0001 | `{self.SHIFT_F}:20` | 틀린 연결 |  |\n\n## 내용\n\n")
            self._push_down(r)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [
                f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |", f"| SCN-AUTH-0001 | `{self.SHIFT_F}:20` | 틀린 연결 |  |"])
            self.assertNotIn("지금 자리로 옮겼다", out)
            self.assertIn("밀린 표 줄이 여럿이라 안 옮겼다", out)
        finally:
            r.close()

    def test_audit_does_not_move_onto_a_place_a_judged_row_already_holds(self):
        """새 자리가 이미 판정한 줄로 표에 있으면 옮기지 않고 알린다(같은 키 두 줄이 생기지 않는다). 판정은 둘 다 남는다."""
        r = self._shift_repo()
        try:
            self._set_row(r, "SCN-AUTH-0001", f"{self.SHIFT_F}:1", "맞음")
            self._push_down(r)
            doc = r.read(self.AUDIT_FILE)
            r.write(self.AUDIT_FILE, doc.replace("\n## 내용", f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` | 약함 |  |\n\n## 내용", 1))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            rows = self._table_rows(r)
            self.assertIn(f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |", rows)
            self.assertIn(f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` | 약함 |  |", rows)
            self.assertEqual(len([x for x in rows if "SCN-AUTH-0001" in x]), 2)
            self.assertNotIn(f"SCN-AUTH-0001 `{self.SHIFT_F}:1` → `{self.SHIFT_F}:2`", out)      # 0001 은 안 옮긴다(0002 의 판정 전 줄은 정상으로 옮겨진다)
            self.assertIn("새 자리가 이미 표에 있어 안 옮겼다", out)
        finally:
            r.close()

    def test_audit_does_not_move_a_judged_row_onto_a_place_a_blank_row_holds(self):
        """리뷰 7회차 1-1: 새 자리를 다른 표 줄이 잡고 있으면 옮길 줄이 판정했든 안 했든 안 옮긴다(빈 줄이 잡았어도). 옛 판이 같은 시험을
        빈 줄로 따로 올린 표는 지금 옮기기가 새 표본보다 먼저 돌아 새로 안 생기니, 사람이 `파일:줄` 을 고치면 audit_dedupe 가 판정한 줄을 남긴다."""
        r = self._shift_repo(n="0")
        try:
            head = "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
            r.write(self.AUDIT_FILE, head + f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |\n| SCN-AUTH-0001 | `{self.SHIFT_F}:2` |  |  |\n\n## 내용\n\n")
            self._push_down(r)
            note = r.run("tc", "--change", "add-login-lock").stdout
            self.assertNotIn("옮길 수 있음", note)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |", f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` |  |  |"])
            self.assertNotIn("지금 자리로 옮겼다", out)
            self.assertIn("그 줄 번호에 ID 가 없는 줄 1 은 판정했거나 메모를 적은 것이라 표에 남겼다", out)
            self.assertIn(f"  SCN-AUTH-0001 `{self.SHIFT_F}:1` → 같은 파일의 지금 연결 `{self.SHIFT_F}:2` (새 자리가 이미 표에 있어 안 옮겼다)", out)
            # 사람이 안내대로 `파일:줄` 을 고치면 같은 키 두 줄이 되고, 판정한 줄이 남는다
            r.write(self.AUDIT_FILE, head + f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` | 맞음 | 읽음 |\n| SCN-AUTH-0001 | `{self.SHIFT_F}:2` |  |  |\n\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:2` | 맞음 | 읽음 |"])
            self.assertIn("같은 표본이 표에 두 줄 이상 올라 있어", out)
            self.assertIn("표본 감사 1 · 판정 1", out)
        finally:
            r.close()

    TWO_SAME_ID = ("test('잠금 SCN-AUTH-0001 5회', () => {\n  expect(lock(5)).toBe(true);\n});\n"
                   "test('잠금 SCN-AUTH-0001 4회', () => {\n  expect(lock(4)).toBe(false);\n});\n")

    def test_audit_does_not_move_the_judgement_to_another_test_with_the_same_id(self):
        """리뷰 7회차 1-1: 같은 파일에 같은 ID 시험 둘(A 판정함, B 빈 줄)이 표에 올라 있는데 A 의 ID 만 지우면 A 의 판정이 B 로 옮겨지고
        B 의 빈 줄이 사라져, 한 번도 판정 안 한 B 가 「맞음」이 되고 새 표본으로도 안 뽑혔다. 안 옮기고 B 는 빈 줄 그대로 판정을 기다린다."""
        r = self._shift_repo(self.TWO_SAME_ID, "0")
        try:
            r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |\n| SCN-AUTH-0001 | `{self.SHIFT_F}:4` |  |  |\n\n## 내용\n\n")
            r.write(self.SHIFT_F, self.TWO_SAME_ID.replace("잠금 SCN-AUTH-0001 5회", "잠금 5회"))       # A 의 ID 만 지운다(시험은 남는다)
            note = r.run("tc", "--change", "add-login-lock").stdout
            self.assertNotIn("옮길 수 있음", note)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |", f"| SCN-AUTH-0001 | `{self.SHIFT_F}:4` |  |  |"])
            self.assertNotIn("지금 자리로 옮겼다", out)
            self.assertIn(f"  SCN-AUTH-0001 `{self.SHIFT_F}:1` → 같은 파일의 지금 연결 `{self.SHIFT_F}:4` (새 자리가 이미 표에 있어 안 옮겼다)", out)
            self.assertIn("표본 감사 2 · 판정 1 (맞음 1", out)
            self.assertIn("판정 안 한 것 1", out)                                    # B 는 판정을 기다린다
            # 새 표본으로 뽑을 때도 B 는 이미 표에 있다
            out = r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1").stdout
            self.assertIn("새 표본 0", out)
        finally:
            r.close()

    def test_audit_still_moves_when_a_new_test_was_added_above(self):
        """제보 31 보호: 새 시험을 파일 위에 더해 판정한 시험의 줄이 밀리면(옛 줄 번호에는 ID 없는 다른 시험 시작 줄이 온다) 옮긴다.
        리뷰 7회차 1-2 의 「옛 자리에 시험 시작 줄이 있으면 안 옮김」은 이 흐름과 구분이 안 되어 넣지 않았다."""
        r = self._shift_repo()
        try:
            self._set_row(r, "SCN-AUTH-0001", f"{self.SHIFT_F}:1", "맞음", "내가 읽음")
            r.write(self.SHIFT_F, "test('새 시험', () => {\n  expect(extra()).toBe(1);\n});\n" + r.read(self.SHIFT_F))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn(f"| SCN-AUTH-0001 | `{self.SHIFT_F}:4` | 맞음 | 내가 읽음 |", self._table_rows(r))
            self.assertIn("줄이 밀린 표 줄 2 의 파일:줄 을 지금 자리로 옮겼다", out)
        finally:
            r.close()

    def test_audit_keeps_judged_rows_when_a_hand_edited_table_has_the_same_key_twice(self):
        """리뷰 6회차 1-1: 사람이 안내대로 표 줄의 파일:줄 을 고쳐 같은 키 두 줄이 생기면 나중 줄이 앞 줄을 덮어 판정이 사라졌다.
        판정한 줄을 버리지 않는다: 빈 줄만 빼고, 둘 다 판정했으면 둘 다 남기고 알린다."""
        r = self._shift_repo(n="0")
        try:
            head = "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
            r.write(self.AUDIT_FILE, head + f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` |  |  |\n\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 | 읽음 |"])
            self.assertIn("같은 표본이 표에 두 줄 이상 올라 있어 판정이나 메모가 있는 줄만 남겼다 1", out)
            # 빈 줄이 앞이고 판정한 줄이 뒤여도(덮어쓰던 순서) 판정이 남는다
            r.write(self.AUDIT_FILE, head + f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` |  |  |\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 약함 |  |\n\n## 내용\n\n")
            r.run("tc", "--change", "add-login-lock", "--audit", "0")
            self.assertEqual(self._table_rows(r), [f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 약함 |  |"])
            # 둘 다 판정했고 서로 다르면 둘 다 남기고 한 줄을 지우라고 알린다
            r.write(self.AUDIT_FILE, head + f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 맞음 |  |\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:1` | 약함 |  |\n\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertEqual(len(self._table_rows(r)), 2)
            self.assertIn("판정이 서로 다른 두 줄이 모두 남았다", out)
            self.assertIn("표본 감사 2 · 판정 2", out)
        finally:
            r.close()

    def test_audit_move_is_limited_to_the_changes_called(self):
        """다른 change 의 표본 줄은 이번에 부른 change 의 연결만 보고 옮기므로 안 옮긴다(그 change 를 부르면 옮긴다)."""
        r = self._shift_repo()
        try:
            d = "openspec/changes/other-change"
            r.write(f"{d}/proposal.md", PROPOSAL)
            r.write(f"{d}/tasks.md", TASKS)
            r.write(f"{d}/specs/auth/spec.md", DELTA.replace("SCN-AUTH-0001", "SCN-OTH-0001").replace("SCN-AUTH-0002", "SCN-OTH-0002"))
            self.assertEqual(r.run("new", "other-change", "--title", "다른 것", "--ref", "PROJ-2").returncode, 0)
            r.write("server/src/test/OtherTest.java", '@Test\nvoid other() { // SCN-OTH-0001\n  assertThat(x()).isTrue();\n}\n')
            r.junit(("SCN-AUTH-0001", "pass"), ("SCN-AUTH-0002", "pass"), ("SCN-OTH-0001", "pass"))
            r.run("tc", "--change", "other-change", "--audit", "9", "--seed", "1")
            self._set_row(r, "SCN-OTH-0001", "server/src/test/OtherTest.java:2", "맞음")
            r.write("server/src/test/OtherTest.java", "// 윗줄\n" + r.read("server/src/test/OtherTest.java"))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn("| SCN-OTH-0001 | `server/src/test/OtherTest.java:2` | 맞음 |", r.read(self.AUDIT_FILE))
            self.assertNotIn("지금 자리로 옮겼다", out)
            out = r.run("tc", "--change", "other-change", "--audit", "0").stdout
            self.assertIn("| SCN-OTH-0001 | `server/src/test/OtherTest.java:3` | 맞음 |", r.read(self.AUDIT_FILE))
            self.assertIn("줄이 밀린 표 줄 1 의 파일:줄 을 지금 자리로 옮겼다", out)
        finally:
            r.close()

    def test_audit_lists_candidates_in_line_order_up_to_three_with_the_rest_counted(self):
        """리뷰 6회차 1-2: 「같은 파일의 지금 연결」을 줄 번호 숫자순으로(`:4` 가 `:40` 앞), 3곳까지 보이고 나머지는 「외 n」."""
        many = "".join(f"test('잠금 SCN-AUTH-0001 {i}', () => {{\n  expect(lock({i})).toBe(true);\n}});\n" for i in range(14))
        r = self._shift_repo(many, "0")
        try:
            r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n"
                    f"| SCN-AUTH-0001 | `{self.SHIFT_F}:200` | 맞음 |  |\n\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn(f"  SCN-AUTH-0001 `{self.SHIFT_F}:200` → 같은 파일의 지금 연결 "
                          f"`{self.SHIFT_F}:1`, `{self.SHIFT_F}:4`, `{self.SHIFT_F}:7` 외 11", out)
        finally:
            r.close()

    def test_audit_caps_the_list_of_kept_shifted_rows_like_the_dropped_list(self):
        """리뷰 6회차 1-3: 판정한 채 남은 줄이 10줄을 넘으면 앞 10줄만 보이고 「… 외 n」(표에서 뺀 줄 쪽과 같다)."""
        r = self._shift_repo(n="0")
        try:
            rows = "".join(f"| SCN-AUTH-0001 | `{self.SHIFT_F}:{100 + i}` | 맞음 |  |\n" for i in range(12))
            r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n" + rows + "\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn("그 줄 번호에 ID 가 없는 줄 12 은 판정했거나 메모를 적은 것이라 표에 남겼다", out)
            self.assertEqual(len([l for l in out.splitlines() if l.startswith("  SCN-AUTH-0001 `")]), 10)
            self.assertIn("  … 외 2", out)
        finally:
            r.close()

    def test_audit_gone_wording_covers_a_moved_or_deleted_file(self):
        """리뷰 6회차 1-4: 「ID 를 지웠거나 줄이 밀렸다」에 시험 파일을 옮기거나 지운 경우를 더한다(출력과 집계 줄 모두)."""
        r = self._shift_repo()
        try:
            self._set_row(r, "SCN-AUTH-0001", f"{self.SHIFT_F}:1", "맞음")
            (r.root / self.SHIFT_F).rename(r.root / "server/src/test/web/renamed.spec.js")      # 시험 파일 이름을 바꿈: ID 는 그대로
            note = r.run("tc", "--change", "add-login-lock").stdout
            self.assertIn("줄 번호에 ID 없음 1 (판정 전, ID 를 지웠거나 줄이 밀렸거나 파일을 옮기거나 지웠다", note)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn("그 줄 번호에 ID 가 없어 표에서 뺀 줄 1 (판정 전이라 지웠다. ID 를 지웠거나 줄이 밀렸거나 파일을 옮기거나 지웠다)", out)
            self.assertNotIn("지금 자리로 옮겼다", out)                                # 파일이 바뀐 줄은 옮기지 않는다(후보가 다른 파일)
        finally:
            r.close()

    def test_audit_file_gone_drops_unjudged_row_and_keeps_judged_row(self):
        """시험 파일이 없어진 줄: 판정 전이면 표에서 빠지고, 판정한 줄은 남는다."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1")
            self._judge(r, SPEC="틀린 연결")                                          # LockTest.java 줄은 판정 전
            (r.root / "server/src/test/LockTest.java").unlink()
            (r.root / "server/src/test/web/lock.spec.js").unlink()
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            table = r.read(self.AUDIT_FILE).split("## 내용")[0]
            self.assertNotIn("LockTest.java:2", table)
            self.assertIn(self.SPEC_ROW + " 틀린 연결 |", table)
            self.assertIn("그 줄 번호에 ID 가 없어 표에서 뺀 줄 1", out)
            self.assertIn("그 줄 번호에 ID 가 없는 줄 1 은 판정했거나 메모를 적은 것이라 표에 남겼다", out)
            self.assertIn("표본 감사 1 · 판정 1 (맞음 0 · 약함 0 · 틀린 연결 1", out)
        finally:
            r.close()

    def test_audit_keeps_row_with_only_a_human_memo_when_its_link_is_gone(self):
        """판정 칸은 비었어도 사람이 메모를 적은 줄은 그 줄 번호에 ID 가 없어도 지우지 않는다. 남긴 이유를 「판정했거나 메모를 적은 것」이라 말한다."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1")
            doc = r.read(self.AUDIT_FILE)
            self.assertIn(self.SPEC_ROW + "  |  |", doc)
            r.write(self.AUDIT_FILE, doc.replace(self.SPEC_ROW + "  |  |", self.SPEC_ROW + "  | 손으로 쓴 메모 |", 1))
            self._drop_spec_id(r)
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn(self.SPEC_ROW + "  | 손으로 쓴 메모 |", r.read(self.AUDIT_FILE).split("## 내용")[0])
            self.assertIn("그 줄 번호에 ID 가 없는 줄 1 은 판정했거나 메모를 적은 것이라 표에 남겼다", out)
            self.assertNotIn("표에서 뺀 줄", out)
            self.assertIn("표본 감사 2 · 판정 0", out)                                # 메모만 적은 줄은 판정 안 한 것으로 센다
        finally:
            r.close()

    def test_audit_zero_adds_no_sample_and_bare_audit_says_it_adds(self):
        """`--audit 0` 은 새 표본 없이 표만 정리하고 집계를 보인다. N 없는 `--audit` 이 표에 더할 때는 더했다고, 집계만 보는 길을 알린다."""
        r = self._two_links_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "1", "--seed", "1")
            rows = [l for l in r.read(self.AUDIT_FILE).split("## 내용")[0].splitlines() if l.startswith("| SCN-")]
            self.assertEqual(len(rows), 1)
            self._judge(r, **{("LOCK" if "LockTest" in rows[0] else "SPEC"): "맞음"})
            out = r.run("tc", "--change", "add-login-lock", "--audit", "0").stdout
            self.assertIn("새 표본 0 (연결 쌍 2 · 이미 표에 1)", out)
            self.assertIn("표본 감사 1 · 판정 1", out)
            self.assertNotIn("더했다", out)                                          # 더한 것이 없으면 안내도 없다
            out = r.run("tc", "--change", "add-login-lock", "--audit").stdout
            self.assertIn("새 표본 1 (연결 쌍 2 · 이미 표에 1)", out)
            self.assertIn("이미 있는 표 1줄에 새 표본 1쌍을 더했다", out)
            self.assertIn("집계만 볼 때는 `tc --change <id>`", out)
            self.assertIn("표만 정리할 때는 `--audit 0`", out)
            self.assertIn("원치 않으면 표에서 새 줄을 지운다", out)                  # 이미 더해진 새 줄을 되돌리는 법
            out = r.run("tc", "--change", "add-login-lock").stdout                   # 집계만: 새 표본이 없다
            self.assertIn("표본 감사 2 · 판정 1", out)
            self.assertEqual(len([l for l in r.read(self.AUDIT_FILE).split("## 내용")[0].splitlines() if l.startswith("| SCN-")]), 2)
        finally:
            r.close()

    # ---- 같은 시험 안의 ID 줄은 한 쌍 (제보 29)

    def _audit_pairs(self, files: dict[str, str], table: list[tuple[str, str]] | None = None, n: int = 12) -> tuple[str, list[str], str]:
        """files 를 시험 파일로 두고 `tc --audit n` 을 부른다. table 이 있으면 부르기 전에 표에 (file:line, 판정) 줄을 미리 둔다(옛 판이 뽑은 표).
        (출력, 표본 표의 「테스트」 칸 목록, tc-audit.md 전체)"""
        r = Repo()
        try:
            r.change()
            for f, body in files.items():
                r.write(f, body)
            r.junit(("SCN-AUTH-0001", "pass"))
            if table:
                rows = "".join(f"| SCN-AUTH-0001 | `{loc}` | {v} |  |\n" for loc, v in table)
                r.write(self.AUDIT_FILE, "# 표본 감사\n\n## 표본\n\n| Scenario | 테스트 | 판정 | 메모 |\n|---|---|---|---|\n" + rows + "\n## 내용\n\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit", str(n), "--seed", "1").stdout
            doc = r.read(self.AUDIT_FILE)
            locs = [l.split("|")[2].strip().strip("`") for l in doc.split("## 내용")[0].splitlines() if l.startswith("| SCN-AUTH-0001")]
            return out, locs, doc
        finally:
            r.close()

    DART = "server/src/test/lock_test.dart"
    DART_BODY = ("void main() {\n  group('lock', () {\n"
                 "    // SCN-AUTH-0001 5회 실패하면 잠긴다\n"
                 "    testWidgets('SCN-AUTH-0001 잠금', (tester) async {\n"
                 "      expect(find.text('잠김'), findsOneWidget);\n"
                 "    });\n  });\n}\n")

    def test_audit_picks_one_pair_for_comment_above_test_name(self):
        """제보 29: 시험 위 설명 주석에도 시험 이름에도 같은 ID 가 있으면 같은 시험이다. 한 쌍으로 뽑고 시험 이름 줄(시험 안의 첫 ID 줄)이 대표다."""
        out, locs, doc = self._audit_pairs({self.DART: self.DART_BODY})
        self.assertEqual(locs, [f"{self.DART}:4"])
        self.assertIn("새 표본 1 (연결 쌍 1 · 이미 표에 0)", out)
        self.assertIn("같은 시험 안의 ID 줄은 한 쌍으로 센다(ID 를 적은 줄 2 → 쌍 1)", out)
        self.assertIn("- `5: expect(find.text('잠김'), findsOneWidget);`", doc)        # 대표 줄에서 시험 전체의 단정이 읽힌다
        self.assertNotIn("단정 줄이 안 보이는", out)

    def test_audit_picks_one_pair_for_comment_below_test_name(self):
        """시험 이름에 ID 가 있고 그 아래 본문 주석에 같은 ID 가 한 번 더 있어도 한 쌍이다(이름 줄이 대표)."""
        out, locs, doc = self._audit_pairs({"server/src/test/web/lock.spec.js": (
            "it('SCN-AUTH-0001 잠금', () => {\n  // SCN-AUTH-0001 5회 실패하면 잠긴다\n  expect(locked()).toBe(true);\n});\n")})
        self.assertEqual(locs, ["server/src/test/web/lock.spec.js:1"])
        self.assertIn("(ID 를 적은 줄 2 → 쌍 1)", out)
        self.assertIn("- `3: expect(locked()).toBe(true);`", doc)

    def test_audit_picks_one_pair_when_annotation_sits_between_comment_and_name(self):
        """Java: 주석, @Test, @DisplayName(ID) 순서면 @Test 가 두 줄 사이에 있어도 한 시험이다. 시험 안(@Test 아래)의 줄이 대표다."""
        out, locs, doc = self._audit_pairs({"server/src/test/LockTest.java": (
            "class LockTest {\n  // SCN-AUTH-0001 5회 실패하면 잠긴다\n  @Test\n  @DisplayName(\"SCN-AUTH-0001 잠금\")\n"
            "  void lock() {\n    assertThat(locked()).isTrue();\n  }\n}\n")})
        self.assertEqual(locs, ["server/src/test/LockTest.java:4"])
        self.assertIn("(ID 를 적은 줄 2 → 쌍 1)", out)
        self.assertIn("- `6: assertThat(locked()).isTrue();`", doc)

    def test_audit_keeps_different_tests_as_separate_pairs(self):
        """다른 시험의 ID 줄은 묶지 않는다: 사이에 다른 시험이 낀 같은 ID 두 곳, 붙어 있는 한 줄짜리 시험 둘, 앞 시험 본문 끝 주석과 다음 시험
        이름, 파일 머리 주석과 시험 이름. 연결 줄 8개가 그대로 8쌍이고 묶음 안내도 없다."""
        out, locs, _ = self._audit_pairs({
            "server/src/test/web/between.spec.js":
                "it('SCN-AUTH-0001 5회 실패 잠금', () => {\n  expect(a).toBe(1);\n});\nit('다른 시험', () => {\n  expect(b).toBe(2);\n});\n"
                "it('끝 시험', () => {\n  // SCN-AUTH-0001 여기도\n  expect(c).toBe(3);\n});\n",
            "server/src/test/web/adjacent.spec.js":
                "it('SCN-AUTH-0001 5회 잠김', () => expect(lock(5)).toBe(true));\n"
                "it('SCN-AUTH-0001 4회 안 잠김', () => expect(lock(4)).toBe(false));\n",
            "server/src/test/web/tail.spec.js":
                "it('5회 잠금', () => {\n  expect(lock(5)).toBe(true);  // SCN-AUTH-0001\n});\n"
                "it('SCN-AUTH-0001 4회', () => {\n  expect(lock(4)).toBe(false);\n});\n",
            "server/src/test/web/head.spec.js":
                "// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\nimport { expect } from 'vitest'\nconst a = 1\nconst b = 2\n"
                "it('SCN-AUTH-0001 잠금', () => {\n  expect(a).toBe(1);\n});\n"})
        base = "server/src/test/web/"
        self.assertEqual(sorted(locs), sorted([base + x for x in (
            "between.spec.js:1", "between.spec.js:8", "adjacent.spec.js:1", "adjacent.spec.js:2",
            "tail.spec.js:2", "tail.spec.js:4", "head.spec.js:1", "head.spec.js:5")]))
        self.assertIn("(연결 쌍 8 · 이미 표에 0)", out)
        self.assertNotIn("한 쌍으로 센다", out)
        self.assertIn("단정 줄이 안 보이는 연결 1 (표본 밖 포함)", out)                 # 머리 주석 줄은 따로 알린다(제보 17 그대로)
        self.assertIn("  SCN-AUTH-0001 `server/src/test/web/head.spec.js:1`", out)

    def test_audit_groups_only_inside_a_recognized_test_within_the_read_window(self):
        """시험 시작 줄을 못 알아보는 언어(Go)와, 시험에서 단정 읽는 범위(60줄) 밖으로 떨어진 주석(파일 끝 안내)은 묶지 않는다(옛 동작 그대로).
        묶어 버리면 서로 다른 시험, 다른 시험을 가리키는 주석이 한 쌍에 가려진다."""
        filler = "".join(f"  const v{i} = {i};\n" for i in range(70))
        out, locs, _ = self._audit_pairs({
            "server/src/test/lock_test.go":
                "func TestLock(t *testing.T) {\n  // SCN-AUTH-0001 5회\n  check(lock(5))\n}\nfunc TestUnlock(t *testing.T) {\n  // SCN-AUTH-0001 4회\n  check(lock(4))\n}\n",
            "server/src/test/web/footer.spec.js":
                "it('SCN-AUTH-0001 잠금', () => {\n  expect(a).toBe(1);\n" + filler + "});\n// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\n"})
        base = "server/src/test/"
        self.assertEqual(sorted(locs), sorted([base + "lock_test.go:2", base + "lock_test.go:6",
                                               base + "web/footer.spec.js:1", base + "web/footer.spec.js:74"]))
        self.assertNotIn("한 쌍으로 센다", out)

    def test_audit_does_not_fold_dotted_or_group_test_lines_into_the_test_before(self):
        """리뷰 6회차 3-1: `it.skip`, `it.each`, `test.describe` 처럼 점이 붙은 시험 줄과 Dart `group` 도 시험 시작 줄이다. 같은 Scenario ID 를 가진
        앞 시험(60줄 안)의 몸통으로 보면 한 쌍에 가려져 표본에서 사라진다. 시험마다 따로 뽑힌다(묶음 안내도 없다)."""
        first = "it('SCN-AUTH-0001 5회 잠김', () => {\n  expect(lock(5)).toBe(true);\n});\n"
        out, locs, _ = self._audit_pairs({
            "server/src/test/web/skip.spec.js": first + "it.skip('SCN-AUTH-0001 4회 안 잠김', () => {\n  expect(lock(4)).toBe(false);\n});\n",
            "server/src/test/web/only.spec.js": first + "it.only('SCN-AUTH-0001 3회 안 잠김', () => {\n  expect(lock(3)).toBe(false);\n});\n",
            "server/src/test/web/each.spec.js": first + "it.each([1, 2])('SCN-AUTH-0001 %i회 안 잠김', (n) => {\n  expect(lock(n)).toBe(false);\n});\n",
            "server/src/test/web/describe_each.spec.js": first + "describe.each([1, 2])('SCN-AUTH-0001 %i회', (n) => {\n  it('안 잠김', () => {\n    expect(lock(n)).toBe(false);\n  });\n});\n",
            "server/src/test/web/pw.spec.js":
                "test('SCN-AUTH-0001 잠금 화면', async ({ page }) => {\n  await expect(page).toHaveURL(/lock/);\n});\n"
                "test.describe('SCN-AUTH-0001 해제', () => {\n  test('풀린다', async ({ page }) => {\n    await expect(page).toHaveURL(/ok/);\n  });\n});\n",
            "server/src/test/lock_test.dart":
                "void main() {\n  testWidgets('SCN-AUTH-0001 잠금 화면', (t) async {\n    expect(find.text('잠김'), findsOneWidget);\n  });\n\n"
                "  group('SCN-AUTH-0001 해제 흐름', () {\n    testWidgets('풀린다', (t) async {\n      expect(find.text('풀림'), findsOneWidget);\n    });\n  });\n}\n"})
        base = "server/src/test/"
        self.assertEqual(sorted(locs), sorted([base + "web/" + x for x in (
            "skip.spec.js:1", "skip.spec.js:4", "only.spec.js:1", "only.spec.js:4", "each.spec.js:1", "each.spec.js:4",
            "describe_each.spec.js:1", "describe_each.spec.js:4", "pw.spec.js:1", "pw.spec.js:4")] + [base + "lock_test.dart:2", base + "lock_test.dart:6"]))
        self.assertIn("(연결 쌍 12 · 이미 표에 0)", out)
        self.assertNotIn("한 쌍으로 센다", out)

    def test_audit_does_not_fold_a_notice_comment_after_a_closed_test(self):
        """리뷰 6회차 3-3: 시험이 닫힌 뒤(`});` 가 시험 시작 줄과 같은 들여쓰기로 나온 뒤)의 주석은 그 시험의 몸통이 아니다. 같은 ID 를 가진
        시험이 60줄 안에 있어도 따로 뽑고, 다른 시험을 가리키는 주석이라 단정 줄이 안 보이는 연결로 알린다(제보 17)."""
        out, locs, _ = self._audit_pairs({"server/src/test/web/foot.spec.js": (
            "it('SCN-AUTH-0001 잠금', () => {\n  expect(a).toBe(1);\n});\n\n// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\n")})
        self.assertEqual(sorted(locs), ["server/src/test/web/foot.spec.js:1", "server/src/test/web/foot.spec.js:5"])
        self.assertNotIn("한 쌍으로 센다", out)
        self.assertIn("단정 줄이 안 보이는 연결 1 (표본 밖 포함)", out)
        self.assertIn("  SCN-AUTH-0001 `server/src/test/web/foot.spec.js:5`", out)

    def test_audit_still_groups_when_blocks_close_inside_the_test_or_the_signature_line_follows(self):
        """시험 안에서 닫히는 더 깊은 블록(`  }`)이나, 시험 시작 줄과 같은 들여쓰기로 이어지는 선언 줄(Java `void lock() {`, Dart 가 긴 이름 뒤에 두는
        `) async {`, Python `):`)은 시험이 닫힌 표시가 아니다. 한 시험의 주석과 이름은 그대로 한 쌍이다."""
        out, locs, _ = self._audit_pairs({
            "server/src/test/web/nested.spec.js": (
                "it('SCN-AUTH-0001 잠금', () => {\n  if (a) {\n    prepare();\n  }\n  // SCN-AUTH-0001 5회 실패하면 잠긴다\n  expect(a).toBe(1);\n});\n"),
            "server/src/test/LockTest.java": (
                "class LockTest {\n  // SCN-AUTH-0001 5회 실패하면 잠긴다\n  @Test\n  void lock() {\n    // SCN-AUTH-0001 본문\n"
                "    assertThat(locked()).isTrue();\n  }\n}\n"),
            "server/src/test/long_test.dart": (
                "void main() {\n  group('lock', () {\n    testWidgets('SCN-AUTH-0001 긴 이름', (\n      tester,\n    ) async {\n"
                "      // SCN-AUTH-0001 5회 실패하면 잠긴다\n      expect(find.text('잠김'), findsOneWidget);\n    });\n  });\n}\n"),
            "server/src/test/test_lock.py": (
                "@pytest.mark.scn('SCN-AUTH-0001')\ndef test_lock(\n    client,\n):\n    \"\"\"SCN-AUTH-0001 5회 실패\"\"\"\n    assert locked(client)\n")})
        base = "server/src/test/"
        self.assertEqual(sorted(locs), sorted([base + "LockTest.java:5", base + "web/nested.spec.js:1", base + "long_test.dart:3", base + "test_lock.py:5"]))
        self.assertIn("(ID 를 적은 줄 8 → 쌍 4)", out)

    def test_audit_does_not_pick_same_test_again_when_old_table_has_its_lines(self):
        """옛 판이 한 시험을 두 줄(:3 주석, :4 이름)로 따로 뽑아 표에 올렸다. 표에 그 시험의 줄이 있으면 같은 시험을 새로 뽑지 않고,
        표의 줄은 판정과 함께 그대로 둔다. 다른 시험은 그대로 새 표본이 된다."""
        other = {"server/src/test/web/other.spec.js": "it('SCN-AUTH-0001 다른 화면', () => {\n  expect(a).toBe(1);\n});\n"}
        out, locs, doc = self._audit_pairs({self.DART: self.DART_BODY, **other}, table=[(f"{self.DART}:3", "맞음"), (f"{self.DART}:4", "약함")])
        self.assertEqual(sorted(locs), sorted([f"{self.DART}:3", f"{self.DART}:4", "server/src/test/web/other.spec.js:1"]))
        table = doc.split("## 내용")[0]
        self.assertIn(f"| SCN-AUTH-0001 | `{self.DART}:3` | 맞음 |", table)           # 판정한 줄은 지우지 않는다
        self.assertIn(f"| SCN-AUTH-0001 | `{self.DART}:4` | 약함 |", table)
        self.assertIn("새 표본 1 (연결 쌍 2 · 이미 표에 2)", out)
        self.assertIn("표에 같은 시험의 ID 줄이 따로 올라 있는 것 1쌍", out)               # 집계에 줄마다 세어지는 것을 알린다
        self.assertIn(f"  SCN-AUTH-0001 `{self.DART}:3`, `{self.DART}:4`", out)
        # 표에 한 줄만 있어도(주석 줄이든 이름 줄이든) 그 시험의 다른 줄을 새로 뽑지 않는다
        for loc in (f"{self.DART}:3", f"{self.DART}:4"):
            out, locs, _ = self._audit_pairs({self.DART: self.DART_BODY}, table=[(loc, "맞음")])
            self.assertEqual(locs, [loc])
            self.assertIn("새 표본 0 (연결 쌍 1 · 이미 표에 1)", out)
            self.assertNotIn("표에 같은 시험의 ID 줄이 따로", out)

    def test_audit_bare_notice_counts_a_test_once(self):
        """단정 줄이 안 보이는 연결도 같은 시험을 두 번 세지 않는다(주석 줄과 시험 이름 줄이 한 연결)."""
        out, locs, doc = self._audit_pairs({"server/src/test/web/nocheck.spec.js": (
            "// SCN-AUTH-0001 5회 실패하면 잠긴다\nit('SCN-AUTH-0001 잠금 화면', async () => {\n  await page.goto('/lock');\n});\n")})
        self.assertEqual(locs, ["server/src/test/web/nocheck.spec.js:2"])
        self.assertIn("단정 줄이 안 보이는 연결 1 (표본 밖 포함)", out)
        self.assertIn("  SCN-AUTH-0001 `server/src/test/web/nocheck.spec.js:2`", out)
        self.assertIn("| SCN-AUTH-0001 | `server/src/test/web/nocheck.spec.js:2` |  | 단정 줄 없음 |", doc)

    AUDIT_NOTE = "커밋하지 않는 작업 파일"

    def _audit_repo(self) -> "Repo":
        r = Repo()
        r.change()
        r.write("server/src/test/LockTest.java",
                '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n')
        r.junit(("SCN-AUTH-0001", "pass"))
        return r

    def test_audit_file_not_ignored_gets_gitignore_note(self):
        """tc-audit.md 는 커밋하지 않는 작업 파일이다. git 이 새 파일로 보면(`git add -A` 에 딸려 간다) 만든 자리에서 알리고, 제외하면 조용하다."""
        r = self._audit_repo()
        try:
            out = r.run("tc", "--change", "add-login-lock", "--audit", "5", "--seed", "1").stdout
            self.assertIn(self.AUDIT_NOTE, out)
            self.assertIn("`.gitignore` 에 `.specloop/tc-audit.md` 한 줄을 넣는다", out)
            r.write(".gitignore", ".specloop/tc-audit.md\n")
            out = r.run("tc", "--change", "add-login-lock", "--audit").stdout
            self.assertNotIn(self.AUDIT_NOTE, out)
            self.assertIn("표본 감사:", out)                       # 감사 자체는 그대로 돈다
        finally:
            r.close()

    def test_audit_note_silent_when_file_is_tracked(self):
        """이미 커밋하고 있는 저장소(팀이 정한 것)에는 잔소리하지 않는다."""
        r = self._audit_repo()
        try:
            r.run("tc", "--change", "add-login-lock", "--audit", "5", "--seed", "1")
            r.commit()                                            # git add -A 로 tc-audit.md 가 추적 대상이 된다
            out = r.run("tc", "--change", "add-login-lock", "--audit").stdout
            self.assertNotIn(self.AUDIT_NOTE, out)
        finally:
            r.close()

    def test_link_without_asserts_is_flagged(self):
        """다른 시험이 맡는 ID 를 파일 머리 주석에 적으면 그 파일도 이어진다. 연결과 판정은 그대로, 감사가 따로 알린다."""
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java",
                    '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n')
            r.write("server/src/test/web/lock.spec.js",
                    "// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\nimport { test } from 'x';\n\n"
                    "test('잠금 화면', async () => {\n  await expect(page.locator('b')).toBeVisible();\n});\n")
            r.junit(("SCN-AUTH-0001", "pass"))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "1", "--seed", "1").stdout
            self.assertIn("새 표본 1 (연결 쌍 2 · 이미 표에 0)", out)                       # 연결은 그대로 2쌍
            self.assertIn("단정 줄이 안 보이는 연결 1 (표본 밖 포함)", out)                   # 뽑히지 않아도 알린다
            self.assertIn("  SCN-AUTH-0001 `server/src/test/web/lock.spec.js:1`", out)
            self.assertNotIn("LockTest.java:2`\n", out.split("단정 줄이")[1])
            r.run("tc", "--change", "add-login-lock", "--audit", "5", "--seed", "1")
            doc = r.read(".specloop/tc-audit.md")
            self.assertIn("| SCN-AUTH-0001 | `server/src/test/web/lock.spec.js:1` |  | 단정 줄 없음 |", doc)
            self.assertIn("| SCN-AUTH-0001 | `server/src/test/LockTest.java:2` |  |  |", doc)     # 판정 칸은 비워 둔다
            self.assertIn("ID 를 적은 줄: `1: // 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)`", doc)
            self.assertIn("표본 감사 2 · 판정 0", r.run("tc", "--change", "add-login-lock").stdout)
        finally:
            r.close()

    def test_import_lines_are_not_asserts(self):
        """머리 주석 바로 아래 import 줄의 expect, assertThat 같은 낱말은 단정으로 세지 않는다(줄머리 import 꼴)."""
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java",
                    '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n')
            heads = {"server/src/test/web/lock.spec.js": "import { describe, expect, it } from 'vitest'",
                     "server/src/test/web/LockUiTest.java": "import static org.assertj.core.api.Assertions.assertThat;",
                     "server/src/test/web/test_lock_ui.py": "from helpers import assert_locked"}
            for f, imp in heads.items():
                r.write(f, f"// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\n{imp}\n")
            r.junit(("SCN-AUTH-0001", "pass"))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1").stdout
            self.assertIn("단정 줄이 안 보이는 연결 3 (표본 밖 포함)", out)
            for f in heads:
                self.assertIn(f"  SCN-AUTH-0001 `{f}:1`", out)
            doc = r.read(".specloop/tc-audit.md")
            self.assertNotIn("2: import", doc)
            self.assertNotIn("2: from helpers", doc)
            self.assertIn("- `4: assertThat(locked()).isTrue();`", doc)                    # 진짜 단정은 그대로 보인다
        finally:
            r.close()

    HEAD = "// 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\n"

    def _audit_with(self, files: dict[str, str]) -> tuple[str, str]:
        """LockTest 가 진짜 단정으로 잇고, files 는 머리 주석에 ID 를 적은 다른 시험 파일들. (감사 출력, tc-audit.md)"""
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java",
                    '@Test\nvoid lock() { // SCN-AUTH-0001\n  login(5);\n  assertThat(locked()).isTrue();\n}\n')
            for f, body in files.items():
                r.write(f, body)
            r.junit(("SCN-AUTH-0001", "pass"))
            out = r.run("tc", "--change", "add-login-lock", "--audit", "9", "--seed", "1").stdout
            return out, r.read(".specloop/tc-audit.md")
        finally:
            r.close()

    def test_folded_imports_are_not_asserts(self):
        """접힌 import(prettier 가 긴 import 를 `import {` … `} from '…'` 로 접는다, Python `from x import (` … `)`)의 안쪽 줄도 단정이 아니다."""
        out, doc = self._audit_with({
            "server/src/test/web/wrapped.spec.js":
                self.HEAD + "import {\n  describe,\n  expect as baseExpect,\n  it,\n} from 'vitest'\n",
            "server/src/test/web/test_wrapped.py":
                "# 서버가 잠금을 맡는다(LockTest SCN-AUTH-0001)\nfrom helpers import (\n    assert_locked,\n    verify_mail,\n)\n",
            # 접힌 import 뒤의 진짜 단정은 그대로 센다
            "server/src/test/web/mixed.spec.js":
                self.HEAD + "import {\n  expect,\n} from 'vitest'\nexpect(locked()).toBe(true)\n"})
        self.assertIn("단정 줄이 안 보이는 연결 2 (표본 밖 포함)", out)
        self.assertIn("  SCN-AUTH-0001 `server/src/test/web/wrapped.spec.js:1`", out)
        self.assertIn("  SCN-AUTH-0001 `server/src/test/web/test_wrapped.py:1`", out)
        self.assertNotIn("mixed.spec.js:1`\n", out.split("단정 줄이")[1])
        self.assertIn("- `5: expect(locked()).toBe(true)`", doc)
        self.assertNotIn("3: expect,", doc)
        self.assertNotIn("assert_locked,", doc)
        self.assertEqual(doc.count("(단정으로 보이는 줄 없음)"), 2)

    def test_require_lines_are_not_asserts(self):
        """모듈 가져오기 `require('chai')` 줄은 단정이 아니다(한 줄도, 접힌 것도). 조건을 받는 `require(cond)` 는 그대로 센다."""
        out, doc = self._audit_with({
            "server/src/test/web/req.spec.js": self.HEAD + "const { expect } = require('chai')\n",
            "server/src/test/web/req2.spec.js": self.HEAD + "const assert = require(\"node:assert\")\n",
            "server/src/test/web/req3.spec.js": self.HEAD + "const {\n  expect,\n} = require('chai')\n",
            "server/src/test/web/Precond.kt": self.HEAD + "require(locked())\n"})
        self.assertIn("단정 줄이 안 보이는 연결 3 (표본 밖 포함)", out)
        self.assertNotIn("Precond.kt:1`\n", out.split("단정 줄이")[1])
        self.assertIn("- `2: require(locked())`", doc)
        self.assertEqual(doc.count("(단정으로 보이는 줄 없음)"), 3)

    def test_require_inside_a_real_assertion_is_still_an_assert(self):
        """`require(` 가 줄에 있어도 가져오기 문장이 아니라 단정 안에 든 것이면 단정이다(모듈을 못 불러오면 던지는지 보는 꼴 등)."""
        out, doc = self._audit_with({
            "server/src/test/web/throws.spec.js": self.HEAD + "expect(() => require('./x')).toThrow()\n",
            "server/src/test/web/prop.spec.js": self.HEAD + "expect(require('./x').ok).toBe(true)\n"})
        self.assertNotIn("단정 줄이 안 보이는 연결", out)
        self.assertIn("- `2: expect(() => require('./x')).toThrow()`", doc)
        self.assertIn("- `2: expect(require('./x').ok).toBe(true)`", doc)


class BaselineTest(unittest.TestCase):
    """도입 시점 기준선: 그 전 빚은 숫자로만, 새로 생긴 고아만 나열."""

    def test_orphans_after_baseline(self):
        r = Repo()
        try:
            r.change()                                                  # 테스트 없는 Scenario 2개 = 도입 전 빚
            out = r.run("trace", "baseline").stdout
            self.assertIn("테스트 없는 Scenario 2", out)
            self.assertTrue((r.root / ".specloop/trace-baseline.json").exists())
            d = "openspec/changes/add-login-lock/specs/auth/spec.md"
            r.write(d, r.read(d) + "\n#### Scenario: SCN-AUTH-0003 new one\n- **WHEN** x\n- **THEN** y\n")
            out = r.run("trace", "orphans").stdout
            self.assertIn("테스트 없는 Scenario 3 (기준선 이후 새 것 1 · 기준선부터 있던 것 2)", out)
            self.assertIn("SCN-AUTH-0003", out)
            self.assertNotIn("  SCN-AUTH-0001", out)
            self.assertIn("  SCN-AUTH-0001", r.run("trace", "orphans", "--all").stdout)
        finally:
            r.close()


class IdCandidatesTest(unittest.TestCase):
    def test_candidates_from_git_history(self):
        r = Repo()
        try:
            r.change()
            r.write("server/src/test/LockTest.java", "void lockAfterFive() {}\n")   # ID 없는 테스트, change 와 같은 커밋
            r.commit()
            r.write("server/src/test/OtherTest.java", "void other() {}\n")
            r.commit()
            out = r.run("trace", "id-candidates").stdout
            self.assertIn("Scenario ID 없는 테스트 파일 2 / 2 · git 기록으로 후보가 있는 것 1", out)
            self.assertIn("server/src/test/LockTest.java\n  add-login-lock (같은 커밋 1번)\n    SCN-AUTH-0001", out)
            self.assertNotIn("OtherTest", out)
        finally:
            r.close()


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
            r.scenario_row("| SCN-AUTH-0001 | server | 자동 | 예 | |")
            r.write("openspec/changes/add-login-lock/tc/SCN-AUTH-0001.feature", FEATURE.format(stamp=""))
            self.assertEqual(r.run("tc", "--change", "add-login-lock", "--stamp", "SCN-AUTH-0001").returncode, 0)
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
            feats = list((r.root / "openspec/changes/archive").glob("*-add-login-lock/tc/SCN-AUTH-0001.feature"))
            self.assertEqual(len(feats), 1, "TC 문서도 change 와 함께 아카이브돼야 한다")
            self.assertEqual(set(specloop.latest_features(specloop.Profile(r.root))), {"SCN-AUTH-0001"})

            base = "openspec/specs/auth/spec.md"
            if specloop.placeholder_purpose(r.read(base)):        # 1.6.0: 델타 Purpose 를 안 옮긴다
                res = r.run("check")
                self.assertEqual(res.returncode, 1)
                self.assertIn("자리표시(TBD)", res.stdout)
                r.write(base, r.read(base).replace(               # align 6번: 델타 Purpose 문장으로 바꾼다
                    "TBD - created by archiving change add-login-lock. Update Purpose after archive.",
                    "Protect user accounts from password guessing by locking them after repeated failures."))
            res = r.run("check")                                  # 바퀴를 diff 에서 찾는다 (아카이브 쪽)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("· add-login-lock ·", res.stdout)
        finally:
            r.close()


class FieldOrSubTests(unittest.TestCase):
    """review 끝 조건: 「무엇을 만들었나」는 같은 줄 요약이든 아래 들여쓴 하위 불릿이든 채워진 것으로 본다."""

    def test_same_line(self):
        self.assertEqual(specloop.field_or_sub("- 무엇을 만들었나: 잠금 안내\n- TC: 1\n", "무엇을 만들었나"), "잠금 안내")

    def test_sub_bullets(self):
        t = "- 무엇을 만들었나:\n  - 동의 API\n  - 포즈 저장\n- TC: 1\n"
        self.assertIn("동의 API", specloop.field_or_sub(t, "무엇을 만들었나"))

    def test_empty_stays_empty(self):
        # 템플릿 그대로(콜론 뒤 비고, 다음 줄은 들여쓰기 없는 불릿)는 여전히 빈 값
        self.assertEqual(specloop.field_or_sub("- 무엇을 만들었나: \n- TC: 통과 0\n", "무엇을 만들었나"), "")
        self.assertEqual(specloop.field_or_sub("- 무엇을 만들었나:\n\n## 질문\n  - x\n", "무엇을 만들었나"), "")


class ReviewOpinionCountTest(unittest.TestCase):
    """align 끝 조건: 「의견」 한 건 = 맨 앞 불릿 하나(하위 불릿이 있으면 하위 각각), 불릿 없는 글은 빈 줄로 나뉜 문단 하나."""

    def opinions(self, body: str) -> list[str]:
        return specloop.review_items("# x\n\n## 의견\n\n" + body + "\n## 스펙·기획 반영 제안\n")[1]

    def test_group_head_not_counted(self):
        self.assertEqual(self.opinions("- 지적 2건:\n  - A 고침\n  - B 고침\n"), ["A 고침", "B 고침"])

    def test_top_bullets_each_count(self):
        self.assertEqual(len(self.opinions("- A\n- B\n* C\n1. D\n2) E\n")), 5)

    def test_wrapped_bullet_is_one(self):
        self.assertEqual(self.opinions("- 잠금 문구가\n  딱딱함\n- 관리자 해제\n"), ["잠금 문구가 딱딱함", "관리자 해제"])

    def test_paragraphs(self):
        self.assertEqual(self.opinions("잠금 문구가\n딱딱함\n\n관리자 해제도 필요\n"),
                         ["잠금 문구가 딱딱함", "관리자 해제도 필요"])

    def test_empty_section(self):
        self.assertEqual(self.opinions("<!-- 사람이 자유롭게. 예: \"x\" -->\n> 인용\n"), [])
        self.assertEqual(specloop.review_items("# x\n\n## 질문\n")[1], [])

    def test_bullet_characters_beyond_dash_star_plus_number(self):
        """리뷰 6회차 4-1: `·`, `•`, `ㆍ`, `※`, `(1)`, `①` 로 줄마다 쓴 의견도 한 건씩이다. 불릿으로 못 알아보면 빈 줄 없이 이어진 줄이 한 문단 = 1건으로 합쳐져
        반영 기록이 모자라도 끝 조건이 통과한다."""
        cases = [
            ("· 잠금 문구가 딱딱함\n· 관리자 해제도 필요\n· 영문 문구 확인\n", ["잠금 문구가 딱딱함", "관리자 해제도 필요", "영문 문구 확인"]),
            ("• A\n• B\n", ["A", "B"]), ("ㆍA\nㆍB\n", ["A", "B"]), ("※ A\n※ B\n", ["A", "B"]),
            ("(1) A\n(2) B\n(3) C\n", ["A", "B", "C"]), ("① A\n② B\n", ["A", "B"]),
            ("- 머리:\n  · A\n  · B\n", ["A", "B"]),
        ]
        for body, want in cases:
            with self.subTest(body=body):
                self.assertEqual(self.opinions(body), want)
        self.assertEqual(self.opinions("**굵은 글씨로 시작한 의견** 이다\n"), ["**굵은 글씨로 시작한 의견** 이다"])     # 별표 둘은 불릿이 아니다
        self.assertEqual(self.opinions("(3건 반영) 문구 확인\n"), ["(3건 반영) 문구 확인"])                              # 괄호 속 숫자만 번호다

    def test_mixed_indent_sub_bullets_are_siblings(self):
        """리뷰 6회차 4-2: 탭 하나와 공백 둘이 섞이거나 한 칸 어긋나거나 4칸과 2칸이 섞인 하위 불릿은 형제다. 더 깊은 불릿은 2칸 이상 더 들여쓴 것만이다."""
        cases = [
            ("- 머리:\n\t- A\n  - B\n  - C\n", ["A", "B", "C"]),
            ("- 머리:\n  - a\n   - b\n  - c\n", ["a", "b", "c"]),
            ("- 머리:\n    - a\n  - b\n    - c\n", ["a", "b", "c"]),
            ("1. 머리:\n   - a\n   - b\n2. 단독\n", ["a", "b", "단독"]),
        ]
        for body, want in cases:
            with self.subTest(body=body):
                self.assertEqual(self.opinions(body), want)

    def test_bullet_two_columns_deeper_still_attaches_to_the_one_before(self):
        """진짜 중첩(2칸 이상 더 들여쓴 불릿)은 앞 건에 붙는다(세부 설명으로 본다). 탭 한 칸 아래 탭 둘도 같다."""
        self.assertEqual(len(self.opinions("- 지적 묶음:\n  - A\n    - A 안의 세부 1\n    - A 안의 세부 2\n  - B\n")), 2)
        self.assertEqual(len(self.opinions("- 머리:\n\t- A\n\t\t- A 세부\n\t- B\n")), 2)

    def test_runs_of_lines_without_bullet_are_reported(self):
        """리뷰 6회차 4-1: 불릿 없이 빈 줄 없이 이어진 줄 여럿은 한 건으로 세므로 그 줄 수를 알려 준다. 빈 줄로 나눈 문단, 이어 쓴 불릿은 아니다."""
        runs: list[int] = []
        items = specloop.review_items("# x\n\n## 의견\n\n잠금 문구가 딱딱함\n관리자 해제도 필요\n\n영문 확인\n\n- 이어 쓴\n  불릿\n\n## 다음\n", runs)[1]
        self.assertEqual(len(items), 3)
        self.assertEqual(runs, [2])


if __name__ == "__main__":
    unittest.main()
