"""Offline, one-request local ACP peer for the transport lifetime test only."""
import json
import sys


def main():
    mode = sys.argv[1:]
    if mode not in [["respond"], ["no-response"]]:
        return 2
    line = sys.stdin.buffer.readline(4097)
    if not line.endswith(b"\n") or len(line) > 4096:
        return 3
    request = json.loads(line)
    if (request.get("jsonrpc") != "2.0" or "id" not in request
            or request.get("method") != "initialize"
            or request.get("params", {}).get("protocolVersion") != 1):
        return 4
    if mode == ["respond"]:
        response = {
            "jsonrpc": "2.0",
            "id": request["id"],
            "result": {
                "protocolVersion": 1,
                "agentInfo": {"name": "local-transport-fixture", "version": "1"},
            },
        }
        sys.stdout.buffer.write(json.dumps(response, separators=(",", ":")).encode() + b"\n")
        sys.stdout.buffer.flush()
    # A clean process exit is evidence that exactly one request was consumed
    # and the parent subsequently closed its actual stdin pipe.
    return 5 if sys.stdin.buffer.read(1) else 0


if __name__ == "__main__":
    raise SystemExit(main())
