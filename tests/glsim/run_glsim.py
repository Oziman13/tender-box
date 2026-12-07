"""Start the local GenLayer simulator (glsim) with one patch for tests.

glsim moves the VM clock with sim_setTime, but contracts read gl.message.raw["datetime"], which the simulator does not
refresh. This launcher copies the VM time into it on every refresh, exactly like the direct-mode tests do by hand.
It also hands a JSON model answer to the runner as text, as the real GenVM host does (see tests/direct/conftest.py), and
makes sim_installMocks replace the installed mocks instead of adding to them (glsim 0.30 kept the old page first, so a
test could not change the page between two snapshots). genlayer-py 0.19 writes the method name of a call under the key ""
where glsim 0.30 looks for "method"; the decoder is taught both spellings. Nothing in the contract is changed.
"""
import json
import sys

import gltest.direct.wasi_mock as wasi_mock

_original_llm = wasi_mock._handle_llm_request


def _as_text(vm, data):
    result = _original_llm(vm, data)
    if isinstance(result, dict) and "ok" in result and not isinstance(result["ok"], str):
        result = {"ok": json.dumps(result["ok"])}
    return result


wasi_mock._handle_llm_request = _as_text

import glsim.tx_decoder as glsim_decoder  # noqa: E402
import glsim.engine as glsim_engine  # noqa: E402
import glsim.server as glsim_server  # noqa: E402

_original_decode = glsim_decoder.decode_calldata_bytes


def _decode_both(raw):
    out = _original_decode(raw)
    if isinstance(out, dict) and "method" not in out and isinstance(out.get(""), str):
        out = dict(out, method=out[""])
    return out


glsim_engine.decode_calldata_bytes = _decode_both
glsim_server.decode_calldata_bytes = _decode_both

_original_install = glsim_server.RPC_METHODS["sim_installMocks"]


def _install_replacing(state, engine, params):
    for name in ("_web_mocks", "_web_mocks_hit", "_llm_mocks", "_llm_mocks_hit"):
        getattr(engine.vm, name).clear()
    return _original_install(state, engine, params)


glsim_server.RPC_METHODS["sim_installMocks"] = _install_replacing

from gltest.direct.vm import VMContext

_original = VMContext._refresh_gl_message


def _patched(self):
    _original(self)
    module = sys.modules.get("genlayer.message")
    stamp = getattr(self, "_datetime", None)
    if module is not None and stamp and getattr(module, "raw", None) is not None:
        module.raw["datetime"] = stamp


VMContext._refresh_gl_message = _patched

from glsim.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
