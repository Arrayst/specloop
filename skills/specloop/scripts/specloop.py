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

import argparse
import datetime as dt
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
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
HOOK_KINDS = ("run", "do", "skill")
HOOK_LOG = "훅 기록"
SAFE_VAL = re.compile(r"^[A-Za-z0-9._/\\#:@+=~-]*$")   # 셸 명령에 그대로 넣어도 되는 값
RESULTS_DIR = ".specloop/results/**/*.xml"             # 팩이 JUnit 결과를 두는 곳 (늘 결과로 읽는다)
DONE = ("통과", "건너뜀")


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

class Profile:
    def __init__(self, root: Path):
        self.root = root
        path = root / ".specloop" / "profile.toml"
        if not path.exists():
            raise UsageError(f"프로필이 없다: {path}\n→ /specloop init 으로 먼저 만든다.")
        with open(path, "rb") as f:
            self.raw = tomllib.load(f)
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


def set_field(text: str, name: str, value: str) -> str:
    return re.sub(rf"^- {re.escape(name)}:[^\r\n]*", f"- {name}: {value}", text, count=1, flags=re.M)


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
                out.append({**s, "req": r["name"], "file": f})
    return out


def rel(prof: Profile, p: Path) -> str:
    try:
        return p.resolve().relative_to(prof.root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


# ---------------------------------------------------------------- 가정

def scan_asm(prof: Profile, cid: str | None) -> list[dict]:
    found = []
    skip = (".specloop/", prof.openspec_rel.rstrip("/") + "/")
    for f in all_files(prof.root):
        if f.startswith(skip):
            continue
        t = read_text(prof.root / f)
        if not t or "TODO(ASM-" not in t:
            continue
        for n, line in enumerate(t.split("\n"), 1):
            for m in ASM_RE.finditer(line):
                k = m[1]
                if cid and k != cid:
                    continue
                found.append({"id": f"ASM-{k}-{m[2]}", "change": k, "file": f, "line": n,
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

def load_results(root: Path, globs: list[str]) -> list[dict]:
    cases = []
    files = [root / f for f in xml_files(root) if match_any(f, globs)]
    for f in files:
        try:
            tree = ET.parse(f)
        except (ET.ParseError, OSError):
            continue
        for tc in tree.iter("testcase"):
            st = "pass"
            if tc.find("failure") is not None or tc.find("error") is not None:
                st = "fail"
            elif tc.find("skipped") is not None:
                st = "skip"
            ev = [p.get("value", "") for p in tc.iter("property") if p.get("name") == "evidence" and p.get("value")]
            cases.append({"name": tc.get("name", ""), "classname": tc.get("classname", ""), "status": st,
                          "evidence": ev, "source": f.relative_to(root).as_posix()})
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

def tc_matrix(prof: Profile, cid: str, result_globs: list[str] | None) -> tuple[list[dict], dict, list[str]]:
    """한 바퀴의 TC 표. 행마다 Scenario · 종류 · 테스트 위치 · 결과.

    결과: 통과 / 실패 / skip / 미실행 / 테스트 없음 / 결과 없음 / 수동 대기 / 수동 확인
    """
    problems: list[str] = []
    d, _ = change_dir(prof, cid)
    loop = read_text(d / LOOP) if d and (d / LOOP).exists() else None
    names = prof.surface_names()
    rows: dict[str, dict] = {}
    if d:
        for s in change_scenarios(prof, d):
            if not s["id"]:
                problems.append(f"Scenario 머리줄에 ID 없음: {rel(prof, s['file'])}:{s['line']} {s['title']}")
                continue
            if prof.layout == "multi" and not prof.is_spec_home:
                continue   # 멀티레포 코드 저장소는 loop.md 표에서 이 표면 것만
            rows[s["id"]] = {"id": s["id"], "title": s["title"], "body": s["body"], "surface": "", "kind": "자동"}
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
    manual = {}
    if loop:
        for r in parse_table(loop, "수동 확인"):
            m = prof.re_scn.search(r.get("Scenario", ""))
            if m:
                manual[m.group(0)] = r.get("결과", "")
    count = link_tests(prof, rows, result_globs or prof.result_globs(), manual)
    return [rows[k] for k in sorted(rows)], count, problems


MANUAL = [   # 수동 확인 「결과」 칸 → (tc 결과, 셈)
    (("P", "PASS", "통과", "OK"), "수동 통과", "pass"),
    (("F", "FAIL", "실패"), "수동 실패", "fail"),
    (("B", "막힘", "BLOCKED"), "수동 막힘", "unrun"),
    (("N/A", "NA", "제외"), "수동 제외", "pass"),
]


def manual_result(v: str) -> tuple[str, str]:
    v = (v or "").strip()
    if not v:
        return "수동 대기", "unrun"
    for keys, res, cnt in MANUAL:
        if v.upper() in keys or v.split()[0].upper() in keys:
            return res, cnt
    return "수동 확인", "pass"          # 자유 서술 ("확인함 — 홍길동") 은 확인으로 본다


def link_tests(prof: Profile, rows: dict[str, dict], rglobs: list[str], manual: dict[str, str] | None = None) -> dict:
    """rows(Scenario ID → 행)에 테스트 위치·결과·증거를 채운다. 행에 kind(자동/수동)가 있어야 한다.

    테스트 파일에 ID 가 없어도 결과(JUnit) 이름에 ID 가 있으면 연결된 것으로 본다 (E2E 실행기 팩).
    """
    manual = manual or {}
    hits: dict[str, list[str]] = {}
    for f in (f for f in all_files(prof.root) if match_any(f, prof.test_globs())):
        t = read_text(prof.root / f) or ""
        for n, line in enumerate(t.split("\n"), 1):
            for sid in rows:
                if has_id(line, sid):
                    hits.setdefault(sid, []).append(f"{f}:{n}")
    cases = load_results(prof.root, rglobs) if rglobs else []
    count = {"pass": 0, "fail": 0, "unrun": 0, "missing": 0}
    for sid, row in sorted(rows.items()):
        row["tests"], row["evidence"] = hits.get(sid, []), []
        if row["kind"] == "수동":
            row["result"], c = manual_result(manual.get(sid, ""))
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
    return count


def render_tc(cid: str, rows: list[dict], count: dict, rev: str) -> str:
    out = [f"# TC — {cid}", "",
           f"> `specloop tc` 가 스펙·테스트·실행 결과에서 생성한다. 손으로 고치지 않는다. "
           f"(생성 {dt.date.today().isoformat()} · 리비전 {rev or '-'})", "",
           f"통과 {count['pass']} · 실패 {count['fail']} · 미실행 {count['unrun']} · 테스트 없음 {count['missing']}", "",
           "| Scenario | 내용 | 표면 | 종류 | 테스트 | 결과 |" + (" 증거 |" if any(r.get("evidence") for r in rows) else ""),
           "|---|---|---|---|---|---|" + ("---|" if any(r.get("evidence") for r in rows) else "")]
    with_ev = any(r.get("evidence") for r in rows)
    for r in rows:
        title = r["title"].replace(r["id"], "").strip() or "-"
        steps = " / ".join(b.lstrip("- ").replace("**", "") for b in r["body"][:4])
        what = f"{title}<br>{steps}" if steps else title
        tests = "<br>".join(f"`{t}`" for t in r["tests"][:3]) or "-"
        line = f"| {r['id']} | {what.replace('|', '/')} | {r['surface'] or '-'} | {r['kind']} | {tests} | {r['result']} |"
        if with_ev:
            line += " " + ("<br>".join(f"`{e}`" for e in r.get("evidence", [])[:3]) or "-") + " |"
        out.append(line)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 명령

def cmd_doctor(prof: Profile, a) -> int:
    errs, warns = [], []
    print(f"프로필: {prof.name} · {prof.layout} · {prof.strength}")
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
    files = all_files(prof.root)
    for g in GRADE_ORDER:
        n = sum(1 for f in files if prof.grade(f) == g)
        print(f"등급 {g}: 패턴 {len(prof.grades[g])} · 해당 파일 {n}")
    nb = sum(1 for f in files if match_any(f, prof.behavior_globs()))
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


def review_items(review: str) -> tuple[list[tuple[str, str]], list[str]]:
    """review.md → ([(질문, 답)], [의견 줄])."""
    qs = []
    for m in re.finditer(r"^###\s+(Q\d+[^\n]*)\n(.*?)(?=^###\s|^##\s|\Z)", review.replace("\r\n", "\n"), re.M | re.S):
        ans = re.search(r"^\s*-\s*\*\*답:\*\*[ \t]*([^\n]*)", m[2], re.M)
        qs.append((m[1].strip(), ans[1].strip() if ans else ""))
    body = re.sub(r"<!--.*?-->", "", section(review, "의견"), flags=re.S)
    opinions = [l.strip() for l in body.split("\n") if l.strip() and not l.strip().startswith(">")]
    return qs, opinions


def stage_gaps(prof: Profile, cid: str, code: str, results: list[str] | None) -> list[str]:
    """그 단계의 끝 조건 중 못 채운 것. 기계로 확인할 수 있는 것만 본다 (references/stages.md 「끝 조건」)."""
    d, archived = change_dir(prof, cid)
    loop = read_text(d / LOOP) or ""
    gaps: list[str] = []

    def tc_gaps(allow_manual_wait: bool) -> None:
        rows, _, problems = tc_matrix(prof, cid, results)
        gaps.extend(problems)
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
        if not field(rv, "무엇을 만들었나"):
            gaps.append("review.md 「보고」의 「무엇을 만들었나」가 비었다")
        if "(무엇을 정하나)" in rv:
            gaps.append("review.md 질문이 템플릿 그대로다 (질문이 없으면 Q 절을 지운다)")
    elif code == "4-align":
        qs, opinions = review_items(read_text(d / REVIEW) or "")
        gaps += [f"review.md {q}: 답이 없다" for q, ans in qs if not ans]
        need = sum(1 for _, ans in qs if ans) + len(opinions)
        have = len(parse_table(loop, "반영 기록"))
        if have < need:
            gaps.append(f"「반영 기록」 {have}행 < 받은 답·의견 {need}건 — 하나씩 어디에 반영했는지 적는다")
        for r in parse_table(read_text(d / REVIEW) or "", "스펙·기획 반영 제안"):
            if not r.get("승인"):
                gaps.append(f"승인 칸이 빈 반영 제안: {r.get('대상', '')} — {r.get('무엇을 바꾸나', '')}")
        if not archived:
            gaps.append(f"아직 archive 안 됨 (openspec archive {cid} --yes)")
        tc_gaps(allow_manual_wait=True)
    elif code == "5-close":
        pr = field(loop, "브랜치·PR") + " " + field(section(loop, "닫기"), "관련 PR")
        if not re.search(r"https?://|[#!]\d+", pr):
            gaps.append("PR 링크·번호가 loop.md 「브랜치·PR」이나 「닫기」에 없다")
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
    if a.stage not in NEXT:
        raise UsageError(f"단계는 {', '.join(NEXT)} 중 하나")
    gaps = stage_gaps(prof, a.change, a.stage, a.results)
    if gaps:
        print(f"{a.change}: {a.stage} 끝 조건 중 못 채운 것 {len(gaps)}")
        for g in gaps:
            print(f"  - {g}")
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
    when = a.when
    if when in STAGES:
        ons = [f"before:{when}", f"after:{when}"]
    elif HOOK_ON.match(when):
        ons = [when]
    else:
        raise UsageError(f"시점은 <단계> 또는 before:<단계>·after:<단계> (단계: {', '.join(STAGES)})")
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


def cmd_tc(prof: Profile, a) -> int:
    cids = [resolve_change(prof, a.change)] if a.change else [d.name for d in active_loops(prof)]
    cids = [c for c in cids if c]
    if not cids:
        raise UsageError("진행 중 바퀴가 없다. --change <id>")
    rev = git(prof.root, "rev-parse", "--short", "HEAD", check=False).strip()
    for cid in cids:
        d, _ = change_dir(prof, cid)
        if not d:
            raise UsageError(f"change 가 없다: {cid}")
        rows, count, problems = tc_matrix(prof, cid, a.results)
        text = render_tc(cid, rows, count, rev)
        print(f"[{cid}] Scenario {len(rows)} · 통과 {count['pass']} · 실패 {count['fail']}"
              f" · 미실행 {count['unrun']} · 테스트 없음 {count['missing']}")
        for r in rows:
            if r["result"] in ("테스트 없음", "실패", "미실행", "skip", "결과 없음", "수동 대기", "수동 실패", "수동 막힘"):
                print(f"  {r['result']}\t{r['id']}\t{r['title']}")
                if r["result"] == "테스트 없음":
                    for b in r["body"]:
                        print(f"      {b}")
        for p in problems:
            print(f"  문제: {p}")
        if a.write:
            if not prof.is_spec_home:
                print("  (멀티레포 코드 저장소: tc.md 는 스펙 집에서 쓴다 — 출력만)")
            else:
                write_utf8(d / TC, text)
                print(f"  썼다: {d / TC}")
    return 0


def cmd_check(prof: Profile, a) -> int:
    stage = a.stage
    base = a.base or prof.base
    files = changed_files(prof.root, base)
    cid = resolve_change(prof, a.change, files)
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
            if m and m[1] != "archive" and (prof.changes / m[1]).exists():
                active.add(m[1])
        for c in sorted(active):
            g1.append(f"변경 '{c}' 가 아카이브되지 않았다 (openspec archive {c} --yes)")
        touched_delta = any(re.match(rf"^{re.escape(osp)}changes/.+/specs/", f) for f in files)
        touched_base = any(f.startswith(osp + "specs/") for f in files)
        if touched_delta and not touched_base and not active:
            g1.append("스펙 변경분이 있는데 기준본 openspec/specs/ 변경이 없다")
        if not a.no_openspec:
            p = run(["openspec", "validate", "--all", "--strict", "--no-interactive"], prof.spec_home, check=False, shell=True)
            if p.returncode != 0:
                errors.append("G1 openspec validate --strict 실패:\n" + (p.stdout + p.stderr).strip()[-1500:])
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
    rows, count = [], {"pass": 0, "fail": 0, "unrun": 0, "missing": 0, "cases": 0}
    if cid is None:
        warns.append("G3 바퀴를 정하지 못했다 — --change <id> (이번 diff 가 건드린 바퀴가 둘 이상이거나 없음)")
    elif change_dir(prof, cid)[0] is None:
        errors.append(f"G3 change 가 없다: {cid}")
    else:
        rows, count, problems = tc_matrix(prof, cid, a.results)
        errors += [f"G3 {p}" for p in problems]
        for r in rows:
            res = r["result"]
            if res == "테스트 없음":
                errors.append(f"G3 {r['id']} 를 적은 테스트가 없다")
            elif res == "실패":
                errors.append(f"G3 {r['id']} 실패")
            elif res == "skip":
                errors.append(f"G3 {r['id']} skip 만 있다")
            elif res == "미실행":
                errors.append(f"G3 {r['id']} 실행 결과에 없다 ({', '.join(r['tests'])})")
            elif res == "수동 실패":
                errors.append(f"G3 {r['id']} 수동 확인 실패 (loop.md 「수동 확인」)")
            elif res in ("수동 대기", "수동 막힘"):
                soft.append(f"G3 {r['id']} {res} (loop.md 「수동 확인」)")
        if any(r["result"] == "결과 없음" for r in rows):
            msg = "G3 테스트 결과 파일이 없다 — 자동 Scenario 는 미실행으로 센다 (--results 로 지정)"
            (errors if stage == "merge" and prof.strength == "full" else warns).append(msg)

    a_err, a_warn, st = asm_report(prof, cid, stage) if cid else ([], [], {"pending": 0})
    errors += [f"ASM {x}" for x in a_err]
    warns += [f"ASM {x}" for x in a_warn]

    print(f"[specloop check] {prof.name} · {cid or '(바퀴 없음)'} · 단계 {stage} · 기준 {base} · 바뀐 파일 {len(files)}")
    print("| 연결 누락 | 실행 (통과 / 실패 / 미실행) | 사람 승인 |")
    print(f"| {count['missing']} | {count['pass']} / {count['fail']} / {count['unrun']} | 미승인 가정 {st['pending']} |")
    print(f"Scenario {len(rows)}개 · 동작 파일 변경 {len(beh)} · 결과 testcase {count['cases']}")
    for w in warns:
        print(f"주의: {w}")
    for e in errors:
        print(f"실패: {e}")
    print("결과: " + ("실패" if errors else "통과"))
    return 1 if errors else 0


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
            for sid in set(prof.re_scn.findall(line)):
                nodes.setdefault(sid, {"kind": "scenario", "at": None})
                edges.append({"from": sid, "to": f"TEST:{f}", "kind": "테스트", "at": f"{f}:{n}"})
                nodes[f"TEST:{f}"] = {"kind": "test"}
    for x in scan_asm(prof, None):
        nodes[x["id"]] = {"kind": "assumption", "at": f"{x['file']}:{x['line']}"}
        edges.append({"from": x["id"], "to": f"FILE:{x['file']}", "kind": "가정", "at": f"{x['file']}:{x['line']}"})
    rev = git(prof.root, "rev-parse", "--short", "HEAD", check=False).strip()
    return {"revision": rev, "generated": dt.datetime.now().isoformat(timespec="seconds"), "nodes": nodes, "edges": edges}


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
    if q == "orphans":
        has_plan = {e["to"] for e in edges if e["kind"] == "근거"}
        has_test = {e["from"] for e in edges if e["kind"] == "테스트"}
        in_spec = {e["to"] for e in edges if e["kind"] == "시나리오"}
        no_plan = [k for k, v in nodes.items() if v["kind"] == "requirement" and k not in has_plan]
        no_test = [k for k in in_spec if k not in has_test]
        no_id = [k for k in in_spec if k.startswith("SCN?:")]
        dangling = sorted({e["from"] for e in edges if e["kind"] == "테스트"} - in_spec)
        print(f"\n근거(기획 ID) 없는 Requirement {len(no_plan)}")
        for k in no_plan: print(f"  {k}  {nodes[k]['at']}")
        print(f"ID 없는 Scenario {len(no_id)}")
        for k in no_id: print(f"  {k}  {nodes[k]['at']}")
        print(f"테스트 없는 Scenario {len(no_test) - len(no_id)}" + (" (멀티레포: 이 저장소 테스트만 봄)" if prof.layout == "multi" else ""))
        for k in sorted(no_test):
            if not k.startswith("SCN?:"): print(f"  {k}  {nodes[k]['at']}")
        print(f"스펙에 없는 Scenario ID를 적은 테스트 {len(dangling)}")
        for k in dangling:
            for e in edges:
                if e["from"] == k and e["kind"] == "테스트": print(f"  {k}  {e['at']}")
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
    raise UsageError("trace [orphans | impact <ID>]")


def cmd_status(prof: Profile, a) -> int:
    loops = active_loops(prof)
    if not loops:
        print("진행 중 바퀴 없음. OpenSpec change 를 만든 뒤 /specloop start <change-id>")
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
    p = sub.add_parser("hook"); p.add_argument("change"); p.add_argument("when")
    p.add_argument("--run", action="store_true", help="run 훅 실행 (이미 통과한 것은 건너뜀)")
    p.add_argument("--again", action="store_true", help="통과한 run 훅도 다시"); p.add_argument("--yes", action="store_true")
    p.add_argument("--mark"); p.add_argument("--result"); p.add_argument("--note")
    p = sub.add_parser("grade"); p.add_argument("files", nargs="*"); p.add_argument("--base")
    p = sub.add_parser("asm"); p.add_argument("--change")
    p = sub.add_parser("tc"); p.add_argument("--change"); p.add_argument("--results", nargs="*")
    p.add_argument("--write", action="store_true")
    p = sub.add_parser("check"); p.add_argument("--base"); p.add_argument("--change")
    p.add_argument("--results", nargs="*"); p.add_argument("--stage", choices=["build", "merge"], default="merge")
    p.add_argument("--no-openspec", action="store_true", help="openspec validate 생략 (오프라인·테스트용)")
    p = sub.add_parser("render-plan"); p.add_argument("--write", action="store_true")
    p = sub.add_parser("trace"); p.add_argument("query", nargs="?"); p.add_argument("id", nargs="?")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    try:
        prof = Profile(repo_root(Path.cwd()))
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
