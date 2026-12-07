"""Harness shim: the published runner (the hash on the contract's first line) expects a JSON prompt result as TEXT and
parses it itself, as the real GenVM host sends it. genlayer-test 0.30.x hands the runner an already-parsed dict, which
that runner refuses ("JSON result is not text"). This shim gives the runner the text form. Nothing in the contract changes."""

import json

import gltest.direct.wasi_mock as wasi_mock

_original = wasi_mock._handle_llm_request


def _as_text(vm, data):
    result = _original(vm, data)
    if isinstance(result, dict) and "ok" in result and not isinstance(result["ok"], str):
        result = {"ok": json.dumps(result["ok"])}
    return result


wasi_mock._handle_llm_request = _as_text
