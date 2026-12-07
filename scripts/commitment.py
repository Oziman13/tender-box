"""Compute a Tender Box commitment offline, so a bid stays private until it is revealed.

Usage:
  python3 scripts/commitment.py <tender_id> <your address> <price in cents> <proposal file> [salt]

Prints the salt (a new random one if none is given) and the commitment to send with commit(). Keep the salt and the
proposal file exactly as they are: reveal() needs the same price, proposal and salt. Spacing in the proposal is squashed
(runs of spaces and line breaks count as one space), exactly as the contract does.
"""
import hashlib
import secrets
import string
import sys


def commitment_of(tender_id: int, bidder: str, price_cents: int, salt: str, proposal: str) -> str:
    line = "%d|%s|%d|%s|%s" % (tender_id, bidder.lower(), price_cents, salt, " ".join(proposal.split()))
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def new_salt(size: int = 32) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(size))


def main(argv) -> int:
    if len(argv) not in (5, 6):
        print(__doc__)
        return 2
    tender_id, bidder, price = int(argv[1]), argv[2], int(argv[3])
    proposal = open(argv[4], encoding="utf-8").read()
    salt = argv[5] if len(argv) == 6 else new_salt()
    print("salt:       %s" % salt)
    print("commitment: %s" % commitment_of(tender_id, bidder, price, salt, proposal))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
