"""Operate Mission Control through HTTP. The capture and purge steps are separate."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic, sleep
import json
import re

BASE = Path(__file__).resolve().parent
SAMPLE = json.loads((BASE / "input.json").read_text(encoding="utf-8"))
EXPECTED = {"missionId": "XMAS-26", "status": "launched", "stagesCompleted": 4,
            "stages": [{"stage": name, "status": "complete"} for name in
                       ("fuel", "align-gyros", "warm-engines", "ignite")]}


class Operator:
    def __init__(self, port, directory):
        self.port = port
        self.root = directory
        self.root.mkdir(parents=True, exist_ok=True)
        self.journal = directory / "requests.jsonl"

    def write(self, name, obj):
        with (self.root / (name + ".json")).open("x", encoding="utf-8") as file:
            json.dump(obj, file, indent=2)
            file.write("\n")

    def entry(self, name):
        data = json.loads((self.root / (name + ".json")).read_bytes())
        iid = data["instanceId"]
        assert re.fullmatch(r"advent8-[a-z0-9-]{2,65}", iid)
        path = "/launches/" + iid
        assert data["statusUrl"] == f"http://127.0.0.1:{self.port}" + path
        return path

    def call(self, method, path, data=None, code=200, history=False):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=24)
        body = None if data is None else json.dumps(data)
        started = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        clock = monotonic()
        try:
            conn.request(method, path, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            obj = json.loads(response.read())
            ms = round(1000 * (monotonic() - clock), 2)
            if "statusUrl" in obj:
                assert response.getheader("Location") == obj["statusUrl"]
        finally:
            conn.close()
        info = {"utc": started, "method": method, "path": path, "body": data,
                "http": response.status, "elapsedMs": ms,
                "response": {"eventCount": len(obj["events"])} if history and "events" in obj else obj}
        with self.journal.open("a", encoding="utf-8") as f:
            f.write(json.dumps(info) + "\n")
        if code != response.status:
            raise RuntimeError((path, code, response.status, obj))
        return obj

    def wait(self, path, status, phase=None, timeout=135):
        deadline = monotonic() + timeout
        while True:
            result = self.call("GET", path)
            if result["status"] == status and (phase is None or result["phase"] == phase):
                print(status, phase or result["phase"], flush=True)
                return result
            if result["status"] in ("terminated", "failed", "completed") or monotonic() > deadline:
                raise RuntimeError(result)
            sleep(1 if result["status"] == status else .35)

    def snapshot(self, name):
        path = self.entry(name)
        states = self.call("GET", path + "/history", history=True)["events"]
        self.write(name + "-history", states)
        print("History", name, [(h["eventId"], h["kind"]) for h in states if h["rerunnable"]], flush=True)
        return states

    def begin(self):
        if self.journal.exists():
            raise ValueError("Use a fresh evidence directory")
        created = self.call("POST", "/launches", SAMPLE, 202)
        self.write("original", created)
        print("Scheduled", created, flush=True)
        path = self.entry("original")
        self.wait(path, "running", "hold-before-align-gyros", 20)
        self.call("POST", path + "/pause", code=202)
        self.wait(path, "suspended", timeout=12)
        sleep(2)
        self.call("POST", path + "/resume", code=202)
        self.wait(path, "running", timeout=12)
        self.decide("original")

    def decide(self, name, go=True):
        path = self.entry(name)
        self.wait(path, "running", "awaiting-go-no-go")
        self.call("POST", path + "/go-no-go", {"decision": "go" if go else "no-go"}, 202)
        result = self.wait(path, "completed")["output"]
        check = dict(EXPECTED)
        if not go:
            check.update(status="scrubbed", stagesCompleted=3, stages=check["stages"][:-1])
        assert result == check, result
        self.write(name + "-output", result)
        self.snapshot(name)

    def fork(self, name, event_id):
        # Use an event ID supplied by the history of this exact launch.
        path = self.entry("original")
        if (self.root / (name + ".json")).exists():
            raise ValueError("Branch already exists")
        obj = self.call("POST", path + "/rerun", {"eventId": event_id}, 202)
        self.write(name, obj)
        print("Rerun", obj, flush=True)
        return self.entry(name)

    def repeat(self):
        history = json.loads((self.root / "original-history.json").read_bytes())
        children = [e for e in history if e["rerunnable"] and e["name"] == "launch_stage"]
        assert len(children) == 4
        self.fork("repeat", children[2]["eventId"])
        self.decide("repeat")

    def drills(self):
        # Isolate the destructive control on a fork so both proof runs finish.
        original = self.entry("original")
        history = json.loads((self.root / "original-history.json").read_bytes())
        children = [e for e in history if e["rerunnable"] and e["name"] == "launch_stage"]
        self.call("POST", original + "/rerun", {"eventId": 999999}, 404)
        self.fork("scrub", children[2]["eventId"])
        self.decide("scrub", go=False)
        branch = self.fork("abort", children[0]["eventId"])
        self.wait(branch, "running", "hold-before-align-gyros", timeout=15)
        self.call("POST", branch + "/rerun", {"eventId": children[0]["eventId"]}, 409)
        self.call("POST", branch + "/terminate", code=202)
        self.wait(branch, "terminated", timeout=20)
        self.snapshot("abort")

    def purge(self):
        for name in ("original", "repeat"):
            if not (self.root / (name + "-dashboard.jpg")).exists():
                raise ValueError("Capture both Event History screenshots first")
        names = [n for n in ("abort", "scrub", "repeat", "original") if (self.root / (n + ".json")).exists()]
        for name in names:
            path = self.entry(name)
            assert self.call("GET", path)["status"] in ("terminated", "completed")
        for name in names:
            path = self.entry(name)
            self.call("DELETE", path)
            self.call("GET", path, code=404)
            print("Removed and confirmed absent", name, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["begin", "repeat", "drills", "purge"])
    parser.add_argument("--port", type=int, default=16808)
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    op = Operator(opts.port, opts.out)
    getattr(op, opts.step)()
