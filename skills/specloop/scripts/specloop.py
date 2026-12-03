#!/usr/bin/env python3
"""specloop — 스펙 한 바퀴 기계 검사.

규칙: ~/.claude/skills/specloop/references/core.md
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
    "ticket": r"[A-Z][A-Z0-9]+-\d+",
    "plan": r"(?:FRD|POL|MSG|EVT)-[A-Z0-9]+-\d{3,4}",
    "scenario": r"SCN-[A-Z0-9]+-\d{3,4}",
}
GRADE_ORDER = ["forbidden", "human", "fast"]
ASM_RE = re.compile(r"TODO\(ASM-([A-Z][A-Z0-9]+-\d+)-(\d+)\)(.*)")
AUTO_START = re.compile(r"<!--\s*SPEC:AUTO\s+(\S+)\s*-->")
AUTO_END = "<!-- /SPEC:AUTO -->"
MAX_FILE = 2_000_000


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
            self.re_ticket = re.compile(ids["ticket"])
            self.re_plan = re.compile(ids["plan"])
            self.re_scn = re.compile(ids["scenario"])
        except re.error as e:
            raise UsageError(f"[ids] 정규식 오류: {e}")
        spec = r.get("spec", {})
        self.spec_home = (root / spec.get("home", ".")).resolve()
        self.is_spec_home = self.spec_home == root.resolve()
        self.openspec_rel = spec.get("openspec_dir", "openspec")
        self.openspec = self.spec_home / self.openspec_rel
        self.lock_file = spec.get("lock_file", "")
        plan = r.get("plan", {})
        self.plan_root = (root / plan["root"]).resolve() if plan.get("root") else None
        self.plan_globs = plan.get("globs", ["**/*.md"])
        self.surfaces = r.get("surfaces", [])
        g = r.get("grades", {})
        self.grades = {k: g.get(k, []) for k in GRADE_ORDER}
        gates = r.get("gates", {})
        light = self.strength == "light"
        self.asm_cap = int(gates.get("asm_cap", 5 if light else 3))
        self.asm_expiry = int(gates.get("asm_expiry_days", 5))
        self.hotfix_days = int(gates.get("hotfix_days", 3))
        self.base = gates.get("base", "origin/develop")
        self.changes_dir = self.spec_home / ".specloop" / "changes"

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
        return [p for s in self.surfaces for p in s.get("results", [])]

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


def added_lines(root: Path, base: str, pathspec: str) -> list[str]:
    mb = merge_base(root, base)
    out = git(root, "diff", "-U0", mb, "--", pathspec)
    lines = [l[1:] for l in out.split("\n") if l.startswith("+") and not l.startswith("+++")]
    for f in git(root, "ls-files", "--others", "--exclude-standard", "--", pathspec).split("\n"):
        if f:
            t = read_text(root / f)
            if t:
                lines += t.split("\n")
    return lines


def current_branch(root: Path) -> str:
    return git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()


def resolve_key(prof: Profile, key: str | None) -> str | None:
    if key:
        return key
    m = prof.re_ticket.search(current_branch(prof.root))
    return m.group(0) if m else None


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
    m = re.search(rf"^- {re.escape(name)}:\s*(.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def load_chg(prof: Profile, key: str) -> str | None:
    p = prof.changes_dir / key / "CHG.md"
    return p.read_text(encoding="utf-8") if p.exists() else None


# ---------------------------------------------------------------- 스펙 파싱

def spec_files(prof: Profile) -> list[Path]:
    o = prof.openspec
    if not o.exists():
        return []
    out = list((o / "specs").rglob("spec.md")) if (o / "specs").exists() else []
    ch = o / "changes"
    if ch.exists():
        for d in ch.iterdir():
            if d.is_dir() and d.name != "archive":
                out += list(d.rglob("spec.md"))
    return sorted(out)


def parse_spec(prof: Profile, path: Path) -> list[dict]:
    text = read_text(path) or ""
    reqs, cur, cur_scn = [], None, None
    for n, line in enumerate(text.split("\n"), 1):
        m = re.match(r"^###\s+Requirement:\s*(.+)$", line)
        if m:
            cur = {"name": m[1].strip(), "file": path, "line": n, "body": [], "plan": set(), "scenarios": []}
            reqs.append(cur); cur_scn = None
            continue
        if line.startswith("## "):
            cur = None
            continue
        if cur is None:
            continue
        m = re.match(r"^####\s+Scenario:\s*(.+)$", line)
        if m:
            sid = prof.re_scn.search(m[1])
            cur_scn = {"id": sid.group(0) if sid else None, "title": m[1].strip(), "line": n}
            cur["scenarios"].append(cur_scn)
            continue
        cur["body"].append(line)
        if cur_scn is None:
            cur["plan"] |= set(prof.re_plan.findall(line))
    return reqs


def all_requirements(prof: Profile) -> list[dict]:
    return [r for f in spec_files(prof) for r in parse_spec(prof, f)]


def rel(prof: Profile, p: Path) -> str:
    try:
        return p.resolve().relative_to(prof.root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


# ---------------------------------------------------------------- 가정

def scan_asm(prof: Profile, key: str | None) -> list[dict]:
    found = []
    for f in all_files(prof.root):
        if f.startswith(".specloop/"):
            continue
        t = read_text(prof.root / f)
        if not t or "TODO(ASM-" not in t:
            continue
        for n, line in enumerate(t.split("\n"), 1):
            for m in ASM_RE.finditer(line):
                k = m[1]
                if key and k != key:
                    continue
                found.append({"id": f"ASM-{k}-{m[2]}", "key": k, "file": f, "line": n, "text": m[3].strip().lstrip(":").strip()})
    return found


def asm_report(prof: Profile, key: str | None, stage: str) -> tuple[list[str], list[str], dict]:
    errors, warns = [], []
    code = scan_asm(prof, key)
    keys = {a["key"] for a in code} | ({key} if key else set())
    today = dt.date.today()
    pending_total = 0
    for k in sorted(keys):
        chg = load_chg(prof, k)
        in_code = [a for a in code if a["key"] == k]
        if chg is None:
            if in_code:
                errors.append(f"{k}: 코드에 가정 {len(in_code)}건이 있는데 CHG 문서가 없다 ({prof.changes_dir / k})")
            continue
        table = {r.get("ID", ""): r for r in parse_table(chg, "가정") if r.get("ID")}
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
                errors.append(f"{a['id']} {where}: CHG 가정 표에 없음")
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
                warns.append(f"{i}: 만료({prof.asm_expiry}영업일 경과) — 새 CHG 전에 처리")
            msg = f"{i}: 미승인 가정"
            (errors if stage == "merge" else warns).append(msg)
    return errors, warns, {"code": len(code), "pending": pending_total}


# ---------------------------------------------------------------- JUnit 결과

def load_results(root: Path, globs: list[str]) -> list[dict]:
    cases = []
    files = [root / f for f in all_files_unignored(root) if match_any(f, globs)]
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
            cases.append({"name": tc.get("name", ""), "classname": tc.get("classname", ""), "status": st})
    return cases


def all_files_unignored(root: Path) -> list[str]:
    """결과 파일은 보통 gitignore 대상이라 디스크를 직접 훑는다(build·test-results 폴더 위주)."""
    out = []
    skip = {".git", "node_modules", ".gradle", ".idea"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            if fn.endswith(".xml"):
                out.append(Path(dirpath, fn).relative_to(root).as_posix())
    return out


# ---------------------------------------------------------------- 명령

def cmd_doctor(prof: Profile, a) -> int:
    errs, warns = [], []
    print(f"프로필: {prof.name} · {prof.layout} · {prof.strength}")
    print(f"스펙 집: {prof.spec_home} {'(이 저장소)' if prof.is_spec_home else '(외부)'}")
    if not prof.spec_home.exists():
        errs.append(f"스펙 집 경로 없음: {prof.spec_home}")
    elif not prof.openspec.exists():
        warns.append(f"openspec 폴더 없음: {prof.openspec} (openspec init 필요)")
    if prof.layout == "multi" and not prof.is_spec_home and not prof.lock_file:
        warns.append("멀티레포 코드 저장소인데 spec.lock_file 이 비었다")
    if prof.plan_root and not prof.plan_root.exists():
        warns.append(f"기획 정본 경로 없음: {prof.plan_root}")
    if not prof.surfaces:
        errs.append("[[surfaces]] 가 하나도 없다")
    for s in prof.surfaces:
        r = prof.root / s.get("root", ".")
        flag = "" if r.exists() else "  ← 경로 없음"
        if not r.exists():
            errs.append(f"표면 {s.get('name')} 경로 없음: {r}")
        print(f"표면 {s.get('name')}: {s.get('root')}{flag} · 동작 glob {len(s.get('behavior', []))} · 테스트 glob {len(s.get('tests', []))}")
    files = all_files(prof.root)
    for g in GRADE_ORDER:
        n = sum(1 for f in files if prof.grade(f) == g)
        print(f"등급 {g}: 패턴 {len(prof.grades[g])} · 해당 파일 {n}")
    nb = sum(1 for f in files if match_any(f, prof.behavior_globs()))
    nt = sum(1 for f in files if match_any(f, prof.test_globs()))
    print(f"동작 파일 {nb} · 테스트 파일 {nt}")
    if nb == 0:
        warns.append("동작 파일 glob 에 걸리는 파일이 0 — G2 가 아무것도 못 잡는다")
    if nt == 0:
        warns.append("테스트 파일 glob 에 걸리는 파일이 0")
    if shutil.which("openspec") is None:
        warns.append("openspec CLI 없음 — G1 validate 생략됨 (npm i -g @fission-ai/openspec)")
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
    if not prof.changes_dir.exists():
        return out
    today = dt.date.today()
    for d in sorted(prof.changes_dir.iterdir()):
        chg = (d / "CHG.md")
        if not chg.exists():
            continue
        t = chg.read_text(encoding="utf-8")
        if field(t, "상태").startswith("닫힘"):
            continue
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
    if not prof.re_ticket.fullmatch(a.key):
        raise UsageError(f"티켓 키 형식이 아니다: {a.key}")
    d = prof.changes_dir / a.key
    if d.exists():
        print(f"이미 있다: {d}")
        return 0
    b = blockers(prof)
    if b and not a.force:
        print("새 CHG 전에 처리할 것:")
        for x in b:
            print(f"  - {x}")
        print("(먼저 처리하거나 --force)")
        return 1
    d.mkdir(parents=True)
    today = dt.date.today().isoformat()
    title = a.title or ""
    (d / "CHG.md").write_text(fill_template("CHG.md", KEY=a.key, TITLE=title, DATE=today), encoding="utf-8")
    (d / "REVIEW.md").write_text(fill_template("REVIEW.md", KEY=a.key), encoding="utf-8")
    print(f"만듦: {d / 'CHG.md'}")
    print(f"만듦: {d / 'REVIEW.md'}")
    return 0


def cmd_hotfix(prof: Profile, a) -> int:
    d = prof.changes_dir / a.key
    if not d.exists():
        a.force, a.title = True, a.title or "핫픽스"
        cmd_new(prof, a)
    p = d / "CHG.md"
    t = p.read_text(encoding="utf-8")
    due = add_business_days(dt.date.today(), a.days or prof.hotfix_days)
    t2 = re.sub(r"^- 핫픽스:.*$", f"- 핫픽스: 예, 사후 정리 기한 {due.isoformat()}", t, count=1, flags=re.M)
    p.write_text(t2, encoding="utf-8")
    print(f"{a.key}: 핫픽스 등록, 사후 정리 기한 {due}")
    return 0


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
    key = resolve_key(prof, a.key)
    errors, warns, st = asm_report(prof, key, "build")
    for x in scan_asm(prof, key):
        print(f"{x['id']}\t{x['file']}:{x['line']}\t{x['text']}")
    print(f"코드 속 가정 {st['code']} · 미승인 {st['pending']} · 상한 {prof.asm_cap}")
    for w in warns:
        print(f"주의: {w}")
    for e in errors:
        print(f"위반: {e}")
    return 1 if errors else 0


def cmd_check(prof: Profile, a) -> int:
    stage = a.stage
    key = resolve_key(prof, a.key)
    base = a.base or prof.base
    files = changed_files(prof.root, base)
    errors: list[str] = []
    warns: list[str] = []
    soft = errors if stage == "merge" else warns
    osp = prof.openspec_rel.rstrip("/") + "/"

    # G1 아카이브 누락
    g1 = []
    if prof.is_spec_home and prof.openspec.exists():
        active = set()
        for f in files:
            m = re.match(rf"^{re.escape(osp)}changes/([^/]+)/", f)
            if m and m[1] != "archive" and (prof.openspec / "changes" / m[1]).exists():
                active.add(m[1])
        for c in sorted(active):
            g1.append(f"변경 '{c}' 가 아카이브되지 않았다 (openspec archive {c} --yes)")
        touched_delta = any(re.match(rf"^{re.escape(osp)}changes/.+/specs/", f) for f in files)
        touched_base = any(f.startswith(osp + "specs/") for f in files)
        if touched_delta and not touched_base and not active:
            g1.append("스펙 변경분이 있는데 기준본 openspec/specs/ 변경이 없다")
        if not a.no_openspec and shutil.which("openspec"):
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
    scn: dict[str, str] = {}
    chg = load_chg(prof, key) if key else None
    if key and chg is None:
        warns.append(f"G3 CHG 문서 없음({key}) — 스펙 diff 의 Scenario 만 본다")
    if chg:
        names = prof.surface_names()
        for r in parse_table(chg, "Scenario"):
            sid = prof.re_scn.search(r.get("ID", ""))
            surf = r.get("표면", "")
            if sid and (not surf or prof.layout == "mono" or surf in names):
                scn[sid.group(0)] = "수동" if "수동" in r.get("자동/수동", "") else "자동"
    if prof.is_spec_home and prof.openspec.exists():
        for line in added_lines(prof.root, base, prof.openspec_rel):
            if re.match(r"^\s*####\s+Scenario:", line):
                m = prof.re_scn.search(line)
                if m:
                    scn.setdefault(m.group(0), "자동")
                else:
                    errors.append(f"G3 Scenario 머리줄에 ID 없음: {line.strip()}")
    manual_done = {}
    if chg:
        for r in parse_table(chg, "수동 확인"):
            m = prof.re_scn.search(r.get("Scenario", ""))
            if m:
                manual_done[m.group(0)] = bool(r.get("결과"))
    test_hits: dict[str, list[str]] = {}
    tfiles = [f for f in all_files(prof.root) if match_any(f, prof.test_globs())]
    for f in tfiles:
        t = read_text(prof.root / f) or ""
        for sid in scn:
            if sid in t:
                test_hits.setdefault(sid, []).append(f)
    rglobs = a.results or prof.result_globs()
    cases = load_results(prof.root, rglobs) if rglobs else []
    passed = failed = unrun = missing = 0
    for sid, kind in sorted(scn.items()):
        if kind == "수동":
            if not manual_done.get(sid):
                unrun += 1
                soft.append(f"G3 {sid} 수동 확인 결과 없음 (CHG.md 「수동 확인」)")
            else:
                passed += 1
            continue
        hits = test_hits.get(sid)
        if not hits:
            missing += 1
            errors.append(f"G3 {sid} 를 적은 테스트가 없다")
            continue
        if not cases:
            unrun += 1
            continue
        sts = [c["status"] for c in cases if sid in c["name"] or sid in c["classname"]]
        if not sts:
            stems = {Path(h).stem.split(".")[0] for h in hits}
            sts = [c["status"] for c in cases if c["classname"].split(".")[-1] in stems]
        if not sts:
            unrun += 1
            errors.append(f"G3 {sid} 실행 결과에 없다 ({', '.join(hits)})")
        elif "fail" in sts:
            failed += 1
            errors.append(f"G3 {sid} 실패")
        elif all(s == "skip" for s in sts):
            unrun += 1
            errors.append(f"G3 {sid} skip 만 있다")
        else:
            passed += 1
    if scn and not cases:
        msg = "G3 테스트 결과 파일이 없다 — 자동 Scenario 는 미실행으로 센다 (--results 로 지정)"
        (errors if stage == "merge" and prof.strength == "full" else warns).append(msg)

    a_err, a_warn, st = asm_report(prof, key, stage) if key else ([], [], {"pending": 0})
    errors += [f"ASM {x}" for x in a_err]
    warns += [f"ASM {x}" for x in a_warn]

    print(f"[specloop check] {prof.name} · {key or '(키 없음)'} · 단계 {stage} · 기준 {base} · 바뀐 파일 {len(files)}")
    print(f"| 연결 누락 | 실행 (통과 / 실패 / 미실행) | 사람 승인 |")
    print(f"| {missing} | {passed} / {failed} / {unrun} | 미승인 가정 {st['pending']} |")
    print(f"Scenario {len(scn)}개 · 동작 파일 변경 {len(beh)} · 결과 testcase {len(cases)}")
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
        lines, out, i = t.split("\n"), [], 0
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
        new = "\n".join(out)
        if new != t:
            changed += 1
            sys.stdout.writelines(difflib.unified_diff(t.splitlines(True), new.splitlines(True), rp, rp + " (생성)"))
            print()
            if a.write:
                p.write_text(new, encoding="utf-8")
    print(f"바뀐 기획 문서 {changed}개" + (" — 썼다" if a.write and changed else " — 미리보기(--write 로 쓴다)" if changed else ""))
    return 0


def build_index(prof: Profile) -> dict:
    edges, nodes = [], {}
    reqs = all_requirements(prof)
    for r in reqs:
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
    tests = [f for f in all_files(prof.root) if match_any(f, prof.test_globs())]
    for f in tests:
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
    out.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    nodes, edges = idx["nodes"], idx["edges"]
    kinds = {}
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
    if not prof.changes_dir.exists():
        print("CHG 없음")
        return 0
    print("| CHG | 상태 | 시작 | 가정(대기/전체) | Scenario | 핫픽스 |")
    print("|---|---|---|---|---|---|")
    for d in sorted(prof.changes_dir.iterdir()):
        p = d / "CHG.md"
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        asm = parse_table(t, "가정")
        pend = sum(1 for r in asm if (r.get("상태") or "대기") not in ("승인", "기각"))
        print(f"| {d.name} | {field(t, '상태')} | {field(t, '시작')} | {pend}/{len(asm)} | {len(parse_table(t, 'Scenario'))} | {field(t, '핫픽스')} |")
    b = blockers(prof)
    if b:
        print("\n먼저 처리할 것:")
        for x in b:
            print(f"  - {x}")
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="specloop", description="스펙 한 바퀴 기계 검사")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("new"); p.add_argument("key"); p.add_argument("--title"); p.add_argument("--force", action="store_true")
    p = sub.add_parser("hotfix"); p.add_argument("key"); p.add_argument("--days", type=int); p.add_argument("--title")
    p = sub.add_parser("grade"); p.add_argument("files", nargs="*"); p.add_argument("--base")
    p = sub.add_parser("asm"); p.add_argument("--key")
    p = sub.add_parser("check"); p.add_argument("--base"); p.add_argument("--key")
    p.add_argument("--results", nargs="*"); p.add_argument("--stage", choices=["build", "merge"], default="merge")
    p.add_argument("--no-openspec", action="store_true")
    p = sub.add_parser("render-plan"); p.add_argument("--write", action="store_true")
    p = sub.add_parser("trace"); p.add_argument("query", nargs="?"); p.add_argument("id", nargs="?")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    try:
        prof = Profile(repo_root(Path.cwd()))
        return {
            "doctor": cmd_doctor, "new": cmd_new, "hotfix": cmd_hotfix, "grade": cmd_grade, "asm": cmd_asm,
            "check": cmd_check, "render-plan": cmd_render_plan, "trace": cmd_trace, "status": cmd_status,
        }[a.cmd](prof, a)
    except UsageError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
