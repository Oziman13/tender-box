"""Mutation check: change the contract on a disposable copy, one small edit at a time, and see whether the tests notice.

Run from the repository root:  python3 scripts/mutation_check.py [workers]
It first proves that the unmodified contract passes, then runs the tests against every mutant (stopping at the first
failing test). A mutant that survives is either a missing test or an equivalent change; survivors are listed.
Each entry is (label, text to find, replacement, which occurrence of the text to change: 1 = first).
"""
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "contracts/tender_box.py"

MUTANTS = [
    # bounds
    ("title min 4", "TITLE_MIN, TITLE_MAX = 3, 80", "TITLE_MIN, TITLE_MAX = 4, 80", 1),
    ("title max 81", "TITLE_MIN, TITLE_MAX = 3, 80", "TITLE_MIN, TITLE_MAX = 3, 81", 1),
    ("brief min 39", "BRIEF_MIN, BRIEF_MAX = 40, 3000", "BRIEF_MIN, BRIEF_MAX = 39, 3000", 1),
    ("brief max 3001", "BRIEF_MIN, BRIEF_MAX = 40, 3000", "BRIEF_MIN, BRIEF_MAX = 40, 3001", 1),
    ("proposal min 39", "PROPOSAL_MIN, PROPOSAL_MAX = 40, 3000", "PROPOSAL_MIN, PROPOSAL_MAX = 39, 3000", 1),
    ("proposal max 3001", "PROPOSAL_MIN, PROPOSAL_MAX = 40, 3000", "PROPOSAL_MIN, PROPOSAL_MAX = 40, 3001", 1),
    ("description min 9", "DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 300", "DESCRIPTION_MIN, DESCRIPTION_MAX = 9, 300", 1),
    ("description max 301", "DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 300", "DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 301", 1),
    ("name min 1", "NAME_MIN, NAME_MAX = 2, 24", "NAME_MIN, NAME_MAX = 1, 24", 1),
    ("name max 25", "NAME_MIN, NAME_MAX = 2, 24", "NAME_MIN, NAME_MAX = 2, 25", 1),
    ("salt min 5", "SALT_MIN, SALT_MAX = 16, 64", "SALT_MIN, SALT_MAX = 5, 64", 1),
    ("salt max 65", "SALT_MIN, SALT_MAX = 16, 64", "SALT_MIN, SALT_MAX = 16, 65", 1),
    ("6 criteria", "MAX_CRITERIA = 5", "MAX_CRITERIA = 6", 1),
    ("4 criteria", "MAX_CRITERIA = 5", "MAX_CRITERIA = 4", 1),
    ("weight min 0", "WEIGHT_MIN, WEIGHT_MAX = 1, 5", "WEIGHT_MIN, WEIGHT_MAX = 0, 5", 1),
    ("weight max 6", "WEIGHT_MIN, WEIGHT_MAX = 1, 5", "WEIGHT_MIN, WEIGHT_MAX = 1, 6", 1),
    ("price weight 81", "PRICE_WEIGHT_MAX = 80", "PRICE_WEIGHT_MAX = 81", 1),
    ("price weight 79", "PRICE_WEIGHT_MAX = 80", "PRICE_WEIGHT_MAX = 79", 1),
    ("cap bigger", "CAP_MAX = 10 ** 12 ", "CAP_MAX = 10 ** 12 + 1 ", 1),
    ("commit min 599", "COMMIT_MIN, COMMIT_MAX = 600, 2592000", "COMMIT_MIN, COMMIT_MAX = 599, 2592000", 1),
    ("commit max more", "COMMIT_MIN, COMMIT_MAX = 600, 2592000", "COMMIT_MIN, COMMIT_MAX = 600, 2592001", 1),
    ("reveal min 599", "REVEAL_MIN, REVEAL_MAX = 600, 1209600", "REVEAL_MIN, REVEAL_MAX = 599, 1209600", 1),
    ("reveal max more", "REVEAL_MIN, REVEAL_MAX = 600, 1209600", "REVEAL_MIN, REVEAL_MAX = 600, 1209601", 1),
    ("accept min 599", "ACCEPT_MIN, ACCEPT_MAX = 600, 1209600", "ACCEPT_MIN, ACCEPT_MAX = 599, 1209600", 1),
    ("accept max more", "ACCEPT_MIN, ACCEPT_MAX = 600, 1209600", "ACCEPT_MIN, ACCEPT_MAX = 600, 1209601", 1),
    ("101 tenders", "MAX_TENDERS = 100", "MAX_TENDERS = 101", 1),
    ("9 bids", "MAX_BIDS = 8", "MAX_BIDS = 9", 1),
    ("one reserve", "RESERVES = 2", "RESERVES = 1", 1),
    ("three reserves", "RESERVES = 2", "RESERVES = 3", 1),
    ("quote min 11", "QUOTE_MIN, QUOTE_MAX = 12, 300", "QUOTE_MIN, QUOTE_MAX = 11, 300", 1),
    ("quote max 301", "QUOTE_MIN, QUOTE_MAX = 12, 300", "QUOTE_MIN, QUOTE_MAX = 12, 301", 1),
    ("model size 6001", "MAX_MODEL = 6000", "MAX_MODEL = 6001", 1),
    ("one model try", "MODEL_TRIES = 2", "MODEL_TRIES = 1", 1),
    ("three model tries", "MODEL_TRIES = 2", "MODEL_TRIES = 3", 1),
    ("no grade slack", "GRADE_SLACK = 1 ", "GRADE_SLACK = 0 ", 1),
    ("two steps of slack", "GRADE_SLACK = 1 ", "GRADE_SLACK = 2 ", 1),
    ("result limit larger", "MAX_RESULT = 40000", "MAX_RESULT = 400000", 1),
    ("page limit 51", "PAGE_LIMIT = 50", "PAGE_LIMIT = 51", 1),
    ("partial worth full", '"PARTIAL": 1, "MISSING": 0}', '"PARTIAL": 2, "MISSING": 0}', 1),
    ("missing worth a point", '"PARTIAL": 1, "MISSING": 0}', '"PARTIAL": 1, "MISSING": 1}', 1),
    # arguments
    ("control characters allowed", "or any(ord(c) < 32 or ord(c) == 127 for c in text):\n        raise gl.vm.UserError(error)", ":\n        raise gl.vm.UserError(error)", 1),
    ("text not squashed", "    text = _squash(value)\n    if not low", "    text = value\n    if not low", 1),
    ("bool as whole", "if type(value) is not int or not low <= value <= high:", "if not isinstance(value, int) or not low <= value <= high:", 1),
    ("lower name allowed", "and all(c in UPPER or c in DIGITS or c == \"_\" for c in value))", "and True)", 1),
    ("digit name start allowed", "and value[0] in UPPER\n", "\n", 1),
    ("criteria extra keys", 'set(item) != {"name", "weight", "mandatory", "description"}', 'not {"name", "weight", "mandatory", "description"} <= set(item)', 1),
    ("duplicate names allowed", "if (not _name(name) or name in names or", "if (not _name(name) or", 1),
    ("bool weight allowed", "or type(weight) is not int or not WEIGHT_MIN", "or not isinstance(weight, int) or not WEIGHT_MIN", 1),
    ("mandatory not bool", "or type(mandatory) is not bool or", "or", 1),
    ("description not squashed", "        description = _squash(description)\n", "", 1),
    ("description control allowed", "or any(ord(c) < 32 for c in description):", ":", 1),
    ("empty criteria", "not 1 <= len(parsed) <= MAX_CRITERIA", "not 0 <= len(parsed) <= MAX_CRITERIA", 1),
    ("salt any characters", "or any(c not in SALT_CHARS for c in value):\n        raise gl.vm.UserError(\"invalid salt\")", ":\n        raise gl.vm.UserError(\"invalid salt\")", 1),
    ("commitment keeps 0x", '    if text.startswith("0x"):\n        text = text[2:]\n', '', 1),
    ("commitment not lower-cased", 'text = value.lower()\n', 'text = value\n', 1),
    ("commitment length free", "if len(text) != 64 or any", "if any", 1),
    ("commitment hex free", 'or any(c not in "0123456789abcdef" for c in text):\n        raise gl.vm.UserError("invalid commitment")', ':\n        raise gl.vm.UserError("invalid commitment")', 1),
    ("commitment ignores the tender", 'line = "%d|%s|%d|%s|%s" % (tender_id, bidder.lower()', 'line = "%d|%s|%d|%s|%s" % (0, bidder.lower()', 1),
    ("commitment ignores the bidder", '% (tender_id, bidder.lower(), price_cents', '% (tender_id, "", price_cents', 1),
    ("commitment bidder case", '% (tender_id, bidder.lower(), price_cents', '% (tender_id, bidder, price_cents', 1),
    ("commitment ignores the price", 'bidder.lower(), price_cents, salt, _squash(proposal))', 'bidder.lower(), 0, salt, _squash(proposal))', 1),
    ("commitment ignores the salt", 'price_cents, salt, _squash(proposal))', 'price_cents, "", _squash(proposal))', 1),
    ("commitment ignores the proposal", 'salt, _squash(proposal))', 'salt, "")', 1),
    ("commitment not squashed", 'salt, _squash(proposal))', 'salt, proposal)', 1),
    # grading
    ("quote not in proposal accepted", "if grade == \"MISSING\" or not _in_proposal(quote, proposal):", "if grade == \"MISSING\":", 1),
    ("missing keeps quote", 'out[name] = {"grade": "MISSING", "quote": ""}', 'out[name] = {"grade": "MISSING", "quote": quote}', 1),
    ("quote not squashed", "        quote = _squash(quote)\n        if grade", "        if grade", 1),
    ("quote case sensitive", "return QUOTE_MIN <= len(quote) <= QUOTE_MAX and _squash(quote).lower() in proposal.lower()", "return QUOTE_MIN <= len(quote) <= QUOTE_MAX and _squash(quote) in proposal", 1),
    ("answer extra criteria", "if not isinstance(answer, dict) or set(answer) != set(names):", "if not isinstance(answer, dict) or not set(names) <= set(answer):", 1),
    ("item extra keys", 'if not isinstance(item, dict) or set(item) != {"grade", "quote"}:', 'if not isinstance(item, dict) or not {"grade", "quote"} <= set(item):', 1),
    ("unknown grade accepted", "if grade not in GRADES or not isinstance(quote, str):", "if not isinstance(quote, str):", 1),
    ("long answer accepted", "if len(raw) > MAX_MODEL:\n                    continue", "if False:\n                    continue", 1),
    ("one failed bid ignored", '        if grades is None:\n            return {"state": "ERROR"}', '        if grades is None:\n            continue', 1),
    ("prompt shows the price", '+ json.dumps({"proposal": proposal}, ensure_ascii=False)', '+ json.dumps({"proposal": proposal + " price 31415926"}, ensure_ascii=False)', 1),
    # outcome
    ("optional disqualifies", 'if any(c["mandatory"] and grades', 'if any(grades', 1),
    ("mandatory partial disqualifies", 'grades[b["bidder"]][c["name"]]["grade"] == "MISSING" for c in criteria))', 'grades[b["bidder"]][c["name"]]["grade"] != "FULL" for c in criteria))', 1),
    ("disqualified still scored", 'qualified = [b for b in eligible if b["bidder"] not in disqualified]', 'qualified = list(eligible)', 1),
    ("lowest price over all", 'lowest = min((b["price_cents"] for b in qualified), default=0)', 'lowest = min((b["price_cents"] for b in eligible), default=0)', 1),
    ("weights ignored", 'points = sum(c["weight"] * GRADES', 'points = sum(1 * GRADES', 1),
    ("quality scale", "quality = points * 10000 // (2 * total_weight)", "quality = points * 10000 // (total_weight)", 1),
    ("price score inverted", 'price = lowest * 10000 // b["price_cents"]', 'price = b["price_cents"] * 10000 // lowest', 1),
    ("price weight ignored", 'total = ((100 - tender["price_weight"]) * quality + tender["price_weight"] * price) // 100', 'total = quality', 1),
    ("price weight reversed", 'total = ((100 - tender["price_weight"]) * quality + tender["price_weight"] * price) // 100', 'total = (tender["price_weight"] * quality + (100 - tender["price_weight"]) * price) // 100', 1),
    ("worst first", 'key=lambda b: (-scores[b["bidder"]]["total_bp"]', 'key=lambda b: (scores[b["bidder"]]["total_bp"]', 1),
    ("tie to higher price", 'b["price_cents"], b["order"]))', '-b["price_cents"], b["order"]))', 1),
    ("tie to later commit", 'b["price_cents"], b["order"]))', 'b["price_cents"], -b["order"]))', 1),
    ("agreed ignores disqualified", 'return {"disqualified": outcome["disqualified"], "top"', 'return {"disqualified": [], "top"', 1),
    ("agreed only the winner", '"top": outcome["ranking"][:1 + RESERVES]}', '"top": outcome["ranking"][:1]}', 1),
    ("agreed reserves unordered", '"top": outcome["ranking"][:1 + RESERVES]}', '"top": sorted(outcome["ranking"][:1 + RESERVES])}', 1),
    # consensus
    ("well-formed error extras", 'return parsed == {"state": "ERROR"}', 'return True', 1),
    ("well-formed extra keys", 'set(parsed) != {"state", "bids"}', 'not {"state", "bids"} <= set(parsed)', 1),
    ("well-formed bidder set", 'if set(parsed["bids"]) != {b["bidder"] for b in eligible}:', 'if not {b["bidder"] for b in eligible} <= set(parsed["bids"]):', 1),
    ("well-formed recheck off", 'if clean is None or clean != parsed["bids"][bid["bidder"]]:', 'if clean is None:', 1),
    ("validator skips well-formed", "        if not _well_formed(parsed, tender, eligible):\n            return False", "        if False:\n            return False", 1),
    ("validator ignores grade gaps", 'return (_close(parsed["bids"], mine["bids"], tender)\n                and', 'return (True\n                and', 1),
    ("validator ignores outcome", '                and _agreed(_outcome(tender, eligible, parsed["bids"])) == _agreed(_outcome(tender, eligible, mine["bids"])))', '                and True)', 1),
    ("validator trusts an error", '            return parsed["state"] == mine["state"]', '            return True', 1),
    ("validator accepts a leader error", "        if not isinstance(result, gl.vm.Return):\n            return False\n        proposed", "        if not isinstance(result, gl.vm.Return):\n            return True\n        proposed", 1),
    ("validator long result", "if not isinstance(proposed, str) or len(proposed) > MAX_RESULT:", "if not isinstance(proposed, str):", 1),
    ("close compares the wrong way", "> GRADE_SLACK:", ">= GRADE_SLACK:", 1),
    # contract
    ("unknown tender past end", "if type(tender_id) is not int or tender_id < 0 or tender_id >= int(self.count):\n            raise gl.vm.UserError(\"unknown tender\")", "if type(tender_id) is not int or tender_id < 0:\n            raise gl.vm.UserError(\"unknown tender\")", 1),
    ("full count off by one", "if tender_id >= MAX_TENDERS:", "if tender_id > MAX_TENDERS:", 1),
    ("count not advanced", "self.count = tender_id + 1", "self.count = tender_id", 1),
    ("owner not recorded", '"owner": _sender(), "title"', '"owner": "", "title"', 1),
    ("reveal window from opening", '"reveal_until": now + commit + reveal', '"reveal_until": now + reveal', 1),
    ("accept window not stored", '"accept_seconds": accept,', '"accept_seconds": ACCEPT_MIN,', 1),
    ("anyone cancels", '        if _sender() != tender["owner"]:\n            raise gl.vm.UserError("only the owner")', '        if False:\n            raise gl.vm.UserError("only the owner")', 1),
    ("cancel after commit", 'if tender["status"] != "OPEN" or _now() >= tender["commit_until"]:\n            raise gl.vm.UserError("too late to cancel")', 'if tender["status"] != "OPEN":\n            raise gl.vm.UserError("too late to cancel")', 1),
    ("cancel twice", 'if tender["status"] != "OPEN" or _now() >= tender["commit_until"]:\n            raise gl.vm.UserError("too late to cancel")', 'if _now() >= tender["commit_until"]:\n            raise gl.vm.UserError("too late to cancel")', 1),
    ("cancel not stored", 'tender["status"] = "CANCELLED"', 'pass', 1),
    ("commit after window", 'if tender["status"] != "OPEN" or now >= tender["commit_until"]:\n            raise gl.vm.UserError("commit window closed")', 'if tender["status"] != "OPEN" or now > tender["commit_until"]:\n            raise gl.vm.UserError("commit window closed")', 1),
    ("commit on cancelled", 'if tender["status"] != "OPEN" or now >= tender["commit_until"]:\n            raise gl.vm.UserError("commit window closed")', 'if now >= tender["commit_until"]:\n            raise gl.vm.UserError("commit window closed")', 1),
    ("owner may bid", '        if bidder == tender["owner"]:\n            raise gl.vm.UserError("the owner cannot bid")', '        if False:\n            raise gl.vm.UserError("the owner cannot bid")', 1),
    ("two commitments", '        if any(b["bidder"] == bidder for b in tender["bids"]):\n            raise gl.vm.UserError("already committed")', '        if False:\n            raise gl.vm.UserError("already committed")', 1),
    ("bids off by one", 'if len(tender["bids"]) >= MAX_BIDS:', 'if len(tender["bids"]) > MAX_BIDS:', 1),
    ("commit time not stored", '"order": order, "committed": now,', '"order": order, "committed": 0,', 1),
    ("reveal before commit ends", 'not tender["commit_until"] <= now < tender["reveal_until"]', 'not now < tender["reveal_until"]', 1),
    ("reveal after window", 'not tender["commit_until"] <= now < tender["reveal_until"]', 'not tender["commit_until"] <= now <= tender["reveal_until"]', 1),
    ("reveal on cancelled", 'if tender["status"] != "OPEN" or not tender["commit_until"] <= now', 'if not tender["commit_until"] <= now', 1),
    ("reveal twice", '        if bid["revealed"]:\n            raise gl.vm.UserError("already revealed")', '        if False:\n            raise gl.vm.UserError("already revealed")', 1),
    ("reveal not checked", 'if commitment_of(tender_id, bidder, price, salt, proposal) != bid["commitment"]:', 'if False:', 1),
    ("budget inclusive off", '"eligible": price <= tender["budget_cents"]', '"eligible": price < tender["budget_cents"]', 1),
    ("budget ignored", '"eligible": price <= tender["budget_cents"]', '"eligible": True', 1),
    ("reveal time not stored", '"revealed_at": now,', '"revealed_at": 0,', 1),
    ("evaluate twice", '        if tender["status"] != "OPEN":\n            raise gl.vm.UserError("already decided")', '        if tender["status"] == "nothing":\n            raise gl.vm.UserError("already decided")', 1),
    ("evaluate early", 'if now < tender["reveal_until"]:\n            raise gl.vm.UserError("reveal window still open")', 'if now < tender["commit_until"]:\n            raise gl.vm.UserError("reveal window still open")', 1),
    ("unrevealed graded", 'eligible = [b for b in tender["bids"] if b["revealed"] and b["eligible"]]', 'eligible = [b for b in tender["bids"] if b["revealed"]]', 1),
    ("unreadable stored", '            if reading["state"] != "OK":\n                return "UNREADABLE"', '            if False:\n                return "UNREADABLE"', 1),
    ("ranking not cut", '"ranking": outcome["ranking"][:1 + RESERVES]})', '"ranking": outcome["ranking"]})', 1),
    ("grades not stored", 'result.update({"grades": reading["bids"],', 'result.update({"grades": {},', 1),
    ("no award reason wrong", 'tender["reason"] = "NO_VALID_BIDS" if not eligible else "ALL_DISQUALIFIED"', 'tender["reason"] = "NO_VALID_BIDS"', 1),
    ("accept window from evaluation", '"accept_until": now + tender["accept_seconds"], "history": []}', '"accept_until": now + ACCEPT_MIN, "history": []}', 1),
    ("anyone accepts", '        if _sender() != tender["award"]["winner"]:\n            raise gl.vm.UserError("only the winner")\n        now = _now()', '        if False:\n            raise gl.vm.UserError("only the winner")\n        now = _now()', 1),
    ("accept late", 'if now >= tender["award"]["accept_until"]:\n            raise gl.vm.UserError("acceptance window closed")', 'if now > tender["award"]["accept_until"]:\n            raise gl.vm.UserError("acceptance window closed")', 1),
    ("accept time not stored", 'tender["status"], tender["award"]["accepted_at"] = "ACCEPTED", now', 'tender["status"], tender["award"]["accepted_at"] = "ACCEPTED", 0', 1),
    ("accept not final", 'tender["status"], tender["award"]["accepted_at"] = "ACCEPTED", now', 'tender["award"]["accepted_at"] = now', 1),
    ("anyone declines", '        if _sender() != tender["award"]["winner"]:\n            raise gl.vm.UserError("only the winner")\n        self._pass', '        if False:\n            raise gl.vm.UserError("only the winner")\n        self._pass', 1),
    ("pass on early", 'if _now() < tender["award"]["accept_until"]:', 'if _now() < tender["award"]["since"]:', 1),
    ("pass on at the edge", 'if _now() < tender["award"]["accept_until"]:', 'if _now() <= tender["award"]["accept_until"]:', 1),
    ("history not kept", 'award["history"].append({"bidder": award["winner"], "why": why, "at": now})', 'pass', 1),
    ("reserve from the end", 'award["winner"] = award["reserves"].pop(0)', 'award["winner"] = award["reserves"].pop()', 1),
    ("new window not given", 'award["since"], award["accept_until"] = now, now + tender["accept_seconds"]', 'award["since"] = now', 1),
    ("no reserves keeps winner", '            award["winner"] = ""\n', '', 1),
    ("unclaimed not ended", 'tender["status"], tender["reason"] = "NO_AWARD", "UNCLAIMED"', 'tender["reason"] = "UNCLAIMED"', 1),
    # views
    ("phase reveal edge", 'if at < tender["commit_until"]:\n            return "COMMIT"', 'if at <= tender["commit_until"]:\n            return "COMMIT"', 1),
    ("phase evaluate edge", 'return "REVEAL" if at < tender["reveal_until"] else "EVALUATE"', 'return "REVEAL" if at <= tender["reveal_until"] else "EVALUATE"', 1),
    ("page limit 0", "or not 1 <= limit <= PAGE_LIMIT:", "or not 0 <= limit <= PAGE_LIMIT:", 1),
]


# A quick pass over the tests most likely to fail first; a mutant they miss still meets every test in the full pass. Any
# failing test counts the same, so this only saves time.
QUICK = "validator or quote or win or tie or reveal or commit or award or pass"


def run_tests(directory: Path) -> bool:
    base = [sys.executable, "-m", "pytest", "tests/direct", "-q", "-x", "-p", "no:cacheprovider"]
    if subprocess.run(base + ["-k", QUICK], cwd=directory, capture_output=True, text=True).returncode not in (0, 5):
        return False
    return subprocess.run(base, cwd=directory, capture_output=True, text=True).returncode == 0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    only = [a for a in sys.argv[1:] if a.startswith("--only=")]
    workers = int(args[0]) if args else 3
    chosen = {int(x) for x in only[0][7:].split(",")} if only else None
    source = (ROOT / CONTRACT).read_text()
    with tempfile.TemporaryDirectory(prefix="mutation-") as tmp:
        base = Path(tmp)

        def prepare(name: str) -> Path:
            work = base / name
            shutil.copytree(ROOT / "contracts", work / "contracts")
            shutil.copytree(ROOT / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "scripts", work / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            return work

        if "--skip-clean" not in sys.argv and not run_tests(prepare("clean")):
            print("The unmodified contract does not pass its tests; stopping.")
            return 2
        print("unmodified contract passes; %d mutants" % len(MUTANTS), flush=True)

        def one(index_item):
            index, (label, old, new, nth) = index_item
            parts = source.split(old)
            if len(parts) <= nth:
                return label, "NOT FOUND"
            mutated = old.join(parts[:nth]) + new + old.join(parts[nth:])
            if mutated == source:
                return label, "NO CHANGE"
            work = prepare("m%d" % index)
            (work / CONTRACT).write_text(mutated)
            caught = not run_tests(work)
            shutil.rmtree(work, ignore_errors=True)
            state = "caught" if caught else "SURVIVED"
            print("  [%d] %s: %s" % (index, state, label), flush=True)
            return label, state

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(one, [(i, m) for i, m in enumerate(MUTANTS) if chosen is None or i in chosen]))
    bad = [(label, state) for label, state in results if state != "caught"]
    print("%d of %d mutants caught" % (len(results) - len(bad), len(results)))
    for label, state in bad:
        print("  %s: %s" % (state, label))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
