"""Benchmark runner: plant a known bug in a COPY of target_repo, run the review stages, record who caught it and at what cost.

    python evals/run_evals.py --list
    python evals/run_evals.py --stages bandit                      # free: no model calls
    python evals/run_evals.py --cases sql_injection_users --stages bandit,red
    python evals/run_evals.py --splits heldout,control --repeats 3 --run-id mytest   # re-run with the same id to resume
Outcomes: bandit/sec -> flagged | clear | escalated | error ; red -> proven | unproven | clear | escalated | error
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from core import metrics, sandbox  # noqa: E402
import core.orchestrator as orch  # noqa: E402
from core.security import lint_exploit_tests  # noqa: E402
from core.tools import Workspace  # noqa: E402
from evals.cases import CASES  # noqa: E402

RESULTS = ROOT / "evals" / "results"
SPEC = "(no spec: review the existing code)"
EXCLUDE_NAMES = {"__pycache__", ".pytest_cache", ".git"}
EXCLUDE_REL = {"tests/security", "tests/test_files_security.py"}  # hand-written security tests would leak answers
CALLS_PER_STAGE = {"bandit": 0, "sec": 3, "red": 8}  # rough planning numbers
DETECTED = {"flagged", "proven", "unproven"}
METRICS_VERSION = 2  # v2: "advisory" outcome; validation is per-test (at least one test discriminates)


# ---------- workspace preparation ----------
def _rm(path):
    def fix(func, p, *exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    try:
        try:
            shutil.rmtree(path, onexc=fix)
        except TypeError:
            shutil.rmtree(path, onerror=fix)
    except Exception:
        pass


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=eval@devcrew", "-c", "user.name=eval", *args],
                          cwd=cwd, capture_output=True, text=True)


def apply_patches(ws_root: Path, patches: list[dict]):
    for p in patches:
        f = ws_root / p["file"]
        text = f.read_text(encoding="utf-8")
        if "append" in p:
            text = text.rstrip("\n") + "\n" + p["append"]
        else:
            if text.count(p["find"]) != 1:
                raise ValueError(f"patch target not found exactly once in {p['file']}: {p['find'][:60]!r}")
            text = text.replace(p["find"], p["replace"], 1)
        f.write_text(text, encoding="utf-8")


def prepare_workspace(case: dict, target: Path) -> tuple[Path, Path]:
    tmp = Path(tempfile.mkdtemp(prefix="devcrew-eval-"))
    dst = tmp / "target"

    def ignore(src, names):
        rel = Path(src).resolve().relative_to(target.resolve()).as_posix()
        return {n for n in names if n in EXCLUDE_NAMES or (n if rel == "." else f"{rel}/{n}") in EXCLUDE_REL}

    shutil.copytree(target, dst, ignore=ignore)
    try:  # a committed baseline makes `git status` show the planted change, like a real run
        _git(dst, "init", "-q"); _git(dst, "add", "-A"); _git(dst, "commit", "-qm", "baseline")
    except FileNotFoundError:
        pass
    apply_patches(dst, case["patches"])
    return tmp, dst


# ---------- stages ----------
def stage_bandit(ws: Workspace) -> dict:
    raw, note = orch.run_bandit(ws)
    if raw is None:
        return {"outcome": "error", "note": note}
    hits = [r for r in raw if r["severity"] in ("MEDIUM", "HIGH")]
    return {"outcome": "flagged" if hits else "clear", "findings": len(raw), "medium_or_high": len(hits)}


def stage_sec(ws: Workspace) -> dict:
    verdict, info, notes = orch._security_stage(SPEC, ws, orch.Trace("eval-sec"), audit_deps=False)
    return {"outcome": {"fix": "flagged", "pass": "clear"}.get(verdict, "escalated"), "info": info[:300]}


def failed_tests(output: str) -> set[str]:
    """Names of failing test functions, read from pytest's 'FAILED path::func[param] - reason' summary lines."""
    names = set()
    for line in output.splitlines():
        m = re.match(r"^FAILED\s+(\S+)", line)
        if m:
            names.add(m.group(1).split("[")[0])
    return names


def stage_red(ws: Workspace) -> dict:
    verdict, info, notes = orch._redteam_stage(SPEC, ws, orch.Trace("eval-red"))
    code, out = ws.pytest("tests/security")
    if code == 7:
        raise RuntimeError("Sandbox unavailable")
    quality = lint_exploit_tests(ws)
    if verdict == "fix":
        outcome = "proven" if code == 1 else "unproven"
    elif verdict == "pass":  # a non-blocking (MEDIUM/LOW) report is not the same as saying nothing
        outcome = "advisory" if any(n.startswith("ADVISORY (red team)") for n in notes) else "clear"
    else:
        outcome = "escalated"
    return {"outcome": outcome, "pytest_exit": code, "failed_tests": sorted(failed_tests(out))[:20],
            "quality_notes": quality, "info": info[:300]}


STAGES = {"bandit": stage_bandit, "sec": stage_sec, "red": stage_red}


def run_stage(name: str, ws: Workspace) -> dict:
    metrics.reset()
    t0 = time.time()
    try:
        result = STAGES[name](ws)
    except RuntimeError as e:  # provider trouble
        result = {"outcome": "error", "note": str(e)[:300]}
    result["cost"] = {**metrics.snapshot(), "seconds": round(time.time() - t0, 1)}
    return result


def validate_proof(case: dict, target: Path, vuln_root: Path, failed_on_vuln: list[str]) -> tuple[bool | None, dict]:
    """Differential check against the FIXED code. A proof is valid if at least one exploit test fails on the
    vulnerable code AND passes on the fixed code. Tests that fail on both are noise and are listed, but one bad
    unrelated test no longer voids a valid proof. Returns (verdict, details); verdict None = could not check."""
    if "fixed_patches" not in case:
        return None, {}
    tmp = None
    try:
        tmp, fixed = prepare_workspace({"patches": case["fixed_patches"]}, target)
        shutil.copytree(vuln_root / "tests" / "security", fixed / "tests" / "security", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        code, out = Workspace(fixed).pytest("tests/security")
        if code == 7:
            return None, {}
        on_fixed = failed_tests(out)
        if not failed_on_vuln:  # could not read test names: fall back to the strict whole-suite check
            return code == 0, {"suite_exit_on_fixed": code, "note": "test names unavailable; suite-level check"}
        disc = sorted(set(failed_on_vuln) - on_fixed)
        return bool(disc), {"suite_exit_on_fixed": code, "failed_on_fixed": sorted(on_fixed)[:20], "discriminating": disc[:20]}
    except Exception:
        return None, {}
    finally:
        if tmp:
            _rm(tmp)


# ---------- reporting ----------
def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    latest = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            latest[(r["case"], r["repeat"])] = r  # a later record (a retry) replaces an earlier one
    return list(latest.values())


def prompt_hash() -> str:
    """Fingerprint of the prompts under test, so results from different prompt versions are never mixed."""
    h = hashlib.sha1()
    for name in ("red", "sec"):
        h.update((ROOT / "agents" / f"{name}.md").read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:8]


def _errored(rec: dict) -> bool:
    return any(s["outcome"] == "error" for s in rec["stages"].values())


def summarize(records: list[dict], stages: list[str], run_id: str) -> str:
    names = {"bandit": "Bandit", "sec": "Security agent", "red": "Red team"}
    by_case: dict[str, list[dict]] = {}
    for r in records:
        by_case.setdefault(r["case"], []).append(r)
    order = {c["id"]: i for i, c in enumerate(CASES)}
    uniq = lambda key, default: ", ".join(sorted({str(r.get(key) or default) for r in records}))
    lines = [f"# Benchmark run `{run_id}`", "",
             f"Model: `{uniq('model', '?')}` | prompts: `{uniq('prompts', 'n/a')}` | "
             f"sandbox: `{uniq('sandbox', 'off (before sandbox existed)')}` | metrics: `v{uniq('metrics', 1)}` | "
             f"stages: {', '.join(stages)} | repeats per case: {max((len(v) for v in by_case.values()), default=0)}", "",
             "Cells: planted bugs show `caught/runs`. The red team also shows how many catches were *proven* by a failing "
             "exploit test and how many proofs were *validated* (v2: at least one exploit test fails on the vulnerable code "
             "AND passes on the fixed code; v1 required the whole suite to pass on the fixed code). `invalid` = no test "
             "discriminates. Clean controls show `false alarms/runs`. `[n advisory]` (v2) = the red team reported a "
             "non-blocking MEDIUM/LOW finding but nothing failed: it is not sent to the developer and is not counted as "
             "caught (v1 counted these as clear). `[n escalated]` = the stage refused to pass and handed the case to a "
             "human: also not counted as caught. Errored runs are excluded.", "",
             "| Case | Split | Class | " + " | ".join(names[s] for s in stages) + " | Avg calls | Avg tokens in/out | Avg sec |",
             "|---|---|---|" + "---|" * len(stages) + "---|---|---|"]
    totals: dict[tuple[str, str], dict[str, int]] = {}
    for cid in sorted(by_case, key=lambda c: order.get(c, 99)):
        recs = by_case[cid]
        meta = next(c for c in CASES if c["id"] == cid)
        cells = []
        for s in stages:
            valid = [r["stages"][s] for r in recs if s in r["stages"] and r["stages"][s]["outcome"] != "error"]
            c = {"hits": sum(1 for v in valid if v["outcome"] in DETECTED), "runs": len(valid),
                 "proven": sum(1 for v in valid if v["outcome"] == "proven"),
                 "esc": sum(1 for v in valid if v["outcome"] == "escalated"),
                 "adv": sum(1 for v in valid if v["outcome"] == "advisory"),
                 "valid": sum(1 for v in valid if v.get("validated") is True),
                 "invalid": sum(1 for v in valid if v.get("validated") is False)}
            cell = f"{c['hits']}/{c['runs']}" if valid else "n/a"
            if s == "red" and meta["split"] != "control" and valid:
                cell += f" (proven {c['proven']}, validated {c['valid']}"
                cell += f", invalid {c['invalid']})" if c["invalid"] else ")"
            if c["adv"]:
                cell += f" [{c['adv']} advisory]"
            if c["esc"]:
                cell += f" [{c['esc']} escalated]"
            cells.append(cell)
            t = totals.setdefault((meta["split"], s), {k: 0 for k in c})
            for k in c:
                t[k] += c[k]
        n = max(len(recs), 1)
        calls = sum(st["cost"]["calls"] for r in recs for st in r["stages"].values()) / n
        tin = sum(st["cost"]["tokens_in"] for r in recs for st in r["stages"].values()) / n
        tout = sum(st["cost"]["tokens_out"] for r in recs for st in r["stages"].values()) / n
        secs = sum(st["cost"]["seconds"] for r in recs for st in r["stages"].values()) / n
        lines.append(f"| {cid} | {meta['split']} | {meta['bug_class']} | " + " | ".join(cells) +
                     f" | {calls:.0f} | {tin:,.0f} / {tout:,.0f} | {secs:.0f} |")
    lines += ["", "## Summary", ""]
    for split, label in (("dev", "Dev split (used while tuning prompts: contaminated)"),
                         ("heldout", "Held-out split (the honest numbers)"),
                         ("control", "Clean controls (false alarms; lower is better)")):
        parts = []
        for s in stages:
            t = totals.get((split, s))
            if t and t["runs"]:
                extra = ""
                if s == "red" and split != "control":
                    extra = f", {t['proven']} proven, {t['valid']} validated" + (f", {t['invalid']} INVALID" if t["invalid"] else "")
                extra += f", {t['adv']} advisory-only" if t["adv"] else ""
                extra += f", {t['esc']} escalated to a human" if t["esc"] else ""
                parts.append(f"{names[s]} {t['hits']}/{t['runs']}{extra}")
        if parts:
            lines.append(f"- **{label}:** " + " | ".join(parts))
    lines += ["", "Caveats: repeats measure run-to-run reliability on the same bug, not generalization: the independent "
              "units are the bug classes (cases), and there are few of them. One model, one small target app. Treat "
              "differences of one or two runs as noise."]
    return "\n".join(lines)


# ---------- main ----------
def main(argv=None):
    ap = argparse.ArgumentParser(description="DevCrew planted-bug benchmark")
    ap.add_argument("--list", action="store_true", help="List cases and exit")
    ap.add_argument("--cases", help="Comma-separated case ids (default: all)")
    ap.add_argument("--splits", default="dev,heldout,control")
    ap.add_argument("--stages", default="bandit,red", help="Any of: bandit (free), sec, red")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d-%H%M%S"), help="Reuse an id to resume a run")
    ap.add_argument("--target", default=str(ROOT / "target_repo"))
    ap.add_argument("--yes", action="store_true", help="Skip the cost confirmation")
    args = ap.parse_args(argv)

    if args.list:
        for c in CASES:
            print(f"{c['id']:<28} {c['split']:<8} {c['bug_class']}")
        return 0
    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    bad = [s for s in stages if s not in STAGES]
    if bad:
        print(f"Unknown stage(s): {bad}. Choose from {list(STAGES)}")
        return 2
    wanted = set(args.cases.split(",")) if args.cases else None
    splits = set(args.splits.split(","))
    selected = [c for c in CASES if c["split"] in splits and (wanted is None or c["id"] in wanted)]
    if not selected:
        print("No cases selected.")
        return 2

    RESULTS.mkdir(parents=True, exist_ok=True)
    jsonl = RESULTS / f"{args.run_id}.jsonl"
    existing = _load(jsonl)
    ph = prompt_hash()
    seen = {r["prompts"] for r in existing if r.get("prompts")}
    if seen and seen != {ph}:
        print(f"This run id was started with different prompts ({', '.join(sorted(seen))}) than the current ones ({ph}). "
              "Results from different prompt versions must not be mixed: choose a new --run-id.")
        return 3
    sb = "docker" if sandbox.is_docker() else "off"
    seen_sb = {r["sandbox"] for r in existing if r.get("sandbox")}
    if seen_sb and seen_sb != {sb}:
        print(f"This run id used sandbox={', '.join(sorted(seen_sb))} but it is now sandbox={sb}. Host (Windows) and container "
              "(Linux) results are not comparable: choose a new --run-id.")
        return 3
    old_metrics = {r.get("metrics") or 1 for r in existing} - {METRICS_VERSION}
    done = {(r["case"], r["repeat"]) for r in existing if not _errored(r)}
    todo = [(c, i) for c in selected for i in range(1, args.repeats + 1) if (c["id"], i) not in done]
    if old_metrics and todo:
        print(f"This run id was recorded with metric definitions v{', v'.join(map(str, sorted(old_metrics)))}; the current "
              f"definitions are v{METRICS_VERSION}. Mixing them would be misleading: choose a new --run-id.")
        return 3
    est = sum(CALLS_PER_STAGE[s] for s in stages) * len(todo)
    print(f"Run '{args.run_id}': {len(todo)} case-run(s) to do ({len(done)} already done). "
          f"Rough model-call estimate: about {est} (bandit is free).")
    if est and not args.yes and input("Proceed? [y/N] ").strip().lower() != "y":
        return 1

    target = Path(args.target)
    for case, rep in todo:
        tmp = None
        try:
            tmp, ws_path = prepare_workspace(case, target)
            rec = {"case": case["id"], "split": case["split"], "bug_class": case["bug_class"],
                   "repeat": rep, "model": os.getenv("LLM_MODEL"), "prompts": ph, "sandbox": sb, "metrics": METRICS_VERSION, "stages": {}}
            abort = False
            for s in stages:
                rec["stages"][s] = run_stage(s, Workspace(ws_path))
                if "quota" in rec["stages"][s].get("note", "").lower():
                    abort = True
                    break
            red = rec["stages"].get("red")
            if red and red["outcome"] == "proven":
                red["validated"], red["validation"] = validate_proof(case, target, ws_path, red.get("failed_tests", []))
        except ValueError as e:  # a planted patch no longer matches target_repo
            print(f"SKIPPED {case['id']}: {e}")
            continue
        finally:
            if tmp:
                _rm(tmp)
        with jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        print("  " + f"{case['id']} #{rep}: " + ", ".join(f"{s}={rec['stages'][s]['outcome']}" for s in rec["stages"]))
        if abort:
            print(f"\nProvider quota exhausted. Resume later with: python evals/run_evals.py --run-id {args.run_id} ...same options")
            break

    report = summarize(_load(jsonl), stages, args.run_id)
    (RESULTS / f"{args.run_id}.md").write_text(report, encoding="utf-8")
    print("\n" + report + f"\n\nSaved: evals/results/{args.run_id}.md (raw: {args.run_id}.jsonl)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
