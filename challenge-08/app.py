"""Mission Control. A loopback HTTP service in front of a Dapr Workflow worker."""
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from uuid import uuid4
import argparse
import json
import re

import grpc
from dapr.ext.workflow import DaprWorkflowClient, WorkflowRuntime, WorkflowStatus

DECISION = "go-no-go"
FINAL = {WorkflowStatus.COMPLETED, WorkflowStatus.TERMINATED, WorkflowStatus.FAILED}
IDENTIFIER = re.compile(r"advent8-[a-z0-9-]{2,65}")


def launch_stage(_ctx, stage):
    """One durable child per stage. The launch is entirely fictional."""
    return {"stage": stage, "status": "complete"}


def launch_sequence(ctx, mission):
    finished = []
    for index, stage in enumerate(mission["stages"]):
        if index:
            ctx.set_custom_status("hold-before-" + stage)
            yield ctx.create_timer(timedelta(seconds=mission["holdSeconds"]))
        ctx.set_custom_status("running-" + stage)
        child = yield ctx.call_child_workflow(launch_stage, input=stage)
        finished.append(child)

    ctx.set_custom_status("awaiting-go-no-go")
    decision = yield ctx.wait_for_external_event(DECISION)
    if decision == {"decision": "go"}:
        ctx.set_custom_status("running-ignite")
        receipt = yield ctx.call_child_workflow(launch_stage, input="ignite")
        finished.append(receipt)
        result = "launched"
    else:
        result = "scrubbed"
    ctx.set_custom_status(result)
    return {
        "missionId": mission["missionId"],
        "status": result,
        "stagesCompleted": len(finished),
        "stages": finished,
    }


class RequestError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def require(test, message, code=400):
    if not test:
        raise RequestError(code, message)


def validate_mission(data):
    require(isinstance(data, dict) and set(data) == {"missionId", "stages", "holdSeconds"},
            "Expected missionId, stages and holdSeconds")
    name, stages, hold = data["missionId"], data["stages"], data["holdSeconds"]
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9-]{1,48}", name), "Invalid mission ID")
    require(isinstance(stages, list) and 1 <= len(stages) <= 24, "Expected 1 to 24 stages")
    require(all(isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", s) and
                s != "ignite" for s in stages), "Invalid stage or reserved final stage")
    require(type(hold) is int and 1 <= hold <= 3600, "Hold must be 1 to 3600 seconds")
    return data


def checked_id(iid):
    require(isinstance(iid, str) and IDENTIFIER.fullmatch(iid), "Invalid instance ID")
    return iid


def summarize(state):
    phase = state.serialized_custom_status
    if phase and phase.startswith('"'):
        phase = json.loads(phase)
    return {
        "instanceId": state.instance_id,
        "status": state.runtime_status.name.lower(),
        "phase": phase,
        "output": json.loads(state.serialized_output) if state.serialized_output else None,
    }


def history(client, iid):
    return [{"eventId": h.event_id, "kind": h.event_type.name, "name": h.name,
             "sourceId": h.task_scheduled_id, "at": h.timestamp.isoformat(),
             "rerunnable": h.is_rerunnable} for h in client.get_workflow_history(iid)]


class Control:
    def __init__(self, client, port):
        self.client = client
        self.origin = "http://127.0.0.1:" + str(port)

    def accepted(self, iid):
        url = self.origin + "/launches/" + iid
        return 202, {"instanceId": iid, "statusUrl": url}

    def dispatch(self, method, path, data):
        require(isinstance(data, dict), "Expected a JSON object")
        if method == "POST" and path == "/launches":
            mission = validate_mission(data)
            iid = self.client.schedule_new_workflow(
                launch_sequence, input=mission, instance_id="advent8-" + uuid4().hex
            )
            # Start only schedules. Even a pending workflow gets a status URL.
            return self.accepted(iid)

        route = re.fullmatch(r"/launches/([^/]+)(?:/([^/]+))?", path)
        require(route, "Unknown route", 404)
        iid, action = checked_id(route[1]), route[2]
        state = self.client.get_workflow_state(iid)
        require(state and state.name == launch_sequence.__name__, "Launch not found", 404)
        status = state.runtime_status
        if method == "GET" and action is None:
            return 200, summarize(state)
        if method == "GET" and action == "history":
            return 200, {"events": history(self.client, iid)}
        if method == "DELETE" and action is None:
            require(status in FINAL, "Only purge finished launches", 409)
            self.client.purge_workflow(iid, recursive=True)
            return 200, {"purged": iid}

        require(method == "POST", "Method not allowed", 405)
        if action == "rerun":
            require(status in FINAL, "Launch has not finished", 409)
            event_id = data.get("eventId")
            require(set(data) == {"eventId"} and type(event_id) is int, "Expected an integer eventId")
            # Check the event's Dapr ID, never its row number in the dashboard.
            point = next((e for e in self.client.get_workflow_history(iid)
                          if e.event_id == event_id and e.is_rerunnable), None)
            require(point is not None, "Rerun point not found", 404)
            successor = self.client.rerun_workflow_from_event(
                iid, event_id, new_instance_id="advent8-r-" + uuid4().hex
            )
            return self.accepted(successor)
        if action == "pause":
            require(status == WorkflowStatus.RUNNING, "Not running", 409)
            self.client.pause_workflow(iid)
        elif action == "resume":
            require(status == WorkflowStatus.SUSPENDED, "Not paused", 409)
            self.client.resume_workflow(iid)
        elif action == "terminate":
            require(status not in FINAL, "Already finished", 409)
            self.client.terminate_workflow(iid, recursive=True)
        elif action == DECISION:
            require(data in ({"decision": "go"}, {"decision": "no-go"}), "Expected go or no-go")
            require(status == WorkflowStatus.RUNNING and summarize(state)["phase"] == "awaiting-go-no-go",
                    "Not waiting for a decision", 409)
            self.client.raise_workflow_event(iid, DECISION, data=data)
        else:
            raise RequestError(404, "Unknown action")
        return 202, {"instanceId": iid, "accepted": action}


class Handler(BaseHTTPRequestHandler):
    def handle_request(self):
        try:
            require(self.headers.get("Host") in (self.server.host, self.server.host.replace("127.0.0.1", "localhost")),
                    "Loopback only", 403)
            require(not self.headers.get("Origin"), "Use a local HTTP client", 403)
            count = self.headers.get("Content-Length", "0")
            require(count.isdigit() and len(count) <= 6 and int(count) <= 8192, "Invalid length", 413)
            require(not self.headers.get("Transfer-Encoding"), "Unsupported transfer encoding")
            if int(count):
                require(self.headers.get_content_type() == "application/json", "Expected application/json", 415)
            data = json.loads(self.rfile.read(int(count)) or b"{}")
            code, result = self.server.control.dispatch(self.command, urlsplit(self.path).path, data)
        except RequestError as exc:
            code, result = exc.code, {"error": str(exc)}
        except (json.JSONDecodeError, UnicodeError):
            code, result = 400, {"error": "Invalid JSON"}
        except grpc.RpcError as exc:
            code = {grpc.StatusCode.NOT_FOUND: 404, grpc.StatusCode.ALREADY_EXISTS: 409,
                    grpc.StatusCode.FAILED_PRECONDITION: 409,
                    grpc.StatusCode.INVALID_ARGUMENT: 400}.get(exc.code(), 502)
            result = {"error": "Workflow RPC " + exc.code().name}
        except Exception as exc:
            code, result = 502, {"error": "Workflow client " + type(exc).__name__}
        payload = json.dumps(result, separators=(",", ":")).encode()
        self.send_response(code)
        if code == 202 and "statusUrl" in result:
            self.send_header("Location", result["statusUrl"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_POST = do_GET = do_DELETE = handle_request


def serve(port):
    worker = WorkflowRuntime()
    worker.register_workflow(launch_stage)
    worker.register_workflow(launch_sequence)
    worker.start()
    client = DaprWorkflowClient()
    try:
        with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
            server.host = "127.0.0.1:" + str(server.server_port)
            server.control = Control(client, server.server_port)
            print("Mission Control on " + server.host, flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
        worker.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=16808)
    serve(parser.parse_args().port)
