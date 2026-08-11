"""Small dependency-free integration test for the self-hosted API."""

import io
import json
import os
import tempfile
import time


work = tempfile.TemporaryDirectory()
os.environ["GAME_SECRET"] = "test-secret-123456789012345678901234"
os.environ["DATABASE_PATH"] = os.path.join(work.name, "game.db")

from server import app  # noqa: E402


def call(method="GET", body=None, query=""):
    raw = json.dumps(body or {}).encode()
    environ = {
        "PATH_INFO": "/api/online",
        "QUERY_STRING": query,
        "REQUEST_METHOD": method,
        "CONTENT_LENGTH": str(len(raw)) if method == "POST" else "0",
        "wsgi.input": io.BytesIO(raw if method == "POST" else b""),
    }
    result = {}

    def start(status, headers):
        result["status"] = int(status.split()[0])
        result["headers"] = dict(headers)

    result["body"] = json.loads(b"".join(app.application(environ, start)))
    return result


registered = call("POST", {"action": "register", "name": "مانی", "avatar": "🦊"})
assert registered["status"] == 200
player = registered["body"]["player"]
token = registered["body"]["token"]

started = call("POST", {
    "action": "start", "id": player["id"], "token": token, "level": 1, "daily": False
})
assert started["status"] == 200
game_round = started["body"]["round"]
time.sleep(0.75)

submitted = call("POST", {
    "action": "submit", "id": player["id"], "token": token,
    "level": 1, "earned": 100, "roundId": game_round["id"],
})
assert submitted["status"] == 200, submitted

duplicate = call("POST", {
    "action": "submit", "id": player["id"], "token": token,
    "level": 1, "earned": 100, "roundId": game_round["id"],
})
assert duplicate["status"] == 409

state = call(query="player=" + player["id"])
assert state["status"] == 200
assert state["body"]["online"] == 1
assert state["body"]["myRank"] == 1
assert state["body"]["cup"]["myRank"] == 1
assert state["body"]["leaderboard"][0]["score"] == 100

print("self-host API e2e: ok")
