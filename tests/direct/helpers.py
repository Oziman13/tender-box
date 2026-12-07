"""Shared helpers for the Tender Box direct-mode tests."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gltest.direct import create_address

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from commitment import commitment_of  # noqa: E402

CONTRACT = str(ROOT / "contracts" / "tender_box.py")
T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
DAY = 86400
COMMIT, REVEAL, ACCEPT = DAY, DAY, 2 * DAY

TITLE = "Community radio website rebuild"
BRIEF = ("We run a small community radio station and need our website rebuilt: a schedule page, a live player and an "
         "archive of past shows. The work must be finished within eight weeks and handed over with documentation.")
CRITERIA = [
    {"name": "DELIVERY_PLAN", "weight": 3, "mandatory": True,
     "description": "A dated plan that delivers the schedule page, live player and archive within eight weeks."},
    {"name": "TEAM", "weight": 2, "mandatory": False,
     "description": "Named people with relevant experience in audio streaming or radio websites."},
    {"name": "HANDOVER", "weight": 1, "mandatory": False,
     "description": "Documentation and training so volunteers can run the site after delivery."},
]
CRITERIA_JSON = json.dumps(CRITERIA)
NAMES = [c["name"] for c in CRITERIA]

PROPOSALS = {
    "alice": ("Studio Alpha proposal. Week 1-2 schedule page, week 3-5 live player on Icecast, week 6-8 archive of past "
              "shows, all delivered by week 8. Our team: Deniz (8 years building radio streaming sites) and Mert. "
              "We hand over a written manual and two training sessions for volunteers."),
    "bob": ("Bravo Works proposal. We will build the schedule page, the live player and the archive over about two "
            "months. Our team has web experience. Documentation is included at the end."),
    "carol": ("Cedar Labs proposal. Weeks 1-3 schedule page, weeks 4-6 live player, weeks 7-8 archive, finished by week "
              "8. Lead engineer Ayla ran the streaming stack of a city radio for 5 years. A handover video is included."),
}
MARKERS = {"alice": "Studio Alpha", "bob": "Bravo Works", "carol": "Cedar Labs"}
SALT = "s3cretSaltValue0123456789"


def grade(g, quote=""):
    return {"grade": g, "quote": quote}


GOOD = {
    "alice": {"DELIVERY_PLAN": grade("FULL", "week 6-8 archive of past shows, all delivered by week 8"),
              "TEAM": grade("FULL", "Deniz (8 years building radio streaming sites)"),
              "HANDOVER": grade("FULL", "a written manual and two training sessions for volunteers")},
    "bob": {"DELIVERY_PLAN": grade("PARTIAL", "the live player and the archive over about two months"),
            "TEAM": grade("PARTIAL", "Our team has web experience"),
            "HANDOVER": grade("PARTIAL", "Documentation is included at the end")},
    "carol": {"DELIVERY_PLAN": grade("FULL", "weeks 7-8 archive, finished by week 8"),
              "TEAM": grade("FULL", "Lead engineer Ayla ran the streaming stack of a city radio"),
              "HANDOVER": grade("PARTIAL", "A handover video is included")},
}


def stamp(seconds=0):
    return (T0 + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def set_time(vm, seconds=0):
    vm.warp(stamp(seconds))
    module = sys.modules.get("genlayer.message")
    if module is not None:
        module.raw["datetime"] = stamp(seconds)


def epoch(seconds=0):
    return int((T0 + timedelta(seconds=seconds)).timestamp())


def low(address):
    return "0x" + bytes(address).hex() if isinstance(address, (bytes, bytearray)) else str(address).lower()


def who(name):
    return create_address(name)


def deploy(vm, deploy_fn, owner):
    vm.sender = owner
    set_time(vm, 0)
    c = deploy_fn(CONTRACT)
    set_time(vm, 0)
    return c


def open_tender(c, title=TITLE, brief=BRIEF, criteria=CRITERIA_JSON, price_weight=30, budget=500000, commit=COMMIT,
                reveal=REVEAL, accept=ACCEPT):
    return json.loads(c.open_tender(title, brief, criteria, price_weight, budget, commit, reveal, accept))["id"]


def seal(c, vm, tid, name, price, proposal=None, salt=SALT):
    """Commit a bid as `name`."""
    vm.sender = who(name)
    proposal = PROPOSALS[name] if proposal is None else proposal
    return json.loads(c.commit(tid, commitment_of(tid, low(who(name)), price, salt, proposal)))


def unseal(c, vm, tid, name, price, proposal=None, salt=SALT):
    vm.sender = who(name)
    proposal = PROPOSALS[name] if proposal is None else proposal
    return json.loads(c.reveal(tid, price, proposal, salt))


def models(vm, answers):
    """One mocked answer per bidder, matched on the marker in that bidder's proposal."""
    vm.clear_mocks()
    for name, reply in answers.items():
        vm.mock_llm(re.escape(MARKERS[name]), reply if isinstance(reply, str) else json.dumps(reply))


def tender_of(c, tid):
    raw = c.get_tender_json(tid)
    return None if raw == "NONE" else json.loads(raw)


def ready(vm, deploy_fn, owner, prices=None, **kw):
    """A tender with the given bids committed and revealed, at the end of the reveal window. Sender ends as the owner."""
    prices = {"alice": 300000, "bob": 200000, "carol": 250000} if prices is None else prices
    c = deploy(vm, deploy_fn, owner)
    tid = open_tender(c, **kw)
    for name, price in prices.items():
        seal(c, vm, tid, name, price)
    set_time(vm, COMMIT)
    for name, price in prices.items():
        unseal(c, vm, tid, name, price)
    set_time(vm, COMMIT + REVEAL)
    vm.sender = owner
    return c, tid


def evaluate(c, vm, tid, answers=None):
    models(vm, GOOD if answers is None else answers)
    out = c.evaluate(tid)
    return out if out == "UNREADABLE" else json.loads(out)


def lead(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def leader_of(answers):
    """The leader result the contract would build from these (clean) answers."""
    return lead({"state": "OK", "bids": {low(who(n)): a for n, a in answers.items()}})
