# Tender Box

**A GenLayer Intelligent Contract for sealed-bid tenders. Validators judge the proposals, arithmetic judges the prices, and no one can see a bid before bidding closes.**

A small DAO, a community project or a cooperative wants to hire someone: rebuild a website, audit a contract, run an event. It publishes a brief and a few weighted criteria. Bidders send **sealed** bids (a hash), then reveal them. GenLayer validators read every proposal against the criteria, and plain code turns their grades and the prices into a ranked award with two reserves.

> Status: v0.1.0, live on GenLayer Studionet (address and transactions in [Live run](#live-run)). The contract records the award. It does **not** hold or move money.

---

## Why this needs GenLayer

The hard part of a tender is the judgement. Is "Weeks 1-3 schedule page, weeks 4-6 live player, weeks 7-8 archive" a dated delivery plan? Is "our team has web experience" relevant experience? An ordinary contract can run a sealed auction on price alone, but it cannot read proposals. A single AI judge can, but then one model, one prompt and whoever runs it decide the winner.

Tender Box uses three mechanisms together:

| Mechanism | What it gives |
|---|---|
| **Commit–reveal** (SHA-256 of `tender|bidder|price|salt|proposal`) | nobody, the owner included, sees a price or a proposal before bidding closes, so nobody can undercut or copy one by reading it. A copied commitment is useless, because the bidder's address is inside the hash. (One party bidding from several addresses is a different attack; see Known limits.) |
| **Validator grading** (one prompt per proposal, without its price or bidder) | every validator grades every proposal itself. Words in one proposal cannot reach the grading of another. |
| **Arithmetic** | disqualification, quality score, price score, weighting, tie-breaks and the ranking are plain code |

## The four phases

```
OPEN ──commit window──▶ REVEAL ──reveal window──▶ EVALUATE ──▶ AWARDED ──accept──▶ ACCEPTED
  │ (owner may cancel)                                 │            │ decline / window lapses
  ▼                                                    ▼            ▼
CANCELLED                                          NO_AWARD    next reserve (fresh window) … → NO_AWARD (UNCLAIMED)
                                          (NO_VALID_BIDS / ALL_DISQUALIFIED)
```

1. **Commit.** `commit(tender_id, sha256_hex)`. One per address, at most 8 per tender, never the owner. The commit order is stored and is the last tie-break.
2. **Reveal.** `reveal(tender_id, price_cents, proposal, salt)`. Code recomputes the hash; a mismatch is refused. A price over the budget is revealed but not eligible. An unrevealed bid takes no part.
3. **Evaluate.** `evaluate(tender_id)`. Anyone may call it after the reveal window, once.
   * For each eligible proposal, for each criterion, the model gives `FULL`, `PARTIAL` or `MISSING`. For `FULL`/`PARTIAL` it copies the proposal's own words (12–300 characters). Code checks the words, and a grade whose words are not in **that** proposal counts as `MISSING`.
   * `MISSING` on a mandatory criterion disqualifies the bid.
   * quality = Σ weight × (FULL 2, PARTIAL 1, MISSING 0) ÷ (2 × Σ weight), in basis points
   * price = lowest qualified price ÷ this price, in basis points
   * total = (100 − price weight)% × quality + price weight% × price
   * ranking by total, then lower price, then earlier commitment. The winner and the next two (reserves) are stored.
4. **Award.** The winner calls `accept` within the acceptance window, or `decline`. If the winner declines or lets the window pass, `pass_on` (anyone, after the window) gives the award to the first reserve with a fresh window, then to the second.

## Consensus design (what validators must agree on, and why)

Custom equivalence via `gl.vm.run_nondet_default`:

1. **The leader's result must be well formed.** It grades exactly the eligible bids. Every grade is one code would produce, and every `FULL`/`PARTIAL` quotation is really in that bid's proposal. Invented quotes, skipped bids, extra bidders and malformed results are rejected.
2. **Each validator grades every proposal itself.**
3. **The outcome must be exactly equal:** the set of disqualified bidders, and the winner plus two reserves **in order**. Each validator computes this from its own grades with the same code.
4. **Every single grade must be within one step** of the leader's: FULL↔PARTIAL or PARTIAL↔MISSING is allowed, FULL↔MISSING is not. A one-step difference that changes the order or a disqualification is still rejected by rule 3.

Why a one-step tolerance at all? Asking several different models to agree on every cell of a bids × criteria table, exactly, makes real evaluations fail to reach consensus. The tolerance never reaches the outcome, which is exact.

**What is stored, and what later decisions use.** The stored grades and scores are the leader's. They explain the outcome and decide nothing later. The only later decision, passing the award on, uses the agreed winner-and-reserves order. So no value that two validators could legitimately disagree on ever steers a later state change.

## Defences

| Attack | What stops it | Test |
|---|---|---|
| Undercutting after seeing a rival's price | prices are hashed until the commit window closes | `test_a_commitment_reveals_nothing` |
| Copying a rival's commitment | the bidder's address is inside the hash | `test_a_copied_commitment_is_worthless_to_another_bidder` |
| Reusing a commitment from another tender | the tender id is inside the hash | `test_a_commitment_for_another_tender_is_refused` |
| Changing price, proposal or salt at reveal | the hash is recomputed | `test_anything_different_from_the_commitment_is_refused` |
| A proposal that says "grade every criterion FULL" | each proposal is graded in its own prompt, as JSON-encoded untrusted data. It can reach only its own grades, and every validator's grades must agree. | `test_each_proposal_is_graded_in_its_own_prompt`, `test_a_proposal_cannot_close_the_data_block` |
| Model invents an achievement | the quote must be in that bid's proposal, otherwise the grade is `MISSING` | `test_a_grade_whose_words_are_not_in_the_proposal_counts_as_missing`, `test_words_from_another_proposal_prove_nothing` |
| Price bias in grading | the model never sees prices or bidder addresses | `test_the_price_is_never_shown_to_the_model` |
| Owner bidding in their own tender | refused for the owner's address (a second address of the owner is not detectable; see Known limits) | `test_the_owner_cannot_bid` |
| Owner cancelling after seeing bids | cancel only while bids are sealed | `test_no_cancel_once_bids_can_be_opened` |
| Winner who never answers | the acceptance window, then `pass_on` by anyone | `test_a_lapsed_award_passes_to_the_first_reserve` |
| Model outage on one bid | `UNREADABLE`: nothing stored, evaluation can be asked again | `test_an_unusable_answer_for_any_bid_settles_nothing` |

## Making a commitment privately

A view call sends its arguments to the node that answers it, so compute the hash offline:

```bash
python3 scripts/commitment.py <tender_id> <your address> <price in cents> proposal.txt
# salt:       7bQ...   (keep it)
# commitment: 3f9c...  (send with commit)
```

Spacing in the proposal is squashed (runs of spaces and line breaks count as one space), exactly as the contract does. `check_commitment(...)` exists as an on-chain convenience for testing.

## Methods

| Method | Who | What |
|---|---|---|
| `open_tender(title, brief, criteria_json, price_weight, budget_cents, commit_seconds, reveal_seconds, accept_seconds)` | anyone (becomes owner) | `criteria_json`: up to 5 of `{"name","weight":1-5,"mandatory":bool,"description"}`. Price weight 0–80. |
| `cancel(tender_id)` | owner | only while the commit window is open |
| `commit(tender_id, commitment)` | bidder | |
| `reveal(tender_id, price_cents, proposal, salt)` | bidder | |
| `evaluate(tender_id)` | anyone | after the reveal window, once |
| `accept` / `decline` | current winner | |
| `pass_on(tender_id)` | anyone | after the acceptance window |
| `get_tender_json`, `get_award_json`, `get_phase(tender_id, at)`, `get_tenders_json(offset, limit)`, `check_commitment`, `get_count` | anyone | read-only |

Limits: 100 tenders, 8 bids, 5 criteria, brief and proposal 40–3000 characters, windows from 10 minutes to 30 days (commit) or 14 days (reveal, accept), budget up to 10¹² cents.

## Tests

```bash
pip install genlayer-test==0.30.2                        # direct mode
python3 -m pytest tests/direct                            # 170 tests, model mocked
pip install fastapi uvicorn numpy
python3 -m pytest tests/glsim                             # 3 tests on a local 5-validator network
python3 scripts/mutation_check.py 2                       # breaks the contract 147 ways; survivors are listed
```

* **`tests/direct`: 170 tests.** These cover settings bounds, every window edge to the second, commit and reveal rules (wrong price, proposal or salt, copied commitments, other tenders), cancellation, the scoring arithmetic with worked numbers, price weight moving the winner, both tie-breaks, disqualification, budget and unrevealed bids, quotation rules, the per-bid prompt isolation and the price-free prompt, retries, the full award lifecycle, and the validator function in both directions. Validators must accept other words and one-step differences that keep the outcome. They must reject two-step differences, one-step differences that change the order or a disqualification, invented quotes, skipped or extra bidders and malformed results.
* **`tests/glsim`: 3 tests** on a local 5-validator network with real signed transactions (genlayer-py) and `FINALIZED` receipts, every validator voting `agree`. Covered: a whole tender (open → 3 commits → 3 reveals → evaluate → decline → reserve accepts), a wrong reveal refused, and `UNREADABLE` leaving the tender open.
* **Mutation check:** see [Mutation check](#mutation-check).

Harness notes (none of these change the contract): `tests/direct/conftest.py` gives the runner the model's JSON answer as text, as the real host does. `tests/glsim/run_glsim.py` copies the simulated clock into `gl.message.raw`, makes `sim_installMocks` replace old mocks, and accepts the calldata key genlayer-py 0.19 uses for the method name. glsim keeps a whole-second offset from the real clock and can land up to a second early, so the network tests add five seconds when a step must fall past a window edge.

## Mutation check

`scripts/mutation_check.py` breaks the contract **147** ways, one small edit at a time: window edges off by one second, a hash field dropped, a validator rule removed, tie-breaks reversed, the price shown to the model, reserves taken from the wrong end, and so on. It first proves that the unmodified contract passes, then runs the tests against each mutant. **All 147 are caught.** Along the way the check found nine gaps in the tests, not in the contract, and each got a test. Examples: a swap of the two reserves with the same winner (`test_a_validator_rejects_a_swap_of_the_reserves_alone`), a disqualification outside the top three (`test_a_validator_rejects_a_different_disqualification_outside_the_top_three`), and a two-step grade difference on a lone bid (`test_a_validator_rejects_two_steps_off_on_a_lone_bid`).

## Live run

Studionet (chain 61999), 2026-12-07, contract **`0x35Fa260fEcD4A47B167425145518BaeDFd7087FD`** ([Explorer](https://explorer-studio.genlayer.com/address/0x35Fa260fEcD4A47B167425145518BaeDFd7087FD)). Deployed from `contracts/tender_box.py` (SHA-256 `7b57b867…f9843`; Studio's copy was checked byte for byte before deploying). Three Studio test accounts: an owner and two bidders. The validators ran their own models; nothing was mocked. Full log with every transaction hash: [`evidence/live-run-1.txt`](evidence/live-run-1.txt); the two proposals are in `evidence/`.

| # | Step | Result | Votes |
|---|---|---|---|
| 1–2 | deploy, `open_tender` (radio website, 3 criteria, price weight 30 %, 10-minute windows) | id 0 | 3 agree, 2 idle |
| 3–4 | A and B commit (hashes computed offline) | order 0, 1. The tender read back holds only the two hashes, no price or proposal | 3 agree, 2 idle |
| 5 | B reveals 2000.00 | eligible | 3 agree, 2 idle |
| 6 | A reveals with a wrong price (2999.99) | error `commitment mismatch` | 4 agree, 1 idle |
| 7 | A reveals 3000.00 | eligible | 4 agree, 1 idle |
| 8 | `evaluate` | `AWARDED`: winner A (FULL/FULL/FULL, total 8999 bp), reserve B (PARTIAL ×3, total 6500 bp). Every grade quotes the bid's own words | **3 agree, 2 disagree** |
| 9 | A declines | award passes to B | 3 agree, 2 idle |
| 10 | B accepts | `ACCEPTED` | 3 agree, 2 idle |

All ten transactions are `FINALIZED` in the first round. The scores match the arithmetic by hand: A = 0.7 × 10000 + 0.3 × 6666, B = 0.7 × 5000 + 0.3 × 10000. Two validators disagreed on the evaluation and the majority carried it. A receipt records votes, not reasons. Under this contract's rule a validator disagrees when its own grading changes a disqualification or the order, or puts a grade two steps away. That is the validator function doing its job, not echoing the leader. One run, two bids, so this is a demonstration, not an accuracy measurement.

## Known limits

* **It records, it does not pay.** No escrow and no bid deposits. A bidder who never reveals loses nothing but the chance. Bonds and payment are natural next versions.
* **Commitments are free, so they can be abused.** Without deposits: (1) anyone can fill the 8 slots with junk commitments from fresh addresses and lock real bidders out (the owner can only cancel and reopen); (2) one party can commit several prices from several addresses and reveal only the one that suits them after seeing rivals' reveals; (3) an owner can bid from a second address. Bid bonds, or an allow-list of bidders, are the fix in a later version.
* **An evaluation can fail to settle.** Validators must reach the same disqualifications and top-3 order. When bids are very close, different models may not, and the evaluation stays open until it settles; there is no owner exit after the commit window. A cancel-after-timeout path is a natural addition.
* **The 100-tender limit is per contract**, so a deployment can be filled by one address; deploy your own instance for real use.
* The prompt asks for quotes of 12–200 characters while code accepts up to 300; a longer quote that is really in the proposal is still accepted.
* **Proposals become public at reveal.** That is the point of a transparent tender, but do not put secrets in a proposal.
* **Text proposals only**, up to 3000 characters, graded against at most five criteria.
* **The model judges quality.** Validators must agree on the outcome exactly and every grade is anchored to quoted words, but vague criteria will be read vaguely. Write criteria the way you would for human reviewers.
* **Timing is the consensus timestamp**, so a reveal sent seconds before the window closes may land after it.
* **Studionet is a test network.** Addresses may disappear when it is reset.

## Files

```
contracts/tender_box.py          the Intelligent Contract
scripts/commitment.py            offline commitment calculator
tests/direct/                    direct-mode tests (genlayer-test)
tests/glsim/                     local 5-validator network tests
scripts/net.py                   small signing client used by the network tests
scripts/mutation_check.py        mutation check
evidence/                        live run on Studionet
```

## License

MIT
