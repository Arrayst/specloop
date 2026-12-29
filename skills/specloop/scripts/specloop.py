#!/usr/bin/env python3
"""specloop — 스펙 한 바퀴 기계 검사.

한 바퀴 = OpenSpec change 하나 (openspec/changes/<change-id>/).
바퀴 기록은 그 폴더 안의 loop.md · review.md · tc.md 이고, archive 때 change 와 함께 옮겨진다.

규칙: <스킬 폴더>/references/core.md
프로필: <저장소>/.specloop/profile.toml

종료 코드: 0 통과 · 1 규칙 위반 · 2 사용법 오류·판정 불가
Python 3.11+, 표준 라이브러리만. 모든 입출력 UTF-8.
"""
from __future__ import annotations

import sys

if sys.version_info < (3, 11):   # tomllib 가 3.11 부터라, 다른 import 보다 먼저 막는다
    sys.stderr.write(
        "specloop: Python 3.11 이상이 필요합니다 (지금 %d.%d.%d).\n"
        "  uv 가 있으면: uv run --python 3.11 python -X utf8 %s <명령> ...\n"
        "  없으면: https://docs.astral.sh/uv/ 에서 uv 를 설치하거나 python 3.11+ 를 설치하세요.\n"
        % (*sys.version_info[:3], sys.argv[0])
    )
    raise SystemExit(2)

import argparse
import datetime as dt
import difflib
import glob as globmod
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATES = SKILL_DIR / "templates"

DEFAULT_IDS = {
    "plan": r"(?:FRD|POL|MSG|EVT)-[A-Z0-9]+-\d{3,4}",
    "scenario": r"SCN-[A-Z0-9]+-\d{3,4}",
}
CHANGE_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")          # OpenSpec change id (kebab-case)
ARCHIVED_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-(.+)$")         # archive/<날짜>-<change-id>
GRADE_ORDER = ["forbidden", "human", "fast"]
ASM_RE = re.compile(r"TODO\(ASM-([a-z0-9]+(?:-[a-z0-9]+)*?)-(\d+)\)(.*)")
AUTO_START = re.compile(r"<!--\s*SPEC:AUTO\s+(\S+)\s*-->")
AUTO_END = "<!-- /SPEC:AUTO -->"
MAX_FILE = 2_000_000
LOOP, REVIEW, TC = "loop.md", "review.md", "tc.md"
NEXT = {   # 단계 = 마지막으로 끝낸 단계 → 다음 할 일
    "0-new": "/specloop start {id}",
    "1-start": "/specloop build {id}",
    "2-build": "/specloop review {id}",
    "3-review": "review.md 답 기다림 → /specloop align {id}",
    "4-align": "/specloop close {id}",
    "5-close": "PR 머지 (사람)",
}
STAGES = {"start": "1-start", "build": "2-build", "review": "3-review", "align": "4-align", "close": "5-close"}
HOOK_ON = re.compile(r"^(before|after):(start|build|review|align|close)$")
STAGE_NAME = {v: k for k, v in STAGES.items()}   # stage 꼴(1-start) → hook 꼴(start). 둘 다 받는다
HOOK_KINDS = ("run", "do", "skill")
HOOK_LOG = "훅 기록"
SAFE_VAL = re.compile(r"^[A-Za-z0-9._/\\#:@+=~-]*$")   # 셸 명령에 그대로 넣어도 되는 값
RESULTS_DIR = ".specloop/results/**/*.xml"             # 팩이 JUnit 결과를 두는 곳 (늘 결과로 읽는다)
DONE = ("통과", "건너뜀")
TC_DIR = "tc"                                           # TC 문서: openspec/changes/<id>/tc/<Scenario ID>.feature
STEP_RE = re.compile(r"^(Given|When|Then|And|But|\*)\s+(.+)$")
STEP_KIND = {"Given": "준비", "When": "조작", "Then": "확인"}
YES = ("예", "O", "○", "Y", "YES", "✓", "V")
NO = ("아니오", "아니요", "X", "×", "N", "NO", "✗", "✕")      # 화면 칸의 명시적 부정값(YES 와 짝). 빈칸이나 칸 없음은 어느 쪽도 아니다


class UsageError(Exception):
    pass


# ---------------------------------------------------------------- 기본 도구

def run(cmd: list[str], cwd: Path, check: bool = True, shell: bool = False) -> subprocess.CompletedProcess:
    p = subprocess.run(
        cmd if not shell else " ".join(cmd), cwd=str(cwd), shell=shell,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if check and p.returncode != 0:
        raise UsageError(f"명령 실패: {' '.join(cmd)}\n{p.stderr.strip()}")
    return p


def git(cwd: Path, *args: str, check: bool = True) -> str:
    return run(["git", "-c", "core.quotepath=false", *args], cwd, check).stdout


def repo_root(start: Path) -> Path:
    p = run(["git", "rev-parse", "--show-toplevel"], start, check=False)
    if p.returncode != 0:
        raise UsageError("git 저장소 안에서 실행해야 한다.")
    return Path(p.stdout.strip())


def glob_re(pat: str) -> re.Pattern:
    out, i = [], 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3
        elif pat.startswith("**", i):
            out.append(".*"); i += 2
        elif pat[i] == "*":
            out.append("[^/]*"); i += 1
        elif pat[i] == "?":
            out.append("[^/]"); i += 1
        else:
            out.append(re.escape(pat[i])); i += 1
    return re.compile("^" + "".join(out) + "$")


def match_any(path: str, pats: list[str]) -> bool:
    return any(glob_re(p).match(path) for p in pats)


def read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace")


def write_utf8(path: Path, text: str) -> None:
    """UTF-8(BOM 없음)으로, 줄바꿈을 바꾸지 않고 그대로 쓴다.

    Path.write_text 는 Windows 에서 LF 를 CRLF 로 바꾸므로 쓰지 않는다
    (이미 CRLF 인 줄은 CR CR LF 가 된다).
    """
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def has_id(text: str, id_: str) -> bool:
    """ID 가 다른 ID 의 일부가 아닌 온전한 단어로 들어 있나. SCN-A-001 은 SCN-A-0012 에 맞지 않는다."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(id_)}(?![A-Za-z0-9])", text) is not None


def business_days_between(start: dt.date, end: dt.date) -> int:
    days, d = 0, start
    while d < end:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            days += 1
    return days


def add_business_days(start: dt.date, n: int) -> dt.date:
    d = start
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def parse_date(s: str) -> dt.date | None:
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    return dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None


# ---------------------------------------------------------------- 프로필

PROFILE_KEYS = {   # doctor 가 모르는 키·잘못 들어간 키를 알린다 (tracker 는 어댑터마다 키가 달라 보지 않는다)
    "": {"name", "layout", "strength", "nonfunctional", "ids", "spec", "plan", "tracker", "surfaces", "grades",
         "gates", "stages", "hooks"},
    "ids": {"plan", "scenario", "scenario_required"},
    "spec": {"home", "openspec_dir", "lock_file"},
    "plan": {"root", "ref", "globs", "scenario_source", "scenario_keywords", "merged_pattern", "step_keywords"},
    "grades": {"forbidden", "human", "fast"},
    "gates": {"asm_cap", "asm_expiry_days", "hotfix_days", "base", "validate", "validate_ratchet", "archive", "archive_days", "legacy_changes"},
    "surfaces": {"name", "root", "behavior", "tests", "build", "test", "results", "scenario_hint"},
    "hooks": {"name", "on", "run", "do", "skill", "ask", "must_pass", "pack"},
}
TOP_SCALARS = {"name", "layout", "strength", "nonfunctional"}
SCN_SOURCES = ("spec", "plan", "both")


def merge_profile(base: dict, over: dict) -> dict:
    """profile.local.toml 을 덮는다. 표는 키별로, [[surfaces]] 는 name 이 같은 것끼리, 나머지 배열은 통째로."""
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_profile(out[k], v)
        elif k == "surfaces" and isinstance(v, list) and isinstance(out.get(k), list):
            surf = [dict(s) for s in out[k]]
            for s in v:
                hit = next((x for x in surf if x.get("name") == s.get("name")), None)
                if hit is None:
                    surf.append(dict(s))
                else:
                    hit.update(s)
            out[k] = surf
        else:
            out[k] = v
    return out


def profile_warnings(raw: dict) -> list[str]:
    out = [f"알 수 없는 최상위 키 {k}" for k in raw if k not in PROFILE_KEYS[""]]
    for t, v in raw.items():
        items = [(f"[{t}]", v)] if isinstance(v, dict) else \
            [(f"[[{t}]] {i + 1}번째", x) for i, x in enumerate(v) if isinstance(x, dict)] if isinstance(v, list) else []
        if t == "stages" and isinstance(v, dict):
            items = [(f"[stages.{k}]", x) for k, x in v.items() if isinstance(x, dict)]
        for where, tbl in items:
            for k in tbl:
                if t in PROFILE_KEYS and k in PROFILE_KEYS[t]:
                    continue
                if k in TOP_SCALARS:
                    out.append(f"{where} 안에 최상위 키 {k} 가 들어가 읽히지 않는다 — 첫 [표] 위로 옮긴다")
                elif t in PROFILE_KEYS:
                    out.append(f"{where} 의 알 수 없는 키 {k}")
    return out


class Profile:
    def __init__(self, root: Path):
        self.root = root
        path = root / ".specloop" / "profile.toml"
        if not path.exists():
            raise UsageError(f"프로필이 없다: {path}\n→ /specloop init 으로 먼저 만든다.")
        with open(path, "rb") as f:
            self.raw = tomllib.load(f)
        self.overrides: list[str] = []
        self.only_results = False        # --only-results: --results 가 프로필 results 를 대신한다
        local = root / ".specloop" / "profile.local.toml"     # PC마다 다른 경로 (커밋하지 않는다)
        if local.exists():
            try:
                with open(local, "rb") as f:
                    self.raw = merge_profile(self.raw, tomllib.load(f))
            except tomllib.TOMLDecodeError as e:
                raise UsageError(f"profile.local.toml 형식 오류: {e}")
            self.overrides.append(".specloop/profile.local.toml")
        if os.environ.get("SPECLOOP_PLAN_ROOT"):
            self.raw = merge_profile(self.raw, {"plan": {"root": os.environ["SPECLOOP_PLAN_ROOT"]}})
            self.overrides.append("SPECLOOP_PLAN_ROOT")
        self.warnings = profile_warnings(self.raw)
        r = self.raw
        self.name = r.get("name", root.name)
        self.layout = r.get("layout", "mono")
        if self.layout not in ("mono", "multi"):
            raise UsageError("layout 은 mono 또는 multi")
        self.strength = r.get("strength", "full")
        ids = {**DEFAULT_IDS, **r.get("ids", {})}
        try:
            self.re_plan = re.compile(ids["plan"])
            self.re_scn = re.compile(ids["scenario"])
        except re.error as e:
            raise UsageError(f"[ids] 정규식 오류: {e}")
        self.scn_required = bool(r.get("ids", {}).get("scenario_required", True))
        spec = r.get("spec", {})
        self.spec_home = (root / spec.get("home", ".")).resolve()
        self.is_spec_home = self.spec_home == root.resolve()
        self.openspec_rel = spec.get("openspec_dir", "openspec")
        self.openspec = self.spec_home / self.openspec_rel
        self.changes = self.openspec / "changes"
        self.lock_file = spec.get("lock_file", "")
        plan = r.get("plan", {})
        self.plan_root = (root / plan["root"]).resolve() if plan.get("root") else None
        self.plan_globs = plan.get("globs", ["**/*.md"])
        self.plan_ref = plan.get("ref", "")      # 있으면 작업 트리 대신 그 git ref 의 기획을 읽는다
        self.scn_source = plan.get("scenario_source", "spec")
        if self.scn_source not in SCN_SOURCES:
            raise UsageError(f"[plan] scenario_source 는 {' | '.join(SCN_SOURCES)}")
        if self.scn_source != "spec" and not self.plan_root:
            raise UsageError("[plan] scenario_source 가 plan·both 이면 [plan] root 가 필요하다")
        set_step_keywords(plan.get("step_keywords") or {})   # 다른 언어 Gherkin 단계 말 (그러면·그리고 …)
        mp = plan.get("merged_pattern", "")      # 본문이 「S16 으로 합쳤다」뿐인 Scenario = 빈칸 아님
        self.re_merged = re.compile(mp) if mp else None
        kws = plan.get("scenario_keywords", ["Scenario"])
        self.re_plan_scn = re.compile(r"^\s*(?:#+\s*)?(?:" + "|".join(re.escape(k) for k in kws) + r")\s*:\s*(.+?)\s*$")
        self.tracker = r.get("tracker", {})
        self.surfaces = r.get("surfaces", [])
        g = r.get("grades", {})
        self.grades = {k: g.get(k, []) for k in GRADE_ORDER}
        gates = r.get("gates", {})
        light = self.strength == "light"
        self.asm_cap = int(gates.get("asm_cap", 5 if light else 3))
        self.asm_expiry = int(gates.get("asm_expiry_days", 5))
        self.hotfix_days = int(gates.get("hotfix_days", 3))
        self.base = gates.get("base", "origin/main")
        self.archive = gates.get("archive", "same_pr")
        if self.archive not in ("same_pr", "after_merge"):
            raise UsageError("[gates] archive 는 same_pr(코드와 같은 PR 에서) | after_merge(머지·QA 뒤 따로)")
        self.archive_days = int(gates.get("archive_days", 14))
        self.legacy_changes = list(gates.get("legacy_changes", []))   # 스펙이 이 change 안에 사는 옛 change 이름 glob
        self.validate = gates.get("validate", "touched")
        self.validate_ratchet = bool(gates.get("validate_ratchet", True))
        if self.validate not in ("touched", "all"):
            raise UsageError("[gates] validate 는 touched(이번 diff 가 건드린 change·spec) | all")
        self.stages = r.get("stages", {})
        for k, v in self.stages.items():
            if k not in STAGES or not isinstance(v, dict) or not isinstance(v.get("use", ""), str):
                raise UsageError(f"[stages.{k}]: 단계는 {', '.join(STAGES)} 중 하나, 값은 use = \"<스킬 | md 경로 | builtin>\"")
        self.hooks = parse_hooks(r.get("hooks", []))

    def stage_use(self, name: str) -> str:
        return self.stages.get(name, {}).get("use", "") or "builtin"

    def grade(self, path: str) -> str:
        for g in GRADE_ORDER:
            if match_any(path, self.grades[g]):
                return g
        return "agent"

    def test_globs(self) -> list[str]:
        return [p for s in self.surfaces for p in s.get("tests", [])]

    def behavior_globs(self) -> list[str]:
        return [p for s in self.surfaces for p in s.get("behavior", [])]

    def result_globs(self) -> list[str]:
        return [p for s in self.surfaces for p in s.get("results", [])] + [RESULTS_DIR]

    def surface_names(self) -> set[str]:
        return {s.get("name", "") for s in self.surfaces}


# ---------------------------------------------------------------- git 변경

def merge_base(root: Path, base: str) -> str:
    p = run(["git", "merge-base", base, "HEAD"], root, check=False)
    if p.returncode != 0:
        raise UsageError(f"비교 기준 '{base}' 를 찾지 못했다. --base 로 지정하거나 git fetch.")
    return p.stdout.strip()


def changed_files(root: Path, base: str) -> list[str]:
    mb = merge_base(root, base)
    files = set(git(root, "diff", "--name-only", mb).split("\n"))
    files |= set(git(root, "ls-files", "--others", "--exclude-standard").split("\n"))
    return sorted(f for f in files if f)


def all_files(root: Path) -> list[str]:
    files = set(git(root, "ls-files").split("\n"))
    files |= set(git(root, "ls-files", "--others", "--exclude-standard").split("\n"))
    return sorted(f for f in files if f and (root / f).is_file())


def current_branch(root: Path) -> str:
    return git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()


# ---------------------------------------------------------------- 바퀴 (OpenSpec change)

def change_dir(prof: Profile, cid: str) -> tuple[Path | None, bool]:
    """(폴더, 아카이브됨). 진행 중 change 가 우선, 없으면 가장 최근 아카이브."""
    d = prof.changes / cid
    if d.is_dir():
        return d, False
    arch = prof.changes / "archive"
    if arch.is_dir():
        hits = sorted(p for p in arch.iterdir() if p.is_dir() and (m := ARCHIVED_RE.match(p.name)) and m[1] == cid)
        if hits:
            return hits[-1], True
    return None, False


def active_loops(prof: Profile) -> list[Path]:
    if not prof.changes.is_dir():
        return []
    return sorted(d for d in prof.changes.iterdir() if d.is_dir() and d.name != "archive" and (d / LOOP).exists())


def load_loop(prof: Profile, cid: str) -> str | None:
    d, _ = change_dir(prof, cid)
    return read_text(d / LOOP) if d and (d / LOOP).exists() else None


def resolve_change(prof: Profile, given: str | None, files: list[str] | None = None) -> str | None:
    """--change 가 없으면: 이번 diff 가 건드린 바퀴가 하나뿐일 때 그것, 아니면 브랜치 이름에 든 진행 중 바퀴."""
    if given:
        if not CHANGE_RE.fullmatch(given):
            raise UsageError(f"change id 형식이 아니다(kebab-case): {given}")
        return given
    if files and prof.is_spec_home:
        osp = prof.openspec_rel.rstrip("/") + "/changes/"
        found = set()
        for f in files:
            if not f.startswith(osp):
                continue
            parts = f[len(osp):].split("/")
            if parts[0] == "archive" and len(parts) > 2:
                m = ARCHIVED_RE.match(parts[1])
                cid = m[1] if m else None
            else:
                cid = parts[0] if len(parts) > 1 else None
            if cid and change_dir(prof, cid)[0] and (change_dir(prof, cid)[0] / LOOP).exists():
                found.add(cid)
        if len(found) == 1:
            return found.pop()
    branch = current_branch(prof.root)
    hits = [d.name for d in active_loops(prof) if has_id(branch, d.name)]
    return max(hits, key=len) if hits else None


# ---------------------------------------------------------------- 마크다운 표

def parse_table(text: str, heading: str) -> list[dict]:
    lines = text.split("\n")
    rows, i = [], 0
    while i < len(lines) and lines[i].strip() != f"## {heading}":
        i += 1
    i += 1
    header: list[str] | None = None
    while i < len(lines) and not lines[i].startswith("## "):
        l = lines[i].strip()
        if l.startswith("|"):
            cells = [c.strip() for c in l.strip("|").split("|")]
            if header is None:
                header = cells
            elif not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                rows.append(dict(zip(header, cells)))
        i += 1
    return [r for r in rows if any(v for v in r.values())]


def field(text: str, name: str) -> str:
    m = re.search(rf"^- {re.escape(name)}:[ \t]*([^\r\n]*)", text, re.M)
    return m.group(1).strip() if m else ""


def field_or_sub(text: str, name: str) -> str:
    """`- 이름: 값` 의 값. 콜론 뒤가 비어도 바로 아래 들여쓴 줄(하위 불릿)이 있으면 그 줄들을 값으로 본다."""
    v = field(text, name)
    if v:
        return v
    m = re.search(rf"^- {re.escape(name)}:[ \t]*\r?\n((?:[ \t]+\S[^\r\n]*(?:\r?\n|$))+)", text, re.M)
    return m.group(1).strip() if m else ""


def set_field(text: str, name: str, value: str) -> str:
    return re.sub(rf"^- {re.escape(name)}:[^\r\n]*", f"- {name}: {value}", text, count=1, flags=re.M)


PLACEHOLDER_PURPOSE_RE = re.compile(r"^TBD - created by archiving change (\S+?)\.(?:\s|$)", re.M)


def placeholder_purpose(spec_text: str) -> str | None:
    """기준본 「## Purpose」가 OpenSpec archive 의 자리표시(TBD) 그대로면 그 자리표시를 만든 change id.
    OpenSpec archive 는 새 capability 기준본을 만들 때 델타에 ## Purpose 가 없으면 이 자리표시를 쓴다.
    델타에 있어도 1.6.0 은 안 옮기고 1.7.0 부터 옮긴다. validate --strict 는 1.10.0 까지 자리표시를
    통과시키고 1.11.0 부터 경고로 실패시킨다."""
    m = PLACEHOLDER_PURPOSE_RE.search(section(spec_text, "Purpose"))
    return m[1] if m else None


def placeholder_new_since(root: Path, mb: str | None, rel: str, cid: str | None) -> bool:
    """기준본 rel 의 자리표시(cid 가 만든 TBD)가 기준(mb) 뒤에 생겼나: 기준판에 그 파일이 없었거나 그 자리표시가 없었다.
    앞 바퀴가 남긴 옛 TBD(옛 archive 폴더만 고친 PR, 같은 change id 의 둘째 archive)는 잡지 않는다.
    기준을 못 정하면(mb 없음) 생긴 것으로 본다 — 놓치는 것보다 잡는 쪽."""
    if not cid:
        return False
    if not mb:
        return True
    p = run(["git", "show", f"{mb}:./{rel}"], root, check=False)
    return p.returncode != 0 or placeholder_purpose(p.stdout) != cid


def placeholder_purpose_msg(rel: str) -> str:
    return (f"기준본 {rel} 의 Purpose 가 OpenSpec 자리표시(TBD) 그대로다. 델타에 ## Purpose 가 없었거나 옮기지 않는 OpenSpec(1.6.0)이다: "
            "델타가 옮겨진 changes/archive/<날짜>-<id>/specs/<이름>/spec.md 의 ## Purpose 문장으로 TBD 줄을 바꿔 "
            "archive 커밋에 같이 넣는다. 델타에 Purpose 가 없으면 이 capability 가 무엇을 왜 하는지 50자 이상 새로 쓴다 "
            "(stages.md 4. align 6번)")


def section(text: str, heading: str) -> str:
    """`## <heading>` 으로 시작하는 절의 본문 (다음 `## ` 전까지). 머리줄은 앞부분만 맞으면 된다."""
    lines, out, inside = text.replace("\r\n", "\n").split("\n"), [], False
    for l in lines:
        if l.startswith("## "):
            if inside:
                break
            inside = l[3:].strip().startswith(heading)
            continue
        if inside:
            out.append(l)
    return "\n".join(out)


def add_to_section(text: str, heading: str, line: str, header: list[str] | None = None) -> str:
    """절 끝에 한 줄을 넣는다. 절이 없으면 파일 끝에 만든다(header 가 있으면 표 머리까지). 줄바꿈 방식은 지킨다."""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(eol)
    start = next((i for i, l in enumerate(lines) if l.startswith("## ") and l[3:].strip().startswith(heading)), None)
    if start is None:
        while lines and lines[-1] == "":
            lines.pop()
        new = ["", f"## {heading}", ""]
        if header:
            new += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        return eol.join(lines + new + [line, ""])
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = range(start + 1, end)
    if line.startswith("|"):
        rows = [i for i in body if lines[i].strip().startswith("|")]
        if rows:
            lines.insert(rows[-1] + 1, line)
        else:
            lines[start + 1:start + 1] = ["", "| " + " | ".join(header or []) + " |",
                                          "|" + "---|" * len(header or []), line]
        return eol.join(lines)
    blank = next((i for i in body if lines[i].strip() == "-"), None)   # 템플릿의 빈 「- 」 자리
    if blank is not None:
        lines[blank] = line
        return eol.join(lines)
    filled = [i for i in body if lines[i].strip()]
    lines.insert((filled[-1] if filled else start) + 1, line)
    return eol.join(lines)


# ---------------------------------------------------------------- 훅

def parse_hooks(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise UsageError("[[hooks]] 는 표 배열이어야 한다")
    out: list[dict] = []
    for i, h in enumerate(raw, 1):
        where = f"[[hooks]] {i}번째"
        if not isinstance(h, dict):
            raise UsageError(f"{where}: 표가 아니다")
        on = h.get("on", "")
        if not HOOK_ON.match(on):
            raise UsageError(f"{where}: on 은 before:<단계> 또는 after:<단계> (단계: {', '.join(STAGES)}) — {on!r}")
        kinds = [k for k in HOOK_KINDS if h.get(k)]
        if len(kinds) != 1:
            raise UsageError(f"{where}: run · do · skill 중 정확히 하나를 쓴다")
        name = h.get("name") or f"{on}#{sum(1 for x in out if x['on'] == on) + 1}"
        if any(x["name"] == name for x in out):
            raise UsageError(f"{where}: 이름이 겹친다 — {name}")
        if "|" in name:
            raise UsageError(f"{where}: 이름에 | 는 쓸 수 없다")
        out.append({"name": name, "on": on, "kind": kinds[0], "body": str(h[kinds[0]]),
                    "ask": bool(h.get("ask", False)), "must_pass": bool(h.get("must_pass", False)),
                    "pack": str(h.get("pack", ""))})
    return out


def pack_file(prof: Profile, name: str) -> Path | None:
    for base in (prof.root / ".specloop" / "packs", SKILL_DIR / "packs"):
        p = base / name / "PACK.md"
        if p.exists():
            return p
    return None


def hook_vars(prof: Profile, cid: str, d: Path, loop: str) -> dict[str, str]:
    return {"change": cid, "branch": current_branch(prof.root), "ref": field(loop, "참조"),
            "dir": rel(prof, d), "root": str(prof.root), "skill": str(SKILL_DIR)}


def fill_hook(body: str, vars_: dict[str, str], shell: bool) -> str:
    def rep(m: re.Match) -> str:
        v = vars_.get(m[1])
        if v is None:
            return m[0]
        if shell and not SAFE_VAL.match(v):
            raise UsageError(f"{{{m[1]}}} 값을 셸 명령에 넣을 수 없다(공백·특수문자): {v!r}")
        return v
    return re.sub(r"\{(\w+)\}", rep, body)


def hook_state(loop: str) -> dict[str, dict]:
    """훅 이름 → 마지막 기록."""
    st: dict[str, dict] = {}
    for r in parse_table(loop, HOOK_LOG):
        if r.get("훅"):
            st[r["훅"]] = r
    return st


def log_hook(path: Path, name: str, result: str, note: str) -> None:
    t = read_text(path) or ""
    now = dt.datetime.now().isoformat(sep=" ", timespec="minutes")
    note = note.replace("|", "/").replace("\r", " ").replace("\n", " ")[:200]
    row = f"| {now} | {name} | {result} | {note} |"
    write_utf8(path, add_to_section(t, HOOK_LOG, row, ["시각", "훅", "결과", "메모"]))


# ---------------------------------------------------------------- 스펙 파싱

def spec_files(prof: Profile) -> list[Path]:
    o = prof.openspec
    if not o.exists():
        return []
    out = list((o / "specs").rglob("spec.md")) if (o / "specs").exists() else []
    if prof.changes.exists():
        for d in prof.changes.iterdir():
            if d.is_dir() and d.name != "archive":
                out += list(d.rglob("spec.md"))
    return sorted(out)


def parse_spec(prof: Profile, path: Path) -> list[dict]:
    """Requirement 목록. 델타 파일이면 op 에 ADDED/MODIFIED/REMOVED/RENAMED."""
    text = read_text(path) or ""
    reqs, cur, cur_scn, op = [], None, None, None
    for n, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        m = re.match(r"^###\s+Requirement:\s*(.+)$", line)
        if m:
            cur = {"name": m[1].strip(), "file": path, "line": n, "op": op, "plan": set(), "scenarios": []}
            reqs.append(cur); cur_scn = None
            continue
        if line.startswith("## "):
            mo = re.match(r"^##\s+(ADDED|MODIFIED|REMOVED|RENAMED)\b", line)
            op = mo[1] if mo else None
            cur = None
            continue
        if cur is None:
            continue
        m = re.match(r"^####\s+Scenario:\s*(.+)$", line)
        if m:
            sid = prof.re_scn.search(m[1])
            cur_scn = {"id": sid.group(0) if sid else None, "title": m[1].strip(), "line": n, "body": []}
            cur["scenarios"].append(cur_scn)
            continue
        if cur_scn is None:
            cur["plan"] |= set(prof.re_plan.findall(line))
        elif line.strip():
            cur_scn["body"].append(line.strip())
    return reqs


# ---------------------------------------------------------------- 기획 문서의 Scenario ([plan] scenario_source = plan | both)

def plan_files(prof: Profile) -> list[Path]:
    root = prof.plan_root
    if not root or not root.is_dir():
        return []
    out = []
    skip = {".git", "node_modules"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            p = Path(dirpath, fn)
            if match_any(p.relative_to(root).as_posix(), prof.plan_globs):
                out.append(p)
    return sorted(out)


def plan_texts(prof: Profile) -> list[tuple[Path, str]]:
    """기획 문서 (경로, 내용). [plan] ref 가 있으면 체크아웃 상태와 상관없이 그 ref 에서 읽는다 (git cat-file 한 번)."""
    if not prof.plan_ref:
        return [(f, read_text(f) or "") for f in plan_files(prof)]
    root = prof.plan_root
    if not root or not root.is_dir():
        return []
    ls = run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "-z", "--name-only", prof.plan_ref], root, check=False)
    if ls.returncode != 0:
        raise UsageError(f"[plan] ref '{prof.plan_ref}' 를 기획 저장소에서 못 찾았다 (git fetch?): {ls.stderr.strip()[-200:]}")
    names = [n for n in ls.stdout.split("\0") if n and match_any(n, prof.plan_globs)]
    if not names:
        return []
    req = "".join(f"{prof.plan_ref}:{n}\n" for n in names).encode("utf-8")
    p = subprocess.run(["git", "cat-file", "--batch"], cwd=str(root), input=req, capture_output=True)
    out, buf, pos = [], p.stdout, 0
    for n in names:
        nl = buf.index(b"\n", pos)
        head = buf[pos:nl].split()
        pos = nl + 1
        if len(head) < 3 or head[1] != b"blob":
            continue
        size = int(head[2])
        out.append((root / n, buf[pos:pos + size].decode("utf-8", "replace")))
        pos += size + 1
    return out


def parse_plan_scenarios(prof: Profile, path: Path, text: str | None = None) -> list[dict]:
    """Scenario 줄(`#### Scenario: …`, Gherkin `Scenario: …`, 키워드는 프로필) + 바로 위 태그 줄(`@ID`)에서 ID.

    본문은 Scenario 줄 다음부터 빈 줄·제목·태그·다음 Scenario 전까지.
    """
    lines = ((read_text(path) or "") if text is None else text).split("\n")
    out, tags, i = [], [], 0
    while i < len(lines):
        line = lines[i].rstrip("\r")
        s = line.strip()
        m = prof.re_plan_scn.match(line)
        if m:
            sid = prof.re_scn.search(" ".join(tags + [m[1]]))
            body, j = [], i + 1
            while j < len(lines) and not lines[j].strip() and not body:
                j += 1
            while j < len(lines):
                b = lines[j].strip()
                if not b or b.startswith(("#", "@", "```", "~~~")) or prof.re_plan_scn.match(lines[j]):
                    break
                body.append(b); j += 1
            merged = ""
            if getattr(prof, "re_merged", None) and len(body) <= 2:
                merged = next((b for b in body if prof.re_merged.search(b)), "")
            out.append({"id": sid.group(0) if sid else None, "title": m[1].strip(), "body": body,
                        "file": path, "line": i + 1, "merged": merged})
            tags, i = [], j
            continue
        if s.startswith("@"):
            tags.append(s)
        elif s:
            tags = []
        i += 1
    return out


def plan_scenarios(prof: Profile) -> dict[str, dict]:
    """기획 문서 Scenario ID → Scenario (처음 나온 것). 한 번 읽고 기억한다."""
    if getattr(prof, "_plan_scn", None) is None:
        idx: dict[str, dict] = {}
        for f, text in plan_texts(prof):
            for s in parse_plan_scenarios(prof, f, text):
                if s["id"]:
                    idx.setdefault(s["id"], s)
        prof._plan_scn = idx
    return prof._plan_scn


def cited_ids(prof: Profile, d: Path) -> set[str]:
    """change 폴더의 md(제안·설계·작업·델타·loop.md)에 적힌 Scenario ID. tc.md·review.md 는 생성물·대화라 뺀다."""
    out: set[str] = set()
    for f in d.rglob("*.md"):
        if f.name not in (TC, REVIEW):
            out |= scn_ids(prof, read_text(f) or "")
    return out


def scn_ids(prof: Profile, text: str) -> set[str]:
    """글 속 Scenario ID 전부 (정규식에 묶음이 있어도 전체 일치)."""
    return {m.group(0) for m in prof.re_scn.finditer(text)}


def all_requirements(prof: Profile) -> list[dict]:
    return [r for f in spec_files(prof) for r in parse_spec(prof, f)]


def change_scenarios(prof: Profile, d: Path) -> list[dict]:
    """change 델타가 추가·수정한 Scenario (REMOVED 제외)."""
    out = []
    for f in sorted(d.glob("specs/**/spec.md")):
        for r in parse_spec(prof, f):
            if r["op"] == "REMOVED":
                continue
            for s in r["scenarios"]:
                out.append({**s, "req": r["name"], "file": f, "op": r["op"]})
    return out


SAME_AS_BASE_HINT = ("기준본과 같은 Scenario(MODIFIED 로 옮겨 옴): 기존 시험의 이름이나 주석에 ID 를 달면 된다"
                     "(시험 동작은 그대로, 연결 검사는 안 건너뛴다)")


def unchanged_modified_ids(prof: Profile, d: Path) -> set[str]:
    """`## MODIFIED` 블록에 옮겨 온 Scenario 중 기준본(`openspec/specs/`)의 같은 Requirement 에 글자 그대로 같은 것의 ID.

    OpenSpec 은 MODIFIED 에 Requirement 전체를 옮겨 적게 해서 안 바꾼 Scenario 도 이 change 의 것으로 세어진다.
    진행 중 change 에서만 뜻이 있다: archive 뒤에는 기준본이 델타를 이미 합친 것이라 바꾼 Scenario 도 늘 같다.
    """
    out: set[str] = set()
    for f in sorted(d.glob("specs/**/spec.md")):
        base_file = prof.openspec / f.relative_to(d)
        if not base_file.is_file():
            continue
        base = {r["name"]: {scn_text(s) for s in r["scenarios"]} for r in parse_spec(prof, base_file)}
        for r in parse_spec(prof, f):
            if r["op"] == "MODIFIED":
                out |= {s["id"] for s in r["scenarios"] if s["id"] and scn_text(s) in base.get(r["name"], set())}
    return out


def rel(prof: Profile, p: Path) -> str:
    try:
        return p.resolve().relative_to(prof.root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


# ---------------------------------------------------------------- 가정

def scan_asm(prof: Profile, cid: str | None) -> list[dict]:
    """코드 속 TODO(ASM-…). 파일을 하나씩 열면 큰 저장소(Windows)에서 분 단위라 git grep 으로 찾는다."""
    found = []
    skip = (".specloop/", prof.openspec_rel.rstrip("/") + "/")
    p = run(["git", "grep", "-z", "-n", "-I", "--untracked", "-F", "TODO(ASM-"], prof.root, check=False)
    if p.returncode not in (0, 1):
        raise UsageError("git grep 실패: " + p.stderr.strip()[-300:])
    for rec in p.stdout.split("\n"):
        parts = rec.split("\0", 2)
        if len(parts) != 3:
            continue
        f, n, line = parts
        if f.startswith(skip):
            continue
        for m in ASM_RE.finditer(line.rstrip("\r")):
            k = m[1]
            if cid and k != cid:
                continue
            found.append({"id": f"ASM-{k}-{m[2]}", "change": k, "file": f, "line": int(n),
                          "text": m[3].strip().lstrip(":").strip()})
    return found


def asm_report(prof: Profile, cid: str | None, stage: str) -> tuple[list[str], list[str], dict]:
    errors, warns = [], []
    code = scan_asm(prof, cid)
    ids_ = {a["change"] for a in code} | ({cid} if cid else set())
    today = dt.date.today()
    pending_total = 0
    for k in sorted(ids_):
        loop = load_loop(prof, k)
        in_code = [a for a in code if a["change"] == k]
        if loop is None:
            if in_code:
                errors.append(f"{k}: 코드에 가정 {len(in_code)}건이 있는데 바퀴 기록이 없다 ({prof.changes / k / LOOP})")
            continue
        table = {r.get("ID", ""): r for r in parse_table(loop, "가정") if r.get("ID")}
        ids = set(table) | {a["id"] for a in in_code}
        live = {i for i in ids if table.get(i, {}).get("상태", "대기") not in ("기각",)}
        if len(live) > prof.asm_cap:
            errors.append(f"{k}: 가정 {len(live)}건 — 상한 {prof.asm_cap} 초과. 검토 문서를 먼저 낸다.")
        for a in in_code:
            where = f"{a['file']}:{a['line']}"
            if prof.grade(a["file"]) == "forbidden":
                errors.append(f"{a['id']} {where}: 가정 금지 경로에 가정")
            if "되돌리기" not in a["text"]:
                errors.append(f"{a['id']} {where}: 「되돌리기:」 없음")
            row = table.get(a["id"])
            if row is None:
                errors.append(f"{a['id']} {where}: loop.md 가정 표에 없음")
            elif row.get("상태") == "승인":
                warns.append(f"{a['id']} {where}: 승인됐는데 TODO 줄이 남아 있다")
            elif row.get("상태") == "기각":
                errors.append(f"{a['id']} {where}: 기각된 가정이 코드에 남아 있다")
        for i, row in table.items():
            st = row.get("상태", "대기") or "대기"
            if st in ("승인", "기각"):
                continue
            pending_total += 1
            d = parse_date(row.get("날짜", ""))
            if d and business_days_between(d, today) > prof.asm_expiry:
                warns.append(f"{i}: 만료({prof.asm_expiry}영업일 경과) — 새 바퀴 전에 처리")
            (errors if stage == "merge" else warns).append(f"{i}: 미승인 가정")
    return errors, warns, {"code": len(code), "pending": pending_total}


# ---------------------------------------------------------------- 테스트 결과 (JUnit XML)

def is_abs_glob(g: str) -> bool:
    """절대 경로 glob: 드라이브(C:/…), UNC(//host/…, \\\\host\\…), POSIX(/…). 저장소 밖 결과 폴더(WSL·CI 산출물)."""
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|[\\/])", g))


def rel_or_abs(root: Path, f: Path) -> str:
    try:
        return f.relative_to(root).as_posix()
    except ValueError:
        return f.as_posix()


BAD_RESULT_HINT = "읽지 않고 건너뛰었다. 결과를 만든 명령의 출력을 확인한다"
NOT_JUNIT = "JUnit 결과가 아님"
NOT_JUNIT_HINT = "읽지 않고 건너뛰었다. 시험 결과가 아니면 표면 results glob 을 좁힌다"


def bad_result_notes(count: dict) -> list[str]:
    """읽지 못한 결과 파일마다 경고 한 줄. 판정은 바꾸지 않는다 (그 파일이 없을 때와 같다)."""
    return [f"결과 파일 {f}: {why} — {NOT_JUNIT_HINT if why.startswith(NOT_JUNIT) else BAD_RESULT_HINT}"
            for f, why in count.get("bad_results", [])]


def load_results(root: Path, globs: list[str], bad: list[tuple[str, str]] | None = None) -> list[dict]:
    """bad: 읽지 못한 결과 파일 (경로, 이유) 를 여기에 더한다. 빈 파일, XML 로 안 읽힘, testcase 0개,
    JUnit 결과가 아님(testcase 가 없고 뿌리 요소가 testsuite, testsuites 가 아닌 XML. jacoco, lint 보고서 등)."""
    cases = []
    bad = [] if bad is None else bad
    rel_globs = [g for g in globs if not is_abs_glob(g)]
    files = [root / f for f in xml_files(root) if match_any(f, rel_globs)] if rel_globs else []
    for g in (g for g in globs if is_abs_glob(g)):
        files += sorted(Path(p) for p in globmod.glob(g.replace("\\", "/"), recursive=True) if p.endswith(".xml"))
    for f in files:
        try:
            if f.stat().st_size == 0:
                bad.append((rel_or_abs(root, f), "빈 파일"))
                continue
            tree = ET.parse(f)
        except ET.ParseError as e:
            bad.append((rel_or_abs(root, f), f"XML 로 읽히지 않음 ({e})"))
            continue
        except OSError as e:
            bad.append((rel_or_abs(root, f), f"열 수 없음 ({e.strerror or e})"))
            continue
        if next(tree.iter("testcase"), None) is None:
            tag = tree.getroot().tag.rsplit("}", 1)[-1]
            bad.append((rel_or_abs(root, f), "testcase 0개" if tag in ("testsuite", "testsuites")
                        else f"{NOT_JUNIT} (뿌리 요소 <{tag}>)"))
            continue
        for tc in tree.iter("testcase"):
            st = "pass"
            if tc.find("failure") is not None or tc.find("error") is not None:
                st = "fail"
            elif tc.find("skipped") is not None:
                st = "skip"
            ev = [p.get("value", "") for p in tc.iter("property") if p.get("name") == "evidence" and p.get("value")]
            cases.append({"name": tc.get("name", ""), "classname": tc.get("classname", ""), "status": st,
                          "evidence": ev, "source": rel_or_abs(root, f)})
    return cases


def xml_files(root: Path) -> list[str]:
    """결과 파일은 보통 gitignore 대상이라 디스크를 직접 훑는다."""
    out = []
    skip = {".git", "node_modules", ".gradle", ".idea"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            if fn.endswith(".xml"):
                out.append(Path(dirpath, fn).relative_to(root).as_posix())
    return out


# ---------------------------------------------------------------- TC 표 (Scenario ↔ 테스트 ↔ 결과)

def all_result_globs(prof: Profile, extra: list[str] | None) -> list[str]:
    """--results 는 프로필 results 에 더한다 (--only-results 면 대신)."""
    extra = list(extra or [])
    return extra if (prof.only_results and extra) else extra + prof.result_globs()


def tc_matrix(prof: Profile, cid: str, result_globs: list[str] | None) -> tuple[list[dict], dict, list[str]]:
    """한 바퀴의 TC 표. 행마다 Scenario · 종류 · 테스트 위치 · 결과.

    결과: 통과 / 실패 / skip / 미실행 / 테스트 없음 / 결과 없음 / 수동 대기 / 수동 확인
    """
    problems: list[str] = []
    no_id: list[str] = []
    d, archived = change_dir(prof, cid)
    loop = read_text(d / LOOP) if d and (d / LOOP).exists() else None
    names = prof.surface_names()
    rows: dict[str, dict] = {}
    if d:
        same_as_base = unchanged_modified_ids(prof, d) if not archived else set()
        for s in change_scenarios(prof, d):
            if not s["id"]:
                no_id.append(f"{rel(prof, s['file'])}:{s['line']} {s['title']}")
                continue
            if prof.layout == "multi" and not prof.is_spec_home:
                continue   # 멀티레포 코드 저장소는 loop.md 표에서 이 표면 것만
            rows[s["id"]] = {"id": s["id"], "title": s["title"], "body": s["body"], "surface": "", "kind": "자동",
                             "same_as_base": s["id"] in same_as_base}
    if loop:
        for r in parse_table(loop, "Scenario"):
            m = prof.re_scn.search(r.get("ID", ""))
            if not m:
                continue
            surf = r.get("표면", "")
            if prof.layout == "multi" and surf and surf not in names:
                rows.pop(m.group(0), None)
                continue
            row = rows.setdefault(m.group(0), {"id": m.group(0), "title": m.group(0), "body": []})
            row["surface"] = surf
            row["kind"] = "수동" if "수동" in r.get("자동/수동", "") else "자동"
            cell = r.get("화면", "").strip().upper()
            row["screenless"] = cell in NO          # 빈칸이나 칸 없는 옛 표는 화면 있는 것으로 본다
            row["need_tc"] = row["kind"] == "수동" or cell in YES
    merged: list[str] = []              # 합친·없앤 기획 Scenario (프로필 merged_pattern) — TC 대상 아님
    if d and prof.scn_source != "spec":   # 기획 문서 Scenario: change 가 ID 를 적은 것을 TC 대상으로
        plan = plan_scenarios(prof)
        for sid in sorted(cited_ids(prof, d)):
            if sid in plan and plan[sid].get("merged") and sid not in rows:
                merged.append(sid)
            elif sid in plan:
                row = rows.setdefault(sid, {"id": sid, "title": plan[sid]["title"], "body": plan[sid]["body"],
                                            "surface": "", "kind": "자동"})
                if not row.get("body"):
                    row["title"], row["body"] = f"{sid} {plan[sid]['title']}", plan[sid]["body"]
    if no_id:
        if prof.scn_required and prof.scn_source != "plan":
            problems.append(f"Scenario 머리줄에 ID 없음 {len(no_id)}개: " + " · ".join(no_id[:3])
                            + (" …" if len(no_id) > 3 else "") + " ([ids] scenario_required = false 면 경고만)")
    if d:
        problems += link_features(prof, d, rows)
    manual = {}
    if loop:
        for r in parse_table(loop, "수동 확인"):
            m = prof.re_scn.search(r.get("Scenario", "") or r.get("ID", ""))
            if m:
                ev = r.get("증거", "") or r.get("캡처", "")
                manual[m.group(0)] = (r.get("결과", "") or r.get("판정", ""), ev)
    count = link_tests(prof, rows, all_result_globs(prof, result_globs), manual)
    count["no_id"] = len(no_id)
    count["merged"] = len(merged)
    return [rows[k] for k in sorted(rows)], count, problems


# ---------------------------------------------------------------- TC 문서 (Scenario → 단계별 시나리오 .feature)
#
# 스펙이 정본이고 TC 문서는 스펙에서 나온다. 형식은 Gherkin 한 파일에 Scenario 하나.
#   @SCN-AUTH-0003 @spec-1a2b3c4d          ← Scenario ID · 원본 Scenario 지문 (스펙이 바뀌면 낡음)
#   Given/When/Then = 준비/조작/확인. 확인(Then)마다 바로 위 줄에 「# 근거: THEN 1」·「# 근거: 화면」.
#   「# 근거: 정책 필요」 = 스펙에 없는 기대값 → 관문 실패 (질문으로 올려 스펙을 먼저 고친다)
#   실행할 수 없으면 @막힘 태그 + 「# 막힘: 이유」.

def scn_text(s: dict) -> str:
    title = s["title"].replace(s["id"] or "", "").strip()
    body = [re.sub(r"\s+", " ", b.replace("**", "")).strip() for b in s["body"]]
    return "\n".join([title] + [b for b in body if b])


def scn_hash(s: dict) -> str:
    return hashlib.sha256(scn_text(s).encode("utf-8")).hexdigest()[:8]


STEP_DEFAULT = {"given": ["Given"], "when": ["When"], "then": ["Then"], "and": ["And"], "but": ["But"]}
_step_re: re.Pattern | None = None
_step_kind: dict[str, str] = {}


def set_step_keywords(extra: dict) -> None:
    """[plan] step_keywords = { then = ["그러면"], and = ["그리고"] } — 영어 기본에 더한다."""
    global _step_re, _step_kind
    _step_kind = {}
    for kind, words in STEP_DEFAULT.items():
        for w in list(words) + [x for x in (extra.get(kind) or []) if isinstance(x, str)]:
            _step_kind[w.lower()] = kind.upper()
    alt = "|".join(re.escape(w) for w in sorted(_step_kind, key=len, reverse=True))
    _step_re = re.compile(rf"^(?:\*\*)?({alt})(?:\*\*)?(?:\s+|$)(.*)", re.I)


set_step_keywords({})


def spec_parts(body: list[str]) -> list[tuple[str, str]]:
    """Scenario 본문 → [(GIVEN|WHEN|THEN, 문장)]. AND·BUT 은 바로 앞 갈래를 따른다.

    `- **THEN** …`(OpenSpec)도 `그러면 …`(Gherkin, 키워드는 [plan] step_keywords)도 읽는다.
    """
    out, cur = [], "WHEN"
    for b in body:
        t = re.sub(r"^[-*+]\s+", "", b.strip())
        m = _step_re.match(t) if _step_re else None
        if m:
            k = _step_kind.get(m[1].lower(), "")
            if k in ("GIVEN", "WHEN", "THEN"):
                cur = k
            t = m[2]
        t = t.replace("**", "").strip()
        if t:
            out.append((cur, t))
    return out


def parse_feature(text: str, sid: str, scn: dict | None) -> dict:
    """TC 문서 검사. state: 정상 · 낡음 · 형식 오류 · 막힘."""
    tags: list[str] = []
    steps: list[dict] = []
    errors: list[str] = []
    blocked, basis, kind, scns, in_doc = "", None, None, 0, False
    thens =[t for k, t in spec_parts(scn["body"]) if k == "THEN"] if scn else []
    for n, line in enumerate(text.split("\n"), 1):
        s = line.strip()
        if s.startswith('"""') or s.startswith("```"):
            in_doc = not in_doc
            continue
        if in_doc or not s or s.startswith("|"):
            continue
        if s.startswith("#"):
            m = re.match(r"#\s*근거\s*[:：]\s*(.+)$", s)
            if m:
                basis = (m[1].strip(), n)
            m = re.match(r"#\s*막힘\s*[:：]\s*(.+)$", s)
            if m:
                blocked = m[1].strip()
            continue
        if s.startswith("@"):
            tags += s.split()
            continue
        if s.startswith("Feature:"):
            continue
        if re.match(r"^(Scenario|Example):", s):
            scns += 1
            if not has_id(s, sid):
                errors.append(f"{n}행: Scenario 이름에 {sid} 가 없다")
            continue
        if re.match(r"^(Scenario Outline|Scenario Template|Background|Examples|Rule):", s):
            errors.append(f"{n}행: {s.split(':')[0]} 는 쓰지 않는다 — 파일 하나에 Scenario 하나, Given·When·Then 만")
            continue
        m = STEP_RE.match(s)
        if not m:
            errors.append(f"{n}행: Gherkin 단계가 아니다: {s[:40]}")
            continue
        kw, body = m[1], m[2].strip()
        if kw in STEP_KIND:
            kind = STEP_KIND[kw]
        elif kind is None:
            errors.append(f"{n}행: {kw} 앞에 Given·When·Then 이 없다")
            continue
        if re.fullmatch(r"\(.*\)", body):
            errors.append(f"{n}행: 빈칸이 남았다 {body}")
        step = {"kw": kw, "text": body, "kind": kind, "line": n, "basis": ""}
        if kind == "확인":
            if basis and basis[1] < n:
                step["basis"] = basis[0]
            else:
                errors.append(f"{n}행: 확인 단계 바로 위에 「# 근거: THEN n」(스펙) 또는 「# 근거: 화면」이 없다")
        basis = None
        steps.append(step)
    if f"@{sid}" not in tags:
        errors.append(f"태그 @{sid} 가 없다")
    if scns != 1:
        errors.append(f"Scenario 가 {scns}개 — 파일 하나에 하나")
    if not any(s["kind"] == "조작" for s in steps) or not any(s["kind"] == "확인" for s in steps):
        errors.append("When(조작)과 Then(확인)이 하나 이상씩 있어야 한다")
    covered: set[int] = set()
    for st in steps:
        b = st["basis"]
        if not b:
            continue
        if "정책" in b:
            errors.append(f"{st['line']}행: 스펙에 없는 기대값(정책 필요) — review.md 질문으로 올리고 스펙을 먼저 고친다")
        elif b != "화면":
            nums = [int(x) for x in re.findall(r"\d+", b)] if re.match(r"(?i)THEN\b", b) else []
            if not nums:
                errors.append(f"{st['line']}행: 근거는 「THEN n」·「화면」·「정책 필요」 중 하나: {b}")
            for x in nums:
                if not 1 <= x <= len(thens):
                    errors.append(f"{st['line']}행: 스펙에 THEN {x} 이 없다 (THEN {len(thens)}개)")
                covered.add(x)
    for i, t in enumerate(thens, 1):
        if i not in covered:
            errors.append(f"스펙 THEN {i} 을 확인하는 단계가 없다: {t}")
    stamp = next((t[len("@spec-"):] for t in tags if t.startswith("@spec-")), "")
    if not stamp:
        errors.append("원본 지문 태그 @spec-… 가 없다 (tc --stamp)")
    blocked = blocked or ("이유 없음" if "@막힘" in tags else "")
    if blocked and "@막힘" not in tags:
        errors.append("「# 막힘:」이 있으면 @막힘 태그도 단다")
    state = "형식 오류" if errors else ("낡음" if scn and stamp != scn_hash(scn) else ("막힘" if blocked else "정상"))
    return {"state": state, "errors": errors, "steps": steps, "blocked": blocked, "stamp": stamp,
            "copied": not errors and spec_copy(steps, scn)}


def feature_path(d: Path, sid: str) -> Path:
    return d / TC_DIR / f"{sid}.feature"


def archived_feature(prof: Profile, d: Path, sid: str) -> tuple[Path, str] | None:
    """앞서 archive 된 change 가 남긴 같은 Scenario 의 TC 문서 중 가장 최근 것(archive 폴더 이름의 날짜 순)과 그 글. 없으면 None.

    MODIFIED 로 옮겨 온 Scenario 는 이 change 의 Scenario 라 TC 문서가 없다고 세지만, 채운 문서는 앞 change 의 archive 폴더에만 있다.
    진행 중인 다른 change 의 tc/ 는 아직 정해지지 않은 문서라 보지 않는다. d 가 archive 된 change 면 그보다 앞선 archive 만 본다.
    빈 파일(공백뿐인 것 포함)이나 못 읽는 파일은 문서로 치지 않고 그보다 앞선 후보로 내려간다.
    """
    arch = prof.changes / "archive"
    if not arch.is_dir():
        return None
    hits = sorted(p for p in arch.iterdir()
                  if p.is_dir() and ARCHIVED_RE.match(p.name) and feature_path(p, sid).is_file()
                  and (d.parent != arch or p.name < d.name))
    for p in reversed(hits):
        f = feature_path(p, sid)
        text = read_text(f)
        if text and text.strip():
            return f, text
    return None


def archived_doc_fit(text: str, scn: dict) -> str:
    """가져올 archive TC 문서가 지금 Scenario 와 같은 뜻인가. 지문과 옛 「# 스펙 WHEN, THEN」 주석(가져오기 전, 옛 사본)으로만 본다.

    current: 지문이 지금 스펙과 같다(문장이 안 바뀐 Scenario).
    stale: 지문이 낡았고 옛 주석 문장 중 하나라도 지금 Scenario 의 WHEN, THEN 문장과 같다(일부만 바뀐 Scenario).
    no-notes: 지문이 낡았는데 문서에 「# 스펙 WHEN/THEN」 주석 줄이 없어 같은 뜻인지 못 가린다(옛 판 문서).
    other: 지문이 낡았고 옛 주석 문장이 지금 WHEN, THEN 문장과 하나도 안 겹친다(같은 ID 를 다른 뜻으로 다시 쓴 Scenario).
    """
    if parse_feature(text, scn["id"], scn)["stamp"] == scn_hash(scn):
        return "current"
    norm = lambda t: re.sub(r"\s+", " ", t).strip()
    old = {norm(t) for k, t in spec_notes_of(text) if k in ("WHEN", "THEN")}
    if not old:
        return "no-notes"
    now = {norm(t) for k, t in spec_parts(scn["body"]) if k in ("WHEN", "THEN")}
    return "other" if now and not old & now else "stale"


def link_features(prof: Profile, d: Path, rows: dict[str, dict]) -> list[str]:
    """rows 에 tc(TC 문서 검사 결과)를 붙인다. 스펙에 없는 Scenario 의 TC 문서는 문제로 돌려준다."""
    problems = []
    for sid, row in rows.items():
        row.setdefault("need_tc", False)
        p = feature_path(d, sid)
        row["tc"] = None
        if p.exists():
            scn = {"id": sid, "title": row["title"], "body": row["body"]} if row.get("body") else None
            row["tc"] = {**parse_feature(read_text(p) or "", sid, scn), "path": rel(prof, p)}
    if (d / TC_DIR).is_dir():
        for p in sorted((d / TC_DIR).glob("*.feature")):
            if p.stem not in rows:
                problems.append(f"스펙에 없는 Scenario 의 TC 문서: {rel(prof, p)} (지우거나 스펙에 Scenario 를 둔다)")
    return problems


def tc_doc_gaps(rows: list[dict]) -> tuple[list[str], list[str]]:
    """(관문 실패, 대기) — TC 문서가 필요한 Scenario 와 있는 TC 문서."""
    errs, waits = [], []
    for r in rows:
        tc = r.get("tc")
        if tc is None:
            if r.get("need_tc"):
                errs.append(f"{r['id']} TC 문서 없음 (tc --change <id> --scaffold 로 뼈대)")
            continue
        if tc["state"] == "형식 오류":
            errs += [f"{r['id']} TC 문서 {e}" for e in tc["errors"][:5]]
        elif tc["state"] == "낡음":
            errs.append(f"{r['id']} 스펙 Scenario 가 바뀌었다 — 주석이 옛 문장이면 tc --change <id> --scaffold 로 「# 스펙」 주석을 새 문장으로"
                        f" 바꾸고(단계, 지문은 그대로) 단계를 다시 맞춘 뒤 tc --stamp {r['id']}")
        elif tc["state"] == "막힘":
            waits.append(f"{r['id']} TC 문서 막힘: {tc['blocked']}")
    return errs, waits


def tc_doc_notes(rows: list[dict]) -> list[str]:
    """주의(관문은 통과) — When, Then 이 스펙 문장 그대로인 TC 문서."""
    return [f"{r['id']} TC 문서 When, Then 이 스펙 문장 그대로다 — 사람이 따라 할 단계, 눈으로 볼 결과로 다듬었나 본다"
            " (스펙 문장이 이미 그만큼 구체적이면 그대로 둔다)"
            for r in rows if (r.get("tc") or {}).get("copied")]


def feature_skeleton(cid: str, sid: str, scn: dict, spec_path: str, screenless: bool = False,
                     given: list[str] | None = None) -> str:
    """screenless: 화면 칸이 명시적 부정값인 수동 Scenario(채점 스크립트, 명령줄 도구). 조작과 확인 안내를 시험자가 하는 일로.
    given: 공통 준비 문장(--given). 있으면 Given 빈칸 대신 Given, And 줄로 넣는다."""
    parts = spec_parts(scn["body"])
    out = ["# specloop TC 문서 — 스펙 Scenario 에서 나왔다. 스펙이 정본이다.",
           f"# 스펙: {spec_path}",
           "# 스펙이 바뀌면 tc --scaffold 로 아래 「# 스펙」 줄을 새로 받고 단계를 다시 맞춘 뒤 tc --stamp."
           " 쓰는 법: references/core.md 「TC 문서」",
           f"@{sid} @spec-{scn_hash(scn)}",
           f"Feature: {cid}", "",
           f"  Scenario: {scn['title']}"]
    out += [f"    # 스펙 {k}: {t}" for k, t in parts]
    when = ("(조작: 시험자가 하는 일. 터미널 명령이나 장비 조작처럼 구체적으로)" if screenless
            else "(사용자 조작 — 화면에서 누르고 입력하는 말로)")
    then = ("(확인: 출력 값이나 파일 내용처럼 눈으로 확인할 결과)" if screenless
            else "(눈에 보이는 결과 — 문구·값·화면)")
    whens = [t for k, t in parts if k == "WHEN"]
    thens = [t for k, t in parts if k == "THEN"]
    # When, Then 은 스펙 문장을 초안으로 넣는다(그대로 두면 검사가 「스펙 문장 그대로」 주의). 준비는 스펙 밖 몫이라 빈칸
    if given:
        out += [f"    {'Given' if i == 0 else 'And'} {g}" for i, g in enumerate(given)]
    else:
        out += ["    Given (준비할 상태와 데이터 — 계정·값을 따옴표로 구체적으로)"]
    if whens:
        out += [f"    # When 초안은 스펙 문장이다. 사람이 따라 할 단계로 고쳐 쓴다 {when}"]
        out += [f"    {'When' if i == 0 else 'And'} {t}" for i, t in enumerate(whens)]
    else:
        out += [f"    When {when}"]
    if thens:
        out += [f"    # Then 초안은 스펙 문장이다. 눈으로 볼 결과로 고쳐 쓴다 {then}"]
    for i, t in enumerate(thens or [then], 1):
        out += [f"    # 근거: THEN {i}", f"    {'Then' if i == 1 else 'And'} {t}"]
    return "\n".join(out) + "\n"


def fill_given(text: str, given: list[str]) -> str:
    """TC 문서에서 Given 이 괄호 빈칸 그대로인 줄 하나(맨 앞)를 공통 준비 문장(Given, And 줄)으로 바꾼다(--scaffold --given).

    빈칸은 parse_feature 의 「빈칸이 남았다」와 같은 뜻이다(단계 본문이 괄호 하나로 통째로 감싸인 Given).
    사람이 채운 Given, 따옴표 세 개 안의 줄, 그 밖의 줄(지문, When, Then, 주석)은 바이트 그대로 두고,
    바꾸는 줄은 그 줄의 들여쓰기와 끝 문자(LF, CRLF)를 따른다. 채울 빈칸이 없으면 text 를 그대로 돌려준다.
    """
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)          # 줄 끝 문자를 붙여 나눈다(parse_feature 와 같이 \n 이 줄 끝)
    in_doc = False
    for i, ln in enumerate(lines):
        body = ln.rstrip("\r\n")
        s = body.strip()
        if s.startswith('"""') or s.startswith("```"):
            in_doc = not in_doc
            continue
        m = STEP_RE.match(s)
        if in_doc or not m or m[1] != "Given" or not re.fullmatch(r"\(.*\)", m[2].strip()):
            continue
        eol = ln[len(body):]
        indent = body[:len(body) - len(body.lstrip())]
        lines[i] = (eol or "\n").join(f"{indent}{'Given' if k == 0 else 'And'} {g}" for k, g in enumerate(given)) + eol
        return "".join(lines)
    return text


def spec_copy(steps: list[dict], scn: dict | None) -> bool:
    """When(조작)과 Then(확인) 단계가 모두 스펙 WHEN, THEN 문장 그대로인가. 그러면 TC 문서가 스펙보다 구체적이지 않다."""
    if not scn:
        return False
    norm = lambda t: re.sub(r"\s+", " ", t).strip()
    parts = spec_parts(scn["body"])
    spec = {"조작": {norm(t) for k, t in parts if k == "WHEN"}, "확인": {norm(t) for k, t in parts if k == "THEN"}}
    act = [s for s in steps if s["kind"] in spec]
    return bool(act) and all(norm(s["text"]) in spec[s["kind"]] for s in act)


SPEC_NOTE_RE = re.compile(r"^(\s*)#\s*스펙 (GIVEN|WHEN|THEN)\s*[:：]\s*(.*?)\s*$")     # 줄 끝 문자(\r\n)는 뺀 줄에 맞춘다


def spec_notes_of(text: str) -> list[tuple[str, str]]:
    """TC 문서의 「# 스펙 WHEN/THEN/GIVEN: 문장」 주석 → [(종류, 문장)]. 콜론은 반각, 전각 모두."""
    return [(m[2], m[3]) for l in text.split("\n") if (m := SPEC_NOTE_RE.match(l))]


def refresh_spec_notes(text: str, scn: dict) -> str:
    """TC 문서의 「# 스펙 WHEN/THEN」 주석(뼈대가 넣은 스펙 사본)만 지금 스펙 문장으로 바꾼다.

    단계, 태그, 지문은 건드리지 않는다(사람이 단계를 다시 맞췄다는 표시는 tc --stamp 몫).
    주석 줄이 하나도 없는 문서는 그대로 두고, 있는 종류(GIVEN, WHEN, THEN)만 다시 쓴다(사람이 지운 종류는 되살리지 않는다).
    주석 문장이 이미 지금 스펙과 같으면 모양(다른 줄 위로 옮김, 전각 콜론)이 달라도 건드리지 않는다.
    낡지 않은 문서(지문이 지금 스펙 지문과 같다)에서 주석 문장이 모두 지금 스펙 문장 중 하나이면 사람이 줄 일부를 지웠어도
    건드리지 않는다(되살리지 않는다). 낡음이거나 주석에 지금 스펙에 없는 문장이 있으면 다시 쓴다(옛 문장이 남은 문서를 고친다.
    이때는 있는 종류의 주석을 모두 지금 스펙 문장으로 맞추니 같은 종류에서 지운 줄은 돌아올 수 있다).
    주석 밖 줄은 바이트 그대로 두고, 다시 쓰는 주석 줄은 첫 주석 줄의 끝 문자(LF, CRLF)를 따른다.
    """
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)          # 줄 끝 문자를 붙여 나눈다(parse_feature 와 같이 \n 이 줄 끝)
    found = [(i, m) for i, l in enumerate(lines) if (m := SPEC_NOTE_RE.match(l.rstrip("\r\n")))]
    if not found:
        return text
    kinds = {m[2] for _, m in found}
    spec = spec_parts(scn["body"])
    want = [(k, t) for k, t in spec if k in kinds]
    have = [(m[2], m[3]) for _, m in found]
    if have == want:
        return text
    stamp = re.search(r"@spec-([0-9a-f]+)", text)
    if stamp and stamp[1] == scn_hash(scn) and set(have) <= set(spec):     # 낡지 않은 문서에서 사람이 줄 일부를 지운 것: 되살리지 않는다
        return text
    eol_of = lambda l: l[len(l.rstrip("\r\n")):]
    first, m0 = found[0]
    eol = eol_of(lines[first]) or next((e for e in map(eol_of, lines) if e), "\n")
    drop = {i for i, _ in found}
    rest = [l for i, l in enumerate(lines) if i not in drop]
    new = [f"{m0[1]}# 스펙 {k}: {t}{eol}" for k, t in want]
    return "".join(rest[:first] + new + rest[first:])


def report_spec_note_change(prof: Profile, p: Path, old: str, new: str, how: str) -> None:
    """바뀐 「# 스펙」 주석 문장을 전, 지금으로 보인다(--scaffold 와 --stamp 가 같이 쓴다)."""
    before, after = spec_notes_of(old), spec_notes_of(new)
    print(f"  스펙 주석: {rel(prof, p)} ({how})")
    for k, t in before:
        if (k, t) not in after:
            print(f"      전: {t}")
    for k, t in after:
        if (k, t) not in before:
            print(f"      지금: {t}")


SPEC_PATH_RE = re.compile(r"^(\s*#\s*스펙\s*[:：]\s*)(\S.*?)\s*$")     # 머리 주석 「# 스펙: <델타 경로>」(뼈대가 쓴다). 줄 끝 문자는 뺀 줄에 맞춘다


def spec_path_line(lines: list[str]) -> tuple[int, re.Match] | None:
    """TC 문서 머리(맨 앞의 빈 줄, `#` 주석, `@` 태그 줄이 이어지는 곳)에서 「# 스펙: <경로>」 줄 하나. Feature 줄부터는 보지 않는다.
    「# 스펙 WHEN: 문장」 주석은 꼴이 달라 잡히지 않는다."""
    for i, ln in enumerate(lines):
        body = ln.rstrip("\r\n")
        s = body.strip()
        if s and not s.startswith(("#", "@")):
            return None
        if m := SPEC_PATH_RE.match(body):
            return i, m
    return None


def spec_path_of(text: str) -> str | None:
    """TC 문서 머리 주석 「# 스펙: <델타 경로>」의 경로. 없으면 None."""
    hit = spec_path_line(re.findall(r"[^\n]*\n|[^\n]+", text))
    return hit[1][2] if hit else None


def refresh_spec_path(text: str, spec_path: str) -> str:
    """TC 문서 머리 주석 「# 스펙: <델타 경로>」(뼈대가 넣은 경로)를 지금 Scenario 가 있는 델타 경로로 바꾼다.

    스펙 델타 파일을 다른 capability 폴더로 옮기면 뼈대가 쓴 옛 경로가 남는 것을 고친다. 그 줄만 바꾸고 지문, 단계, 그 밖 줄은
    바이트 그대로 두며, 바꾸는 줄은 제 끝 문자(LF, CRLF)를 지킨다. 경로가 이미 같으면 text 를 그대로 돌려준다.
    머리에 그 줄이 없는 문서(사람이 지운 문서, Feature 줄 뒤에 같은 꼴 줄만 있는 문서)에는 새로 넣지 않는다(주석 갱신과 같은 규칙).
    """
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)          # 줄 끝 문자를 붙여 나눈다(parse_feature 와 같이 \n 이 줄 끝)
    hit = spec_path_line(lines)
    if not hit or hit[1][2] == spec_path:
        return text
    i, m = hit
    eol = lines[i][len(lines[i].rstrip("\r\n")):]
    lines[i] = f"{m[1]}{spec_path}{eol}"
    return "".join(lines)


def report_spec_path_change(prof: Profile, p: Path, old: str, new: str) -> None:
    """바뀐 머리 주석 경로를 전, 지금으로 보인다(--scaffold). 지문과 단계는 안 바뀌니 stamp 안내는 붙이지 않는다."""
    print(f"  스펙 경로: {rel(prof, p)} (머리 주석 「# 스펙:」, 지문과 단계는 그대로)")
    print(f"      전: {spec_path_of(old)}")
    print(f"      지금: {spec_path_of(new)}")


def stamp_feature(text: str, h: str) -> str:
    if re.search(r"@spec-[0-9a-f]+", text):
        return re.sub(r"@spec-[0-9a-f]+", f"@spec-{h}", text, count=1)
    return re.sub(r"^(\s*)(@\S[^\r\n]*)(?=\r?$)", rf"\1\2 @spec-{h}", text, count=1, flags=re.M)     # CRLF 줄도 \r 앞에 붙인다


def latest_features(prof: Profile) -> dict[str, Path]:
    """Scenario ID → 가장 최근 TC 문서 (진행 중 change 가 아카이브보다 앞선다). 회귀 QA 용."""
    out: dict[str, Path] = {}
    arch = prof.changes / "archive"
    dirs = sorted(p for p in arch.iterdir() if p.is_dir()) if arch.is_dir() else []
    dirs += sorted(p for p in prof.changes.iterdir() if p.is_dir() and p.name != "archive") if prof.changes.is_dir() else []
    for d in dirs:
        for p in (d / TC_DIR).glob("*.feature") if (d / TC_DIR).is_dir() else []:
            out[p.stem] = p
    return out


MANUAL = [   # 수동 확인 「결과」 칸 → (tc 결과, 셈)
    (("P", "PASS", "통과", "OK", "○", "O"), "수동 통과", "pass"),
    (("F", "FAIL", "실패", "×", "X"), "수동 실패", "fail"),
    (("B", "막힘", "BLOCKED"), "수동 막힘", "unrun"),
    (("N/A", "NA", "제외", "범위", "범위밖"), "수동 제외", "pass"),
]


def manual_result(v: str) -> tuple[str, str]:
    v = (v or "").strip()
    if not v:
        return "수동 대기", "unrun"
    for keys, res, cnt in MANUAL:
        if v.upper() in keys or v.split()[0].upper() in keys:
            return res, cnt
    return "수동 확인", "pass"          # 자유 서술 ("확인함 — 홍길동") 은 확인으로 본다


def link_tests(prof: Profile, rows: dict[str, dict], rglobs: list[str],
               manual: dict[str, tuple[str, str]] | None = None) -> dict:
    """rows(Scenario ID → 행)에 테스트 위치·결과·증거를 채운다. 행에 kind(자동/수동)가 있어야 한다.

    테스트 파일에 ID 가 없어도 결과(JUnit) 이름에 ID 가 있으면 연결된 것으로 본다 (E2E 실행기).
    manual: Scenario ID → (「수동 확인」 결과, 증거).
    """
    manual = manual or {}
    hits: dict[str, list[str]] = {}
    any_id = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(s) for s in sorted(rows, key=len, reverse=True))
                        + r")(?![A-Za-z0-9])") if rows else None
    for f in (f for f in all_files(prof.root) if match_any(f, prof.test_globs())) if any_id else []:
        t = read_text(prof.root / f) or ""
        for n, line in enumerate(t.split("\n"), 1):
            for sid in dict.fromkeys(m[1] for m in any_id.finditer(line)):
                hits.setdefault(sid, []).append(f"{f}:{n}")
    bad: list[tuple[str, str]] = []
    cases = load_results(prof.root, rglobs, bad) if rglobs else []
    count = {"pass": 0, "fail": 0, "unrun": 0, "missing": 0, "human": 0}
    for sid, row in sorted(rows.items()):
        row["tests"], row["evidence"] = hits.get(sid, []), []
        res, ev = manual.get(sid, ("", ""))
        if row["kind"] == "수동":
            row["result"], c = manual_result(res)
            row["evidence"] = [ev] if ev else []
            count[c] += 1
            continue
        matched = [c for c in cases if has_id(c["name"], sid) or has_id(c["classname"], sid)]
        if not matched and row["tests"]:
            stems = {Path(h.rsplit(":", 1)[0]).stem.split(".")[0] for h in row["tests"]}
            matched = [c for c in cases if c["classname"].split(".")[-1] in stems]
        if not row["tests"]:
            row["tests"] = sorted({f"(결과) {c['source']}" for c in matched})
        row["evidence"] = [e for c in matched for e in c["evidence"]]
        sts = [c["status"] for c in matched]
        if not row["tests"]:
            row["result"] = "테스트 없음"; count["missing"] += 1
            if res:      # 사람이 손으로 본 결과는 따로 센다. 테스트를 대신하지 않는다 (그러려면 Scenario 를 수동으로)
                row["result"] += f" · 사람 확인 {res}"
                row["evidence"] = [ev] if ev else []
                count["human"] += 1
        elif not cases:
            row["result"] = "결과 없음"; count["unrun"] += 1
        elif not sts:
            row["result"] = "미실행"; count["unrun"] += 1
        elif "fail" in sts:
            row["result"] = "실패"; count["fail"] += 1
        elif all(s == "skip" for s in sts):
            row["result"] = "skip"; count["unrun"] += 1
        else:
            row["result"] = "통과"; count["pass"] += 1
    count["cases"] = len(cases)
    count["result_files"] = sorted({c["source"] for c in cases})
    count["bad_results"] = sorted(set(bad))
    return count


def render_tc(cid: str, rows: list[dict], count: dict, rev: str) -> str:
    out = [f"# TC — {cid}", "",
           f"> `specloop tc` 가 스펙·테스트·실행 결과에서 생성한다. 손으로 고치지 않는다. "
           f"(생성 {dt.date.today().isoformat()} · 리비전 {rev or '-'})", "",
           f"통과 {count['pass']} · 실패 {count['fail']} · 미실행 {count['unrun']} · 테스트 없음 {count['missing']}", "",
           "| Scenario | 내용 | 표면 | 종류 | TC 문서 | 테스트 | 결과 |" + (" 증거 |" if any(r.get("evidence") for r in rows) else ""),
           "|---|---|---|---|---|---|---|" + ("---|" if any(r.get("evidence") for r in rows) else "")]
    with_ev = any(r.get("evidence") for r in rows)
    for r in rows:
        title = r["title"].replace(r["id"], "").strip() or "-"
        steps = " / ".join(b.lstrip("- ").replace("**", "") for b in r["body"][:4])
        what = f"{title}<br>{steps}" if steps else title
        tests = "<br>".join(f"`{t}`" for t in r["tests"][:3]) or "-"
        tc = r.get("tc")
        if tc:
            doc = f"`{TC_DIR}/{r['id']}.feature` {len(tc['steps'])}단계" + ("" if tc["state"] == "정상" else f" · {tc['state']}")
            doc += " · 스펙 그대로" if tc.get("copied") else ""
        else:
            doc = "없음" if r.get("need_tc") else "-"
        line = (f"| {r['id']} | {what.replace('|', '/')} | {r['surface'] or '-'} | {r['kind']} | {doc} | {tests}"
                f" | {r['result']} |")
        if with_ev:
            line += " " + ("<br>".join(f"`{e}`" for e in r.get("evidence", [])[:3]) or "-") + " |"
        out.append(line)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 명령

def surface_id_tests(prof: Profile) -> dict[str, tuple[int, int]]:
    """표면 → (테스트 파일 수, 그중 Scenario ID 를 적은 파일 수)."""
    out = {}
    files = all_files(prof.root)
    for s in prof.surfaces:
        tf = [f for f in files if match_any(f, s.get("tests", []))]
        n = sum(1 for f in tf if prof.re_scn.search(read_text(prof.root / f) or ""))
        out[s.get("name", "?")] = (len(tf), n)
    return out


OUTSIDE_TAIL = {
    "tests": "다른 저장소의 시험은 그 저장소에 프로필을 두거나(멀티레포), 결과를 JUnit XML 로 "
             ".specloop/results/ 나 results 절대 경로에 둔다 (profile.md 「시험이 다른 저장소에 있을 때」)",
    "behavior": "다른 저장소의 동작 파일은 그 저장소의 프로필(멀티레포)에서 본다 (profile.md 「시험이 다른 저장소에 있을 때」)",
    "results": "저장소 밖 결과 폴더는 `../` 로 시작하는 상대 경로가 아니라 절대 경로로 쓴다 "
               "(profile.md 「시험이 다른 저장소에 있을 때」)",
}


def outside_repo_globs(prof: Profile) -> list[str]:
    """표면 tests, behavior glob 은 저장소 안 파일(git 이 아는 것)만 본다. `../` 나 절대 경로는 조용히 0건이 된다.
    results 는 절대 경로를 읽으므로(`load_results`) `../` 로 시작하는 상대 glob 만 0건이 된다."""
    out = []
    for s in prof.surfaces:
        for key, tail in OUTSIDE_TAIL.items():
            for g in s.get(key, []):
                if (key != "results" and is_abs_glob(g)) or re.match(r"^\.\.(?:[\\/]|$)", g):
                    out.append(f"표면 {s.get('name', '?')}: {key} glob '{g}' 는 저장소 밖을 가리킨다: "
                               f"이 glob 은 저장소 안 파일만 봐서 0건이다. {tail}")
    return out


def cmd_doctor(prof: Profile, a) -> int:
    errs, warns = [], []
    print(f"프로필: {prof.name} · {prof.layout} · {prof.strength}"
          + (f" · 덮어쓰기: {', '.join(prof.overrides)}" if prof.overrides else ""))
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 11):
        errs.append("Python 3.11 이상이 필요하다 (tomllib). Windows 는 py -3.11")
    warns += [f"프로필: {w}" for w in prof.warnings]
    if prof.scn_source != "spec":
        n = len(plan_scenarios(prof))
        print(f"Scenario 정본: {prof.scn_source} · 기획 문서 Scenario {n}")
        if n == 0:
            warns.append("기획 문서에서 Scenario 를 하나도 못 찾았다 ([plan] globs·scenario_keywords, [ids] scenario 확인)")
    print(f"스펙 집: {prof.spec_home} {'(이 저장소)' if prof.is_spec_home else '(외부)'}")
    exe = shutil.which("openspec")
    if exe is None:
        errs.append("openspec CLI 없음 — specloop 는 OpenSpec 위에서만 돈다 (npm i -g @fission-ai/openspec)")
    else:
        v = run(["openspec", "--version"], prof.root, check=False, shell=True).stdout.strip()
        print(f"openspec: {v}")
    if not prof.spec_home.exists():
        errs.append(f"스펙 집 경로 없음: {prof.spec_home}")
    elif not prof.openspec.exists():
        errs.append(f"openspec 폴더 없음: {prof.openspec} (openspec init 필요)")
    if prof.layout == "multi" and not prof.is_spec_home and not prof.lock_file:
        warns.append("멀티레포 코드 저장소인데 spec.lock_file 이 비었다")
    if prof.plan_root and not prof.plan_root.exists():
        warns.append(f"기획 경로 없음: {prof.plan_root}")
    elif prof.plan_root and (prof.plan_root / ".git").exists():
        head = git(prof.plan_root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
        sha = git(prof.plan_root, "rev-parse", "--short", "HEAD", check=False).strip()
        if prof.plan_ref:
            ref = git(prof.plan_root, "rev-parse", "--short", prof.plan_ref, check=False).strip()
            print(f"기획: {prof.plan_ref} ({ref or '없음'}) 에서 읽음 · 체크아웃은 {head}@{sha}")
            if not ref:
                errs.append(f"[plan] ref '{prof.plan_ref}' 가 기획 저장소에 없다 (git fetch?)")
        else:
            print(f"기획: 체크아웃 {head}@{sha} 을 읽음 (정본 브랜치로 고정하려면 [plan] ref)")
    if prof.tracker:
        print(f"트래커 어댑터: {prof.tracker.get('kind', '?')}" + (f" ({prof.tracker['adapter']})" if prof.tracker.get("adapter") else ""))
        ad = prof.tracker.get("adapter")
        if ad and not (prof.root / ad).exists():
            errs.append(f"트래커 어댑터 파일 없음: {ad}")
    for k in prof.stages:
        print(f"단계 교체 {k}: {prof.stage_use(k)}")
    for h in prof.hooks:
        if h["pack"] and pack_file(prof, h["pack"]) is None:
            errs.append(f"훅 {h['name']}: 팩 '{h['pack']}' 의 PACK.md 가 없다 (.specloop/packs/ 또는 스킬 packs/)")
    if prof.hooks:
        print(f"훅 {len(prof.hooks)} (" + ", ".join(f"{h['name']}@{h['on']}" for h in prof.hooks) + ")")
    if not prof.surfaces:
        errs.append("[[surfaces]] 가 하나도 없다")
    for s in prof.surfaces:
        r = prof.root / s.get("root", ".")
        if not r.exists():
            errs.append(f"표면 {s.get('name')} 경로 없음: {r}")
        print(f"표면 {s.get('name')}: {s.get('root')}{'' if r.exists() else '  ← 경로 없음'}"
              f" · 동작 glob {len(s.get('behavior', []))} · 테스트 glob {len(s.get('tests', []))}")
    for w in outside_repo_globs(prof):
        warns.append(w)
    files = all_files(prof.root)
    for name, (nf, ni) in surface_id_tests(prof).items():
        print(f"표면 {name}: 테스트 파일 {nf} · Scenario ID 를 적은 파일 {ni}")
        if nf and not ni:
            warns.append(f"표면 {name}: Scenario ID 를 적은 테스트가 0 — 이 표면에서 구현한 Scenario 는 전부 「테스트 없음」으로 나온다")
    nb = sum(1 for f in files if match_any(f, prof.behavior_globs()))
    beh = [f for f in files if match_any(f, prof.behavior_globs())]
    for g in GRADE_ORDER:
        n = sum(1 for f in files if prof.grade(f) == g)
        nbg = sum(1 for f in beh if prof.grade(f) == g)
        ratio = f" · 동작 파일의 {nbg * 100 // len(beh)}%" if beh else ""
        print(f"등급 {g}: 패턴 {len(prof.grades[g])} · 해당 파일 {n}{ratio}")
        if g == "forbidden" and beh and nbg * 2 > len(beh):
            warns.append(f"동작 파일의 {nbg * 100 // len(beh)}% 가 가정 금지(forbidden)다 — 거의 모든 작업이 멈춰서 묻게 된다. 패턴을 좁힌다")
    nt = sum(1 for f in files if match_any(f, prof.test_globs()))
    print(f"동작 파일 {nb} · 테스트 파일 {nt} · 진행 중 바퀴 {len(active_loops(prof))}")
    if nb == 0:
        warns.append("동작 파일 glob 에 걸리는 파일이 0 — G2 가 아무것도 못 잡는다")
    if nt == 0:
        warns.append("테스트 파일 glob 에 걸리는 파일이 0")
    for w in warns:
        print(f"주의: {w}")
    for e in errs:
        print(f"오류: {e}")
    return 1 if errs else 0


def fill_template(name: str, **kw) -> str:
    t = (TEMPLATES / name).read_text(encoding="utf-8")
    for k, v in kw.items():
        t = t.replace("{" + k + "}", v)
    return t


def blockers(prof: Profile) -> list[str]:
    out = []
    today = dt.date.today()
    for d in active_loops(prof):
        t = read_text(d / LOOP) or ""
        hf = field(t, "핫픽스")
        due = parse_date(hf) if hf.startswith("예") else None
        if due and today > due:
            out.append(f"{d.name}: 핫픽스 사후 정리 기한({due}) 지남")
        for r in parse_table(t, "가정"):
            if (r.get("상태") or "대기") in ("승인", "기각"):
                continue
            dd = parse_date(r.get("날짜", ""))
            if dd and business_days_between(dd, today) > prof.asm_expiry:
                out.append(f"{r.get('ID')}: 가정 만료")
    return out


def cmd_new(prof: Profile, a) -> int:
    cid = a.change
    if not CHANGE_RE.fullmatch(cid):
        raise UsageError(f"change id 는 OpenSpec 처럼 kebab-case 로: {cid} (예: add-login-lock)")
    if not prof.is_spec_home:
        raise UsageError(f"바퀴 기록은 스펙 집에 만든다: {prof.spec_home}")
    if not prof.openspec.exists():
        raise UsageError(f"openspec 폴더가 없다: {prof.openspec} (openspec init)")
    d = prof.changes / cid
    if (d / LOOP).exists():
        print(f"이미 있다: {d / LOOP}")
        return 0
    b = blockers(prof)
    if b and not a.force:
        print("새 바퀴 전에 처리할 것:")
        for x in b:
            print(f"  - {x}")
        print("(먼저 처리하거나 --force)")
        return 1
    if not (d / "proposal.md").exists():
        print(f"주의: {d / 'proposal.md'} 가 없다 — change 본문은 OpenSpec propose 로 만든다")
    d.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    write_utf8(d / LOOP, fill_template(LOOP, ID=cid, TITLE=a.title or "", DATE=today, REF=a.ref or "-"))
    write_utf8(d / REVIEW, fill_template(REVIEW, ID=cid))
    print(f"만듦: {d / LOOP}")
    print(f"만듦: {d / REVIEW}")
    return 0


def cmd_hotfix(prof: Profile, a) -> int:
    d = prof.changes / a.change
    if not (d / LOOP).exists():
        a.force, a.title, a.ref = True, a.title or "핫픽스", getattr(a, "ref", None)
        if cmd_new(prof, a) != 0:
            return 1
    p = d / LOOP
    due = add_business_days(dt.date.today(), a.days or prof.hotfix_days)
    write_utf8(p, set_field(read_text(p) or "", "핫픽스", f"예, 사후 정리 기한 {due.isoformat()}"))
    print(f"{a.change}: 핫픽스 등록, 사후 정리 기한 {due}")
    return 0


# 의견 불릿: `-`, `*`, `+`, `1.`, `1)` 은 뒤에 공백이 있을 때만(`**굵게**`, `-1` 같은 글과 가르려고), 한국어 입력에 흔한 `•`, `·`, `ㆍ`, `‣`, `▪`, `◦`, `○`,
# `※`, `(1)`, `①` 은 공백 없이 붙여도 불릿이다
OPINION_BULLET_RE = re.compile(r"(?:[-*+]|\d+[.)])\s+(.*)|(?:[•·ㆍ‣▪◦○※]|\(\d+\)|[①-⑳])\s*(.+)")
OPINION_DEEPER = 2      # 첫 하위 불릿보다 이만큼(칸) 이상 더 들여쓴 불릿만 「더 깊은 불릿」(앞 건에 붙는다). 한 칸 어긋난 것은 형제
OPINION_SHOWN = 10      # stage 4-align 이 센 의견을 한 줄씩 보이는 건수. 넘으면 「… 외 n건」


def review_opinions(body: str, runs: list[int] | None = None) -> list[str]:
    """「의견」 절 본문 → 의견 목록 (한 건을 한 줄로 이은 글). 세는 법은 templates/review.md 「의견」 안내와 같다.

    한 건 = 들여쓰지 않은 불릿(OPINION_BULLET_RE: `- `, `* `, `1. `, `·`, `•`, `※`, `(1)`, `①` 등) 하나. 그 아래 들여쓴 하위 불릿이 있으면 머리는
    묶음 제목이라 세지 않고 하위 불릿을 하나씩 센다. 하위 불릿의 수준은 첫 하위 불릿이 정하고(탭은 4칸), 그보다 2칸 이상 더 들여쓴 불릿과 불릿 아닌
    이어 쓴 줄은 앞 건에 붙는다(한 칸 어긋나거나 4칸과 2칸이 섞인 것은 형제). 불릿 없는 글은 빈 줄로 나뉜 문단 하나가 한 건. 주석과 `>` 인용 줄은 세지 않는다.
    runs 를 주면 불릿 없이 빈 줄 없이 이어진 줄이 둘 이상이라 한 건으로 센 문단의 줄 수를 거기에 더한다(의견마다 불릿이나 빈 줄로 나누지 않았을 수 있다).
    """
    items: list[dict] = []     # {"head": [글], "subs": [[글]], "ind": 첫 하위 불릿 들여쓰기, "para": 불릿 없는 문단}
    blank = True
    new = lambda head, para=False: {"head": head, "subs": [], "ind": None, "para": para}
    for raw in re.sub(r"<!--.*?-->", "", body, flags=re.S).split("\n"):
        s = raw.strip()
        if not s:
            blank = True
            continue
        if s.startswith(">"):
            continue
        ind = len(raw.expandtabs(4)) - len(raw.expandtabs(4).lstrip())
        m = OPINION_BULLET_RE.match(s)
        cur = items[-1] if items else None
        if m and ind == 0:
            items.append(new([m[m.lastindex]]))
        elif m:
            if cur is None:                       # 머리 없이 들여쓴 불릿으로 시작
                cur = new([])
                items.append(cur)
            if cur["ind"] is None:
                cur["ind"] = ind
            if ind < cur["ind"] + OPINION_DEEPER:
                cur["subs"].append([m[m.lastindex]])
            else:
                cur["subs"][-1].append(s)
        elif cur is None or (blank and ind == 0):
            items.append(new([s], para=True))
        else:
            (cur["subs"][-1] if cur["subs"] else cur["head"]).append(s)
        blank = False
    out = []
    for it in items:
        if runs is not None and it["para"] and not it["subs"] and len(it["head"]) >= 2:
            runs.append(len(it["head"]))
        out += [" ".join(x) for x in it["subs"]] if it["subs"] else [" ".join(it["head"])]
    return out


def review_items(review: str, runs: list[int] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """review.md → ([(질문, 답)], [의견 한 건씩]). runs 는 review_opinions 와 같다."""
    qs = []
    for m in re.finditer(r"^###\s+(Q\d+[^\n]*)\n(.*?)(?=^###\s|^##\s|\Z)", review.replace("\r\n", "\n"), re.M | re.S):
        ans = re.search(r"^\s*-\s*\*\*답:\*\*[ \t]*([^\n]*)", m[2], re.M)
        qs.append((m[1].strip(), ans[1].strip() if ans else ""))
    return qs, review_opinions(section(review, "의견"), runs)


def stage_gaps(prof: Profile, cid: str, code: str, results: list[str] | None,
               notes: list[str] | None = None) -> list[str]:
    """그 단계의 끝 조건 중 못 채운 것. 기계로 확인할 수 있는 것만 본다 (references/stages.md 「끝 조건」).

    notes: 끝 조건은 아니지만 보여 줄 주의 (읽지 못한 결과 파일). 여기에 더한다.
    """
    d, archived = change_dir(prof, cid)
    loop = read_text(d / LOOP) or ""
    gaps: list[str] = []

    def tc_gaps(allow_manual_wait: bool) -> None:
        rows, count, problems = tc_matrix(prof, cid, results)
        gaps.extend(problems)
        if notes is not None:
            notes.extend(n for n in bad_result_notes(count) if n not in notes)
        doc_errs, _ = tc_doc_gaps(rows)          # 막힘은 수동 대기처럼 기다릴 수 있다
        gaps.extend(doc_errs)
        if notes is not None:
            notes.extend(n for n in tc_doc_notes(rows) if n not in notes)
        for r in rows:
            res = r["result"]
            if res in ("수동 대기", "수동 막힘") and allow_manual_wait:
                continue
            if res not in ("통과", "수동 통과", "수동 확인", "수동 제외"):
                gaps.append(f"TC {r['id']}: {res}")

    if code == "1-start":
        if shutil.which("openspec") is None:
            gaps.append("openspec CLI 없음 — validate 판정 불가")
        elif not archived:
            p = run(["openspec", "validate", cid, "--strict", "--no-interactive"], prof.spec_home, check=False, shell=True)
            if p.returncode != 0:
                gaps.append("openspec validate --strict 실패: " + (p.stdout + p.stderr).strip()[-500:])
        if prof.scn_required and prof.scn_source != "plan":
            gaps += [f"Scenario 머리줄에 ID 없음: {s['title']}" for s in change_scenarios(prof, d) if not s["id"]]
        for r in parse_table(loop, "결정 필요"):
            if r.get("등급", "") in ("forbidden", "가정 금지") and (r.get("상태") or "대기") in ("대기", ""):
                gaps.append(f"가정 금지 결정에 답이 없다: #{r.get('#', '?')} {r.get('무엇을 정하나', '')}")
    elif code == "2-build":
        tc_gaps(allow_manual_wait=True)
        errs, _, _ = asm_report(prof, cid, "build")
        gaps += [f"가정 {e}" for e in errs]
    elif code == "3-review":
        rv = read_text(d / REVIEW) or ""
        if not field_or_sub(rv, "무엇을 만들었나"):
            gaps.append("review.md 「보고」의 「무엇을 만들었나」가 비었다")
        if "(무엇을 정하나)" in rv:
            gaps.append("review.md 질문이 템플릿 그대로다 (질문이 없으면 Q 절을 지운다)")
    elif code == "4-align":
        runs: list[int] = []
        qs, opinions = review_items(read_text(d / REVIEW) or "", runs)
        gaps += [f"review.md {q}: 답이 없다" for q, ans in qs if not ans]
        need = sum(1 for _, ans in qs if ans) + len(opinions)
        have = len(parse_table(loop, "반영 기록"))
        if have < need:
            gaps.append(f"「반영 기록」 {have}행 < 받은 답·의견 {need}건 — 하나씩 어디에 반영했는지 적는다")
        if opinions and notes is not None:      # 멈출 때도 통과할 때도: 무엇을 한 건으로 셌나 반영 기록과 하나씩 맞춰 보게 의견마다 한 줄(번호)로 보인다
            shown = [f"  {i}. 「{o[:40]}{'…' if len(o) > 40 else ''}」" for i, o in enumerate(opinions[:OPINION_SHOWN], 1)]
            if len(opinions) > OPINION_SHOWN:
                shown.append(f"  … 외 {len(opinions) - OPINION_SHOWN}건 (전부는 review.md 「의견」)")
            notes.append(f"의견으로 센 것 {len(opinions)}건 (묶음 머리 불릿은 세지 않음, 반영 기록과 하나씩 맞춰 본다):\n" + "\n".join(shown))
            if runs:      # 의견마다 불릿이나 빈 줄로 나누지 않아 여러 줄이 한 건으로 합쳐졌을 수 있다
                notes.append("불릿 없이 이어진 줄 " + ", ".join(f"{n}개" for n in runs) + ("를 각각 " if len(runs) > 1 else "를 ")
                             + "한 건으로 셌다(의견마다 불릿이나 빈 줄로 나눈다)")
        for r in parse_table(read_text(d / REVIEW) or "", "스펙·기획 반영 제안"):
            if not r.get("승인"):
                gaps.append(f"승인 칸이 빈 반영 제안: {r.get('대상', '')} — {r.get('무엇을 바꾸나', '')}")
        if not archived and prof.archive == "same_pr":
            gaps.append(f"아직 archive 안 됨 (openspec archive {cid} --yes)")
        if archived and (d / "specs").is_dir():   # 이 바퀴의 archive 가 만든 자리표시만 (기준에 있던 옛 TBD 는 제외)
            try:
                mb = merge_base(prof.spec_home, prof.base)
            except UsageError:
                mb = None
            for cap in sorted(p.name for p in (d / "specs").iterdir() if p.is_dir()):
                rel = f"{prof.openspec_rel}/specs/{cap}/spec.md"
                if placeholder_purpose(read_text(prof.spec_home / rel) or "") == cid \
                        and placeholder_new_since(prof.spec_home, mb, rel, cid):
                    gaps.append(placeholder_purpose_msg(rel))
                    if not mb and notes is not None:
                        notes.append(f"기준({prof.base})을 못 찾아 {rel} 의 자리표시가 이번 바퀴 것인지 가리지 않고 잡았다 "
                                     "(git fetch 하거나 프로필 [gates] base 를 맞춘다)")
        tc_gaps(allow_manual_wait=True)
    elif code == "5-close":
        pr = field(loop, "브랜치·PR") + " " + field(section(loop, "닫기"), "관련 PR")
        if not re.search(r"https?://|[#!]\d+", pr):
            gaps.append("PR 링크·번호가 loop.md 「브랜치·PR」이나 「닫기」에 없다 "
                        "(PR 을 만든 뒤 적고 다시 부른다. 다시 부르면 이 명령이 고치는 단계 기록과 함께 PR 브랜치에 커밋 하나로 push, "
                        "stages.md 5. close)")
    name = next((k for k, v in STAGES.items() if v == code), None)
    if name:
        st = hook_state(loop)
        for h in prof.hooks:
            if h["on"] == f"after:{name}" and h["must_pass"]:
                last = st.get(h["name"], {}).get("결과", "")
                if last not in DONE:
                    gaps.append(f"반드시 통과할 훅 {h['name']}: {last or '기록 없음'} (hook {cid} {name})")
    return gaps


def cmd_stage(prof: Profile, a) -> int:
    d, _ = change_dir(prof, a.change)
    if not d or not (d / LOOP).exists():
        raise UsageError(f"바퀴 기록이 없다: {a.change}")
    a.stage = STAGES.get(a.stage, a.stage)   # start 꼴도 받아 기록은 1-start 꼴로
    if a.stage not in NEXT:
        raise UsageError(f"단계는 {', '.join(NEXT)} 중 하나 (번호 없는 {', '.join(STAGES)} 도 된다)")
    notes: list[str] = []
    gaps = stage_gaps(prof, a.change, a.stage, a.results, notes)
    if gaps:
        print(f"{a.change}: {a.stage} 끝 조건 중 못 채운 것 {len(gaps)}")
        for g in gaps:
            print(f"  - {g}")
    for n in notes:
        print(f"주의: {n}")
    if a.check:
        print("끝 조건 충족" if not gaps else "(--check: 기록하지 않음)")
        return 1 if gaps else 0
    if gaps and not a.force:
        print("단계를 올리지 않았다. 채운 뒤 다시, 또는 사람이 넘기기로 했으면 --force --why \"<이유>\"")
        return 1
    if gaps and not a.why:
        raise UsageError("--force 에는 --why \"<이유>\" 가 필요하다 (loop.md 결정 로그에 남는다)")
    p = d / LOOP
    t = set_field(read_text(p) or "", "단계", a.stage)
    t = set_field(t, "다음", a.next or NEXT[a.stage].format(id=a.change))
    if gaps:
        t = add_to_section(t, "결정 로그", f"- {dt.date.today().isoformat()} {a.stage} 끝 조건 넘김: {a.why} "
                                         f"(못 채운 것: {'; '.join(gaps)[:300]})")
    write_utf8(p, t)
    print(f"{a.change}: 단계 {a.stage} · 다음: {field(t, '다음')}")
    return 0


def cmd_hook(prof: Profile, a) -> int:
    d, _ = change_dir(prof, a.change)
    if not d or not (d / LOOP).exists():
        raise UsageError(f"바퀴 기록이 없다: {a.change}")
    pre, sep, name = a.when.rpartition(":")
    when = pre + sep + STAGE_NAME.get(name, name)   # 1-start 꼴도 받아 start 꼴로
    if when in STAGES:
        ons = [f"before:{when}", f"after:{when}"]
    elif HOOK_ON.match(when):
        ons = [when]
    else:
        raise UsageError(f"시점은 <단계> 또는 before:<단계>·after:<단계> "
                         f"(단계: {', '.join(STAGES)} 또는 stage 와 같은 {', '.join(STAGES.values())})")
    p = d / LOOP
    loop = read_text(p) or ""
    hooks = [h for h in prof.hooks if h["on"] in ons]
    if a.mark:
        h = next((h for h in hooks if h["name"] == a.mark), None)
        if not h:
            raise UsageError(f"{when} 에 그런 훅이 없다: {a.mark}")
        if a.result not in ("통과", "실패", "건너뜀"):
            raise UsageError("--result 는 통과 · 실패 · 건너뜀")
        if a.result == "건너뜀" and h["must_pass"]:
            raise UsageError(f"{h['name']} 은 반드시 통과해야 하는 훅이라 건너뛸 수 없다")
        log_hook(p, h["name"], a.result, a.note or "")
        print(f"{a.change}: 훅 {h['name']} {a.result} 기록")
        return 0
    stage = ons[0].split(":")[1]
    use = prof.stage_use(stage)
    print(f"[{a.change}] {stage} — 실행: {use}" + ("" if use == "builtin" else "  (프로필 [stages." + stage + "])"))
    vars_ = hook_vars(prof, a.change, d, loop)
    st = hook_state(loop)
    failed = 0
    for on in ons:
        mine = [h for h in hooks if h["on"] == on]
        print(f"{on}: {len(mine)}")
        for h in mine:
            body = fill_hook(h["body"], vars_, shell=False)
            tags = ", ".join(x for x in (("승인 필요" if h["ask"] else ""), ("반드시 통과" if h["must_pass"] else ""),
                                         (f"팩 {h['pack']}" if h["pack"] else "")) if x)
            last = st.get(h["name"])
            state = f"{last['결과']} {last.get('시각', '')}" if last else "대기"
            print(f"  [{state}] {h['name']} · {h['kind']}: {body}" + (f"  ({tags})" if tags else ""))
            if not a.run or h["kind"] != "run" or (last and last.get("결과") in DONE and not a.again):
                continue
            if h["ask"] and not a.yes:
                print("      → 승인 필요: 사용자에게 위 명령을 보여 주고 승인받은 뒤 --yes")
                continue
            cmd = fill_hook(h["body"], vars_, shell=True)
            pr = subprocess.run(cmd, cwd=str(prof.root), shell=True, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
            ok = pr.returncode == 0
            tail = (pr.stdout + pr.stderr).strip().splitlines()[-5:]
            for l in tail:
                print(f"      | {l}")
            log_hook(p, h["name"], "통과" if ok else "실패", f"exit {pr.returncode}")
            print(f"      → {'통과' if ok else '실패'} (exit {pr.returncode}) — loop.md 「{HOOK_LOG}」에 기록")
            if not ok and h["must_pass"]:
                failed += 1
    left = [h for h in hooks if h["kind"] != "run" and st.get(h["name"], {}).get("결과") not in DONE]
    if left:
        print("do·skill 훅은 에이전트가 수행하고 기록한다: hook <id> <시점> --mark <이름> --result 통과|실패|건너뜀")
    return 1 if failed else 0


def cmd_grade(prof: Profile, a) -> int:
    files = a.files or changed_files(prof.root, a.base or prof.base)
    groups: dict[str, list[str]] = {g: [] for g in GRADE_ORDER + ["agent"]}
    for f in files:
        groups[prof.grade(f.replace("\\", "/"))].append(f)
    label = {"forbidden": "가정 금지", "human": "사람 결정", "fast": "빠른 길", "agent": "에이전트 결정"}
    for g, fs in groups.items():
        print(f"[{g}] {label[g]} — {len(fs)}")
        for f in fs:
            print(f"  {f}")
    return 0


def cmd_asm(prof: Profile, a) -> int:
    cid = resolve_change(prof, a.change)
    errors, warns, st = asm_report(prof, cid, "build")
    for x in scan_asm(prof, cid):
        print(f"{x['id']}\t{x['file']}:{x['line']}\t{x['text']}")
    print(f"코드 속 가정 {st['code']} · 미승인 {st['pending']} · 상한 {prof.asm_cap}")
    for w in warns:
        print(f"주의: {w}")
    for e in errors:
        print(f"위반: {e}")
    return 1 if errors else 0


def tc_docs(prof: Profile, cid: str, d: Path, a) -> None:
    """--scaffold: TC 문서가 필요한데 없는 Scenario 에 뼈대(앞서 archive 된 change 에 같은 문서가 있으면 그것을 가져온다.
    단 같은 ID 를 다른 뜻으로 쓴 Scenario, 곧 지문이 낡았고 옛 「# 스펙」 문장이 지금 문장과 하나도 안 겹치면 가져오지 않고 빈 뼈대),
    이미 있는 TC 문서는 「# 스펙」 주석과 머리 주석의 델타 경로만 지금 스펙으로.
    --stamp: 단계를 다시 맞춘 TC 문서에 지금 스펙 지문(주석도 지금 스펙으로)."""
    scns = {s["id"]: s for s in change_scenarios(prof, d) if s["id"]}
    rows, _, _ = tc_matrix(prof, cid, [])
    if a.scaffold:
        given = a.given or []             # cmd_tc 가 다듬고 검사했다(줄마다 하나, 빈 줄이나 괄호 빈칸 꼴이 아니다)
        # 대상 문서를 모두 읽고 바꿀 내용을 다 만든 뒤에 쓴다: 만들다 멈춰도 일부 문서만 바뀐 채 남지 않는다
        plan: list[tuple[Path, str, list[tuple]]] = []        # (경로, 새 글, 쓴 뒤 보일 안내 [(함수, 인자…)])
        filled = skipped = 0
        for r in rows:
            p = feature_path(d, r["id"])
            if r.get("need_tc") and not p.exists() and r["id"] in scns:
                s = scns[r["id"]]
                found = archived_feature(prof, d, r["id"])
                fit = archived_doc_fit(found[1], s) if found else ""
                if found and fit != "other":
                    src, text = found
                    # 앞 change 가 채운 같은 Scenario 의 TC 문서를 가져온다. 머리 주석 경로와 「# 스펙」 주석만 지금 스펙으로, 지문과 단계는 가져온 그대로
                    # (안 바뀐 Scenario 는 지문이 지금 스펙과 같아 바로 쓰고, 바뀐 것은 낡음이라 단계를 다시 맞춘 뒤 stamp)
                    refreshed = refresh_spec_notes(text, s)
                    pathed = refresh_spec_path(refreshed, rel(prof, s["file"]))
                    new = fill_given(pathed, given) if given else pathed        # 채워진 Given 은 안 건드린다
                    say = [(print, f"  가져옴: {rel(prof, src)} → {rel(prof, p)} "
                                   + ("(지문 지금)" if fit == "current" else f"(지문 낡음: 단계를 다시 맞춘 뒤 tc --stamp {r['id']})")
                                   # 「# 스펙」 주석이 없는 옛 문서는 같은 뜻인지 가릴 문장이 없어 가져오되 사람이 알아보게 한다
                                   + (". 「# 스펙」 주석이 없는 옛 문서라 같은 뜻인지 가리지 못했다. 다른 뜻이면 이 문서를 지우고 직접 쓴다"
                                      "(--scaffold 는 다시 가져온다)" if fit == "no-notes" else ""))]
                    if refreshed != text:
                        say.append((report_spec_note_change, prof, p, text, refreshed, "가져온 문서의 옛 문장을 지금 스펙으로, 단계와 지문은 그대로"))
                    if new != pathed:
                        say.append((print, f"  준비 채움: {rel(prof, p)}"))
                        filled += 1
                    elif given:
                        skipped += 1
                    plan.append((p, new, say))
                    continue
                new = feature_skeleton(cid, r["id"], s, rel(prof, s["file"]),
                                       screenless=r["kind"] == "수동" and r.get("screenless", False), given=given)
                say = [(print, f"  뼈대: {rel(prof, p)}")]
                if fit == "other":       # 같은 ID 를 다른 뜻으로 다시 쓴 Scenario: 앞 change 문서를 가져오지 않고 빈 뼈대(지워도 다시 가져오지 않는다)
                    say.insert(0, (print, f"  가져오지 않음: {rel(prof, found[0])}(문장이 하나도 안 겹쳐 다른 Scenario 로 봄)"))
                plan.append((p, new, say))
                filled += bool(given)
                continue
            # 이미 있는 TC 문서: 「# 스펙」 주석(스펙 사본)과 머리 주석의 델타 경로만 지금 스펙으로. 단계, 지문은 그대로라 낡음 점검은 남는다
            if p.exists() and r["id"] in scns:
                text = read_text(p) or ""
                refreshed = refresh_spec_notes(text, scns[r["id"]])
                pathed = refresh_spec_path(refreshed, rel(prof, scns[r["id"]]["file"]))      # 델타 파일을 다른 폴더로 옮긴 뒤의 옛 경로
                new = fill_given(pathed, given) if given else pathed             # --given: Given 이 빈칸 그대로인 문서만
                say: list[tuple] = []
                if refreshed != text:
                    # 지문이 지금 스펙과 같으면 옛 문장만 고친 것이라 stamp 가 필요 없다. 지문 값만 본다(뼈대의 빈칸 등 형식 오류가 있으면 tc 상태가 낡음이 아니라 형식 오류로 나온다)
                    current = (r.get("tc") or {}).get("stamp") == scn_hash(scns[r["id"]])
                    say.append((report_spec_note_change, prof, p, text, refreshed,
                                "단계, 지문은 그대로(지문이 지금 스펙이라 stamp 필요 없음)" if current
                                else f"단계, 지문은 그대로. 단계를 다시 맞춘 뒤 tc --stamp {r['id']}"))
                if pathed != refreshed:
                    say.append((report_spec_path_change, prof, p, refreshed, pathed))        # 지문, 단계는 그대로라 stamp 안내 없음
                if new != pathed:
                    say.append((print, f"  준비 채움: {rel(prof, p)}"))
                    filled += 1
                elif given:
                    skipped += 1
                if new != text:
                    plan.append((p, new, say))
        for p, new, say in plan:
            p.parent.mkdir(parents=True, exist_ok=True)
            write_utf8(p, new)
            for fn, *args in say:
                fn(*args)
        made = len(plan)
        if given:
            print(f"  공통 준비(Given): 채움 {filled}개, 건너뜀 {skipped}개(Given 이 이미 채워짐)")
        if not made:
            stale = [r["id"] for r in rows if (r.get("tc") or {}).get("state") == "낡음"]
            if stale:     # 낡음 메시지가 시킨 대로 했는데 「문서가 없는 것」 말을 듣지 않게
                print("  바꿀 주석이 없다(주석 줄이 없거나 있는 종류는 이미 지금 스펙이다). 단계를 다시 맞춘 뒤 tc --stamp "
                      + " ".join(stale))
            else:
                print("  뼈대를 만들 Scenario 없음 (loop.md 「Scenario」 표 화면=예 또는 수동인데 TC 문서가 없는 것)")
    for sid in a.stamp or []:
        p = feature_path(d, sid)
        if sid not in scns or not p.exists():
            raise UsageError(f"{sid}: 이 change 의 Scenario 나 TC 문서가 없다")
        h = scn_hash(scns[sid])
        old = read_text(p) or ""
        refreshed = refresh_spec_notes(old, scns[sid])
        text = stamp_feature(refreshed, h)
        res = parse_feature(text, sid, scns[sid])
        if res["errors"]:
            raise UsageError(f"{sid}: 형식 오류가 있어 지문을 찍지 않는다 — " + " / ".join(res["errors"][:5]))
        write_utf8(p, text)
        print(f"  지문: {rel(prof, p)} @spec-{h}")
        if refreshed != old:
            report_spec_note_change(prof, p, old, refreshed, "지문과 같이 지금 스펙으로")


def result_note(prof: Profile, count: dict) -> str:
    """결과 파일이 언제 것인지 — 일부만 다시 돌려 덮인 「미실행」과 진짜 미실행을 가리게."""
    files = count.get("result_files", [])
    if not files and count.get("bad_results"):
        return f"읽은 결과 파일 없음 — 위 경고의 파일 {len(count['bad_results'])}개를 읽지 못했다"
    if not files:
        cmds = [f"{s.get('name')}: {s['test']}" for s in prof.surfaces if s.get("test")]
        return ("결과 파일 없음 — JUnit XML 을 만드는 명령으로 돌리고 --results 로 준다"
                + (" (프로필: " + " · ".join(cmds) + ")" if cmds else ""))
    ts = []
    for f in files:
        try:
            ts.append(dt.datetime.fromtimestamp((prof.root / f).stat().st_mtime))
        except OSError:
            pass
    when = (f" · {min(ts):%m-%d %H:%M} ~ {max(ts):%m-%d %H:%M}" if ts else "")
    return f"결과 파일 {len(files)}개 · testcase {count.get('cases', 0)}{when} (미실행이 많으면 일부만 다시 돌려 덮인 것인지 본다)"


def cmd_tc(prof: Profile, a) -> int:
    if a.given:
        if not a.scaffold:
            raise UsageError('--given 은 --scaffold 와 같이 쓴다 (tc --change <id> --scaffold --given "<줄>")')
        a.given = [g.strip() for g in a.given]
        for g in a.given:
            if not g or re.search(r"[\r\n]", g):
                raise UsageError("--given 은 비지 않은 한 줄이어야 한다 (준비가 여러 줄이면 --given 을 여러 번)")
            if re.fullmatch(r"\(.*\)", g):
                raise UsageError(f"--given 이 괄호로 통째로 감싼 줄이라 「빈칸이 남았다」로 읽힌다: {g}")
    cids = [resolve_change(prof, a.change)] if a.change else [d.name for d in active_loops(prof)]
    cids = [c for c in cids if c]
    if not cids:
        raise UsageError("진행 중 바퀴가 없다. --change <id>")
    if a.audit is not None:
        return cmd_audit(prof, cids, a.audit, a.seed, a.results)
    rev = git(prof.root, "rev-parse", "--short", "HEAD", check=False).strip()
    for cid in cids:
        d, archived = change_dir(prof, cid)
        if not d:
            raise UsageError(f"change 가 없다: {cid}")
        if a.scaffold or a.stamp:
            if not prof.is_spec_home:
                raise UsageError("TC 문서는 스펙 집에서 쓴다")
            tc_docs(prof, cid, d, a)
        rows, count, problems = tc_matrix(prof, cid, a.results)
        text = render_tc(cid, rows, count, rev)
        print(f"[{cid}] Scenario {len(rows)} · 통과 {count['pass']} · 실패 {count['fail']}"
              f" · 미실행 {count['unrun']} · 테스트 없음 {count['missing']}")
        for r in rows:
            if r["result"].startswith("테스트 없음") or r["result"] in (
                    "실패", "미실행", "skip", "결과 없음", "수동 대기", "수동 실패", "수동 막힘"):
                print(f"  {r['result']}\t{r['id']}\t{r['title']}")
                if r["result"].startswith("테스트 없음"):
                    for b in r["body"]:
                        print(f"      {b}")
                    if r.get("same_as_base"):
                        print(f"      → {SAME_AS_BASE_HINT}")
        doc_errs, doc_waits = tc_doc_gaps(rows)
        for e in doc_errs + doc_waits:
            print(f"  TC 문서: {e}")
        for n in tc_doc_notes(rows):
            print(f"  주의: {n}")
        for p in problems:
            print(f"  문제: {p}")
        for n in bad_result_notes(count):
            print(f"  경고: {n}")
        print("  " + result_note(prof, count))
        if any(r["result"].startswith("테스트 없음") for r in rows):
            dead = [n for n, (nf, ni) in surface_id_tests(prof).items() if nf and not ni]
            if dead:
                print(f"  표면 {', '.join(dead)}: Scenario ID 를 적은 테스트가 0 — 「테스트 없음」 중 그 표면 것은 표면 전체가 연결 안 된 탓")
        if count.get("no_id") and not any("ID 없음" in p for p in problems):
            print(f"  ID 없는 Scenario {count['no_id']}개는 TC 표에서 빠졌다 (머리줄에 ID 를 달면 들어온다)")
        if count.get("merged"):
            print(f"  합치거나 없앤 기획 Scenario {count['merged']}개는 TC 표에서 뺐다 ([plan] merged_pattern)")
        if a.write:
            if not prof.is_spec_home:
                print("  (멀티레포 코드 저장소: tc.md 는 스펙 집에서 쓴다 — 출력만)")
            else:
                write_utf8(d / TC, text)
                print(f"  썼다: {d / TC}")
    note = audit_note(prof, cids, a.results)
    if note:
        print(note)
    return 0


# ---------------------------------------------------------------- 표본 감사 (ID 연결 + 통과 ≠ 그 Scenario 를 검증)
#
# 연결된 (Scenario, 테스트) 쌍에서 무작위로 뽑아 「그러면 절 ↔ 테스트 단정 줄」을 나란히 적는다.
# 판정(맞음 · 약함 · 틀린 연결 · 무의미)은 사람·에이전트가 채운다. 자동 판정은 하지 않는다.

AUDIT = "tc-audit.md"
AUDIT_VERDICTS = ("맞음", "약함", "틀린 연결", "무의미")
ASSERT_RE = re.compile(r"assert|expect|verify|should|\.to(Be|Equal|Have|Contain|Throw)|isEqualTo|isTrue|isFalse"
                       r"|isNull|isNotNull|hasSize|contains|then\(|must|require\(|check\(", re.I)
TEST_START_RE = re.compile(r"@Test\b|^\s*(it|test|testWidgets|describe|scenario)\s*\(|^\s*def test_|^\s*(async\s+)?fun\s|^\s*@ParameterizedTest")
# 같은 시험인지 가리는 데만 쓰는 시험 시작 줄(test_regions). TEST_START_RE 에 점이 붙은 꼴(`it.skip(`, `it.only(`, `it.each([…])(`, `test.describe(`,
# `describe.each(…)(`, `it.each` 뒤 템플릿 문자열)과 Dart `group(`, `context(`, `suite(` 를 더한다. TEST_START_RE 는 단정을 읽는 범위(test_asserts)에도 쓰니 건드리지 않는다.
# 못 알아보는 시험 줄은 앞 시험의 몸통이 되어 같은 Scenario ID 를 가진 앞 시험과 한 쌍으로 묶이고 표본에서 사라진다
GROUP_START_RE = re.compile(TEST_START_RE.pattern + r"|^\s*(?:it|test|describe|context|group|suite|scenario|testWidgets)(?:\.\w+)*\s*[(`]")
AUDIT_WINDOW = 60       # test_asserts 가 ID 줄부터 단정을 읽는 줄 수. 같은 시험으로 묶는 범위도 이 안이다(audit_groups)
IMPORT_RE = re.compile(r"^\s*(import\b|from\s+\S+\s+import\b)")     # 줄머리 import 꼴은 단정 아님 (import { expect } … 등)
# 접힌 import 의 첫 줄: `import {`(prettier 가 긴 import 를 접은 꼴, `const {` … `} = require(…)` 도), Python `from x import (`
FOLDED_IMPORT_RE = re.compile(r"^\s*(?:(?:import|const|let|var)\b[^'\"=]*\{[^}]*|from\s+\S+\s+import\s*\([^)]*)$")
# 줄이 모듈 가져오기 문장일 때만 단정이 아니다: `require('chai')`, `const { expect } = require('chai')`, `const e = require('chai').expect;`.
# require(조건)이나 단정 안에 든 `expect(() => require('./x')).toThrow()` 는 단정이다(줄 어디에든 require(' 가 있다고 빼지 않는다)
REQUIRE_RE = re.compile(r"^\s*(?:(?:const|let|var)\b[^=]*=\s*)?(?:await\s+)?require\s*\(\s*['\"`][^'\"`]*['\"`]\s*\)"
                        r"(?:\.\w+)*\s*;?\s*(?://.*)?$")
# 시험 시작 줄 바로 위에 이어 붙은 줄: 주석(`// SCN-… 설명`, `# …`, `/** … */`)과 어노테이션(`@DisplayName(…)`, `@pytest.mark.x`)
LEAD_RE = re.compile(r"^\s*(//|#|/\*|\*|@)")


def test_regions(lines: list[str]) -> list[int]:
    """줄(0부터)마다 그 줄이 속한 시험의 시작 줄 번호(1부터). 시험 시작 줄(GROUP_START_RE)부터 다음 시험 시작 앞까지가 한 시험이고,
    시작 줄 바로 위에 이어 붙은 주석, 어노테이션 줄(LEAD_RE)은 아래 시험의 것이다(`// SCN-… 설명` 바로 아래가 시험 이름인 꼴).
    첫 시험 앞의 줄(파일 머리 주석 등)은 0 이다. 같은 시험인지 가리는 데만 쓴다(단정을 읽는 범위는 test_asserts 가 따로 정한다)."""
    starts = [bool(GROUP_START_RE.search(ln)) for ln in lines]
    region, cur = [], 0
    for i, s in enumerate(starts):
        cur = i + 1 if s else cur
        region.append(cur)
    for i, s in enumerate(starts):
        j = i - 1
        while s and j >= 0 and not starts[j] and LEAD_RE.match(lines[j]):
            region[j] = i + 1
            j -= 1
    return region


def test_closed_between(lines: list[str], start: int, a: int, b: int) -> bool:
    """줄 a 와 b(1부터, a < b) 사이에서 시험(시작 줄 start)이 이미 닫혔나. 닫는 괄호(`}`, `)`, `]`)로 시작하고 시험 시작 줄과 같거나 더 얕게
    들여쓴 줄(`});`, `}`)이 있으면 닫힌 것이라 b 의 주석은 그 시험의 몸통이 아니다(시험이 끝난 뒤의 안내 주석). 닫는 괄호가 여는 괄호보다 많은 줄만
    닫힘으로 본다: 시험 안에서 닫히는 더 깊은 블록과, 시험 시작 줄과 같은 들여쓰기로 이어지는 선언 줄(Dart 가 긴 이름 뒤에 두는 `) async {`,
    Java `void lock() {`, Python `):`)은 닫힘이 아니다. 시험 이름을 몰라도 쓴다."""
    ind = lambda s: len(s.expandtabs(4)) - len(s.expandtabs(4).lstrip())
    base = ind(lines[start - 1])

    def closes(s: str) -> bool:
        s = s.strip()
        return s[:1] in ("}", ")", "]") and not s.endswith(":") and sum(map(s.count, ")}]")) > sum(map(s.count, "({["))

    return any(ind(lines[i]) <= base and closes(lines[i]) for i in range(a, b - 1))


def test_asserts(prof: Profile, loc: str, limit: int = AUDIT_WINDOW) -> list[str]:
    """file:line(Scenario ID 를 적은 줄)부터 다음 테스트 시작 전까지의 단정 줄. import, require 가져오기 줄은 세지 않는다
    (접힌 import 는 닫는 줄까지). 줄 어디에 require(' 가 있다고 빼지 않는다: 단정 안에 든 것은 단정이다."""
    f, _, n = loc.rpartition(":")
    lines = (read_text(prof.root / f) or "").split("\n")
    start = int(n) if n.isdigit() else 1
    out, closer = [], ""
    for i in range(start - 1, min(len(lines), start - 1 + limit)):
        if i > start + 1 and TEST_START_RE.search(lines[i]):
            break
        if closer:                                    # 접힌 import 안쪽 줄: 닫는 줄까지 단정이 아니다
            closer = "" if closer in lines[i] else closer
        elif FOLDED_IMPORT_RE.match(lines[i]):
            closer = "}" if "{" in lines[i] else ")"
        elif ASSERT_RE.search(lines[i]) and not IMPORT_RE.match(lines[i]) and not REQUIRE_RE.match(lines[i]):
            out.append(f"{i + 1}: {lines[i].strip()}")
    return out


def id_line(prof: Profile, loc: str) -> str:
    """file:line 의 그 줄(Scenario ID 를 적은 줄) 원문."""
    f, _, n = loc.rpartition(":")
    lines = (read_text(prof.root / f) or "").split("\n")
    i = int(n) if n.isdigit() else 0
    return f"{i}: {lines[i - 1].strip()}" if 0 < i <= len(lines) else loc


def audit_thens(prof: Profile, r: dict) -> list[str]:
    """Scenario 의 「그러면」 절. 정본이 기획(plan)이면 기획 문서 본문에서, both 면 둘 다(기획 쪽에 표시)."""
    spec = [x for k, x in spec_parts(r.get("body", [])) if k == "THEN"]
    if prof.scn_source == "spec":
        return spec
    s = plan_scenarios(prof).get(r["id"])
    plan = [x for k, x in spec_parts(s["body"]) if k == "THEN"] if s else []
    if prof.scn_source == "plan":
        return plan or spec
    return spec + [f"(기획) {x}" for x in plan if x not in spec]


def audit_pairs(prof: Profile, cids: list[str], results: list[str] | None) -> dict[tuple[str, str], dict]:
    pairs = {}
    for c in cids:
        rows, _, _ = tc_matrix(prof, c, results)
        for r in rows:
            if r.get("kind") == "수동":
                continue
            thens = audit_thens(prof, r)
            for loc in r.get("tests", []):
                if not loc.startswith("(결과)"):
                    pairs[(r["id"], loc)] = {"change": c, "result": r.get("result", ""), "thens": thens}
    return pairs


def audit_groups(prof: Profile, pairs: dict[tuple[str, str], dict]) -> dict[tuple[str, str], list[str]]:
    """연결 쌍을 표본의 한 쌍으로 묶는다(제보 29). 연결(link_tests)은 ID 가 든 줄마다 하나라 같은 시험의 설명 주석과 시험 이름,
    시험 이름과 본문 주석이 따로 연결이 된다. 같은 Scenario, 같은 파일, 같은 시험(test_regions)의 연결을 한 쌍으로 센다.
    연결과 tc, check 의 판정은 줄 단위 그대로다. 대표는 시험 안(시작 줄부터)의 첫 ID 줄이라 그 줄부터 단정을 읽으면 시험 전체가 읽히고,
    시험 위 주석에만 ID 가 있으면 그 줄이다. 묶는 것은 시험 시작 줄을 알아본 시험 안이고 단정을 읽는 범위(AUDIT_WINDOW) 안이며 두 줄 사이에서
    시험이 닫히지 않았을 때(test_closed_between)만이다: 첫 시험 앞(파일 머리 주석)과 시험 시작 줄을 못 알아보는 언어, 시험에서 멀리 떨어졌거나
    시험이 닫힌 뒤의 주석(파일 끝 안내 등)은 줄마다 따로 둔다(옛 동작 그대로).
    반환: (Scenario, 대표 file:line) → 묶인 file:line 들(줄 번호순)."""
    num = lambda loc: int(loc.rpartition(":")[2])
    files: dict[str, tuple[list[str], list[int]]] = {}
    by: dict[tuple, list[str]] = {}
    for sid, loc in pairs:
        f = loc.rpartition(":")[0]
        if f not in files:
            lines = (read_text(prof.root / f) or "").split("\n")
            files[f] = (lines, test_regions(lines))
        reg = files[f][1]
        start = reg[num(loc) - 1] if 0 < num(loc) <= len(reg) and reg[num(loc) - 1] > 0 else loc     # 시험을 못 알아본 줄은 묶지 않는다
        by.setdefault((sid, f, start), []).append(loc)
    groups = {}
    for (sid, f, start), locs in by.items():
        locs.sort(key=num)
        parts = [[locs[0]]]
        for l in locs[1:]:
            if num(l) - num(parts[-1][0]) < AUDIT_WINDOW and not (
                    isinstance(start, int) and test_closed_between(files[f][0], start, num(parts[-1][-1]), num(l))):
                parts[-1].append(l)
            else:
                parts.append([l])
        for part in parts:
            inside = [l for l in part if isinstance(start, int) and num(l) >= start]
            groups[(sid, (inside or part)[0])] = part
    return groups


AUDIT_AUTO_MEMO = "단정 줄 없음"       # 표본을 뽑을 때 기계가 채우는 메모. 사람이 쓴 것이 아니다


def audit_key(r: dict) -> tuple[str, str]:
    return r.get("Scenario", ""), r.get("테스트", "").strip("`")


def audit_gone(prof: Profile, sid: str, loc: str) -> bool:
    """표의 줄이 가리키던 자리(file:line)에 그 Scenario ID 가 더는 없나. ID 를 지웠거나 파일을 옮기거나 지웠거나 줄이 밀렸다.
    줄이 밀렸고 같은 파일에 같은 시험이 하나뿐이면 audit_moves 가 새 자리로 옮긴다.
    연결은 줄 단위로 ID 를 찾아 잇는다(link_tests). 다른 change 의 표본은 이 호출에서 안 불렀어도 자리에 ID 가 있으면 살아 있다."""
    f, _, n = loc.rpartition(":")
    if not n.isdigit():
        return False
    lines = (read_text(prof.root / f) or "").split("\n")
    return not (0 < int(n) <= len(lines) and has_id(lines[int(n) - 1], sid))


def audit_now_at(groups: dict, sid: str, loc: str) -> list[str]:
    """줄이 밀린 표 줄(sid, loc)과 같은 파일에서 같은 Scenario 가 지금 연결된 시험들의 자리(줄 번호순, 이번에 부른 change 안의 연결만)."""
    f = loc.rpartition(":")[0]
    return sorted((l for s, l in groups if s == sid and l.rpartition(":")[0] == f), key=lambda l: int(l.rpartition(":")[2]))


def audit_row_line(groups: dict, sid: str, loc: str, why: str = "") -> str:
    now = audit_now_at(groups, sid, loc)
    shown = ", ".join(f"`{x}`" for x in now[:3]) + (f" 외 {len(now) - 3}" if len(now) > 3 else "")
    return f"  {sid} `{loc}`" + (f" → 같은 파일의 지금 연결 {shown}" if now else "") + (f" ({why})" if why and now else "")


def audit_touched(r: dict) -> bool:
    """사람이 손댄 줄: 판정을 적었거나, 기계가 채운 것이 아닌 메모가 있다."""
    return bool(r.get("판정", "").strip()) or r.get("메모", "").strip() not in ("", AUDIT_AUTO_MEMO)


def audit_dead(prof: Profile, r: dict) -> bool:
    """그 줄 번호에 ID 가 없고 사람이 손댄 것이 없는 줄(판정 칸이 비고 메모가 비었거나 기계가 채운 것). 이 줄만 표에서 뺀다. 판정했거나 메모를 적은 줄은 남긴다."""
    return not audit_touched(r) and audit_gone(prof, *audit_key(r))


AUDIT_WHY = {"two": "후보가 둘 이상이라 안 옮겼다", "many": "같은 파일에 줄이 밀린 표 줄이 여럿이라 안 옮겼다",
             "held": "새 자리가 이미 표에 있어 안 옮겼다"}


def audit_moves(prof: Profile, rows: list[dict], groups: dict) -> tuple[dict[int, str], dict[int, str]]:
    """줄이 밀린 표 줄(제보 31)을 새 자리로 옮길 수 있나. 표 줄의 파일:줄 에 ID 가 없고(audit_gone), 같은 파일에 같은 Scenario 의
    지금 연결이 같은 시험 묶음(audit_groups) 하나뿐이고, 그 파일에서 밀린 표 줄도 그 Scenario 로 하나뿐이면 그 시험의 대표 자리로 옮긴다
    (판정과 메모는 그대로). 근거는 ID 뿐이라 같은 ID 로 새로 쓴 시험도 옮겨질 수 있다: 알림에서 시험 내용이 바뀌었으면 다시 판정하라고 한다.
    안 옮기는 때: 후보가 0 이나 둘 이상, 밀린 표 줄이 여럿(어느 줄이 그 시험인지 모른다), 새 자리를 다른 표 줄이 이미 잡고 있다.
    잡은 줄이 빈 줄이어도, 옮길 줄에 판정이나 메모가 있어도 안 옮긴다(리뷰 7회차 1-1: 같은 파일의 같은 ID 시험 둘 중 하나의 ID 만 지우면
    그 줄의 판정이 다른 시험의 빈 줄 자리로 옮겨 가 한 번도 판정 안 한 시험이 「맞음」이 된다). 옮기기가 새 표본 뽑기보다 먼저 돌아
    밀린 시험의 빈 줄이 새로 생기지 않으니, 옛 판이 만든 표(같은 시험이 빈 줄로 따로 올라 있다)는 사람이 `파일:줄` 을 고치면
    audit_dedupe 가 판정한 줄을 남기고 빈 줄만 뺀다.
    반환: (옮길 {표 줄 위치: 새 file:line}, 안 옮긴 이유 {표 줄 위치: AUDIT_WHY 키}, 후보가 있었던 줄만)."""
    keys = [audit_key(r) for r in rows]
    stale = [i for i, k in enumerate(keys) if audit_gone(prof, *k)]
    per_file: dict[tuple[str, str], set[str]] = {}
    for i in stale:
        per_file.setdefault((keys[i][0], keys[i][1].rpartition(":")[0]), set()).add(keys[i][1])
    moves, why = {}, {}
    for i in stale:
        sid, loc = keys[i]
        f = loc.rpartition(":")[0]
        cands = [g for g in groups if g[0] == sid and g[1].rpartition(":")[0] == f]
        if not cands:
            continue
        if len(cands) > 1:
            why[i] = "two"
        elif len(per_file[(sid, f)]) > 1:
            why[i] = "many"
        else:
            locs = groups[cands[0]]
            if any(j != i and k[0] == sid and k[1] in locs for j, k in enumerate(keys)):      # 새 자리를 다른 표 줄이 이미 잡고 있다
                why[i] = "held"
            else:
                moves[i] = cands[0][1]
    return moves, why


def audit_dedupe(entries: list[tuple[tuple[str, str], dict]]) -> tuple[list[tuple[tuple[str, str], dict]], int, int]:
    """같은 키(Scenario, 파일:줄) 줄이 둘 이상이면 줄인다(리뷰 6회차 1-1: 손으로 고친 표, 옛 판이 만든 표의 빈 줄). 사람이 손댄 줄(판정이나 메모)은
    버리지 않고 빈 줄만 뺀다. 손댄 줄이 없으면 첫 줄만 남긴다. 손댄 줄이 서로 다르면 모두 남긴다(어느 쪽이 맞는지는 사람이 본다).
    반환: (줄인 줄들, 뺀 줄 수, 판정이나 메모가 서로 다른데 모두 남은 키 수)."""
    by: dict[tuple[str, str], list[dict]] = {}
    for k, r in entries:
        by.setdefault(k, []).append(r)
    out, seen, dropped, both = [], set(), 0, 0
    for k, _ in entries:
        if k in seen:
            continue
        seen.add(k)
        grp = by[k]
        touched = [r for r in grp if audit_touched(r)]
        kept: list[dict] = []
        for r in (touched or grp[:1]):
            if not any((r.get("판정", ""), r.get("메모", "")) == (x.get("판정", ""), x.get("메모", "")) for x in kept):
                kept.append(r)
        dropped += len(grp) - len(kept)
        both += len(kept) > 1
        out += [(k, r) for r in kept]
    return out, dropped, both


def cmd_audit(prof: Profile, cids: list[str], n: int, seed: int | None, results: list[str] | None) -> int:
    out = prof.root / ".specloop" / AUDIT
    old = parse_table(read_text(out) or "", "표본") if out.exists() else []
    pairs = audit_pairs(prof, cids, results)
    groups = audit_groups(prof, pairs)                            # 같은 시험 안의 ID 줄은 한 쌍
    moves, why = audit_moves(prof, old, groups)                   # 줄이 밀려 후보가 하나뿐인 표 줄은 새 자리로 옮긴다(판정과 메모는 그대로)
    moved = [(audit_key(r)[0], audit_key(r)[1], moves[i]) for i, r in enumerate(old) if i in moves]
    why_by = {audit_key(old[i]): AUDIT_WHY[w] for i, w in why.items()}
    entries = [((audit_key(r)[0], moves.get(i) or audit_key(r)[1]), r) for i, r in enumerate(old)]
    entries, twins, differ = audit_dedupe(entries)                # 같은 키 두 줄이면 판정한 줄을 버리지 않는다
    dead = [k for k, r in entries if not audit_touched(r) and audit_gone(prof, *k)]
    keep = [(k, r) for k, r in entries if k not in dead]
    keep_keys = {k for k, _ in keep}
    fresh = sorted(k for k, locs in groups.items() if not any((k[0], l) in keep_keys for l in locs))     # 표에 그 시험의 줄이 하나라도 있으면 새로 안 뽑는다
    pick = random.Random(seed).sample(fresh, min(n, len(fresh)))
    bare = {k for k in groups if not test_asserts(prof, k[1])}    # 단정 줄이 안 보이는 연결 (다른 시험을 가리키는 주석 등)
    rows = keep + [(k, {"판정": "", "메모": AUDIT_AUTO_MEMO if k in bare else ""}) for k in sorted(pick)]
    lines = ["# 표본 감사 — Scenario 「그러면」 ↔ 테스트 단정", "",
             f"`specloop tc --audit` 가 연결된 (Scenario, 테스트) 쌍에서 뽑았다. 판정 칸에 {' · '.join(AUDIT_VERDICTS)} 중 하나를 적는다.",
             "약함: 그러면 절 일부만 확인(「그리고」 누락), 부재만 확인, mock 호출만 확인 등. 다음 `tc`·`check` 가 이 표를 센다.",
             "다시 돌리면 판정한 줄은 그대로 두고 새 표본만 더한다(집계만 볼 때는 `tc` 만, 새 표본 없이 표만 정리할 때는 `--audit 0`).", "",
             "## 표본", "", "| Scenario | 테스트 | 판정 | 메모 |", "|---|---|---|---|"]
    for (sid, loc), r in rows:
        lines.append(f"| {sid} | `{loc}` | {r.get('판정', '')} | {r.get('메모', '')} |")
    lines += ["", "## 내용", ""]
    for (sid, loc), _ in rows:
        pr = pairs.get((sid, loc))
        lines.append(f"### {sid} — `{loc}`" + (f" ({pr['change']} · {pr['result']})" if pr else
                                                  " (그 줄 번호에 ID 가 없다)" if audit_gone(prof, sid, loc) else " (이번에 부른 change 밖)"))
        if pr:
            lines.append(f"ID 를 적은 줄: `{id_line(prof, loc)}`")
            lines += ["그러면:"] + [f"- {x}" for x in pr["thens"] or ["(스펙 본문에 THEN 없음)"]]
            lines += ["단정:"] + [f"- `{x}`" for x in test_asserts(prof, loc) or ["(단정으로 보이는 줄 없음)"]]
        lines.append("")
    write_utf8(out, "\n".join(lines))
    print(f"표본 감사: {out} · 새 표본 {len(pick)} (연결 쌍 {len(groups)} · 이미 표에 {len(keep)})")
    if len(groups) != len(pairs):
        print(f"같은 시험 안의 ID 줄은 한 쌍으로 센다(ID 를 적은 줄 {len(pairs)} → 쌍 {len(groups)}).")
    twice = [(k[0], [l for l in locs if (k[0], l) in keep_keys]) for k, locs in sorted(groups.items())
             if sum((k[0], l) in keep_keys for l in locs) > 1]
    if twice:                                                     # 옛 판이 한 시험을 줄마다 뽑아 표에 올린 것: 지우지 않고 알린다
        print(f"표에 같은 시험의 ID 줄이 따로 올라 있는 것 {len(twice)}쌍(옛 판이 줄마다 뽑았다). 지우지 않았고 집계에는 줄마다 센다. 판정은 같게 적는다:")
        for sid, locs in twice[:10]:
            print(f"  {sid} " + ", ".join(f"`{l}`" for l in locs))
        if len(twice) > 10:
            print(f"  … 외 {len(twice) - 10}")
    if keep and pick:
        print(f"이미 있는 표 {len(keep)}줄에 새 표본 {len(pick)}쌍을 더했다(`--audit` 은 부를 때마다 더한다). "
              "집계만 볼 때는 `tc --change <id>` 만 부르고, 새 표본 없이 표만 정리할 때는 `--audit 0` 을 쓴다. "
              "원치 않으면 표에서 새 줄을 지운다.")
    if moved:
        print(f"줄이 밀린 표 줄 {len(moved)} 의 파일:줄 을 지금 자리로 옮겼다(같은 파일에 같은 Scenario 의 시험이 하나뿐이라 판정과 메모는 그대로 뒀다). "
              "ID 로만 짝지은 것이라 그 시험 내용이 바뀌었으면 그 줄은 다시 판정한다:")
        for sid, old_loc, new_loc in moved[:10]:
            print(f"  {sid} `{old_loc}` → `{new_loc}` (새 ID 줄 `{id_line(prof, new_loc)[:100]}`)")
        if len(moved) > 10:
            print(f"  … 외 {len(moved) - 10}")
    if twins:
        print(f"같은 표본이 표에 두 줄 이상 올라 있어 판정이나 메모가 있는 줄만 남겼다 {twins}(옛 판이 만든 표이거나 `파일:줄` 을 손으로 고친 표)."
              + (f" 판정이나 메모가 서로 다른 두 줄이 모두 남았다 {differ}: 어느 쪽이 맞는지 보고 한 줄을 지운다(집계에는 둘 다 센다)." if differ else ""))
    elif differ:
        print(f"판정이 서로 다른 두 줄이 모두 남았다 {differ}: 같은 시험의 같은 자리가 표에 두 줄이니 어느 쪽이 맞는지 보고 한 줄을 지운다(집계에는 둘 다 센다).")
    if dead:
        print(f"그 줄 번호에 ID 가 없어 표에서 뺀 줄 {len(dead)} (판정 전이라 지웠다. ID 를 지웠거나 줄이 밀렸거나 파일을 옮기거나 지웠다):")
        for sid, loc in dead[:10]:
            print(audit_row_line(groups, sid, loc, why_by.get((sid, loc), "")))
        if len(dead) > 10:
            print(f"  … 외 {len(dead) - 10}")
    kept_gone = [k for k, _ in keep if k not in pairs and audit_gone(prof, *k)]
    if kept_gone:
        print(f"그 줄 번호에 ID 가 없는 줄 {len(kept_gone)} 은 판정했거나 메모를 적은 것이라 표에 남겼다(집계에는 그대로 센다).")
        shown = [k for k in kept_gone if audit_now_at(groups, *k)]       # 같은 파일에 지금 연결이 있는 줄만: 줄이 밀린 것일 수 있다
        for sid, loc in shown[:10]:
            print(audit_row_line(groups, sid, loc, why_by.get((sid, loc), "")))
        if len(shown) > 10:
            print(f"  … 외 {len(shown) - 10}")
        if shown:
            print("  같은 시험이 맞으면 표 줄의 `파일:줄` 을 그 자리로 고친다(같은 자리가 표에 두 줄이 되면 다음 `--audit` 이 판정한 줄을 남긴다).")
    if bare:
        print(f"단정 줄이 안 보이는 연결 {len(bare)} (표본 밖 포함) — ID 가 다른 시험을 가리키는 주석에만 있으면"
              " 그 주석에서 ID 를 지운다(지우기 전까지 이 파일도 그 Scenario 의 시험으로 이어진다). 표본에 있으면"
              " 그 파일을 열어 단정이 정말 없을 때만 「틀린 연결」로 판정한다(이 검사가 못 읽는 단정 꼴일 수 있다):")
        for sid, loc in sorted(bare)[:10]:
            print(f"  {sid} `{loc}`")
        if len(bare) > 10:
            print(f"  … 외 {len(bare) - 10}")
    note = audit_note(prof)
    if note:
        print(note)
    ign = audit_ignore_note(prof)
    if ign:
        print(ign)
    return 0


def audit_ignore_note(prof: Profile) -> str:
    """tc-audit.md 는 커밋하지 않는 작업 파일(저장소 루트에 하나, 호출마다 표본이 쌓인다, 집계는 review.md 「보고」에 남는다).
    git 이 이 파일을 새 파일(`??`)로 보면 `git add -A` 에 딸려 가니 .gitignore 한 줄을 알린다.
    이미 제외했거나 추적 중(팀이 커밋하기로 한 것)이면 조용하다. 파일이 `??` 인 동안은 `tc --audit` 을 부를 때마다(제외할 때까지)
    나오고, 파일을 만드는 명령에서만 보므로 doctor·check 에는 두지 않는다."""
    rel = f".specloop/{AUDIT}"
    p = run(["git", "--no-optional-locks", "status", "--porcelain", "--untracked-files=all", "--", rel],
            prof.root, check=False)
    if p.returncode != 0 or not any(ln.startswith("??") for ln in p.stdout.splitlines()):
        return ""
    return (f"주의: `{rel}` 는 커밋하지 않는 작업 파일인데 git 이 새 파일로 본다(`git add -A` 에 딸려 간다). "
            f"`.gitignore` 에 `{rel}` 한 줄을 넣는다(집계는 review.md 「보고」에 한 줄로 남는다).")


def audit_note(prof: Profile, cids: list[str] | None = None, results: list[str] | None = None) -> str:
    """표본 감사 집계 한 줄(파일은 안 건드린다). cids 가 있고 줄 번호에 ID 없는 줄이 있으면 그 change 의 연결로 옮길 수 있는 줄을 가린다(audit_moves)."""
    p = prof.root / ".specloop" / AUDIT
    if not p.exists():
        return ""
    all_rows = parse_table(read_text(p) or "", "표본")
    if not all_rows:
        return ""
    moves: dict[int, str] = {}
    if cids and any(audit_gone(prof, *audit_key(r)) for r in all_rows):
        moves, _ = audit_moves(prof, all_rows, audit_groups(prof, audit_pairs(prof, cids, results)))
    rows = [r for i, r in enumerate(all_rows) if i in moves or not audit_dead(prof, r)]      # 그 줄 번호에 ID 가 없는 판정 전 줄은 「판정 안 한 것」에 세지 않는다(옮길 수 있는 줄은 센다)
    gone = len(all_rows) - len(rows)
    got = {v: sum(1 for r in rows if r.get("판정", "").strip() == v) for v in AUDIT_VERDICTS}
    done = sum(got.values())
    bad = done - got["맞음"]
    rate = f" — 맞음이 아닌 비율 {round(100 * bad / done)}%" if done else ""
    return (f"표본 감사 {len(rows)} · 판정 {done} (" + " · ".join(f"{k} {v}" for k, v in got.items()) + f"){rate}"
            + (f" · 판정 안 한 것 {len(rows) - done}" if len(rows) > done else "")
            + (f" · 옮길 수 있음 {len(moves)} (줄이 밀렸고 같은 파일에 같은 시험이 하나뿐이다. 다음 `--audit` 이 새 자리로 옮긴다)" if moves else "")
            + (f" · 줄 번호에 ID 없음 {gone} (판정 전, ID 를 지웠거나 줄이 밀렸거나 파일을 옮기거나 지웠다. 다음 `--audit` 이 표에서 뺀다)" if gone else "")
            + " — 「통과」는 ID 연결 + 실행 통과일 뿐, 그 Scenario 를 검증하는지는 이 표가 본다")


def validate_issues(cwd: Path, target: list[str]) -> tuple[bool, set[tuple[str, str, str]] | None, str]:
    """openspec validate --strict --json. (통과, 문제 집합 — JSON 을 못 읽으면 None, 원문)."""
    p = run(["openspec", "validate", *target, "--strict", "--json", "--no-interactive"], cwd, check=False, shell=True)
    raw = (p.stdout + p.stderr).strip()
    try:
        data = json.loads(p.stdout[p.stdout.index("{"):])
    except (ValueError, json.JSONDecodeError):
        return p.returncode == 0, None, raw
    issues = {(i.get("level", ""), i.get("path", ""), i.get("message", ""))
              for it in data.get("items", []) for i in it.get("issues", [])}
    return p.returncode == 0, issues, raw


def base_snapshot(prof: Profile, base: str) -> tempfile.TemporaryDirectory | None:
    """기준 커밋의 openspec 폴더를 임시 폴더에 푼다 (래칫: 기준에도 있던 문제는 이 PR 탓이 아니다)."""
    try:
        mb = merge_base(prof.root, base)
    except UsageError:
        return None
    p = subprocess.run(["git", "archive", "--format=tar", mb, prof.openspec_rel], cwd=str(prof.root), capture_output=True)
    if p.returncode != 0:
        return None
    tmp = tempfile.TemporaryDirectory(prefix="specloop-base-")
    import io
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tf:
        tf.extractall(tmp.name, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(tmp.name)
    return tmp


def g1_validate(prof: Profile, targets: list[list[str]], base: str) -> tuple[list[str], list[str]]:
    """G1 strict validate. 래칫(기본): 기준에서도 같은 대상을 검사해 새로 생긴 문제만 실패로 친다."""
    errs, notes, snap = [], [], None
    try:
        for tg in targets:
            ok, now, raw = validate_issues(prof.spec_home, tg)
            if ok:
                continue
            label = f"G1 openspec validate {' '.join(tg)} --strict"
            if now is None or not prof.validate_ratchet or tg == ["--all"]:
                errs.append(f"{label} 실패:\n" + raw[-1500:])
                continue
            if snap is None:
                snap = base_snapshot(prof, base) or False
            old: set = set()
            if snap and (Path(snap.name) / prof.openspec_rel).is_dir():
                _, o, _ = validate_issues(Path(snap.name), tg)
                old = o or set()
            new = sorted(now - old)
            kept = len(now & old)
            if new:
                errs.append(f"{label} 새 문제 {len(new)}개" + (f" (기준에도 있던 문제 {kept}개는 제외)" if kept else "") + ":\n"
                            + "\n".join(f"    {lv} {path}: {msg[:200]}" for lv, path, msg in new[:10]))
            elif kept:
                notes.append(f"{label} — 기준({base})에도 있던 문제 {kept}개뿐이라 통과 (래칫)")
    finally:
        if snap:
            snap.cleanup()
    return errs, notes


def test_ids_changed(prof: Profile, base: str, files: list[str], by: str) -> set[str]:
    """이번 diff 의 테스트에 적힌 Scenario ID. line: 더하거나 고친 줄만 (기본) · file: 바뀐 파일 전체."""
    tests = [f for f in files if match_any(f, prof.test_globs()) and (prof.root / f).is_file()]
    if not tests:
        return set()
    if by == "file":
        return {i for f in tests for i in scn_ids(prof, read_text(prof.root / f) or "")}
    ids: set[str] = set()
    tracked = set(git(prof.root, "ls-files", "--", *tests, check=False).split("\n"))
    diff = git(prof.root, "diff", "-U0", merge_base(prof.root, base), "--", *[f for f in tests if f in tracked], check=False)
    for line in diff.split("\n"):
        if line.startswith("+") and not line.startswith("+++"):
            ids |= scn_ids(prof, line)
    for f in tests:
        if f not in tracked:                         # 새 파일(추적 전)은 전체가 더한 줄
            ids |= scn_ids(prof, read_text(prof.root / f) or "")
    return ids


def changes_from_tests(prof: Profile, ids: set[str], known: set[str]) -> list[str]:
    """Scenario ID → 그 ID 를 가진 진행 중 change. 스펙은 안 고치고 코드·시험만 고친 바퀴 찾기."""
    if not ids or not prof.changes.is_dir():
        return []
    out = []
    for d in sorted(x for x in prof.changes.iterdir() if x.is_dir() and x.name != "archive"):
        if d.name in known:
            continue
        mine = {s["id"] for s in change_scenarios(prof, d) if s["id"]}
        if prof.scn_source != "spec":
            mine |= cited_ids(prof, d)
        if mine & ids:
            out.append(d.name)
    return out


def cmd_check(prof: Profile, a) -> int:
    stage = a.stage
    base = a.base or prof.base
    files = changed_files(prof.root, base)
    given = [c.strip() for c in (a.change or "").split(",") if c.strip()]
    cids = [resolve_change(prof, c, files) for c in given] if given else [resolve_change(prof, None, files)]
    cids = [c for c in cids if c]
    cid = ",".join(cids) or None
    errors: list[str] = []
    warns: list[str] = []
    soft = errors if stage == "merge" else warns
    osp = prof.openspec_rel.rstrip("/") + "/"

    if not a.no_openspec and shutil.which("openspec") is None:
        raise UsageError("openspec CLI 없음 — 판정 불가 (npm i -g @fission-ai/openspec)")

    # G1 아카이브 누락
    g1 = []
    if prof.is_spec_home and prof.openspec.exists():
        active = set()
        for f in files:
            m = re.match(rf"^{re.escape(osp)}changes/([^/]+)/", f)
            if m and m[1] != "archive" and (prof.changes / m[1]).exists() and not match_any(m[1], prof.legacy_changes):
                active.add(m[1])
        if prof.archive == "same_pr":   # after_merge: 머지·QA 뒤 따로 아카이브 (status 가 오래된 것을 알린다)
            for c in sorted(active):
                g1.append(f"변경 '{c}' 가 아카이브되지 않았다 (openspec archive {c} --yes)")
            touched_delta = any((m := re.match(rf"^{re.escape(osp)}changes/([^/]+)/specs/", f))
                                and not match_any(m[1], prof.legacy_changes) for f in files)
            touched_base = any(f.startswith(osp + "specs/") for f in files)
            if touched_delta and not touched_base and not active:
                g1.append("스펙 변경분이 있는데 기준본 openspec/specs/ 변경이 없다")
        # 이번 diff 에서 archive 한 change 가 기준본에 남긴 자리표시 Purpose (archive 시점과 상관없이 본다).
        # 기준판에 없던 자리표시만: 옛 archive 폴더만 고친 PR, 같은 change id 의 둘째 archive 는 앞 바퀴 TBD 를 안 잡는다
        archived_now = {m[1] for f in files if (m := re.match(rf"^{re.escape(osp)}changes/archive/\d{{4}}-\d{{2}}-\d{{2}}-([^/]+)/", f))}
        mb = merge_base(prof.root, base) if archived_now else None
        for f in files:
            if archived_now and re.match(rf"^{re.escape(osp)}specs/[^/]+/spec\.md$", f) \
                    and (ph := placeholder_purpose(read_text(prof.root / f) or "")) in archived_now \
                    and placeholder_new_since(prof.root, mb, f, ph):
                g1.append(placeholder_purpose_msg(f))
        if not a.no_openspec:
            if prof.validate == "all":
                targets = [["--all"]]
            else:   # 이번 diff 가 건드린 것만 — 남의 change 오류로 내 PR 이 막히지 않게
                caps = sorted({m[1] for f in files if (m := re.match(rf"^{re.escape(osp)}specs/([^/]+)/", f))
                               and (prof.openspec / "specs" / m[1]).is_dir()})
                targets = [[c, "--type", "change"] for c in sorted(active)] + [[c, "--type", "spec"] for c in caps]
            g1e, g1n = g1_validate(prof, targets, base); errors += g1e; warns += g1n
    soft.extend(f"G1 {x}" for x in g1)

    # G2 스펙 없는 동작 변경
    beh = [f for f in files if match_any(f, prof.behavior_globs())]
    if beh:
        spec_changed = any(f.startswith(osp) for f in files) if prof.is_spec_home else False
        lock_changed = bool(prof.lock_file) and prof.lock_file in files
        test_changed = any(match_any(f, prof.test_globs()) for f in files)
        if not (spec_changed or lock_changed or test_changed):
            errors.append("G2 동작 파일이 바뀌었는데 스펙·테스트·스펙 lock 변경이 없다:\n    " + "\n    ".join(beh[:20]))

    # G3 시나리오 실행
    rows: list[dict] = []
    count = {"pass": 0, "fail": 0, "unrun": 0, "missing": 0, "cases": 0, "human": 0}
    no_test: list[tuple[str, str]] = []          # (Scenario ID, 표면) — ID 0 표면 탓인지 결과 줄에서 가른다
    warns += [f"프로필: {w}" for w in prof.warnings]
    guess = changes_from_tests(prof, test_ids_changed(prof, base, files, a.guess), set(cids))
    if guess:
        by = "바뀐 테스트 줄" if a.guess == "line" else "바뀐 테스트 파일"
        warns.append(f"{by}의 Scenario ID 로 추정한 change {len(guess)}개 — 이번 브랜치가 고친 바퀴면 --change 에 넣는다:\n"
                     f"    --change {','.join(cids + guess)}")
    if not cids:
        warns.append("G3 바퀴를 정하지 못했다 — --change <id> 또는 여러 바퀴면 --change a,b,c"
                     " (이번 diff 가 건드린 바퀴가 둘 이상이거나 없음)")
    for c in [c for c in cids if change_dir(prof, c)[0] is None]:
        errors.append(f"G3 change 가 없다: {c}")
    for c in [c for c in cids if change_dir(prof, c)[0] is not None]:
        crows, ccount, problems = tc_matrix(prof, c, a.results)
        tag = f"G3 [{c}]" if len(cids) > 1 else "G3"
        for k, v in ccount.items():
            if isinstance(v, int):
                count[k] = count.get(k, 0) + v if k != "cases" else max(count.get(k, 0), v)
        rows += crows
        errors += [f"{tag} {p}" for p in problems]
        warns += [w for w in (f"G3 {n}" for n in bad_result_notes(ccount)) if w not in warns]
        doc_errs, doc_waits = tc_doc_gaps(crows)
        errors += [f"{tag} {e}" for e in doc_errs]
        soft += [f"{tag} {w}" for w in doc_waits]
        warns += [f"{tag} {n}" for n in tc_doc_notes(crows)]
        for r in crows:
            res = r["result"]
            if res.startswith("테스트 없음"):
                errors.append(f"{tag} {r['id']} 를 적은 테스트가 없다" + res[len("테스트 없음"):]
                              + (f". {SAME_AS_BASE_HINT}" if r.get("same_as_base") else ""))
                no_test.append((r["id"], r.get("surface", "")))
            elif res == "실패":
                errors.append(f"{tag} {r['id']} 실패")
            elif res == "skip":
                errors.append(f"{tag} {r['id']} skip 만 있다")
            elif res == "미실행":
                errors.append(f"{tag} {r['id']} 실행 결과에 없다 ({', '.join(r['tests'])})")
            elif res == "수동 실패":
                errors.append(f"{tag} {r['id']} 수동 확인 실패 (loop.md 「수동 확인」)")
            elif res in ("수동 대기", "수동 막힘"):
                soft.append(f"{tag} {r['id']} {res} (loop.md 「수동 확인」)")
    if any(r["result"] == "결과 없음" for r in rows):
        msg = "G3 테스트 결과 파일이 없다 — 자동 Scenario 는 미실행으로 센다 (--results 로 지정)"
        (errors if stage == "merge" and prof.strength == "full" else warns).append(msg)

    st = {"pending": 0}
    for c in cids:
        a_err, a_warn, cst = asm_report(prof, c, stage)
        errors += [f"ASM {x}" for x in a_err]
        warns += [f"ASM {x}" for x in a_warn]
        st["pending"] += cst["pending"]

    print(f"[specloop check] {prof.name} · {cid or '(바퀴 없음)'} · 단계 {stage} · 기준 {base} · 바뀐 파일 {len(files)}")
    print("| 연결 누락 | 실행 (통과 / 실패 / 미실행) | 사람 승인 |")
    print(f"| {count['missing']} | {count['pass']} / {count['fail']} / {count['unrun']} | 미승인 가정 {st['pending']}"
          + (f" · 테스트 없이 사람 확인 {count['human']}" if count.get("human") else "") + " |")
    print(f"Scenario {len(rows)}개 · 동작 파일 변경 {len(beh)} · 결과 testcase {count['cases']}"
          + (f" · 합치거나 없앤 기획 Scenario {count['merged']} 뺌" if count.get("merged") else ""))
    note = audit_note(prof, [c for c in cids if change_dir(prof, c)[0] is not None], a.results)
    if note:
        print(note)
    for w in warns:
        print(f"주의: {w}")
    for e in errors:
        print(f"실패: {e}")
    print("결과: " + ("실패" if errors else "통과") + dead_surface_note(prof, errors, no_test))
    return 1 if errors else 0


def surface_hint(prof: Profile, sid: str) -> set[str]:
    """loop.md 「표면」 칸이 없을 때: 프로필 [[surfaces]] scenario_hint(정규식 목록)로 Scenario 의 표면 추정."""
    out = set()
    for s in prof.surfaces:
        hints = s.get("scenario_hint", [])
        if isinstance(hints, str):
            hints = [hints]
        if any(re.search(h, sid) for h in hints):
            out.add(s.get("name", "?"))
    return out


def dead_surface_note(prof: Profile, errors: list[str], no_test: list[tuple[str, str]]) -> str:
    """실패 중 「Scenario ID 를 적은 테스트가 0 인 표면」 탓인 것을 가른다. 통과로 바꾸지는 않는다 — 빈칸은 빈칸."""
    if not errors or not no_test:
        return ""
    dead = {n for n, (nf, ni) in surface_id_tests(prof).items() if not ni}
    if not dead:
        return ""
    hit: set[str] = set()
    n = guessed = 0
    for sid, surf in no_test:
        names = {x for x in re.split(r"[,/\s]+", surf) if x}
        hinted = not names
        if hinted:
            names = surface_hint(prof, sid)
        if names and names <= dead:
            n += 1
            guessed += hinted
            hit |= names
    if not n:
        return ""
    where = f"ID 0 표면({', '.join(sorted(hit))})"
    est = f" (그중 {guessed}개는 표면을 scenario_hint 로 추정)" if guessed else ""
    if n == len(errors):
        return f" — 실패 {n}개 모두 {where} 것{est}: 이번 표면 일은 끝났고, 남은 건 그 표면을 Scenario ID 로 잇는 일"
    return f" — 실패 {len(errors)}개 중 {n}개는 {where} 것{est}"


def render_block(prof: Profile, pid: str, reqs: list[dict]) -> str:
    hit = [r for r in reqs if pid in r["plan"]]
    out = [f"<!-- SPEC:AUTO {pid} -->",
           f"> 아래는 스펙에서 생성한 현재 동작이다. 손으로 고치지 않는다. (생성 {dt.date.today().isoformat()})", ""]
    if not hit:
        out.append("_이 ID를 근거로 둔 Requirement가 없다._")
    for r in hit:
        out.append(f"- **{r['name']}** — `{rel(prof, r['file'])}`")
        for s in r["scenarios"]:
            out.append(f"  - {s['title']}")
    out.append(AUTO_END)
    return "\n".join(out)


def cmd_render_plan(prof: Profile, a) -> int:
    if not prof.plan_root or not prof.plan_root.exists():
        raise UsageError("plan.root 가 없거나 경로가 없다")
    reqs = [r for f in spec_files(prof) if "/changes/" not in f.as_posix() for r in parse_spec(prof, f)]
    changed = 0
    for p in sorted(prof.plan_root.rglob("*")):
        if not p.is_file():
            continue
        rp = p.relative_to(prof.plan_root).as_posix()
        if not match_any(rp, prof.plan_globs):
            continue
        t = read_text(p)
        if not t or "SPEC:AUTO" not in t:
            continue
        eol = "\r\n" if "\r\n" in t else "\n"
        lines, out, i = t.split(eol), [], 0
        while i < len(lines):
            m = AUTO_START.search(lines[i])
            if not m:
                out.append(lines[i]); i += 1
                continue
            j = i + 1
            while j < len(lines) and AUTO_END not in lines[j]:
                j += 1
            out.extend(render_block(prof, m[1], reqs).split("\n"))
            i = j + 1 if j < len(lines) else i + 1
        new = eol.join(out)
        if new != t:
            changed += 1
            sys.stdout.writelines(difflib.unified_diff(t.splitlines(True), new.splitlines(True), rp, rp + " (생성)"))
            print()
            if a.write:
                write_utf8(p, new)
    print(f"바뀐 기획 문서 {changed}개" + (" — 썼다" if a.write and changed else " — 미리보기(--write 로 쓴다)" if changed else ""))
    return 0


def build_index(prof: Profile) -> dict:
    edges, nodes = [], {}
    for r in all_requirements(prof):
        if r["op"] == "REMOVED":
            continue
        rid = f"REQ:{r['name']}"
        loc = f"{rel(prof, r['file'])}:{r['line']}"
        nodes[rid] = {"kind": "requirement", "at": loc}
        for pid in sorted(r["plan"]):
            nodes.setdefault(pid, {"kind": "plan"})
            edges.append({"from": pid, "to": rid, "kind": "근거", "at": loc})
        for s in r["scenarios"]:
            sid = s["id"] or f"SCN?:{s['title']}"
            nodes[sid] = {"kind": "scenario", "at": f"{rel(prof, r['file'])}:{s['line']}"}
            edges.append({"from": rid, "to": sid, "kind": "시나리오", "at": nodes[sid]["at"]})
    for f in (f for f in all_files(prof.root) if match_any(f, prof.test_globs())):
        t = read_text(prof.root / f) or ""
        for n, line in enumerate(t.split("\n"), 1):
            for sid in scn_ids(prof, line):
                nodes.setdefault(sid, {"kind": "scenario", "at": None})
                edges.append({"from": sid, "to": f"TEST:{f}", "kind": "테스트", "at": f"{f}:{n}"})
                nodes[f"TEST:{f}"] = {"kind": "test"}
    for x in scan_asm(prof, None):
        nodes[x["id"]] = {"kind": "assumption", "at": f"{x['file']}:{x['line']}"}
        edges.append({"from": x["id"], "to": f"FILE:{x['file']}", "kind": "가정", "at": f"{x['file']}:{x['line']}"})
    rev = git(prof.root, "rev-parse", "--short", "HEAD", check=False).strip()
    return {"revision": rev, "generated": dt.datetime.now().isoformat(timespec="seconds"), "nodes": nodes, "edges": edges}


BASELINE = "trace-baseline.json"
PLAN_GROUPS = ("change·스펙도 테스트도 없음", "스펙에는 있고 테스트 없음", "테스트만 있고 스펙에 없음")
MERGED_GROUP = "합치거나 없앤 Scenario (빈칸 아님)"


def load_baseline(prof: Profile) -> dict | None:
    p = prof.root / ".specloop" / BASELINE
    if not p.exists():
        return None
    try:
        return json.loads(read_text(p) or "{}")
    except json.JSONDecodeError:
        raise UsageError(f"{p} 형식 오류 — trace baseline 으로 다시 만든다")


def split_base(base: dict | None, name: str, ids: list[str]) -> tuple[list[str], int]:
    """(기준선 이후 새로 생긴 것, 기준선부터 있던 수). 기준선이 없으면 전부 새 것."""
    if base is None:
        return ids, 0
    old = set(base.get("groups", {}).get(name, []))
    new = [i for i in ids if i not in old]
    return new, len(ids) - len(new)


def group_head(base: dict | None, name: str, total: int, new: int, old: int) -> str:
    if base is None:
        return f"{name} {total}"
    return f"{name} {total} (기준선 이후 새 것 {new} · 기준선부터 있던 것 {old})"


def orphan_groups(nodes: dict, edges: list[dict]) -> dict[str, list[str]]:
    has_plan = {e["to"] for e in edges if e["kind"] == "근거"}
    has_test = {e["from"] for e in edges if e["kind"] == "테스트"}
    in_spec = {e["to"] for e in edges if e["kind"] == "시나리오"}
    return {
        "근거(기획 ID) 없는 Requirement": [k for k, v in nodes.items() if v["kind"] == "requirement" and k not in has_plan],
        "ID 없는 Scenario": sorted(k for k in in_spec if k.startswith("SCN?:")),
        "테스트 없는 Scenario": sorted(k for k in in_spec if k not in has_test and not k.startswith("SCN?:")),
        "스펙에 없는 Scenario ID를 적은 테스트": sorted({e["from"] for e in edges if e["kind"] == "테스트"} - in_spec),
    }


def plan_gap_groups(prof: Profile, edges: list[dict], only: str = "") -> tuple[dict, set, set, dict[str, list[dict]]]:
    """기획 문서의 Scenario 중 어떤 change·스펙에도, 어떤 테스트에도 걸리지 않은 것 — 아무도 맡지 않은 기획."""
    if not prof.plan_root:
        raise UsageError("[plan] root 가 없다 — 기획 문서가 있어야 plan-gaps 를 본다")
    plan = {k: v for k, v in plan_scenarios(prof).items()
            if not only or k.startswith(only) or only in v["file"].relative_to(prof.plan_root).as_posix()}
    in_spec: set[str] = set()
    for f in prof.openspec.rglob("*.md") if prof.openspec.is_dir() else []:
        if f.name not in (TC, REVIEW):
            in_spec |= scn_ids(prof, read_text(f) or "")
    tested = {e["from"] for e in edges if e["kind"] == "테스트"}
    groups: dict[str, list[dict]] = {g: [] for g in PLAN_GROUPS}
    if prof.re_merged:
        groups[MERGED_GROUP] = []
    for sid, s in sorted(plan.items(), key=lambda kv: (str(kv[1]["file"]), kv[1]["line"])):
        sp, te = sid in in_spec, sid in tested
        if s.get("merged"):
            groups[MERGED_GROUP].append(s)
        elif not (sp and te):
            groups[PLAN_GROUPS[1] if sp else PLAN_GROUPS[2] if te else PLAN_GROUPS[0]].append(s)
    return plan, in_spec, tested, groups


def trace_plan_gaps(prof: Profile, edges: list[dict], only: str = "", show_all: bool = False) -> int:
    plan, in_spec, tested, groups = plan_gap_groups(prof, edges, only)
    if not plan:
        print("기획 문서에서 Scenario 를 못 찾았다 ([plan] globs·scenario_keywords, [ids] scenario 확인)")
        return 0
    base = load_baseline(prof)
    print(f"기획 Scenario {len(plan)} · 스펙에 걸림 {sum(1 for k in plan if k in in_spec)}"
          f" · 테스트에 걸림 {sum(1 for k in plan if k in tested)}")
    for name, items in groups.items():
        new, old = split_base(base, name, [s["id"] for s in items])
        print(f"\n{group_head(base, name, len(items), len(new), old)}")
        keep = set(new) if base is not None and not show_all else {s["id"] for s in items}
        last = None
        for s in items:
            if s["id"] not in keep:
                continue
            f = s["file"].relative_to(prof.plan_root).as_posix()
            if f != last:
                print(f"  {f}")
                last = f
            print(f"    {s['id']}  {s['title'].replace(s['id'], '').strip()}  :{s['line']}"
                  + (f"  — {s['merged']}" if s.get("merged") else ""))
    return 0


def trace_baseline(prof: Profile, idx: dict) -> int:
    """지금의 고아·빈칸을 기준선으로 적는다. 이후 orphans·plan-gaps 는 기준선 이후 새로 생긴 것만 나열한다."""
    groups = orphan_groups(idx["nodes"], idx["edges"])
    if prof.plan_root and plan_scenarios(prof):
        _, _, _, pg = plan_gap_groups(prof, idx["edges"])
        groups.update({k: [s["id"] for s in v] for k, v in pg.items()})
    data = {"created": dt.date.today().isoformat(), "revision": idx["revision"],
            "note": "specloop trace baseline — 도입 시점의 빚. 커밋해서 팀이 같이 쓴다. 다시 만들면 빚이 지워진다.",
            "groups": groups}
    out = prof.root / ".specloop" / BASELINE
    write_utf8(out, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(f"기준선: {out} · 리비전 {idx['revision']}")
    for k, v in groups.items():
        print(f"  {k} {len(v)}")
    return 0


def trace_id_candidates(prof: Profile, only: str = "") -> int:
    """Scenario ID 가 없는 테스트 파일마다, git 기록에서 같은 커밋에 함께 바뀐 change 와 그 Scenario 를 후보로.

    이름 문자열은 맞추지 않는다(틀린 연결을 만든다). 확정은 사람: 맞는 ID 를 테스트 이름·주석에 적는다.
    """
    tests = [f for f in all_files(prof.root) if match_any(f, prof.test_globs()) and f.startswith(only)]
    bare = {f for f in tests if not prof.re_scn.search(read_text(prof.root / f) or "")}
    osp = re.escape(prof.openspec_rel.rstrip("/"))
    chg_re = re.compile(rf"^{osp}/changes/(?:archive/\d{{4}}-\d{{2}}-\d{{2}}-)?([^/]+)/")
    log = git(prof.root, "log", "-n", "3000", "--name-only", "--format=@@%H", check=False)
    counter: dict[str, dict[str, int]] = {}
    for commit in log.split("@@")[1:]:
        names = [x for x in commit.split("\n")[1:] if x]
        chg = {m[1] for x in names if (m := chg_re.match(x)) and m[1] != "archive"}
        if not chg:
            continue
        for f in names:
            if f in bare:
                for c in chg:
                    counter.setdefault(f, {}).setdefault(c, 0)
                    counter[f][c] += 1
    plan = plan_scenarios(prof) if prof.scn_source != "spec" else {}
    print(f"Scenario ID 없는 테스트 파일 {len(bare)} / {len(tests)} · git 기록으로 후보가 있는 것 {len(counter)}")
    print("확정은 사람이 한다: 맞는 Scenario ID 를 테스트 이름이나 주석에 적는다. 후보가 틀렸으면 적지 않는다.")
    for f in sorted(counter):
        print(f"\n{f}")
        for c, n in sorted(counter[f].items(), key=lambda kv: -kv[1])[:3]:
            d, _ = change_dir(prof, c)
            scns = [(s["id"], s["title"]) for s in change_scenarios(prof, d) if s["id"]] if d else []
            if d and plan:
                scns += [(i, plan[i]["title"]) for i in sorted(cited_ids(prof, d)) if i in plan and i not in dict(scns)]
            note = ""
            if d and plan and not scns:     # Scenario ID 대신 기획 문서 ID 만 적은 change → 가장 많이 적은 문서 둘의 Scenario
                cnt: dict[str, int] = {}
                for f in d.rglob("*.md"):
                    if f.name not in (TC, REVIEW):
                        for m in prof.re_plan.finditer(read_text(f) or ""):
                            cnt[m.group(0)] = cnt.get(m.group(0), 0) + 1
                docs = [k for k, _ in sorted(cnt.items(), key=lambda kv: -kv[1])[:2]]
                scns = [(i, s["title"]) for i, s in sorted(plan.items())
                        if any(i.startswith(doc) or doc in s["file"].name for doc in docs)]
                note = f" — Scenario ID 대신 기획 문서 {', '.join(docs)} 를 적었다: 그 문서의 Scenario" if docs else ""
            print(f"  {c} (같은 커밋 {n}번){'' if d else ' — change 폴더 없음'}{note}")
            for sid, title in scns[:8]:
                print(f"    {sid}  {title.replace(sid, '').strip()}")
            if len(scns) > 8:
                print(f"    … {len(scns) - 8}개 더")
    return 0


def cmd_trace(prof: Profile, a) -> int:
    idx = build_index(prof)
    out = prof.root / ".specloop" / "trace-index.json"
    out.parent.mkdir(exist_ok=True)
    write_utf8(out, json.dumps(idx, ensure_ascii=False, indent=1) + "\n")
    nodes, edges = idx["nodes"], idx["edges"]
    kinds: dict[str, int] = {}
    for v in nodes.values():
        kinds[v["kind"]] = kinds.get(v["kind"], 0) + 1
    print(f"색인: {out} · 리비전 {idx['revision']} · " + " · ".join(f"{k} {v}" for k, v in sorted(kinds.items())) + f" · 연결 {len(edges)}")
    q = a.query or "orphans"
    if q == "baseline":
        return trace_baseline(prof, idx)
    if q == "id-candidates":
        return trace_id_candidates(prof, a.id or "")
    if q == "orphans":
        base = load_baseline(prof)
        if base:
            print(f"기준선: {base.get('created')} · 리비전 {base.get('revision')} — 그 뒤 새로 생긴 것만 나열 (--all 이면 전부)")
        groups = orphan_groups(nodes, edges)
        in_spec = {e["to"] for e in edges if e["kind"] == "시나리오"}
        for name, ids in groups.items():
            new, old = split_base(base, name, ids)
            extra = " (멀티레포: 이 저장소 테스트만 봄)" if name == "테스트 없는 Scenario" and prof.layout == "multi" else ""
            print(f"\n{group_head(base, name, len(ids), len(new), old)}{extra}")
            for k in (ids if base is None or a.all else new):
                if name == "스펙에 없는 Scenario ID를 적은 테스트":
                    for e in edges:
                        if e["from"] == k and e["kind"] == "테스트":
                            print(f"  {k}  {e['at']}")
                else:
                    print(f"  {k}  {nodes[k]['at']}")
        last: dict[str, str] = {}
        for k in in_spec:
            m = re.match(r"^(.*?)(\d+)$", k)
            if m and not k.startswith("SCN?:"):
                if m[1] not in last or int(m[2]) > int(last[m[1]][len(m[1]):]):
                    last[m[1]] = k
        print("영역별 마지막 Scenario 번호 (새 번호는 이 다음)")
        for area in sorted(last):
            print(f"  {last[area]}")
        return 0
    if q == "plan-gaps":
        return trace_plan_gaps(prof, edges, a.id or "", a.all)
    if q == "impact":
        if not a.id:
            raise UsageError("trace impact <ID>")
        seen, frontier = {a.id}, [a.id]
        while frontier:
            cur = frontier.pop()
            for e in edges:
                if e["from"] == cur and e["to"] not in seen:
                    seen.add(e["to"]); frontier.append(e["to"])
                    print(f"{e['kind']}\t{cur} → {e['to']}\t{e['at']}")
        if len(seen) == 1:
            print(f"{a.id} 에서 이어지는 것이 없다")
        return 0
    raise UsageError("trace [orphans | plan-gaps [접두] | baseline | id-candidates [경로] | impact <ID>] [--all]")


def unlooped_note(prof: Profile, loops: list[Path]) -> str:
    """loop.md 없는(바퀴가 아닌) 진행 중 change — 도입 초기 저장소에서 아카이브 안 된 것이 얼마나 쌓였나."""
    if not prof.changes.is_dir():
        return ""
    names = {d.name for d in loops}
    other = [d for d in prof.changes.iterdir() if d.is_dir() and d.name != "archive" and d.name not in names]
    if not other:
        return ""
    ages = []
    for d in other:
        ct = git(prof.root, "log", "-1", "--format=%ct", "--", rel(prof, d), check=False).strip()
        if ct.isdigit():
            ages.append(((dt.datetime.now() - dt.datetime.fromtimestamp(int(ct))).days, d.name))
    old = max(ages) if ages else None
    return (f"바퀴가 아닌 진행 중 change {len(other)}개 (아카이브 안 됨"
            + (f", 가장 오래 손 안 댄 것 {old[1]} {old[0]}일" if old else "") + ")")


def cmd_status(prof: Profile, a) -> int:
    loops = active_loops(prof)
    note = unlooped_note(prof, loops)
    if not loops:
        print("진행 중 바퀴 없음. OpenSpec change 를 만든 뒤 /specloop start <change-id>")
        if note:
            print(note)
        return 0
    print("| 바퀴(change) | 단계 | 시작 | 참조 | 가정(대기/전체) | Scenario | 다음 |")
    print("|---|---|---|---|---|---|---|")
    for d in loops:
        t = read_text(d / LOOP) or ""
        asm = parse_table(t, "가정")
        pend = sum(1 for r in asm if (r.get("상태") or "대기") not in ("승인", "기각"))
        stage = field(t, "단계")
        nxt = field(t, "다음") or NEXT.get(stage, "").format(id=d.name)
        nscn = len({s["id"] for s in change_scenarios(prof, d) if s["id"]})
        hf = " (핫픽스)" if field(t, "핫픽스").startswith("예") else ""
        print(f"| {d.name}{hf} | {stage} | {field(t, '시작')} | {field(t, '참조')} | {pend}/{len(asm)} | {nscn} | {nxt} |")
    if note:
        print("\n" + note)
    if prof.archive == "after_merge":
        late = []
        for d in loops:
            t = read_text(d / LOOP) or ""
            if field(t, "단계") == "5-close":
                start = parse_date(field(t, "시작"))
                late.append((d.name, business_days_between(start, dt.date.today()) if start else -1))
        if late:
            old = max(late, key=lambda x: x[1])
            print(f"\n닫혔지만 아카이브 안 된 바퀴 {len(late)} · 가장 오래된 것 {old[0]} (시작부터 영업일 {old[1]}일)")
            for n, days in late:
                if days > prof.archive_days:
                    print(f"  주의: {n} 시작부터 영업일 {days}일 > archive_days {prof.archive_days} — QA 가 끝났으면 openspec archive {n} --yes")
    b = blockers(prof)
    if b:
        print("\n먼저 처리할 것:")
        for x in b:
            print(f"  - {x}")
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="specloop", description="스펙 한 바퀴 기계 검사 (한 바퀴 = OpenSpec change 하나)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("new"); p.add_argument("change"); p.add_argument("--title"); p.add_argument("--ref")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("hotfix"); p.add_argument("change"); p.add_argument("--days", type=int)
    p.add_argument("--title"); p.add_argument("--ref")
    p = sub.add_parser("stage"); p.add_argument("change"); p.add_argument("stage"); p.add_argument("--next")
    p.add_argument("--check", action="store_true", help="끝 조건만 확인하고 기록하지 않는다")
    p.add_argument("--force", action="store_true"); p.add_argument("--why"); p.add_argument("--results", nargs="*")
    p.add_argument("--only-results", action="store_true", help="--results 만 읽는다 (기본: 프로필 results 에 더함)")
    p = sub.add_parser("hook"); p.add_argument("change"); p.add_argument("when")
    p.add_argument("--run", action="store_true", help="run 훅 실행 (이미 통과한 것은 건너뜀)")
    p.add_argument("--again", action="store_true", help="통과한 run 훅도 다시"); p.add_argument("--yes", action="store_true")
    p.add_argument("--mark"); p.add_argument("--result"); p.add_argument("--note")
    p = sub.add_parser("grade"); p.add_argument("files", nargs="*"); p.add_argument("--base")
    p = sub.add_parser("asm"); p.add_argument("--change")
    p = sub.add_parser("tc"); p.add_argument("--change"); p.add_argument("--results", nargs="*")
    p.add_argument("--only-results", action="store_true", help="--results 만 읽는다 (기본: 프로필 results 에 더함)")
    p.add_argument("--write", action="store_true")
    p.add_argument("--scaffold", action="store_true", help="TC 문서(tc/<ID>.feature)가 필요한데 없는 Scenario 에 뼈대(앞서 archive 된 change 에 같은 ID 의 TC 문서가 있으면 가장 최근 것을 가져와 머리 경로와 「# 스펙」 주석만 지금 스펙으로, 지문은 그대로. 같은 ID 를 다른 뜻으로 쓴 Scenario 는 가져오지 않고 빈 뼈대). 이미 있는 TC 문서는 「# 스펙」 주석과 머리 주석 「# 스펙: <델타 경로>」만 지금 스펙으로(경로는 델타 파일을 다른 폴더로 옮긴 뒤 새로 받는다)")
    p.add_argument("--given", action="append", metavar="줄",
                   help="--scaffold 와 같이: 문서마다 같은 준비(계정, 시작 화면) 문장. 새 뼈대의 Given 과, 이미 있는 TC 문서 중 Given 이 괄호 빈칸 그대로인 것을 "
                        "이 문장으로 채운다(여러 번 주면 Given, And 줄). 사람이 채운 Given, 지문, When, Then, 주석은 안 건드린다. 채운 문서와 건너뛴 문서 수를 보인다")
    p.add_argument("--stamp", nargs="+", metavar="ID",
                   help="단계를 다시 맞춘 TC 문서에 지금 스펙 지문을 찍는다. ID 는 여러 개를 공백으로 이어 준다"
                        "(ID 없이 전부 찍는 옵션은 없다: 도구는 사람이 단계를 다시 맞췄는지 볼 수 없어 옵션이 점검을 지키지 못한다."
                        " 「모든 문서의 단계를 맞춘 뒤에만 찍는다」는 검사 없는 에이전트 지침이다."
                        " 한 줄 예시(bash 에서, 스펙 폴더 기준)는 references/core.md 「지문」)")
    p.add_argument("--audit", type=int, nargs="?", const=10, metavar="N",
                   help="연결된 (Scenario, 테스트) 쌍 새 표본 N개(기본 10)를 .specloop/tc-audit.md 에 판정 칸과 함께 더한다. 부를 때마다 더하니 "
                        "집계만 볼 때는 tc 만 부르고, 새 표본 없이 표만 정리하려면 --audit 0")
    p.add_argument("--seed", type=int, help="--audit 표본을 다시 같게 뽑을 때")
    p = sub.add_parser("check"); p.add_argument("--base")
    p.add_argument("--change", help="바퀴 id. 여러 바퀴를 한 브랜치에서 고쳤으면 a,b,c")
    p.add_argument("--guess", choices=["line", "file"], default="line",
                   help="고친 바퀴 추정: 바뀐 테스트 줄의 ID(기본) | 바뀐 테스트 파일 전체의 ID")
    p.add_argument("--results", nargs="*"); p.add_argument("--stage", choices=["build", "merge"], default="merge")
    p.add_argument("--only-results", action="store_true", help="--results 만 읽는다 (기본: 프로필 results 에 더함)")
    p.add_argument("--no-openspec", action="store_true", help="openspec validate 생략 (오프라인·테스트용)")
    p = sub.add_parser("render-plan"); p.add_argument("--write", action="store_true")
    p = sub.add_parser("trace"); p.add_argument("query", nargs="?"); p.add_argument("id", nargs="?")
    p.add_argument("--all", action="store_true", help="기준선이 있어도 전부 나열")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    try:
        prof = Profile(repo_root(Path.cwd()))
        prof.only_results = bool(getattr(a, "only_results", False))
        return {
            "doctor": cmd_doctor, "new": cmd_new, "hotfix": cmd_hotfix, "stage": cmd_stage, "hook": cmd_hook,
            "grade": cmd_grade,
            "asm": cmd_asm, "tc": cmd_tc, "check": cmd_check, "render-plan": cmd_render_plan,
            "trace": cmd_trace, "status": cmd_status,
        }[a.cmd](prof, a)
    except UsageError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
