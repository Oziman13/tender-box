"""A small GenLayer network client used by the network tests (local glsim) and by the live run (Studionet).

It signs real transactions with genlayer-py, waits until each is FINALIZED, and returns a short summary of the receipt:
network status, execution result, the method's return value (or the error), and the validators' votes. The full receipt
is kept too, so a live run can save it as evidence. No key is ever printed.
"""
import base64
import json
import time

from genlayer_py import create_account, create_client
from genlayer_py.chains import localnet, studionet

CHAINS = {"localnet": localnet, "studionet": studionet}


def _status(receipt: dict) -> str:
    for key in ("status_name", "status"):
        value = receipt.get(key)
        if isinstance(value, str) and value and not value.isdigit():
            return value.upper()
    life = receipt.get("lifecycle")
    if isinstance(life, dict) and isinstance(life.get("state"), str):
        return life["state"].upper()
    return str(receipt.get("status"))


def _payload(result) -> object:
    """The method's return value from a leader receipt's result, decoded as far as it can be."""
    if isinstance(result, dict):
        payload = result.get("payload")
        if isinstance(payload, dict) and "readable" in payload:
            payload = payload["readable"]
            try:
                payload = json.loads(payload)
            except Exception:
                pass
        return payload
    if isinstance(result, str):
        try:
            return base64.b64decode(result).decode("utf-8", "replace")
        except Exception:
            return result
    return result


def summary(receipt: dict) -> dict:
    data = receipt.get("consensus_data") or {}
    leaders = data.get("leader_receipt") or []
    leader = leaders[0] if isinstance(leaders, list) and leaders else (leaders if isinstance(leaders, dict) else {})
    result = leader.get("result")
    kind = result.get("status") if isinstance(result, dict) else None
    votes = data.get("votes") or {}
    return {
        "tx": receipt.get("hash"),
        "status": _status(receipt),
        "execution": leader.get("execution_result") or receipt.get("tx_execution_result_name"),
        "result_kind": kind,
        "value": _payload(result),
        "votes": dict(votes) if isinstance(votes, dict) else votes,
        "rotations": receipt.get("rotation_count", receipt.get("last_round", {}).get("rotation") if isinstance(
            receipt.get("last_round"), dict) else None),
    }


class Net:
    def __init__(self, rpc: str, chain: str = "localnet", private_key: str = None, retries: int = 200,
                 interval_ms: int = 3000):
        self.account = create_account(private_key) if private_key else create_account()
        self.chain = chain
        self.client = create_client(chain=CHAINS[chain], endpoint=rpc, account=self.account)
        self.retries, self.interval = retries, interval_ms
        self.log = []

    @property
    def address(self) -> str:
        return self.account.address

    def as_account(self, private_key: str):
        """Another signer on the same network (for a second member or bidder)."""
        other = Net.__new__(Net)
        other.account = create_account(private_key)
        other.chain, other.client = self.chain, self.client
        other.retries, other.interval, other.log = self.retries, self.interval, self.log
        return other

    def _wait(self, tx_hash, label):
        started = time.time()
        receipt = self.client.wait_for_transaction_receipt(transaction_hash=tx_hash, wait_until="finalized",
                                                           interval=self.interval, retries=self.retries)
        out = summary(receipt)
        out["label"], out["seconds"], out["from"] = label, round(time.time() - started, 1), self.account.address
        self.log.append({"summary": out, "receipt": receipt})
        return out

    def deploy(self, path: str, args=None, label="deploy") -> dict:
        code = open(path, encoding="utf-8").read()
        tx_hash = self.client.deploy_contract(code=code, account=self.account, args=args or [])
        out = self._wait(tx_hash, label)
        receipt = self.log[-1]["receipt"]
        address = (receipt.get("data") or {}).get("contract_address") or receipt.get("to_address")
        out["address"] = address
        return out

    def write(self, address: str, method: str, args=None, label=None) -> dict:
        tx_hash = self.client.write_contract(address=address, function_name=method, account=self.account,
                                             args=args or [])
        return self._wait(tx_hash, label or method)

    def read(self, address: str, method: str, args=None):
        value = self.client.read_contract(address=address, function_name=method, args=args or [])
        if isinstance(value, str) and value[:1] in "{[":
            try:
                return json.loads(value)
            except Exception:
                return value
        return value


def value_json(out: dict):
    """A write's return value parsed as JSON when it is JSON text."""
    value = out.get("value")
    if isinstance(value, str) and value[:1] in "{[":
        return json.loads(value)
    return value
