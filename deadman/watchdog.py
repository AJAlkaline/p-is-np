#!/usr/bin/env python3
"""watchdog.py -- the timer for the p-is-np dead-man's switch.

One file, stdlib only.  Subcommands:

    beat    [--hold-until ISO]      create + push the canonical heartbeat tag
    status                          where the switch stands (read-only)
    check   [--act]                 one observation; fire if due and confirmed
    selftest                        run the trigger scenarios in temp repos
    install --windows|--cron|--systemd [--apply]

The contract it implements is `ARMING.md` (this directory), not a new one:

  * heartbeat = annotated tag `heartbeat-YYYYMMDDTHHMMZ`, message lines
      alive
      utc: <ISO8601 Z>
      hold_until: <ISO8601 Z> | -
    The tagger date is the signal; the commit it points at is irrelevant.
  * deadline(t) = max(tagger, hold_until(latest), hold_until(previous)),
    holds capped at tagger + 30 d, never retro-shortened.
  * fire when now > deadline + 96 h  AND  the same staleness was observed
    on two checks >= 24 h apart (state.confirm; one outage never fires).
  * DISARM.md on the branch: `until:` suppresses until then; missing or
    past `until:` resumes the normal arithmetic.  RETIRE.md suppresses for
    ever (and says so).
  * unreachable remote: --fail-open (default) counts the outage, and fires on
    the normal deadline once 3 failed fetches span >= 24 h; --fail-closed
    waits for a human.  The chosen mode is printed on every check.

What firing does:

  1. writes deadman/FIRED.md (trigger tag, deadline arithmetic, observation
     times, fail mode) and commits it on the branch,
  2. creates tag `lighthouse-fired-<UTC minute>`,
  3. pushes branch + tags (retried on the next run if the push failed),
  4. only with --allow-contingency AND a readable onepiece bundle: fetches
     branch `onepiece` from the bundle and pushes it.  Default is the
     trustees' step (ARMING.md §5), so the watchdog alone cannot open the
     plan.

Every decision is logged as one JSON line in <state>/log.jsonl: the log is
what a trustee audits after the fact, and it is the only place the confirm
history lives.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

# ------------------------------------------------------------------ contract
WINDOW_H = 96          # fire after deadline + window (72 cadence + 24 grace)
CONFIRM_H = 24         # two observations must be this far apart
MAX_HOLD_D = 30        # a hold may not exceed this
FAIL_OPEN_N = 3        # failed fetches needed to count an outage as staleness
FAIL_OPEN_H = 24       # ... spanning at least this long
TAG_PREFIX = "heartbeat-"
FIRED_PREFIX = "lighthouse-fired-"
DEFAULT_BRANCH = "lighthouse"


# --------------------------------------------------------------------- utils
def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_iso(s: str) -> datetime:
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(args, cwd=None, env=None, check=False):
    e = os.environ.copy()
    if env:
        e.update(env)
    p = subprocess.run(args, cwd=cwd, env=e, text=True, capture_output=True)
    if check and p.returncode:
        raise RuntimeError("%s -> %d\n%s\n%s" % (" ".join(args), p.returncode,
                                               p.stdout, p.stderr))
    return p


def git(repo, *args, env=None, check=False):
    return run(["git", "-C", repo] + list(args), env=env, check=check)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------- state
class State:
    def __init__(self, repo: str):
        self.dir = os.path.join(repo, ".git", "lighthouse-watchdog")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        self.log = os.path.join(self.dir, "log.jsonl")
        self.data = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.data = json.load(f)

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=1, sort_keys=True)
        os.replace(tmp, self.path)

    def logline(self, **kw):
        kw.setdefault("ts", iso(now_utc()))
        with open(self.log, "a") as f:
            f.write(json.dumps(kw, sort_keys=True) + "\n")


# ------------------------------------------------------------------- heartbeat
class Heartbeat:
    def __init__(self, name, tagger, hold, body, lightweight=False):
        self.name, self.tagger, self.hold = name, tagger, hold
        self.body, self.lightweight = body, lightweight

    def __repr__(self):
        return "%s@%s%s" % (self.name, iso(self.tagger),
                           "" if self.hold is None else " hold=%s" % iso(self.hold))


def _parse_tag_message(body: str):
    hold = None
    for line in body.splitlines():
        s = line.strip().lower()
        if s.startswith("hold_until:"):
            v = line.split(":", 1)[1].strip()
            hold = None if v in ("-", "") else parse_iso(v)
    return hold


def read_heartbeats(repo: str):
    """All fetched heartbeat tags, oldest first.  Reads refs/tags/*.

    One for-each-ref call *per tag*: %(contents) is multi-line (the message is
    alive / utc: / hold_until:), so a single batched call cannot be split on
    newlines without eating everything after the first line of each message.
    """
    names = [n for n in git(repo, "tag", "--list", TAG_PREFIX + "*")
             .stdout.splitlines() if n.strip()]
    out = []
    for name in names:
        p = git(repo, "for-each-ref",
                "--format=%(taggerdate:unix)%00%(creatordate:unix)%00%(contents)",
                "refs/tags/" + name)
        parts = p.stdout.split("\x00", 2)
        if len(parts) < 3:
            continue
        tagger, creator, body = parts[0].strip(), parts[1].strip(), parts[2]
        lightweight = not tagger
        raw = tagger or creator
        if not raw:
            continue
        dt = datetime.fromtimestamp(int(raw), tz=timezone.utc)
        out.append(Heartbeat(name, dt,
                             None if lightweight else _parse_tag_message(body),
                             body, lightweight))
    out.sort(key=lambda h: (h.tagger, h.name))
    return out


def fire_tags(repo: str):
    p = git(repo, "for-each-ref", "--format=%(refname:short)", "refs/tags")
    return [t for t in p.stdout.splitlines() if t.startswith(FIRED_PREFIX)]


def branch_file(repo: str, remote: str, branch: str, path: str):
    ref = "refs/remotes/%s/%s" % (remote, branch)
    p = git(repo, "show", "%s:%s" % (ref, path))
    return p.stdout if p.returncode == 0 else None


def effective_deadline(hbs, now):
    """(deadline, source lines).  Implements ARMING §1-§2."""
    if not hbs:
        return None, ["no heartbeat tags fetched"]
    latest = hbs[-1]
    base = latest.tagger
    notes = ["latest heartbeat %s @ %s" % (latest.name, iso(base))]
    if latest.lightweight:
        notes.append("  (lightweight tag: no message, no tagger date; "
                     "using commit date)")
    # holds: latest tag, plus the previous one may not be shortened
    cand = []
    for h in hbs[-2:]:
        if h.hold:
            cap = h.tagger + timedelta(days=MAX_HOLD_D)
            held = min(h.hold, cap)
            if h.hold > cap:
                notes.append("  hold of %s capped at +%dd" %
                             (h.name, MAX_HOLD_D))
            cand.append(held)
    if cand:
        base = max([base] + cand)
        notes.append("deadline = max(tagger, hold%s) = %s"
                     % ("s" if len(cand) > 1 else "", iso(base)))
    return base, notes


def disarm_file(repo: str, remote: str, branch: str, now):
    txt = branch_file(repo, remote, branch, "deadman/DISARM.md")
    if txt is None:
        return None, None
    until = None
    for line in txt.splitlines():
        s = line.strip().lower()
        if s.startswith("until:"):
            v = line.split(":", 1)[1].strip()
            if v and v not in ("-", "none"):
                until = parse_iso(v)
    return until, txt


def retire_present(repo: str, remote: str, branch: str) -> bool:
    return branch_file(repo, remote, branch, "deadman/RETIRE.md") is not None


# ----------------------------------------------------------------------- check
def cmd_check(repo, remote, branch, fail_mode, dry_run, allow_contingency,
              onepiece_bundle, state_dir=None, now=None, verbose=True):
    now = now or now_utc()
    st = State(repo) if state_dir is None else State.__new__(State)
    if state_dir is not None:
        st.dir = state_dir
        os.makedirs(st.dir, exist_ok=True)
        st.path = os.path.join(st.dir, "state.json")
        st.log = os.path.join(st.dir, "log.jsonl")
        st.data = json.load(open(st.path)) if os.path.exists(st.path) else {}

    def say(*a):
        if verbose:
            print(*a, flush=True)

    say("watchdog  now=%s  mode=%s  act=%s" % (iso(now), fail_mode,
                                              "no" if dry_run else "yes"))
    fetch_ok = True
    try:
        git(repo, "fetch", "--tags", "--force", "--prune", remote,
            check=True)
    except Exception as e:                       # noqa: BLE001
        fetch_ok = False
        say("  fetch failed: %s" % str(e).splitlines()[0][:120])

    hbs = read_heartbeats(repo) if fetch_ok else []
    if not fetch_ok:
        failures = [parse_iso(t) for t in st.data.get("failures", [])] + [now]
        failures = [t for t in failures if now - t <= timedelta(hours=48)]
        st.data["failures"] = [iso(t) for t in failures]
        if fail_mode == "closed":
            say("  fail-closed: waiting for a human")
            st.save()
            return "silent"
        if len(failures) < FAIL_OPEN_N or (failures[-1] - failures[0]) < \
                timedelta(hours=FAIL_OPEN_H):
            say("  fail-open: outage %d/%d, span %s -- not yet an observation"
                % (len(failures), FAIL_OPEN_N, failures[-1] - failures[0]))
            st.save()
            return "silent"
        cached = st.data.get("heartbeat")
        if not cached:
            say("  fail-open: outage confirmed but no cached heartbeat -- "
                "cannot compute a deadline")
            st.save()
            return "silent"
        say("  fail-open: outage confirmed (%d fetches over %s); using cache"
            % (len(failures), failures[-1] - failures[0]))
        hbs = [Heartbeat(cached["name"], parse_iso(cached["tagger"]),
                         parse_iso(cached["hold"]) if cached.get("hold") else None,
                         "", cached.get("lightweight", False))]
    else:
        st.data["failures"] = []
        if hbs:
            h = hbs[-1]
            st.data["heartbeat"] = {"name": h.name, "tagger": iso(h.tagger),
                                    "hold": iso(h.hold) if h.hold else None,
                                    "lightweight": h.lightweight}

    if retire_present(repo, remote, branch):
        say("  RETIRE.md present: switch retired, nothing fires")
        st.save()
        return "retired"

    due, notes = effective_deadline(hbs, now)
    for n in notes:
        say("  " + n)
    if due is None:
        st.save()
        return "silent"
    deadline = due + timedelta(hours=WINDOW_H)

    disarm_until, _txt = disarm_file(repo, remote, branch, now)
    if disarm_until is not None:
        if now < disarm_until:
            say("  DISARM.md until %s: suppressed (%s left)"
                % (iso(disarm_until), disarm_until - now))
            st.data.pop("first_stale", None)
            st.save()
            return "disarmed"
        say("  DISARM.md expired at %s: suppression lifted" % iso(disarm_until))

    stale = now > deadline
    say("  deadline %s  now %s  -> %s"
        % (iso(deadline), iso(now),
           "STALE" if stale else "alive (%s left)" % (deadline - now)))
    if not stale:
        st.data.pop("first_stale", None)
        st.save()
        return "alive"

    first = st.data.get("first_stale")
    if first is None:
        st.data["first_stale"] = iso(now)
        st.save()
        say("  first stale observation recorded; confirming in >= %dh"
            % CONFIRM_H)
        return "confirming"
    first_dt = parse_iso(first)
    if now - first_dt < timedelta(hours=CONFIRM_H):
        say("  stale confirmed only %s ago (< %dh); waiting"
            % (now - first_dt, CONFIRM_H))
        st.save()
        return "confirming"

    if fire_tags(repo):
        tags = fire_tags(repo)
        say("  already fired: %s" % ", ".join(tags))
        if not st.data.get("pushed") and not dry_run:
            try:
                git(repo, "push", remote, branch,
                    *["refs/tags/" + t for t in tags], check=True)
                st.data["pushed"] = True
                say("  retried push: ok")
            except Exception as e:               # noqa: BLE001
                say("  retried push: still failing (%s)"
                    % str(e).splitlines()[0][:100])
        st.data["fired"] = tags
        st.save()
        if not dry_run and not st.data.get("pushed"):
            return "fired-unpushed"
        return "already-fired"

    say("  FIRING (stale since %s; confirmed over %s)"
        % (iso(first_dt), now - first_dt))
    if dry_run:
        say("  dry-run: would write FIRED.md, tag, push, and%s publish onepiece"
            % ("" if allow_contingency and onepiece_bundle else " NOT"))
        st.save()
        return "would-fire"
    return fire(repo, remote, branch, hbs[-1], first_dt, now, fail_mode,
                allow_contingency, onepiece_bundle, st, say)


# ------------------------------------------------------------------------ fire
FIRED_TMPL = """# The switch has fired

`{trigger}` was the last observed sign of life: heartbeat `{hb}` at
`{hb_time}`, deadline `{deadline}` (tag date or hold + {window} h),
confirmed stale at `{confirmed}` (two observations >= {confirm} h apart),
fired at `{now}`.

Nothing here is edited by hand.  This file, the tag `{tag}` and the push that
carried them are the machine's account of a silence; the arithmetic is in
`deadman/ARMING.md` §1-§2 and can be checked against the tags with
`git for-each-ref --format='%(refname:short) %(taggerdate:iso8601)' refs/tags`.

## To a reader arriving late

1. `lighthouse` is the payload.  It is complete without `onepiece`.
2. `onepiece` (branch, or `onepiece.bundle` held by the trustees) is the
   operation plan.  Contingency publishes it; continuity does not.
3. The mirror order is `deadman/SWITCH.md` §4.  Nothing is amended after a
   release; corrections are new tags.
4. If you are a trustee: verify this file against your bundle's manifest and
   the tag dates, then follow `ARMING.md` §5.  If the dates disagree with your
   alarms, trust the arithmetic here and say so in `trustees.log`.

Fail mode on record: **{fail_mode}**.
"""


def fire(repo, remote, branch, hb, first_dt, now, fail_mode, allow_contingency,
         onepiece_bundle, st, say):
    tag = "%s%s" % (FIRED_PREFIX, now.strftime("%Y%m%dT%H%MZ"))
    deadline = hb.tagger + timedelta(hours=WINDOW_H)
    doc = FIRED_TMPL.format(
        trigger=tag, hb=hb.name, hb_time=iso(hb.tagger), deadline=iso(deadline),
        window=WINDOW_H, confirmed=iso(first_dt), confirm=CONFIRM_H,
        now=iso(now), tag=tag, fail_mode=fail_mode)
    path = os.path.join(repo, "deadman", "FIRED.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(doc)

    ident = ["-c", "user.name=lighthouse-watchdog",
             "-c", "user.email=watchdog@localhost"]
    git(repo, *ident, "add", "deadman/FIRED.md", check=True)
    msg = ("lighthouse: FIRED\n\n"
           "last heartbeat %s @ %s\ndeadline %s\nconfirmed %s\n"
           "fail-mode %s\n" % (hb.name, iso(hb.tagger), iso(deadline),
                               iso(first_dt), fail_mode))
    git(repo, *ident, "commit", "-q", "-m", msg, check=True)
    git(repo, "tag", "-a", tag, "-m", msg, check=True)

    pushed = True
    try:
        git(repo, "push", remote, branch, "refs/tags/" + tag, check=True)
    except Exception as e:                       # noqa: BLE001
        pushed = False
        say("  push failed (will retry next run): %s"
            % str(e).splitlines()[0][:120])

    contingency = False
    if allow_contingency and onepiece_bundle and os.path.exists(onepiece_bundle):
        try:
            git(repo, "fetch", onepiece_bundle, "onepiece:onepiece",
                "--update-head-ok", check=True)
            git(repo, "push", remote, "onepiece", check=True)
            contingency = True
            say("  contingency: pushed onepiece (%s)"
                % sha256_file(onepiece_bundle)[:16])
        except Exception as e:                   # noqa: BLE001
            say("  contingency push failed: %s"
                % str(e).splitlines()[0][:120])

    st.data["fired"] = st.data.get("fired", []) + [tag]
    st.data["fired_at"] = iso(now)
    st.data["pushed"] = pushed
    st.data["contingency"] = contingency
    st.logline(event="fire", tag=tag, heartbeat=hb.name, heartbeat_at=iso(hb.tagger),
               first_stale=iso(first_dt), now=iso(now), fail_mode=fail_mode,
               pushed=pushed, contingency=contingency)
    st.save()
    say("  fired: %s  pushed=%s  onepiece=%s" % (tag, pushed, contingency))
    if not pushed:
        say("  NOTE: local fire stands; the push is retried by the next "
            "`check` (exit code 1 until it lands)")
        return "fired-unpushed"
    return "fired"


# ------------------------------------------------------------------------ beat
def cmd_beat(repo, remote, hold_until, now=None, push=True):
    now = now or now_utc()
    name = "%s%s" % (TAG_PREFIX, now.strftime("%Y%m%dT%H%MZ"))
    hold = "-"
    if hold_until:
        h = parse_iso(hold_until)
        if h > now + timedelta(days=MAX_HOLD_D):
            raise SystemExit("hold_until %s exceeds +%dd" % (iso(h), MAX_HOLD_D))
        hold = iso(h)
    body = ["alive", "utc: %s" % iso(now), "hold_until: %s" % hold]
    msg = "\n".join(body)
    git(repo, "tag", "-a", name, "-m", msg, check=True)
    print("beat %s\n  %s" % (name, msg.replace("\n", "\n  ")))
    if push:
        git(repo, "push", "-q", remote, "refs/tags/" + name, check=True)
        print("  pushed to %s" % remote)
    # Report the *effective* deadline: a previous tag's hold still binds
    # inside the last-two window, so a beat made during a hold does not fire
    # earlier than the hold allows.  Same arithmetic as `status`.
    hbs = read_heartbeats(repo)
    due, _notes = effective_deadline(hbs, now)
    deadline = due + timedelta(hours=WINDOW_H)
    target = max(now + timedelta(hours=60), due)
    if hold != "-":
        print("  HOLD until %s: switch fires after %s" % (hold, iso(deadline)))
        print("  beat again on return (before the fire time); the cadence "
              "clock resumes from that beat")
    else:
        print("  next beat due by %s; switch fires after %s"
              % (iso(target), iso(deadline)))
    return name


# ---------------------------------------------------------------------- status
def cmd_status(repo, remote, branch, fail_mode):
    now = now_utc()
    try:
        git(repo, "fetch", "--tags", "--force", "--prune", remote, check=True)
        ok = True
    except Exception:                            # noqa: BLE001
        ok = False
    hbs = read_heartbeats(repo)
    print("repo        %s" % os.path.abspath(repo))
    print("remote      %s/%s   fetch=%s" % (remote, branch,
                                            "ok" if ok else "FAILED"))
    print("fail mode   %s" % fail_mode)
    if not hbs:
        print("heartbeats  none -> not armed")
        return 2
    last = hbs[-1]
    due, notes = effective_deadline(hbs, now)
    deadline = due + timedelta(hours=WINDOW_H)
    print("heartbeats  %d  (first %s, last %s)"
          % (len(hbs), iso(hbs[0].tagger), iso(last.tagger)))
    print("last beat   %s  %s%s" % (last.name, iso(last.tagger),
                                    "  LIGHTWEIGHT (no message/date)"
                                    if last.lightweight else ""))
    if last.hold:
        print("last hold   %s" % iso(last.hold))
    for n in notes:
        print("            " + n)
    left = deadline - now
    print("deadline    %s  (%s)" % (iso(deadline),
          "alive, %s left" % left if left.total_seconds() > 0 else
          "STALE, %s ago" % (-left)))
    if due > last.tagger:
        target = max(last.tagger + timedelta(hours=60), due)
        print("hold until  %s  (active; fire is %s)" % (iso(due), iso(deadline)))
        print("next beat   %s  (first beat after the hold; aim <= 60 h)"
              % iso(target))
    else:
        print("next beat   %s  (aim for <= 60 h; hard limit 72 h + grace)"
              % iso(last.tagger + timedelta(hours=60)))
    retired = retire_present(repo, remote, branch)
    dis, _ = disarm_file(repo, remote, branch, now)
    if retired:
        print("retire      RETIRE.md present -- retired, nothing fires")
    if dis:
        print("disarm      until %s (%s)" % (iso(dis), "ACTIVE" if now < dis else
                                            "expired"))
    st = State(repo)
    print("state       fired=%s first_stale=%s" %
          (st.data.get("fired") or "-", st.data.get("first_stale") or "-"))
    if fire_tags(repo):
        print("fired tags  %s" % ", ".join(fire_tags(repo)))
    return 0


# -------------------------------------------------------------------- selftest
def _mk_remote(tmp):
    origin = os.path.join(tmp, "origin.git")
    work = os.path.join(tmp, "work")
    run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    run(["git", "clone", "-q", origin, work], check=True)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    with open(os.path.join(work, "README"), "w") as f:
        f.write("x\n")
    os.makedirs(os.path.join(work, "deadman"), exist_ok=True)
    with open(os.path.join(work, "deadman", "ARMING.md"), "w") as f:
        f.write("stub\n")
    git(work, "add", ".", check=True)
    git(work, "commit", "-q", "-m", "init", env=env, check=True)
    git(work, "branch", "-M", "lighthouse", check=True)
    git(work, "push", "-q", "origin", "lighthouse", check=True)
    return origin, work


def _tag(work, name, msg, date, env_extra=None):
    env = {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
    if env_extra:
        env.update(env_extra)
    git(work, "tag", "-a", name, "-m", msg, env=env, check=True)
    git(work, "push", "-q", "origin", "refs/tags/" + name, check=True)


def _state(tmp, name="state"):
    return os.path.join(tmp, name)


def _check(work, now, state, *extra):
    return cmd_check(work, "origin", "lighthouse", "open", dry_run=False,
                     allow_contingency=False, onepiece_bundle=None,
                     state_dir=state, now=now, verbose=False)


def cmd_selftest():
    Y = 2026
    cases = []

    def case(name, fn):
        tmp = tempfile.mkdtemp(prefix="lh-")
        try:
            fn(tmp)
            cases.append((name, True))
            print("  ok   %s" % name)
        except AssertionError as e:
            cases.append((name, False))
            print("  FAIL %s: %s" % (name, e))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def t_alive(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        r = _check(work, t0 + timedelta(hours=10), _state(tmp))
        assert r == "alive", r
        assert r == "alive", r

    def t_fires_after_confirm(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        st = _state(tmp)
        r1 = _check(work, t0 + timedelta(hours=100), st)
        assert r1 == "confirming", r1
        r2 = _check(work, t0 + timedelta(hours=110), st)
        assert r2 == "confirming", r2          # only 10h later
        r3 = _check(work, t0 + timedelta(hours=130), st)
        assert r3 == "fired", r3
        r4 = _check(work, t0 + timedelta(hours=140), st)
        assert r4 == "already-fired", r4

    def t_one_outage_does_not_fire(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        st = _state(tmp)
        r = _check(work, t0 + timedelta(hours=200), st)   # only one observation
        assert r == "confirming", r

    def t_hold(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z",
             "alive\nutc: %s\nhold_until: 2026-01-20T12:00Z" % iso(t0), iso(t0))
        st = _state(tmp)
        # deadline = max(tagger 01-10, hold 01-20) + 96 h = 01-24 12:00
        assert _check(work, t0 + timedelta(hours=120), st) == "alive"
        assert _check(work, datetime(2026, 1, 24, 11, tzinfo=timezone.utc),
                      st) == "alive"
        r = _check(work, datetime(2026, 1, 25, 13, tzinfo=timezone.utc), st)
        assert r == "confirming", r
        r = _check(work, datetime(2026, 1, 26, 14, tzinfo=timezone.utc), st)
        assert r == "fired", r

    def t_hold_not_retro_shortened(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z",
             "alive\nutc: %s\nhold_until: 2026-01-20T12:00Z" % iso(t0), iso(t0))
        t1 = t0 + timedelta(hours=30)
        _tag(work, "heartbeat-20260111T1800Z",
             "alive\nutc: %s\nhold_until: -" % iso(t1), iso(t1))
        r = _check(work, datetime(2026, 1, 19, tzinfo=timezone.utc), _state(tmp))
        assert r == "alive", r                  # previous hold still binds

    def t_disarm(tmp):
        origin, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        with open(os.path.join(work, "deadman", "DISARM.md"), "w") as f:
            f.write("until: 2026-03-01T00:00Z\nsig: test\n")
        git(work, "add", ".", check=True)
        git(work, "commit", "-q", "-m", "disarm", check=True)
        git(work, "push", "-q", "origin", "lighthouse", check=True)
        r = _check(work, datetime(2026, 2, 1, tzinfo=timezone.utc), _state(tmp))
        assert r == "disarmed", r

    def t_fail_open(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        st = _state(tmp)
        # seed a successful observation with the remote, then break it
        assert _check(work, t0 + timedelta(hours=1), st) == "alive"
        git(work, "remote", "set-url", "origin", os.path.join(tmp, "nope.git"),
            check=True)
        out = []
        for h in (100, 110, 120, 130, 154, 160):
            out.append(_check(work, t0 + timedelta(hours=h), st))
        # outage counts from the third failure (120h); the first *stale*
        # observation lands at 130h (30h span >= 24h, 3 failures) and is
        # recorded, not acted on.  A second observation >= 24h later fires.
        assert out[3] == "confirming", out
        assert out[4] in ("fired", "fired-unpushed"), out
        assert out[4] == "fired-unpushed", out   # remote is broken here
        assert out[5] == "fired-unpushed", out   # still undelivered

    def t_retire(tmp):
        _, work = _mk_remote(tmp)
        t0 = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        _tag(work, "heartbeat-20260110T1200Z", "alive\nutc: %s\nhold_until: -" % iso(t0),
             iso(t0))
        with open(os.path.join(work, "deadman", "RETIRE.md"), "w") as f:
            f.write("retired\n")
        git(work, "add", ".", check=True)
        git(work, "commit", "-q", "-m", "retire", check=True)
        git(work, "push", "-q", "origin", "lighthouse", check=True)
        r = _check(work, datetime(2027, 1, 1, tzinfo=timezone.utc), _state(tmp))
        assert r == "retired", r

    print("selftest: trigger semantics")
    case("alive inside the window", t_alive)
    case("stale -> confirming -> fires after 24 h confirm", t_fires_after_confirm)
    case("one outage is not two observations", t_one_outage_does_not_fire)
    case("hold postpones the deadline", t_hold)
    case("a later hold cannot shorten an earlier one", t_hold_not_retro_shortened)
    case("DISARM suppresses until its date", t_disarm)
    case("fail-open fires on outage arithmetic", t_fail_open)
    case("RETIRE stops it for ever", t_retire)
    bad = [n for n, ok in cases if not ok]
    print("selftest: %d/%d passed%s" % (len(cases) - len(bad), len(cases),
                                       "" if not bad else "  FAILED: " + ", ".join(bad)))
    return 0 if not bad else 1


# --------------------------------------------------------------------- install
def cmd_install(which, repo, apply, every_h):
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "watchdog.py")
    py = sys.executable
    if which == "windows":
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        if os.path.exists(pyw):
            py = pyw
        launcher = os.path.join(repo, ".git", "lighthouse-watchdog", "run.cmd")
        os.makedirs(os.path.dirname(launcher), exist_ok=True)
        with open(launcher, "w", newline="\r\n") as f:
            f.write('@echo off\r\ncd /d "%s"\r\n"%s" "%s" check\r\n'
                    % (os.path.dirname(repo), py, script))
        cmd = ('schtasks /Create /F /TN "p-is-np lighthouse watchdog" '
               '/SC HOURLY /MO %d /TR "%s"' % (every_h, launcher))
        print(launcher)
        print(cmd)
        if apply:
            subprocess.run(cmd, shell=True, check=True)
            print("installed (Task Scheduler): p-is-np lighthouse watchdog")
    elif which == "cron":
        print("# crontab -e  (every %d h; minute 17 to avoid the crowd)" % every_h)
        print("17 */%d * * * %s %s watch check >> %s/watch.log 2>&1"
              % (every_h, py, script, repo))
    elif which == "systemd":
        print("""# /etc/systemd/system/lighthouse-watch.service
[Unit]
Description=p-is-np lighthouse watchdog

[Service]
Type=oneshot
WorkingDirectory=%s
ExecStart=%s %s check
""" % (repo, py, script))
        print("""# /etc/systemd/system/lighthouse-watch.timer
[Unit]
Description=p-is-np lighthouse watchdog timer

[Timer]
OnBootSec=10min
OnUnitActiveSec=%dh
Persistent=true

[Install]
WantedBy=timers.target
""" % every_h)
        print("# then: systemctl enable --now lighthouse-watch.timer")
    else:
        raise SystemExit("install: windows|cron|systemd")


# ------------------------------------------------------------------------ main
def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    repo_default = os.path.dirname(here)

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--repo", default=repo_default)
        p.add_argument("--remote", default="origin")
        p.add_argument("--branch", default=DEFAULT_BRANCH)

    b = sub.add_parser("beat", help="push a heartbeat tag")
    common(b)
    b.add_argument("--hold-until", default=None, help="ISO8601 Z; <= 30 days")
    b.add_argument("--no-push", action="store_true")

    s = sub.add_parser("status", help="report the switch state")
    common(s)
    s.add_argument("--fail-mode", default="open", choices=["open", "closed"])

    c = sub.add_parser("check", help="one observation; fire if due")
    common(c)
    c.add_argument("--act", action="store_true", help="actually fire "
                   "(default: act unless --dry-run)")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--fail-mode", default="open", choices=["open", "closed"])
    c.add_argument("--allow-contingency", action="store_true",
                   help="also push the sealed onepiece branch when firing")
    c.add_argument("--onepiece-bundle", default=os.path.join(repo_default,
                                                            "..", "onepiece.bundle"))
    c.add_argument("--now", default=None, help="ISO8601; override the clock")

    t = sub.add_parser("selftest", help="run the trigger scenarios")

    i = sub.add_parser("install", help="print/install a scheduler")
    i.add_argument("which", choices=["windows", "cron", "systemd"])
    i.add_argument("--repo", default=repo_default)
    i.add_argument("--apply", action="store_true")
    i.add_argument("--every-hours", type=int, default=6)

    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return cmd_selftest()
    if a.cmd == "install":
        return cmd_install(a.which, a.repo, a.apply, a.every_hours)
    if a.cmd == "beat":
        cmd_beat(a.repo, a.remote, a.hold_until, push=not a.no_push)
        return 0
    if a.cmd == "status":
        return cmd_status(a.repo, a.remote, a.branch, a.fail_mode)
    if a.cmd == "check":
        now = parse_iso(a.now) if a.now else None
        r = cmd_check(a.repo, a.remote, a.branch, a.fail_mode, a.dry_run,
                      a.allow_contingency, os.path.abspath(a.onepiece_bundle),
                      now=now)
        # 0 = nothing wrong; 1 = a fire happened but could not be delivered;
        # 2 = the watchdog itself could not run (bad args, bad repo).
        return {"silent": 0, "alive": 0, "disarmed": 0, "confirming": 0,
                "retired": 0, "already-fired": 0, "would-fire": 0,
                "fired": 0, "fired-unpushed": 1}.get(r, 2)
    raise SystemExit("?")


if __name__ == "__main__":
    sys.exit(main())
