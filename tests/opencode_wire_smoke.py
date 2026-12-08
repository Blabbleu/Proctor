"""Isolated wire fixture for the actual OpenCode executable; run as described in docs/opencode.md.
No upstream call: the only server is loopback inside a --network none container.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import time
import subprocess
import threading

from proctor.harness import OpenCode

MODEL = "gpt-6.1-terra"
calls = []


class Gateway(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/responses", self.path
        assert self.headers.get("Authorization") == "Bearer smoke-token"
        assert request["model"] == MODEL and request["stream"] and request.get("store") is False
        assert request.get("instructions"), sorted(request)
        assert any(t.get("name") == "bash" for t in request["tools"])
        calls.append(request)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        sequence = 0
        def send(kind, **kwargs):
            nonlocal sequence
            sequence += 1
            data = json.dumps(dict(type=kind, sequence_number=sequence, **kwargs))
            self.wfile.write(f"event: {kind}\ndata: {data}\n\n".encode())
        resp = {"id": "resp_smoke", "created_at": 1, "model": MODEL, "object": "response", "output": []}
        send("response.created", response=dict(resp, status="in_progress"))
        if len(calls) == 1:
            args = json.dumps({"command": "printf 'verified\\n' > marker.txt", "description": "Write smoke marker"})
            item = {"type": "function_call", "id": "fc_smoke", "call_id": "call_smoke", "name": "bash", "arguments": ""}
            send("response.output_item.added", output_index=0, item=item)
            send("response.function_call_arguments.delta", output_index=0, item_id=item["id"], delta=args)
            item = dict(item, arguments=args, status="completed")
            send("response.function_call_arguments.done", output_index=0, item_id=item["id"], arguments=args)
        else:
            item = {"type": "message", "id": "msg_smoke", "role": "assistant", "content": []}
            send("response.output_item.added", output_index=0, item=item)
            send("response.content_part.added", output_index=0, content_index=0, item_id=item["id"], part={"type":"output_text", "text":"", "annotations":[]})
            send("response.output_text.delta", output_index=0, content_index=0, item_id=item["id"], delta="Verified marker.")
            item["content"] = [{"type": "output_text", "text": "Verified marker.", "annotations": []}]
        send("response.output_item.done", output_index=0, item=item)
        self.wfile.flush()
        time.sleep(0.25)
        send("response.completed", response=dict(resp, status="completed", output=[item], usage={"input_tokens": 20, "output_tokens": 4, "total_tokens": 24}))


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = dict(os.environ, PROCTOR_MODEL=MODEL, PROCTOR_HARNESS="opencode", HOME="/home/proctor")
    env.update(OpenCode().env({"model": MODEL}, "fixture", "smoke-token", {"gateway": {"bind": "127.0.0.1", "port": server.server_port}}, max_turns=5))
    out = Path("/job/out")
    for round_no in range(2):
        r = subprocess.run(["bash", "/opt/proctor/run.sh", "worker"], env=env, timeout=65)
        parsed = OpenCode().parse(out)
        assert r.returncode == 0 and parsed["subtype"] == "success", (r.returncode, parsed, (out/"worker.stderr").read_text()[-1200:], (out/"worker.jsonl").read_text()[-2000:])
        if round_no == 0:
            assert Path("/work/marker.txt").exists(), (out/"worker.jsonl").read_text()[-4500:]
            assert parsed["tools"] and parsed["session_id"] and Path("/work/marker.txt").read_text() == "verified\n"
            env["PROCTOR_RESUME"] = parsed["session_id"]
        else:
            assert parsed["session_id"] == env["PROCTOR_RESUME"]
    assert len(calls) >= 3
    print(f"PASS: {len(calls)} loopback Responses requests; tool wrote /work/marker.txt; resumed same session. No upstream calls.")
