#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/mbutler/.local/bin:$PATH"

HERDR_BIN="${HERDR_BIN_PATH:-herdr}"
CACHE_DIR="/Users/mbutler/.config/herdr/cache"
mkdir -p "$CACHE_DIR"

SNAPSHOT=$("$HERDR_BIN" api snapshot 2>/dev/null) || exit 0

python3 - "$HERDR_BIN" "$CACHE_DIR" <<'PY' "$SNAPSHOT"
import json, os, re, subprocess, sys

herdr_bin = sys.argv[1]
cache_dir = sys.argv[2]
raw_snapshot = sys.argv[3]

PIPELINE_PY = "/Users/mbutler/github/skills/tools/pipeline.py"
SKILLS_DIR = "/Users/mbutler/github/skills/skills"
STATUS_CACHE = os.path.join(cache_dir, "status-summary.json")
MBE_GH_CACHE = os.path.join(cache_dir, "mbe-gh.txt")

try:
    snap = json.loads(raw_snapshot)["result"]["snapshot"]
except Exception:
    raise SystemExit(0)

workspaces = snap.get("workspaces", [])
panes = snap.get("panes", [])

# Build map workspace_id -> first pane cwd
ws_cwd = {}
for p in panes:
    wid = p.get("workspace_id")
    cwd = p.get("foreground_cwd") or p.get("cwd") or ""
    if wid and wid not in ws_cwd and cwd:
        ws_cwd[wid] = cwd

def run_cmd(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except Exception:
        return 1, ""

def parse_mbe_gh_cache():
    if not os.path.isfile(MBE_GH_CACHE):
        return ""
    try:
        txt = open(MBE_GH_CACHE, "r", encoding="utf-8").read().strip()
        m_ready = re.search(r"ready:(\S+)", txt)
        m_pr = re.search(r"pr:(\S+)", txt)
        parts = []
        if m_ready:
            parts.append(f"ready:{m_ready.group(1)}")
        if m_pr:
            parts.append(f"pr:{m_pr.group(1)}")
        return " ".join(parts)
    except Exception:
        return ""

def orient_summary(repo_root):
    if not os.path.isfile(PIPELINE_PY):
        return "", None
    rc, out = run_cmd(["python3", PIPELINE_PY, "orient", repo_root, "--json"], timeout=10)
    if rc != 0 or not out:
        return "", None
    try:
        data = json.loads(out)
    except Exception:
        return "", None
    runs = data.get("runs", [])
    stage_order = ["ship", "review", "verify", "implement", "decompose", "architect", "ux-design", "prd"]
    active = [r for r in runs if not r.get("complete") and r.get("next_stage") in stage_order]
    active.sort(key=lambda r: stage_order.index(r["next_stage"]))
    if not active:
        in_flight = len([r for r in runs if not r.get("complete")])
        return (f"{in_flight} runs" if in_flight else "", data)
    top = active[0]
    short_stage = {
        "implement": "impl",
        "decompose": "decomp",
        "architect": "arch",
        "ux-design": "ux",
    }.get(top["next_stage"], top["next_stage"])
    slug = top.get("ref", "").split(":", 1)[-1]
    if len(slug) > 16:
        slug = slug[:15] + "…"
    prog = top.get("progress")
    if isinstance(prog, dict) and prog.get("total"):
        return f"{short_stage}:{slug} {prog.get('done', 0)}/{prog['total']}", data
    return f"{short_stage}:{slug}", data

def status_summary():
    if not os.path.isfile(STATUS_CACHE):
        return "prod ?"
    try:
        data = json.loads(open(STATUS_CACHE, "r", encoding="utf-8").read())
        total = len(data)
        up = sum(1 for s in data if s.get("status") == "up")
        return f"{up}/{total} up" if up == total else f"{up}/{total} DEGRADED"
    except Exception:
        return "prod ?"

orient_cache = {}

def report_meta(wid, stage, meta):
    cmd = [herdr_bin, "workspace", "report-metadata", wid, "--source", "mbe-ops"]
    if stage:
        cmd += ["--token", f"stage={stage}"]
    else:
        cmd += ["--clear-token", "stage"]
    if meta:
        cmd += ["--token", f"meta={meta}"]
    else:
        cmd += ["--clear-token", "meta"]
    run_cmd(cmd, timeout=5)

for ws in workspaces:
    wid = ws.get("workspace_id")
    if not wid:
        continue
    cwd = ws_cwd.get(wid, "")
    if not cwd or not os.path.isdir(cwd):
        report_meta(wid, "", "")
        continue

    rc, root = run_cmd(["git", "-C", cwd, "rev-parse", "--show-toplevel"])
    if rc != 0 or not root:
        report_meta(wid, "", "")
        continue

    _, remote = run_cmd(["git", "-C", cwd, "remote", "get-url", "origin"])
    _, dirty_out = run_cmd(["git", "-C", cwd, "status", "--porcelain"])
    dirty_count = len([ln for ln in dirty_out.splitlines() if ln.strip()]) if dirty_out else 0
    _, branch = run_cmd(["git", "-C", cwd, "branch", "--show-current"])

    stage = ""
    meta = ""

    is_mbe = ("mattbutlerengineering/mattbutlerengineering" in remote) or root.endswith("/mattbutlerengineering") or "/overnight-worktrees/" in root
    is_skills = ("mattbutlerengineering/skills" in remote) or root.endswith("/skills")
    is_status = ("mattbutlerengineering/status" in remote) or root.endswith("/status")

    if is_mbe:
        is_worktree = "/overnight-worktrees/" in root or root != "/Users/mbutler/github/mattbutlerengineering"
        if is_worktree:
            meta = f"dirty:{dirty_count}" if dirty_count else "clean"
            # Check if branch or dirty docs point to a feature/fix run
            rc_diff, diff_out = run_cmd(["git", "-C", cwd, "diff", "--name-only", "HEAD"])
            docs_touched = any(p.startswith(("docs/features/", "docs/fixes/")) for p in diff_out.splitlines())
            if docs_touched:
                stage, _ = orient_summary(root)
            else:
                slug_hint = re.sub(r"^(feat|fix|chore|lane)/(\d+-)?", "", branch or "")
                base_root = "/Users/mbutler/github/mattbutlerengineering"
                if slug_hint and os.path.isdir(os.path.join(base_root, "docs", "features", slug_hint)):
                    if base_root not in orient_cache:
                        orient_cache[base_root] = orient_summary(base_root)
                    _, odata = orient_cache[base_root]
                    if odata:
                        for r in odata.get("runs", []):
                            if r.get("ref") == f"feature:{slug_hint}":
                                stage = r.get("next_stage") or ""
                                break
                if not stage:
                    stage = "lane" if branch.startswith("lane/") else "wt"
        else:
            if root not in orient_cache:
                orient_cache[root] = orient_summary(root)
            stage, _ = orient_cache[root]
            gh_meta = parse_mbe_gh_cache()
            dirty_meta = f"dirty:{dirty_count}" if dirty_count else ""
            meta = " ".join(p for p in [gh_meta, dirty_meta] if p)
    elif is_skills:
        stage, _ = orient_summary(root)
        if not stage:
            stage = "ready"
        skill_count = 0
        if os.path.isdir(SKILLS_DIR):
            skill_count = len([d for d in os.listdir(SKILLS_DIR) if os.path.isdir(os.path.join(SKILLS_DIR, d)) and not d.startswith(".")])
        meta = f"{skill_count} skills" + (f" dirty:{dirty_count}" if dirty_count else "")
    elif is_status:
        stage = status_summary()
        meta = "upptime"
    else:
        meta = f"dirty:{dirty_count}" if dirty_count else "clean"

    report_meta(wid, stage, meta)
PY
exit 0
