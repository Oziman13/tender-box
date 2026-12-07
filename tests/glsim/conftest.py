"""Starts a local 5-validator glsim network (tests/glsim/run_glsim.py) for the module and tears it down after."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


class Sim:
    def __init__(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "run_glsim.py"), "--no-browser", "--port",
                                      str(self.port), "--seed", "7", "--validators", "5"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=ROOT)
        self.url = "http://127.0.0.1:%d/api" % self.port
        for _ in range(150):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % self.port, timeout=1).read()
                return
            except Exception:
                time.sleep(0.2)
        self.close()
        raise RuntimeError("glsim did not start")

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()

    def rpc(self, method, **params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"content-type": "application/json"})
        reply = json.load(urllib.request.urlopen(req, timeout=120))
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]

    def set_time(self, iso):
        self.rpc("sim_setTime", datetime=iso)

    def model(self, pattern, reply):
        self.rpc("sim_installMocks", llm_mocks={pattern: reply if isinstance(reply, str) else json.dumps(reply)},
                 web_mocks={})


@pytest.fixture(scope="module")
def sim():
    s = Sim()
    yield s
    s.close()
