#!/usr/bin/env python3
"""Print the X calls for this round as one JSON object on stdout.

  bin/plan.py --new-run --publish-if-done
  bin/plan.py --new-run --max-calls N

The scripts never call X. An agent runs the printed calls with CallDynamicTool
and passes the result files to bin/ingest.py.

Read-saving rules:
- Source posts come from chatsite-feed. X is never called for quotes == 0.
- Priority 1: newly appearing source posts with quotes > 0, or previously
  checked posts whose quote count increased. Newest first.
- Priority 2: unchecked existing source posts with quotes > 0, newest → oldest.
- One get_posts_quoted_posts call per source post (max_pages_per_post, default 1).
- No call is planned when today's reads-left is below account_reserve (300)
  or when this collector's daily cap is spent.
"""
import json
import os
import sys
import uuid

from common import (Lock, _atomic_write, block_reason, budget_remaining_today, budget_roll,
                    jst_iso, load_all, load_config, log, minute_cap, now_utc, parse_iso,
                    plan_file, report_calls, save_all, sync_sources)

# referenced_posts (not referenced_tweets.id) keeps CallDynamicTool and TS
# routine scripts compatible. Do not put referenced_tweets in post.fields.
POST_FIELDS = ["created_at", "entities", "public_metrics", "note_post", "text", "id", "lang", "referenced_posts"]
EXPANSIONS = ["author_id", "referenced_posts"]
USER_FIELDS = ["username", "name", "id", "description", "url", "profile_image_url"]


def start_run(st, now, cfg, cap=None):
    rem = budget_remaining_today(st, cfg, now)
    allowance = min(cfg["budget"]["max_calls_per_run"], rem)
    if cap is not None:
        allowance = min(allowance, cap)
    st["run"] = {
        "id": now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6],
        "started_at": jst_iso(now),
        "allowance": allowance,
        "used": 0,
        "round": 0,
        "new_quotes": 0,
        "closed": False,
    }
    return st["run"]


def quoted_arguments(source_id, cfg):
    return {
        "id": str(source_id),
        "max_results": cfg["max_results"],
        "exclude": ["retweets"],
        "expansions": list(EXPANSIONS),
        "post.fields": list(POST_FIELDS),
        "user.fields": list(USER_FIELDS),
    }


def _id_num(pid):
    try:
        return int(pid)
    except (TypeError, ValueError):
        return 0


def _is_new(rec, last_sync_at):
    if not last_sync_at:
        return True
    first = rec.get("first_seen_at") or ""
    return first > last_sync_at


def queue_sources(sources, last_sync_at=None):
    """Return source ids in fetch order. quotes == 0 are omitted."""
    p1 = []
    p2 = []
    for pid, rec in (sources or {}).items():
        if not isinstance(rec, dict):
            continue
        quotes = int(rec.get("last_known_quotes") or 0)
        if quotes <= 0:
            continue
        checked = int(rec.get("checked_count") or 0)
        checked_quotes = rec.get("checked_quotes")
        checked_quotes_n = int(checked_quotes) if checked_quotes is not None else 0
        if checked <= 0:
            if _is_new(rec, last_sync_at):
                p1.append(rec)
            else:
                p2.append(rec)
        elif quotes > checked_quotes_n:
            p1.append(rec)
    p1.sort(key=lambda r: (
        r.get("first_seen_at") or "",
        r.get("posted_at") or "",
        _id_num(r.get("id")),
    ), reverse=True)
    p2.sort(key=lambda r: (
        r.get("posted_at") or "",
        _id_num(r.get("id")),
    ), reverse=True)
    return [str(r["id"]) for r in p1 + p2]


def make_plan(st, sources, now, cfg):
    """Choose calls. Does not write files. Returns (calls, info)."""
    run = st.get("run") or start_run(st, now, cfg)
    why = block_reason(st, cfg, now)
    rem_day = budget_remaining_today(st, cfg, now)
    cap_min = minute_cap(st, now)
    avail = max(0, min(int(run["allowance"]) - int(run["used"]), cfg["budget"]["max_calls_per_round"], rem_day))
    if cap_min is not None:
        avail = min(avail, cap_min)
    info = {"wait_seconds": None, "reason": None, "budget_left_today": rem_day}

    def finish(calls):
        for i, c in enumerate(calls):
            c["call_id"] = "C%d" % (i + 1)
        info["done"] = not calls and not info["wait_seconds"]
        return calls, info

    if why:
        info["reason"] = why
        return finish([])
    if avail <= 0 and cap_min == 0:
        info["wait_seconds"] = 60
        info["reason"] = "minute-budget"
        return finish([])
    if avail <= 0:
        info["reason"] = "budget"
        return finish([])

    queued = queue_sources(sources, st.get("last_sync_at"))
    info["queued"] = len(queued)
    calls = []
    pages = max(1, int(cfg.get("max_pages_per_post") or 1))
    # One page per source post. Extra pages are not planned.
    _ = pages
    for sid in queued:
        if len(calls) >= avail:
            break
        calls.append({
            "kind": "quoted",
            "tool": "get_posts_quoted_posts",
            "arguments": quoted_arguments(sid, cfg),
            "source_id": sid,
        })
    if not calls:
        info["reason"] = "nothing-due"
    return finish(calls)


def _next_step(calls, info):
    if calls:
        files = " ".join("%s=<file>" % c["call_id"] for c in calls)
        return ("Make every call below with CallDynamicTool(namespace='x', toolName=<tool>, "
                "arguments=<arguments>, write_to_file=true) in one parallel batch. Copy arguments "
                "verbatim. Do not add calls, do not open the linked sites. Then run: "
                "python3 bin/ingest.py --publish-if-done " + files)
    if info.get("wait_seconds"):
        return "Minute budget is empty. Wait 60 seconds, then run: python3 bin/plan.py"
    if "--publish-if-done" in sys.argv:
        return "No X calls. Publishing now (see output below)."
    return "No X calls. Run: bash bin/publish.sh"


def print_plan(st, sources, quotes, seen, now, cfg=None):
    cfg = cfg or load_config()
    run = st.get("run") or start_run(st, now, cfg)
    calls, info = make_plan(st, sources, now, cfg)
    if info["done"] and not run.get("closed"):
        run["closed"] = True
        st.setdefault("stats", {}).setdefault("runs", [])
        st["stats"]["runs"] = (st["stats"]["runs"] + [{
            "id": run.get("id"),
            "started_at": run.get("started_at"),
            "used": run.get("used", 0),
            "new_quotes": run.get("new_quotes", 0),
        }])[-48:]
    stored = {}
    for c in calls:
        stored[c["call_id"]] = {k: v for k, v in c.items() if k != "arguments"}
    _atomic_write(plan_file(), json.dumps({
        "run_id": run.get("id"),
        "round": int(run.get("round") or 0) + 1,
        "calls": stored,
    }, ensure_ascii=False, indent=1) + "\n")
    queued = queue_sources(sources, st.get("last_sync_at"))
    out = {
        "run_id": run.get("id"),
        "round": int(run.get("round") or 0) + 1,
        "calls_this_run": int(run.get("used") or 0),
        "run_allowance": run.get("allowance"),
        "budget_left_today": info["budget_left_today"],
        "queued": len(queued),
        "sources": len(sources or {}),
        "quotes": len([q for q in (quotes or {}).values() if isinstance(q, dict) and q.get("qualified")]),
        "done": info["done"],
        "next_step": _next_step(calls, info),
        "calls": [{"call_id": c["call_id"], "tool": c["tool"], "arguments": c["arguments"]} for c in calls],
    }
    if info.get("wait_seconds"):
        out["wait_seconds"] = info["wait_seconds"]
        out["done"] = False
    if info.get("reason"):
        out["reason"] = info["reason"]
    print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    report_calls(run)
    return calls


def publish_if_done(calls):
    import subprocess
    if "--publish-if-done" in sys.argv and calls is not None and len(calls) == 0:
        sys.stdout.flush()
        subprocess.run(["bash", os.path.join(os.path.dirname(os.path.abspath(__file__)), "publish.sh")], check=True)


def main():
    cfg = load_config()
    with Lock():
        st, sources, quotes, seen = load_all(cfg)
        now = now_utc()
        budget_roll(st, now)
        prev_sync = st.get("last_sync_at")
        sync_sources(st, sources, cfg, now)
        cap = None
        if "--max-calls" in sys.argv:
            cap = int(sys.argv[sys.argv.index("--max-calls") + 1])
        if "--new-run" in sys.argv or not st.get("run"):
            start_run(st, now, cfg, cap)
        calls = print_plan(st, sources, quotes, seen, now, cfg)
        st["last_sync_at"] = jst_iso(now)
        # Keep the previous watermark available only for this planning pass.
        _ = prev_sync
        save_all(st, sources, quotes, seen)
    publish_if_done(calls)


if __name__ == "__main__":
    main()
