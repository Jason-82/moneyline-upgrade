"""`.venv/Scripts/python.exe -m agentic <command>` (Git Bash): the operator's entry point (SPEC section 12; runbook
in agentic/README.md).

Exit codes: 0 ok, 1 something needs attention (signal errors, plan errors, reconcile mismatch), 2 cannot run
(no config, no signals, missing data, bad arguments).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agentic import ledger
from agentic.config import (EXAMPLE, REPO, VALID_FEEDS, ConfigError, cli_command, crypto_universe,
                            direct_crypto_possible, ensure_dirs, equity_universe, load_config, paths, validate)

UTC = timezone.utc
CRYPTO_COST, ETF_COST = 0.0095, 0.0002        # per side: Robinhood direct crypto (default route), spot ETF / stock


class CliError(Exception):
    """A bad argument or missing input: one line on stderr, exit 2."""


def _now() -> datetime:
    """Current time; tests monkeypatch this (there is deliberately no --now flag: plans must use real time)."""
    return datetime.now(UTC)


def _rel(f: Path) -> str:
    try:
        return Path(f).relative_to(paths()["base"]).as_posix()       # forward slashes: Git Bash on Windows
    except ValueError:
        return Path(f).as_posix()


def _placeholder(v) -> bool:
    return not v or str(v).upper().startswith("FILL-IN")


def _crypto_vehicles(cfg: dict) -> list[dict]:
    return [a for a in cfg["assets"] if a.get("enabled") and a["vehicle"]["type"] == "crypto"]


def effective_config(cfg: dict, sig: dict | None = None) -> tuple[dict, list[str]]:
    """The config plus the crypto and stock universes' assets from the signals file (`sig`, default the newest one),
    re-checked against the config (universe.with_universe, stocks.with_equity_universe; with a universe off, the held
    assets it keeps for exits)."""
    from agentic.signals import latest_signals
    from agentic.stocks import with_equity_universe
    from agentic.universe import with_universe
    if sig is None:
        sig, _ = latest_signals()
    cfg, w1 = with_universe(cfg, sig)
    cfg, w2 = with_equity_universe(cfg, sig)
    return cfg, w1 + w2


def crypto_needed(cfg: dict, needs: dict | None = None) -> bool:
    """Crypto positions and orders must be captured: an enabled asset or the universe may trade a coin directly, an
    enabled universe asset trades a coin this run (`needs`, e.g. a held coin kept for exits after direct_crypto was
    turned off), or the reconciled positions or this system's recent orders hold a coin (reconcile compares them).
    fetch-list, the snapshot and the account check all use this, so they agree."""
    return direct_crypto_possible(cfg) or bool((needs or {}).get("crypto_vehicles")) or ledger.holds_crypto()


# ------------------------------------------------------------------ init / flags / status

# settings blocks whose missing keys init --update adds; any other dict (etf_map, class_max_frac, account,
# sleeve_initial_qty, modes) is a value: added whole when missing, never merged into
MERGE_BLOCKS = {("allocation",), ("entry",), ("limits",), ("capital",), ("universe",), ("universe", "crypto"),
                ("universe", "equity")}


def _add_missing(raw: dict, ex: dict, path: tuple = ()) -> list[str]:
    """Copy into `raw` the keys of `ex` it lacks, recursing into MERGE_BLOCKS; returns the added paths (a nested
    _comment comes along silently, a top-level one never)."""
    added = []
    for k, v in ex.items():
        if str(k).startswith("_") and not path:
            continue
        if k not in raw:
            raw[k] = copy.deepcopy(v)
            if not str(k).startswith("_"):
                added.append(".".join(path + (k,)))
        elif isinstance(v, dict) and isinstance(raw[k], dict) and path + (k,) in MERGE_BLOCKS:
            added += _add_missing(raw[k], v, path + (k,))
    return added


def _leaves(v, path: str) -> list[str]:
    if isinstance(v, dict):
        return [p for k, x in v.items() if not str(k).startswith("_") for p in _leaves(x, f"{path}.{k}")]
    return [path]


def _get(d, path: str):
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


def effective_changes(raw: dict, merged: dict, added: list[str]) -> list[str]:
    """Added settings whose effective value differs from what applied before, when the setting was missing (e.g.
    allocation.method "fixed" -> "slots" when the whole allocation block is added)."""
    try:
        before = validate(raw)
    except ConfigError:
        return []
    after = validate(merged)
    out = []
    for path in added:
        for leaf in _leaves(_get(merged, path), path):
            b, a = _get(before, leaf), _get(after, leaf)
            if not isinstance(a, (dict, list)) and b is not None and b != a:
                out.append(f"{leaf}: {json.dumps(b)} -> {json.dumps(a)}")
    return out


def init_update(cfg_path: Path, example: Path = EXAMPLE, kept: list | None = None) -> tuple[dict, list[str]]:
    """The private config with every block of the example that it lacks (e.g. universe, allocation, entry) and every
    missing setting inside its settings blocks (e.g. allocation.favorites, universe.equity), nothing else changed: no
    existing value, list or asset is touched, and a missing nested setting whose example value would change what
    applies now (e.g. a missing allocation.slot_frac means the code default 0.20; the example's is 0.10) is not added
    but listed in `kept`. (merged config, added paths). Raises ConfigError if the result does not validate."""
    raw = json.loads(Path(cfg_path).read_text(encoding="utf-8-sig"))
    ex = json.loads(Path(example).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError("config.json is not a JSON object")
    merged = copy.deepcopy(raw)
    added = _add_missing(merged, ex)
    for path in [a for a in added if "." in a]:
        ch = effective_changes(raw, merged, [path])
        if ch:
            *parent, key = path.split(".")
            del _get(merged, ".".join(parent))[key]
            added.remove(path)
            if kept is not None:
                kept += [f"{c.split(':')[0]}: stays {c.split(': ')[1].split(' -> ')[0]} (the example's "
                         f"{c.split(' -> ')[1]} would change it)" for c in ch]
    validate(merged)
    return merged, added


def _init_update(p: dict) -> int:
    f = p["config"]
    if not f.exists():
        print(f"no config at {f}: run `{cli_command()} init` first")
        return 2
    kept: list[str] = []
    merged, added = init_update(f, kept=kept)
    for k in kept:
        print(f"  not added: {k}; set it yourself if you want it")
    if not added:
        print(f"config is up to date: it has every block and setting of {EXAMPLE.name} (except any listed above); "
              "nothing changed")
        return 0
    print(f"would add these from {EXAMPLE.name}, unchanged (existing values, lists and assets are never touched):")
    for k in added:
        print(f"  {k}: {json.dumps(_get(merged, k))[:300]}")
    raw = json.loads(f.read_text(encoding="utf-8-sig"))
    for c in effective_changes(raw, merged, added):
        print(f"  note: {c} (the block was missing, so the code default applied until now)")
    if "universe" in added and crypto_universe(validate(merged))["enabled"]:
        print("  note: this turns the crypto universe on (README section 10); `allocation` decides how much each "
              "coin gets, and `live` stays as it is")
    if not sys.stdin.isatty():                   # an agent's shell has no terminal: only the user changes the config
        print("refusing to change the config without an interactive terminal: run this in your own terminal "
              "(Git Bash window: prefix it with winpty)", file=sys.stderr)
        return 2
    if input("type 'update' to write these into config.json: ").strip().lower() != "update":
        print("not changed")
        return 1
    backup = f.with_name(f"config.json.bak-{_now().strftime('%Y%m%dT%H%M%SZ')}")
    shutil.copyfile(f, backup)
    tmp = f.with_name(f".config.json.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")     # key order kept
    ledger.replace_file(tmp, f)
    try:
        os.chmod(f, 0o600)
        os.chmod(backup, 0o600)
    except OSError:
        pass
    print(f"backup: {_rel(backup)}")
    print(f"added: {', '.join(added)}. Next: `{cli_command()} doctor`, then `{cli_command()} signals --all` to see "
          "what the new settings do before the next /moneyline")
    return 0


def cmd_init(args) -> int:
    p = ensure_dirs()
    if getattr(args, "update", False):
        return _init_update(p)
    existed = p["config"].exists()
    if existed:
        print(f"config exists, not overwritten: {p['config']}")
    else:
        shutil.copyfile(EXAMPLE, p["config"])
        try:
            os.chmod(p["config"], 0o600)
        except OSError:
            pass
        print(f"created {p['config']} from the example (live=false, shadow mode)")
    base = p["base"].resolve()
    if base.is_relative_to(REPO) and not base.is_relative_to(REPO / "private"):
        print(f"WARNING: {base} is inside the public repo but not under private/: make sure git ignores it")
    if existed:
        print(f"config older than the example? `{cli_command()} init --update` adds the example's missing blocks and "
              "settings (e.g. universe, allocation.favorites) without changing anything else")
    print("next: fill in account.account_number and account.rhs_account_number there (from get_accounts, the "
          f"account with agentic_allowed=true), choose assets and modes, then run `{cli_command()} doctor` and "
          f"`{cli_command()} fetch-list`")
    return 0


def cmd_flag(args) -> int:
    """`stop` / `flatten`: write the flag file and a hook.log record (_flag_log: hook "cli", tool "stop"/"flatten",
    decision "STOP"/"FLATTEN"). The STOP record makes STOP sticky (hooks.sticky_stop): deleting the file does not
    undo it, only `resume` does. FLATTEN stays file-based; its record is for the audit trail."""
    name = args.cmd.upper()
    now = _now()
    text = " ".join(args.reason) or f"set by `{cli_command()} {args.cmd}`"
    reason = f"{ledger.iso_z(now)} {text}"
    prior = ledger.read_flags(log=False).get(name)       # keep e.g. a STOP reason written by the hook
    if name == "STOP":
        return _set_stop(text, f"{prior}\n{reason}" if prior else reason, now)
    ledger.set_flag(name, f"{prior}\n{reason}" if prior else reason)
    _flag_log(args.cmd, name, text, now)
    print("FLATTEN set: every target is 0 and only sells of the sleeve's own shares are allowed. Run `fetch-list` "
          "and `run` to get the exit orders; the new plan replaces the current one and cancels its open buys. "
          "Reject any buy proposals still waiting in the Robinhood app. Rejecting does not clear the hook's "
          "pending-proposal count, which blocks sells too: once none waits in the app any more, run "
          f"`{cli_command()} resume --proposals` in this terminal (`status` shows the count).")
    return 0


def _set_stop(text: str, file_text: str, now: datetime) -> int:
    """`stop`: the hook.log record first (it keeps STOP active even if the file cannot be written), then the file.
    Exit 1 if either is missing, after saying which."""
    logged = _flag_log("stop", "STOP", text, now)
    try:
        ledger.set_flag("STOP", file_text)
    except OSError as e:
        if not logged:
            raise
        print(f"WARNING: the STOP file could not be written ({type(e).__name__}: {e}); hook.log records the STOP, so "
              "the hook still blocks every place call", file=sys.stderr)
        return 1
    print("STOP set: the hook blocks every place call until you run `resume` in your own terminal (deleting the STOP "
          "file does not undo it: hook.log records it). To pull open orders: `fetch-list`, make the reads, then "
          "`plan` - it lists a cancel for each of this system's open orders; make those cancel calls.")
    if not logged:
        print("WARNING: STOP is held by the STOP file alone: deleting the file would re-enable place calls",
              file=sys.stderr)
        return 1
    return 0


def _flag_log(cmd: str, decision: str, text: str, now: datetime) -> bool:
    """Append `stop`'s / `flatten`'s hook.log record; False (after a warning) if it cannot be written."""
    try:
        _cli_log(decision, text, now, tool=cmd)
        return True
    except Exception as e:
        print(f"WARNING: could not record {decision} in hook.log ({type(e).__name__}: {e})", file=sys.stderr)
        return False


def _newest_stop() -> dict | None:
    """The newest STOP record in hook.log's window ({"id", "ts", "reason"} of its origin, cleared or not): the STOP a
    `resume` CLEAR names in "through" (hooks.stop_state)."""
    from agentic import hooks as H
    return H.stop_state(paths()["hook_log"])[1]


def _future_dated(seen: dict | None, now: datetime) -> bool:
    """Is `seen` the sticky STOP in force, dated in the future (the PC clock was ahead when it was written)?"""
    from agentic import hooks as H
    cur = H.sticky_stop(paths()["hook_log"])
    t = H._ts_or_none(seen.get("ts")) if seen and cur and cur.get("id") == seen.get("id") else None
    return t is not None and t > now + H.FUTURE_SKEW


def cmd_resume(args) -> int:
    if getattr(args, "proposals", False):
        return resolve_proposals()
    seen = _newest_stop()                         # before the flags: a STOP recorded in between is never cleared
    active = ledger.read_flags()
    names = [args.flag.upper()] if args.flag else list(active)
    names = [n for n in names if n in active]
    if not names:
        print("no flags set")
        return 0
    for n in names:
        print(f"{n}: {active[n] or '(no reason recorded)'}")
    if "STOP" in names:
        if str(active["STOP"]).startswith("STOP is active per hook.log"):
            print("The STOP file is missing, but hook.log keeps STOP active: deleting the file never clears STOP. "
                  "Resuming clears it and records the clear in hook.log.")
        elif str(active["STOP"]).startswith("STOP is treated as active"):
            print("hook.log cannot be read, so STOP stays active (fail closed) until it can: make it readable "
                  "first; resume cannot record a clear in it.")
        if _future_dated(seen, _now()):
            print(f"NOTE: the newest STOP in hook.log is dated {seen['ts']}, in the future: the PC clock was ahead "
                  "when it was written. Resuming clears it all the same (the clear names the STOP it clears); check "
                  "the PC clock.")
        print("Before resuming after a STOP: check the Robinhood app for unexpected orders and confirm Trade approvals "
              "are ON (Agent Settings -> Safety Controls).")
    if "BLOCK_BUYS" in names:
        print("BLOCK_BUYS usually comes from reconcile: check positions, then `reconcile --accept` to adopt them.")
    if not sys.stdin.isatty():                    # an agent's shell has no terminal: only the user may clear flags
        print("refusing to clear flags without an interactive terminal: the user must run this in a terminal",
              file=sys.stderr)
        return 2
    if input(f"type 'resume' to clear {', '.join(names)}: ").strip().lower() != "resume":
        print("not cleared")
        return 1
    now_flags = ledger.read_flags()
    if (any(now_flags.get(n) != active[n] for n in names)     # e.g. the hook wrote a new STOP meanwhile
            or ("STOP" in names and _stop_id(_newest_stop()) != _stop_id(seen))):
        print("not cleared: the flags changed while you were confirming (a new STOP?); run resume again to see them",
              file=sys.stderr)
        return 1
    cleared: list[str] = []
    try:
        for n in names:
            ledger.clear_flag(n)                  # no file (a STOP held by hook.log alone): nothing to remove
            cleared.append(n)
    except OSError as e:                          # Windows: a flag file held open (WinError 32); the rest stay set
        print(f"could not clear {n} ({type(e).__name__}: {e}): close whatever has the file open, then run resume "
              "again", file=sys.stderr)
    finally:                                      # record every flag actually cleared, even if a later one failed
        if cleared:
            print(f"cleared {', '.join(cleared)}")
            try:
                log_flag_clear(cleared, active, _now(), through=seen)
            except Exception as e:                # the flags are cleared; say loudly that the record is missing
                print(f"WARNING: could not record this in hook.log ({type(e).__name__}: {e})", file=sys.stderr)
    if "STOP" in cleared:                         # the CLEAR record must now clear every STOP record
        from agentic import hooks as H
        still = H.sticky_stop(paths()["hook_log"])
        if still is not None and still.get("id") and still["id"] != _stop_id(seen):
            print(f"WARNING: a new STOP was recorded while resume was clearing (written {still.get('ts')}: "
                  f"{still.get('reason')}), so STOP stays active: check it, then run resume again", file=sys.stderr)
            return 1
        if still is not None:
            print(f"WARNING: STOP is still active: {H.sticky_stop_message(still)}", file=sys.stderr)
            return 1
        if paths()["STOP"].exists():              # the hook wrote a new STOP file after resume removed it
            print("WARNING: a new STOP file appeared while resume was clearing, so STOP stays set: run resume again "
                  "to see it", file=sys.stderr)
            return 1
    return 0 if len(cleared) == len(names) else 1


def _stop_id(s: dict | None) -> str | None:
    return s.get("id") if s else None


def _place_line(e: dict) -> str:
    """One journal place entry for `resume --proposals`: time, kind, side, quantity, symbol, limit price, state."""
    prm = e.get("params") if isinstance(e.get("params"), dict) else {}
    kind = "crypto" if "crypto" in str(e.get("tool") or "") else "equity"
    px = f" @ {prm['limit_price']}" if prm.get("limit_price") not in (None, "") else ""
    return (f"{e.get('ts')} {kind} {prm.get('side') or '?'} {prm.get('quantity') or '?'} {prm.get('symbol') or '?'}"
            f"{px} ({e.get('state')}, plan {e.get('plan_id')})")


def resolve_proposals() -> int:
    """`resume --proposals`: the user's acknowledgement that the place calls the pending-proposal guard still counts
    (hooks.awaiting_approval) no longer wait for approval in the Robinhood app, e.g. proposals rejected there, which
    no order listing may ever show. Lists them; then, in a terminal only and after a typed 'resolved', journals a
    hooks.RESOLVED_EVENT entry with exactly their place_ids (the guard stops counting those, and only those) and
    appends a hook.log record (log_proposals_resolved). Never run by Claude (README section 6)."""
    from agentic import hooks as H
    p = paths()
    now = _now()
    days = H.PENDING_LOOKBACK.days
    pend = H.awaiting_approval(ledger.read_journal(), p["inbox"], now)
    if not pend:
        print(f"no place call of the last {days} days counts as pending approval: nothing to resolve")
        return 0
    print(f"{len(pend)} place call(s) of the last {days} days still count as pending approval (the PreToolUse hook "
          "blocks every place call, sells included, at limits.max_pending_proposals):")
    for e in pend:
        print(f"  {_place_line(e)}")
    print("Check each one in the Robinhood app first. Approve or reject any that still waits for your approval: "
          "Robinhood may execute agent orders beyond about 5 pending approvals without approval (README section 5). "
          "Confirm only when none of these waits for approval any more (rejected, expired, or approved).")
    if not sys.stdin.isatty():                    # an agent's shell has no terminal: only the user may resolve them
        print("refusing to resolve proposals without an interactive terminal: the user must run this in a terminal "
              "(Git Bash window: prefix it with winpty)", file=sys.stderr)
        return 2
    if input(f"type 'resolved' if none of these {len(pend)} waits for approval in the app: ").strip().lower() \
            != "resolved":
        print("not changed")
        return 1
    ledger.append_journal({"event": H.RESOLVED_EVENT, "places": [H.place_id(e) for e in pend], "count": len(pend)},
                          now_utc=now)
    print(f"resolved {len(pend)}: the pending-proposal guard no longer counts them")
    try:
        log_proposals_resolved(pend, now)
    except Exception as e:                        # resolved; say loudly that the record is missing
        print(f"WARNING: could not record this in hook.log ({type(e).__name__}: {e})", file=sys.stderr)
    return 0


FLAG_TEXT_MAX, CLEAR_REASON_MAX = 300, 1000       # characters of each flag's text, and of the whole reason


def _cli_log(decision: str, reason: str, now: datetime, tool: str = "resume", **extra) -> dict:
    """Append one CLI record to hook.log, as the hooks write theirs: {ts, hook "cli", tool ("resume", "stop" or
    "flatten"), decision, reason (account numbers and long digit runs masked, truncated to CLEAR_REASON_MAX), ref_id
    null, **extra}."""
    from agentic import hooks as H
    entry = {"ts": H.iso_z(now), "hook": "cli", "tool": tool, "decision": decision,
             "reason": H.scrub(reason, H.account_secrets())[:CLEAR_REASON_MAX], "ref_id": None, **extra}
    H.append_jsonl(paths()["hook_log"], entry)
    return entry


def log_flag_clear(names: list[str], previous: dict, now: datetime, through: dict | None = None) -> dict:
    """Append `resume`'s record to hook.log: decision "CLEAR", "flags" = the flags cleared, reason = each cleared flag
    and its previous text (truncated). With STOP: "through" = the id of the newest STOP record the user was shown
    (`through`, hooks.stop_state; null if hook.log held none) and "through_ts" its time. Such a CLEAR ends exactly that
    sticky STOP (hooks.sticky_stop), whatever the dates; a STOP recorded after the prompt stays in force. `status`
    shows the newest one."""
    parts = []
    for n in names:
        text = " | ".join(x.strip() for x in str(previous.get(n) or "").splitlines() if x.strip())
        parts.append(f"{n} (was: {text[:FLAG_TEXT_MAX] or 'no reason recorded'})")
    extra = {"through": through.get("id"), "through_ts": through.get("ts")} if through else \
        {"through": None, "through_ts": None}
    return _cli_log("CLEAR", "cleared " + "; ".join(parts), now, flags=list(names),
                    **(extra if "STOP" in names else {}))


def log_proposals_resolved(places: list[dict], now: datetime) -> dict:
    """Append `resume --proposals`' record to hook.log: decision "RESOLVE", reason = how many and each place's time
    and plan key. `status` shows the newest one."""
    return _cli_log("RESOLVE", f"resolved {len(places)} proposal(s) the user confirmed no longer wait for approval: "
                    + "; ".join(f"{e.get('ts')} {e.get('key')}" for e in places), now)


def last_flag_clear(tail: int = 1 << 20) -> dict | None:
    """The newest `resume` record in hook.log (log_flag_clear), from its last `tail` bytes; None if there is none."""
    return last_cli_record("CLEAR", tail)


def last_cli_record(decision: str, tail: int = 1 << 20) -> dict | None:
    """The newest `resume` record with this decision ("CLEAR": flags, "RESOLVE": proposals) in hook.log, from its last
    `tail` bytes; None if there is none."""
    try:
        with open(paths()["hook_log"], "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(fh.tell() - tail, 0))
            text = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    for line in reversed(text.splitlines()):
        try:
            e = json.loads(line)
        except (ValueError, RecursionError):      # RecursionError: a damaged line of deeply nested brackets
            continue
        if isinstance(e, dict) and (e.get("hook"), e.get("tool"), e.get("decision")) == ("cli", "resume", decision):
            return e
    return None


def cmd_status(args) -> int:
    from agentic.signals import latest_signals
    p = paths()
    now = _now()
    flags = ledger.read_flags()
    for line in ledger.flag_banner(flags):        # first and loud: e.g. an order that went live without approval
        print(line)
    try:
        cfg = load_config()
        print(f"config: ok, {'LIVE' if cfg['live'] else 'SHADOW (live=false)'}, "
              f"{sum(1 for a in cfg['assets'] if a.get('enabled'))} enabled assets, "
              f"capital max ${float(cfg['capital']['max_usd']):,.0f}, max_day_usd {cfg['limits']['max_day_usd']}, "
              f"allocation {cfg['allocation']['method']}, entry {cfg['entry']['policy']}, crypto universe "
              + (f"on ({crypto_universe(cfg)['source']}, max {crypto_universe(cfg)['max_assets']})"
                 if crypto_universe(cfg)["enabled"] else "off") + ", stock universe "
              + (f"on ({len(equity_universe(cfg)['symbols'])} symbols, feed {equity_universe(cfg)['feed']})"
                 if equity_universe(cfg)["enabled"] else "off"))
    except ConfigError as e:
        cfg = None
        print(f"config: {e}")
    print("flags: " + (", ".join(f"{k} ({v})" if v else k for k, v in flags.items()) if flags else "none"))
    clear = last_flag_clear()
    print("last flag clear: " + (f"{clear.get('ts')} {str(clear.get('reason'))[:300]}" if clear else
                                 "none recorded in hook.log"))
    sig, f = latest_signals()
    if sig:
        print(f"signals: {f.name} generated {sig.get('generated_at')}")
        for a in sig.get("assets", []):
            if a.get("universe") and not (a.get("held") or a.get("changed") or a.get("errors")):
                continue                              # universe coins: only held, changed or in error
            err = f"  ERRORS {len(a['errors'])}" if a.get("errors") else ""
            print(f"  {a['name']:<9} bar {a.get('bar_date')}  target {a.get('target_frac')}  "
                  f"prev {a.get('prev_target_frac')}{'  NEW' if a.get('changed') else ''}{err}")
    else:
        print(f"signals: none yet (`{cli_command()} signals`)")
    plan = ledger.read_json(p["plan_current"], None)
    if isinstance(plan, dict):
        vu = ledger.parse_ts(plan.get("valid_until"))
        state = "expired" if vu is None or now >= vu else "valid"
        print(f"plan: {plan.get('plan_id')} created {plan.get('created_at')} valid until {plan.get('valid_until')} "
              f"({state}), {'LIVE' if plan.get('live') else 'SHADOW'}, {len(plan.get('orders') or [])} orders, "
              f"{len(plan.get('cancels') or [])} cancels, {len(plan.get('errors') or [])} errors"
              + (f", {plan['deferred']} deferred (max_orders_per_plan)" if plan.get('deferred') else ""))
    else:
        print("plan: none")
    cap = f" of max_day_usd {cfg['limits']['max_day_usd']}" if cfg else ""
    print(f"ledger {ledger.day_key(now)} (ET): ${ledger.placed_usd(now):,.2f} placed{cap}")
    print(pending_line(now, cfg))
    res = last_cli_record("RESOLVE")
    if res:
        print(f"last proposals resolved: {res.get('ts')} {str(res.get('reason'))[:300]}")
    caps = sorted(p["inbox"].glob("*.json")) if p["inbox"].is_dir() else []
    print(f"inbox: {len(caps)} captures" + (f", newest {caps[-1].name.split('_', 1)[0]}" if caps else ""))
    tail = ledger.read_journal()[-args.n:]
    print(f"journal (last {len(tail)}):")
    for e in tail:
        bits = [str(e.get(k)) for k in ("event", "tool", "key", "state") if e.get(k) not in (None, "")]
        usd = f" ${float(e['notional_usd']):,.2f}" if ledger.num(e.get("notional_usd")) is not None else ""
        err = " ERROR" if e.get("error") else ""
        print(f"  {e.get('ts')} {' '.join(bits)}{usd}{err}")
    return 0


def pending_line(now: datetime, cfg: dict | None) -> str:
    """`status`: the proposals that may still wait for approval, counted as the PreToolUse hook counts them
    (hooks.pending_proposals): from Robinhood's approval list when fetch-list read it within the hour, else the last 7
    days' proposals not seen settled, with how to release rejected ones (`resume --proposals`)."""
    from agentic import hooks as H
    p = paths()
    acct = (cfg or {}).get("account", {}).get("account_number") if cfg else None
    try:
        got = H.pending_proposals(H.read_journal(p["journal"], strict=False), p["inbox"], now, acct)
    except Exception as e:
        return f"proposals pending approval: unknown ({type(e).__name__})"
    n = got["n"]
    cap = cfg["limits"]["max_pending_proposals"] if cfg else None
    blocks = f" (the hook blocks place calls at {cap}, limits.max_pending_proposals)" if cap else ""
    if got["source"] == "robinhood":
        return (f"proposals pending approval: {n}{blocks}; from Robinhood's approval list at "
                f"{got['as_of'].astimezone(H.UTC):%H:%M}Z ({got['listed']} waiting there) plus {n - got['listed']} "
                "placed since")
    line = (f"proposals pending approval (last {H.PENDING_LOOKBACK.days} days): {n}{blocks}; counted from the journal "
            "(no get_trade_approvals list read in the last hour)")
    if n:
        line += (f"; rejecting in the app does not clear these: run /moneyline (it reads Robinhood's approval list), "
                 f"or, once none waits there, `{cli_command()} resume --proposals` in your own terminal")
    return line


# ------------------------------------------------------------------ fetch-list

# get_currency_pairs page size: a pair row of the official output schema is about 600-700 characters of JSON
# (indented); 40 rows at a conservative 1,000 each stay at RH_MAX_RESULT_CHARS (40,000), well under Claude Code's
# 50,000-character limit for an MCP text result. The old single call (limit 700, a few hundred pairs at ~650
# characters each) could exceed it and come back as Claude Code's "too large" notice, which holds no data.
PAIRS_CHARS_PER_ROW = 1000


def _orders_since(now: datetime) -> str:
    ref = ledger.read_json(paths()["positions_ref"], None)
    as_of = ledger.parse_ts(ref.get("as_of")) if isinstance(ref, dict) else None
    start = now - timedelta(days=30) if as_of is None else min(as_of - timedelta(days=1), now - timedelta(days=7))
    return f"{start.date().isoformat()}T00:00:00Z"


def fetch_needs(cfg: dict, now_utc=None) -> dict:
    """fetch-list's needs: the crypto universe's (universe.fetch_needs) and the stock universe's (stocks.fetch_needs),
    merged. Stage 1 (those calls, then fetch-list again) while the crypto universe has no pair list yet or a universe
    stock has no get_equity_tradability capture of the last 7 days."""
    from agentic import stocks, universe
    now = now_utc or _now()
    eq1 = stocks.tradability_stage1(cfg, now)
    if eq1:
        etfs = universe.stage1_etfs(cfg, now)
        return dict(stage1=True, pairs_stage1=etfs is not None, stock_stage1=eq1,
                    tradability=sorted(set(etfs or []) | set(eq1)), equity_quotes=[], crypto_quotes=[], candidates=[],
                    crypto_vehicles=False, report=None)
    needs = universe.fetch_needs(cfg, now)
    if needs.get("stage1"):
        return needs
    eq = stocks.fetch_needs(cfg, now, crypto_assets=needs.get("assets") or [])
    return dict(needs, tradability=sorted(set(needs.get("tradability") or []) | set(eq["tradability"])),
                equity_quotes=sorted(set(needs.get("equity_quotes") or []) | set(eq["equity_quotes"])),
                historicals=eq["historicals"], stock_candidates=eq["candidates"], stock_report=eq["report"],
                stocks_scanned=eq["scanned"])


def fetch_calls(cfg: dict, now_utc=None, needs: dict | None = None) -> list[dict]:
    """The Robinhood MCP read calls for this run, in order, with exact arguments ({tool, params, why}). `needs`
    (default: fetch_needs, which reads the Coinbase and yfinance caches) adds, with a universe on (or off but still
    holding its assets), the pair list, the tradability checks, the missing Robinhood bars and the quotes the plan can
    need. Robinhood bars: only what the Robinhood cache lacks (stocks.history_calls)."""
    from agentic.data import history_days
    from agentic.snapshot import pair_for
    from agentic.stocks import history_calls
    from agentic.universe import QUOTE_CHUNK, TRADABILITY_CHUNK, chunks
    now = now_utc or _now()
    pairs_call = dict(tool="get_currency_pairs", params={"limit": pairs_page_limit()},
                      why="every coin Robinhood offers (the crypto universe), with order increments; "
                          f"{pairs_page_limit()} per page: follow \"next\"")
    acct = cfg["account"]
    an, rhs = str(acct.get("account_number") or ""), str(acct.get("rhs_account_number") or "")
    enabled = [a for a in cfg["assets"] if a.get("enabled")]
    uni = crypto_universe(cfg)["enabled"]
    if needs is None:
        needs = fetch_needs(cfg, now)
    needs = needs or {}
    trad_why = "is each mapped spot ETF or universe stock tradable on this account (vehicle; whole or fractional)"
    if needs.get("stage1"):                          # no coin list or tradability yet: those first, then fetch-list
        first = [pairs_call] if needs.get("pairs_stage1", True) else []
        return first + [dict(tool="get_equity_tradability", params={"account_number": an, "symbols": syms},
                             why=trad_why) for syms in chunks(list(needs.get("tradability") or []), TRADABILITY_CHUNK)]
    crypto = crypto_needed(cfg, needs)
    since = _orders_since(now)
    calls = [dict(tool="get_accounts", params={}, why="confirm the agentic account (agentic_allowed=true)"),
             dict(tool="get_portfolio", params={"account_number": an}, why="total value, cash, buying power"),
             dict(tool="get_trade_approvals", params={"account_number": an},
                  why="the trade approvals still waiting in the Robinhood app (the pending-proposal guard counts "
                      "these)"),
             dict(tool="get_equity_orders", params={"account_number": an, "created_at_gte": since},
                  why="open orders and recent fills (orders before positions)")]
    if crypto:
        calls.append(dict(tool="get_crypto_orders", params={"rhs_account_number": rhs, "created_at_gte": since},
                          why="recent crypto orders and fills"))
        calls.append(dict(tool="get_crypto_orders", params={"rhs_account_number": rhs, "state_group": "open"},
                          why="every open crypto order, however old (gtc lasts 90 days)"))
    calls.append(dict(tool="get_equity_positions", params={"account_number": an}, why="stock/ETF positions"))
    if crypto:
        calls.append(dict(tool="get_crypto_positions", params={"rhs_account_number": rhs}, why="crypto positions"))
    if uni:
        calls.append(pairs_call)
    elif crypto:
        calls.append(dict(pairs_call, why=f"crypto order size and price increments; {pairs_page_limit()} per page: "
                                          "follow \"next\""))
    starts: dict = {}
    for a in enabled:
        if a["signal"].get("source", "computed") == "computed" and a["signal"].get("feed") == "robinhood":
            sym, st = str(a["signal"]["symbol"]).upper(), (now - timedelta(days=history_days(a, cfg))).date()
            starts[sym] = min(starts.get(sym, st), st)
    for sym, st in (needs.get("historicals") or {}).items():
        starts[sym] = min(starts.get(sym, st), st)
    calls += history_calls(starts, now)              # only the bars the Robinhood cache lacks, in small results
    for syms in chunks(list(needs.get("tradability") or []), TRADABILITY_CHUNK):
        calls.append(dict(tool="get_equity_tradability", params={"account_number": an, "symbols": syms},
                          why=trad_why))
    eq = sorted({str(a["vehicle"]["symbol"]).upper() for a in enabled if a["vehicle"]["type"] == "equity"}
                | set(needs.get("equity_quotes") or []))
    for syms in chunks(eq, QUOTE_CHUNK):
        calls.append(dict(tool="get_equity_quotes", params={"symbols": syms}, why="prices for sizing (fetch last)"))
    pairs = sorted({pair_for(a["vehicle"]["symbol"]) for a in _crypto_vehicles(cfg)}
                   | set(needs.get("crypto_quotes") or []))
    for syms in chunks(pairs, QUOTE_CHUNK if uni else max(len(pairs), 1)):
        calls.append(dict(tool="get_crypto_quotes", params={"symbols": syms, "rhs_account_number": rhs},
                          why="crypto prices on this account's routing (fetch last)"))
    return calls


def pairs_page_limit() -> int:
    """The `limit` of every get_currency_pairs call (PAIRS_CHARS_PER_ROW): 40."""
    from agentic.stocks import RH_MAX_RESULT_CHARS
    return max(RH_MAX_RESULT_CHARS // PAIRS_CHARS_PER_ROW, 1)


def _accounts_missing(cfg: dict, crypto: bool) -> bool:
    """Print the get_accounts step if account_number (or, when crypto is needed, rhs_account_number) is not filled."""
    acct = cfg["account"]
    missing = [k for k in ("account_number", "rhs_account_number")
               if _placeholder(acct.get(k)) and (k == "account_number" or crypto)]
    if missing:
        print(f"account.{' and account.'.join(missing)} not filled in. Make this call first, then put the agentic "
              "account's account_number and rhs_account_number (agentic_allowed=true) into config.json:\n"
              " 1. get_accounts {}")
    return bool(missing)


def cmd_fetch_list(args) -> int:
    cfg = load_config()
    if _accounts_missing(cfg, crypto_needed(cfg)):
        return 2
    needs = fetch_needs(cfg, _now())
    if not needs.get("stage1") and _accounts_missing(cfg, crypto_needed(cfg, needs)):    # as fetch_calls decides
        return 2
    calls = fetch_calls(cfg, needs=needs)
    if args.json:
        print(json.dumps(calls, indent=1))
        return 0
    print("Make these Robinhood MCP read calls now, in this order, with exactly these arguments (the PostToolUse hook "
          "saves every result to the inbox). If a result has a non-empty \"next\", repeat the same call with "
          "\"cursor\" set to that value, verbatim, until \"next\" is empty.")
    for i, c in enumerate(calls, 1):
        print(f"{i:>2}. {c['tool']} {json.dumps(c['params'])}    # {c['why']}")
    if needs.get("stage1"):
        if needs.get("pairs_stage1", True):
            print("(crypto universe, first run: no get_currency_pairs capture yet, so the coin list comes first)")
        if needs.get("stock_stage1"):
            print(f"(stock universe: {len(needs['stock_stage1'])} tickers have no get_equity_tradability capture of "
                  "the last 7 days, so the tradability checks come first)")
        print(f"Then run fetch-list again: {cli_command()} fetch-list")
        return 0
    r = needs.get("report") or {}
    if r.get("enabled") or r.get("coins"):
        print(f"(crypto universe{'' if r.get('enabled') else ' (off: held coins only)'}: "
              f"{sum(1 for c in r['coins'] if c['outcome'] in ('etf', 'direct', 'watch'))} coins "
              f"scanned; quotes for {len(needs['candidates'])} held or green and entry-eligible today"
              + (f": {', '.join(needs['candidates'])}" if needs["candidates"] else "") + ")")
        if r.get("coinbase_down"):
            print(f"WARNING: Coinbase unreachable ({r['coinbase_down']}): coins without current cached bars were not "
                  "scanned")
    if needs.get("stocks_scanned") or needs.get("stock_report"):
        sc, sr = needs.get("stock_candidates") or [], needs.get("stock_report") or {}
        how = ("held or green and entry-eligible today" if sr else
               "every tradable or held ticker (the robinhood feed: its bars come with these calls)")
        print(f"(stock universe: {needs.get('stocks_scanned') or 0} tickers scanned; quotes for {len(sc)} {how}"
              + (f": {', '.join(sc)}" if sc and sr else "") + ")")
        if sr.get("data_down"):
            print(f"WARNING: {sr['data_down']}: tickers without current cached bars were not scanned")
    print(f"Then run: {cli_command()} run")
    return 0


# ------------------------------------------------------------------ signals / plan / run / reconcile

def _signals(args, cfg, now) -> tuple[dict, int]:
    from agentic.data import SPLIT_NOTE
    from agentic.signals import compute_signals, format_digest, write_digest, write_signals
    classes = [args.cls] if getattr(args, "cls", None) else None
    sig = compute_signals(cfg, now, paths()["inbox"], include_disabled=getattr(args, "all", False), classes=classes,
                          skip_feeds=getattr(args, "skip_feed", None))
    f = write_signals(sig)
    text = "\n".join(ledger.flag_banner() + [format_digest(sig, full=getattr(args, "all", False))])
    d = write_digest(sig, text)
    print(text)
    print(f"signals: {_rel(f)}  digest: {_rel(d)}")
    bad = [a["name"] for a in sig["assets"] if a["enabled"] and a["errors"]]
    if bad:
        print(f"ALERT: signal errors for {', '.join(bad)}: these assets will not trade today", file=sys.stderr)
    split = [a["name"] for a in sig["assets"] if any(w.startswith(SPLIT_NOTE) for w in a["warnings"])]
    if split:
        print(f"ACTION: {SPLIT_NOTE} for {', '.join(split)} (Robinhood bars): before any other call, run "
              f"`{cli_command()} fetch-list` again, make every call it lists (the full history), then run again; "
              "once per run", file=sys.stderr)
    return sig, 1 if bad else 0


def cmd_signals(args) -> int:
    cfg = load_config()
    ensure_dirs()
    return _signals(args, cfg, _now())[1]


def plan_calls(plan: dict) -> list[dict]:
    """Tool calls in execution order: cancels, then per order its preview and its place (sells before buys)."""
    out = [dict(tool=c["tool"], params=c["params"], kind="cancel", note=f"{c.get('symbol')} {c.get('side')}: "
                                                                        f"{c.get('reason')}")
           for c in plan.get("cancels") or []]
    for o in plan.get("orders") or []:
        out.append(dict(tool=o["preview_tool"], params=o["preview_params"], kind="preview", note=o["key"]))
        out.append(dict(tool=o["tool"], params=o["params"], kind="place",
                        note=f"{o['key']} ${float(o['notional_usd']):,.2f}"))
    return out


def format_calls(plan: dict) -> str:
    calls = plan_calls(plan)
    if not calls:
        return "\n".join(_refetch_lines(plan) + ["EXACT TOOL CALLS: none"])
    live = bool(plan.get("live"))
    lines = ["EXACT TOOL CALLS - copy each params object verbatim (all values are strings; never edit, round or "
             "re-type them). Preview before place. Stop at the first hook block or tool error."]
    if not live:
        lines.append("SHADOW MODE: make ONLY the preview calls. Cancels and places below are what a live run would "
                     "do; do not make them.")
    for i, c in enumerate(calls, 1):
        skip = not live and c["kind"] != "preview"
        tag = "  (shadow: do not call)" if skip else ""
        lines.append(f"[{i}] {c['tool']} {json.dumps(c['params'])}{tag}    # {c['note']}")
    return "\n".join(_refetch_lines(plan) + lines)


def _refetch_lines(plan: dict) -> list[str]:
    calls = plan.get("refetch") or []
    if not calls:
        return []
    return (["RE-FETCH QUOTES - this plan is missing quotes it needs. Before any other call: make these read calls "
             "once, verbatim, then re-plan with the same attempt "
             f"(`{cli_command()} plan --attempt {plan.get('attempt') or 1}`) and use that plan instead:"]
            + [f"[R{i}] {c['tool']} {json.dumps(c['params'])}" for i, c in enumerate(calls, 1)])


def _valid_plan(now) -> dict | None:
    plan = ledger.read_json(paths()["plan_current"], None)
    if not isinstance(plan, dict):
        return None
    vu = ledger.parse_ts(plan.get("valid_until"))
    return plan if vu is not None and now < vu else None


def default_attempt(now) -> int:
    """`plan` without --attempt: the current plan's attempt while it is valid and held orders back behind cancels
    (the re-plan after those cancels settle must keep the wider collar), else 1."""
    from agentic.planner import CANCEL_MSG
    plan = _valid_plan(now)
    if plan and (plan.get("refetch") or any(isinstance(x, dict) and CANCEL_MSG in str(x.get("reason"))
                                            for x in plan.get("skipped") or [])):
        return min(max(int(plan.get("attempt") or 1), 1), 3)
    return 1


def replan_problem(now, attempt: int) -> str | None:
    """Why a new plan must not replace the current one: it is still valid and has placed orders at this attempt
    (a new plan would cancel or duplicate proposals still awaiting approval). None if re-planning is fine: no valid
    plan, a higher attempt, or the flags changed since it was made (STOP and FLATTEN must always re-plan)."""
    plan = _valid_plan(now)
    if plan is None or attempt > int(plan.get("attempt") or 1):
        return None
    flags = ledger.read_flags()
    if "STOP" in flags or "FLATTEN" in flags or sorted(flags) != sorted(plan.get("flags") or []):
        return None
    journal = ledger.read_journal()
    placed = [e for e in journal if e.get("event") == "place" and e.get("plan_id") == plan.get("plan_id")
              and (not e.get("error") or e.get("state") == ledger.FAILED)]
    if not placed:
        return None
    left = _left_unplaced(plan, placed)
    if left and _all_settled(placed, journal):
        return None
    rest = (f" Its {left} order{'s' if left != 1 else ''} not placed yet (deferred by max_orders_per_plan, or "
            "stopped) can be planned once every placed one shows up filled, cancelled or rejected in an order "
            "listing: approve them in the Robinhood app, then run /moneyline again." if left else "")
    return (f"plan {plan.get('plan_id')} is valid until {plan.get('valid_until')} and {len(placed)} of its orders "
            "were placed (awaiting approval or fills): a new plan would cancel or duplicate them. Use `calls` or "
            f"`status`; to re-quote unfilled orders run `plan --attempt {attempt + 1}`.{rest}")


def _left_unplaced(plan: dict, placed: list[dict]) -> int:
    """The current plan's orders that were never placed: deferred by max_orders_per_plan, or listed but not placed
    (a hook block or an error stopped the run)."""
    keys = {e.get("key") for e in placed}
    return int(plan.get("deferred") or 0) + sum(1 for o in plan.get("orders") or []
                                                if isinstance(o, dict) and o.get("key") not in keys)


def _all_settled(placed: list[dict], journal: list[dict]) -> bool:
    """Every place in `placed` has since shown up filled, cancelled or rejected in an order listing captured after it
    (hooks.unsettled; anything unmatched counts as still open): a new plan can then neither cancel nor duplicate any of
    them, so the orders the plan left unplaced may be planned now."""
    from agentic import hooks as H
    try:
        return not H.unsettled(placed, journal, paths()["inbox"])
    except Exception:
        return False


def _plan(args, cfg, now) -> tuple[dict | None, int]:
    from agentic.planner import format_plan, make_plan, write_plan
    from agentic.signals import latest_signals
    from agentic.snapshot import build_snapshot
    from agentic.stocks import cross_check
    attempt = args.attempt or default_attempt(now)
    why = None if getattr(args, "replan", False) else replan_problem(now, attempt)
    if why:
        print(f"NOT RE-PLANNING: {why}", file=sys.stderr)
        return None, 1
    sig, f = latest_signals()
    if sig is None:
        print(f"no signals file: run `{cli_command()} signals` (or `run`)", file=sys.stderr)
        return None, 2
    cfg, uwarn = effective_config(cfg, sig)
    snap = build_snapshot(paths()["inbox"], cfg, now, crypto=crypto_needed(cfg))
    plan = make_plan(sig, snap, cfg, now, attempt=attempt, crosscheck=cross_check(cfg, snap))
    plan["warnings"] += uwarn
    pf = write_plan(plan)
    print(format_plan(plan))
    print(format_calls(plan))
    print(f"plan: {_rel(pf)} (copied to plan_current.json); signals: {f.name}")
    if plan["orders"] or plan["cancels"]:
        print("Do not re-run `plan` while these orders await approval or fills: a new plan cancels them. "
              f"Use `{cli_command()} calls` to show this plan again.")
    return plan, 1 if plan["errors"] else 0


def cmd_plan(args) -> int:
    return _plan(args, load_config(), _now())[1]


def _reconcile(cfg, now, accept: bool) -> int:
    from agentic.snapshot import build_snapshot
    eff = effective_config(cfg)[0]
    snap = build_snapshot(paths()["inbox"], eff, now, crypto=crypto_needed(eff))
    res = ledger.reconcile_snapshot(snap, now_utc=now, accept=accept, initial_sleeve=cfg.get("sleeve_initial_qty"))
    if res.get("skipped"):
        print("RECONCILE SKIPPED (missing or stale captures: nothing compared)")
        for line in res["report"]:
            print(f"  {line}")
        return 1
    print("RECONCILE " + ("ok" if res["ok"] else "accepted" if accept else "MISMATCH"))
    for line in res["report"] + res["notes"]:
        print(f"  {line}")
    for fl in res["fills"]:
        print(f"  fill: {fl['kind']} {fl['symbol']} {fl['side']} {fl['filled_delta']:g} "
              f"(order {str(fl['order_id'])[:8]})")
    if res["block_buys"]:
        print("  BLOCK_BUYS written: exits stay allowed. Check positions in the app, then `reconcile --accept`.")
    if res["baseline_written"]:
        print("  baseline updated (positions_reconciled.json)")
    return 0 if res["ok"] or accept else 1


def cmd_reconcile(args) -> int:
    return _reconcile(load_config(), _now(), args.accept)


def cmd_run(args) -> int:
    cfg = load_config()
    ensure_dirs()
    now = _now()
    _, rc_sig = _signals(args, cfg, now)
    print()
    rc_rec = _reconcile(cfg, now, False)
    print()
    _, rc_plan = _plan(args, cfg, now)
    return max(rc_sig, rc_rec, rc_plan)


def cmd_doctor(args) -> int:
    from agentic.doctor import run
    return run()


def cmd_calls(args) -> int:
    plan = ledger.read_json(paths()["plan_current"], None)
    if not isinstance(plan, dict):
        print(f"no plan_current.json: run `{cli_command()} plan`", file=sys.stderr)
        return 2
    vu = ledger.parse_ts(plan.get("valid_until"))
    if vu is None or _now() >= vu:
        print(f"plan {plan.get('plan_id')} expired at {plan.get('valid_until')}: fetch again and re-run the plan; "
              "never re-send an old plan", file=sys.stderr)
        return 1
    print(f"plan {plan.get('plan_id')} valid until {plan.get('valid_until')}")
    print(format_calls(plan))
    return 0


# ------------------------------------------------------------------ backtest

def _find_asset(cfg: dict, args) -> dict:
    if args.symbol:
        cls = args.cls or "equity"
        feed = "coinbase" if cls == "crypto" else "csv"
        sym = args.symbol.upper()
        return validate({"capital": {"max_usd": 1}, "assets": [{
            "name": args.asset or sym, "class": cls, "signal": {"source": "computed", "feed": feed, "symbol": sym},
            "vehicle": {"type": "equity", "symbol": sym}}]})["assets"][0]
    for a in cfg["assets"]:
        if a["name"].upper() == str(args.asset).upper():
            return a
    raise CliError(f"no asset named {args.asset!r} in the config ({', '.join(a['name'] for a in cfg['assets'])}); "
                   "or pass --symbol SYM [--class crypto|equity]")


def cmd_backtest(args) -> int:
    import pandas as pd
    from agentic.backtest import compare_modes, compare_tv_modes, load_history
    from agentic.indicator import TV_MODES
    if not args.asset and not args.symbol:
        raise CliError("backtest needs --asset NAME (or --symbol SYM)")
    try:
        cfg = load_config()
    except ConfigError:
        cfg = validate(json.loads(EXAMPLE.read_text(encoding="utf-8")))
        print("(no config in the state dir: using agentic/config.example.json)")
    asset = _find_asset(cfg, args)
    modes = {k: v for k, v in cfg["modes"].items() if not k.startswith("_")}
    if args.modes:
        want = [m.strip() for m in args.modes.split(",") if m.strip()]
        unknown = [m for m in want if m not in modes]
        if unknown:
            raise CliError(f"unknown modes {unknown}; defined: {sorted(modes)}")
        modes = {m: modes[m] for m in want}
    if args.cost is not None and not 0 <= args.cost < 0.05:
        raise CliError("--cost is a fraction per side, e.g. 0.0015 for 0.15%")
    direct = asset["vehicle"]["type"] == "crypto"
    cost = args.cost if args.cost is not None else CRYPTO_COST if direct else ETF_COST
    crypto = asset["class"] == "crypto"
    ppy = 365 if crypto else 252
    tax = cfg.get("tax") or {}
    st, lt = float(tax.get("st_rate", 0.35)), float(tax.get("lt_rate", 0.20))
    hist = load_history(asset, cfg, csv=args.csv)
    if hist.attrs.get("note"):
        print(f"WARNING: {hist.attrs['note']}", file=sys.stderr)
    if asset["signal"].get("source") == "tv_export" and not args.csv:
        tv_modes = [m for m in modes if m in TV_MODES]
        how = str(asset["signal"].get("tv_confirm", "count")).lower()
        table = compare_tv_modes(hist, cost, ppy, modes=tv_modes, start=args.start, st_rate=st, lt_rate=lt,
                                 tv_confirm=how)
        src = f"TradingView export {Path(hist.attrs.get('path', '')).name} (new MoneyLine, tv_confirm={how})"
    else:
        table = compare_modes(hist, modes, cost, ppy, start=args.start, st_rate=st, lt_rate=lt)
        src = f"{asset['signal'].get('symbol') or args.csv} computed (old MoneyLine)"
    a = table.attrs
    print(f"{asset['name']}: {src}, {pd.Timestamp(a['start']).date()} to {pd.Timestamp(a['end']).date()}, "
          f"cost {cost * 100:.2f}%/side, {ppy} bars/yr, tax {st:.0%} short-term yearly / {lt:.0%} long-term once (B&H)")
    with pd.option_context("display.width", 200):
        print(table.round(2).to_string())
    if crypto and not direct:
        print("note: fills at the next crypto open, 7 days a week; the ETF route waits for the next NYSE session "
              "(analysis_2026/gate.py models that)")
    return 0


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=cli_command(), description="MoneyLine execution on the Robinhood agentic "
                                 "account. Runbook: agentic/README.md. State: private/agentic (or AGENTIC_STATE_DIR).")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="command")
    s = sub.add_parser("init", help="create the state dirs; copy the example config if missing")
    s.add_argument("--update", action="store_true", help="add the example's blocks and settings the config lacks "
                   "(e.g. universe, allocation.favorites), changing nothing else; writes a backup first (terminal "
                   "only)")
    s.set_defaults(func=cmd_init)
    s = sub.add_parser("signals", help="compute signals (phase 1) and write the digest")
    s.add_argument("--all", action="store_true", help="include disabled assets; print every asset and every "
                   "universe coin's outcome")
    s.add_argument("--class", dest="cls", choices=("crypto", "equity"), help="only this asset class")
    s.add_argument("--skip-feed", dest="skip_feed", action="append", choices=VALID_FEEDS, metavar="FEED",
                   help="leave out assets on this feed, not counted as errors (repeatable; the scheduled job skips "
                        "robinhood, whose bars need Claude's captures)")
    s.set_defaults(func=cmd_signals)
    s = sub.add_parser("fetch-list", help="print the Robinhood read calls Claude must make now")
    s.add_argument("--json", action="store_true", help="machine-readable list")
    s.set_defaults(func=cmd_fetch_list)
    for name, fn, hlp in (("plan", cmd_plan, "build the snapshot and the plan; print the exact tool calls"),
                          ("run", cmd_run, "signals, then reconcile, then plan")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("--attempt", type=int, choices=(1, 2, 3), default=None,
                       help="re-quote attempt 1-3 (wider collar, new ref_ids); default 1, or the current plan's "
                            "attempt when it held orders back behind cancels")
        s.add_argument("--replan", action="store_true",
                       help="replace a valid plan that has placed orders (user only: cancels or duplicates them)")
        if name == "run":
            s.add_argument("--all", action="store_true", help=argparse.SUPPRESS)
        s.set_defaults(func=fn)
    sub.add_parser("calls", help="show the current plan's exact tool calls again").set_defaults(func=cmd_calls)
    sub.add_parser("doctor", help="check the install: Python, packages, AGENTIC_PYTHON, config, hooks, Git Bash "
                   "(README section 1)").set_defaults(func=cmd_doctor)
    s = sub.add_parser("reconcile", help="compare captured positions with expected; BLOCK_BUYS on mismatch")
    s.add_argument("--accept", action="store_true", help="adopt the captured positions as the new baseline")
    s.set_defaults(func=cmd_reconcile)
    s = sub.add_parser("status", help="flags, last signals and plan, today's ledger, journal tail")
    s.add_argument("-n", type=int, default=10, help="journal lines to show")
    s.set_defaults(func=cmd_status)
    for name, hlp in (("stop", "kill switch: block every place call"), ("flatten", "sell everything toward 0")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("reason", nargs="*")
        s.set_defaults(func=cmd_flag)
    s = sub.add_parser("resume", help="remove flag files, or with --proposals release proposals that no longer wait "
                                      "for approval (in a terminal only; asks for confirmation)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--flag", choices=ledger.FLAGS, help="clear only this flag")
    g.add_argument("--proposals", action="store_true",
                   help="list the place calls the pending-proposal guard still counts (e.g. proposals you rejected in "
                        "the app, which no order listing shows) and, after you confirm none waits for approval any "
                        "more, stop counting them; flags are not touched")
    s.set_defaults(func=cmd_resume)
    s = sub.add_parser("backtest", help="compare modes vs buy & hold for one asset")
    s.add_argument("--asset", help="asset name from the config")
    s.add_argument("--symbol", help="ad-hoc symbol instead of a config asset")
    s.add_argument("--class", dest="cls", choices=("crypto", "equity"), help="class of --symbol (default equity)")
    s.add_argument("--modes", help="comma-separated mode names (default: all in the config)")
    s.add_argument("--csv", help="local OHLC CSV instead of repo data / the live feed")
    s.add_argument("--start", help="YYYY-MM-DD (after the 120-bar warm-up)")
    s.add_argument("--cost", type=float, help="fraction per side (default 0.0095 direct crypto, 0.0002 otherwise)")
    s.set_defaults(func=cmd_backtest)
    return ap


def _utf8_output() -> None:
    """Windows: output to a pipe or file (Git Bash, Claude Code's Bash tool, cron.log) defaults to the ANSI code page,
    which cannot encode every character in a digest or an error. Write UTF-8 and never fail on a character."""
    if os.name != "nt":
        return
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv=None) -> int:
    _utf8_output()
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    except (CliError, FileNotFoundError, ValueError) as e:      # incl. agentic.data.DataError
        print(f"error: {e}", file=sys.stderr)
        return 2
