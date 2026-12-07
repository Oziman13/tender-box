"""Tender Box on a local 5-validator network (glsim): signed transactions, leader and validators, FINALIZED receipts.

Run from the repository root:  python3 -m pytest tests/glsim
The model is mocked (every validator gets the same answers); disagreement between validators is covered in tests/direct.
"""
import json
import os
import sys

import pytest
from net import Net, value_json

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tests", "direct"))
from helpers import CRITERIA_JSON, BRIEF, GOOD, PROPOSALS, SALT, TITLE  # noqa: E402
from commitment import commitment_of  # noqa: E402

CONTRACT = os.path.join(ROOT, "contracts", "tender_box.py")
KEYS = {"alice": "0x" + "a1" * 32, "bob": "0x" + "b2" * 32, "carol": "0x" + "c3" * 32}
PRICES = {"alice": 300000, "bob": 200000, "carol": 250000}
DAY = 86400


def at(sim, seconds, margin=5):
    """Move the simulated clock. glsim keeps a whole-second offset from the real clock and can land up to a second early,
    so a step that must land past a window edge adds five seconds; opening a tender uses no margin."""
    from datetime import datetime, timedelta, timezone
    sim.set_time((datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=seconds + margin))
                 .strftime("%Y-%m-%dT%H:%M:%SZ"))


def agreed(out):
    votes = list(out["votes"].values())
    return out["status"] == "FINALIZED" and len(votes) == 5 and all(v == "agree" for v in votes)


@pytest.fixture(scope="module")
def world(sim):
    at(sim, 0, margin=0)
    owner = Net(sim.url, "localnet")
    bidders = {n: owner.as_account(k) for n, k in KEYS.items()}
    out = owner.deploy(CONTRACT)
    assert out["status"] == "FINALIZED" and out["execution"] == "SUCCESS"
    return {"sim": sim, "owner": owner, "bidders": bidders, "address": out["address"]}


def test_a_whole_tender_runs_through_five_validators(world):
    sim, owner, bidders, address = world["sim"], world["owner"], world["bidders"], world["address"]
    out = owner.write(address, "open_tender", [TITLE, BRIEF, CRITERIA_JSON, 30, 500000, DAY, DAY, 2 * DAY])
    assert agreed(out) and value_json(out)["id"] == 0
    for name, net in bidders.items():
        h = commitment_of(0, net.address.lower(), PRICES[name], SALT, PROPOSALS[name])
        assert agreed(net.write(address, "commit", [0, h]))
    raw = json.dumps(owner.read(address, "get_tender_json", [0]))
    assert "Studio Alpha" not in raw and "300000" not in raw              # sealed
    at(sim, DAY)
    for name, net in bidders.items():
        out = net.write(address, "reveal", [0, PRICES[name], PROPOSALS[name], SALT])
        assert agreed(out) and value_json(out) == {"eligible": True}
    at(sim, 2 * DAY)
    sim.rpc("sim_installMocks", web_mocks={}, llm_mocks={
        "Studio Alpha": json.dumps(GOOD["alice"]), "Bravo Works": json.dumps(GOOD["bob"]),
        "Cedar Labs": json.dumps(GOOD["carol"])})
    out = owner.write(address, "evaluate", [0])
    a, b, c = (bidders[n].address.lower() for n in ("alice", "bob", "carol"))
    assert agreed(out) and value_json(out) == {"status": "AWARDED", "winner": a, "reserves": [c, b], "disqualified": []}
    out = bidders["alice"].write(address, "decline", [0])
    assert agreed(out) and value_json(out)["winner"] == c
    out = bidders["carol"].write(address, "accept", [0])
    assert agreed(out) and value_json(out)["status"] == "ACCEPTED"
    assert owner.read(address, "get_tender_json", [0])["award"]["history"][0]["why"] == "DECLINED"


def test_a_wrong_reveal_is_refused_by_the_network(world):
    sim, owner, bidders, address = world["sim"], world["owner"], world["bidders"], world["address"]
    at(sim, 3 * DAY, margin=0)
    out = owner.write(address, "open_tender", [TITLE, BRIEF, CRITERIA_JSON, 30, 500000, DAY, DAY, 2 * DAY])
    tid = value_json(out)["id"]
    net = bidders["bob"]
    net.write(address, "commit", [tid, commitment_of(tid, net.address.lower(), 1000, SALT, PROPOSALS["bob"])])
    at(sim, 4 * DAY)
    out = net.write(address, "reveal", [tid, 999, PROPOSALS["bob"], SALT])
    assert out["execution"] == "ERROR" and "commitment mismatch" in str(out["value"])
    assert owner.read(address, "get_tender_json", [tid])["bids"][0]["revealed"] is False


def test_an_unusable_answer_leaves_the_tender_open(world):
    sim, owner, bidders, address = world["sim"], world["owner"], world["bidders"], world["address"]
    at(sim, 6 * DAY, margin=0)
    tid = value_json(owner.write(address, "open_tender", [TITLE, BRIEF, CRITERIA_JSON, 30, 500000, DAY, DAY, DAY]))["id"]
    net = bidders["alice"]
    net.write(address, "commit", [tid, commitment_of(tid, net.address.lower(), 1, SALT, PROPOSALS["alice"])])
    at(sim, 7 * DAY)
    net.write(address, "reveal", [tid, 1, PROPOSALS["alice"], SALT])
    at(sim, 8 * DAY)
    sim.rpc("sim_installMocks", web_mocks={}, llm_mocks={"Studio Alpha": "not json at all"})
    out = owner.write(address, "evaluate", [tid])
    assert agreed(out) and out["value"] == "UNREADABLE"
    assert owner.read(address, "get_tender_json", [tid])["status"] == "OPEN"
