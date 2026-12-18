"""web_api.py — runs the arena's request handler inside the browser (Pyodide).

The page calls call(method, path, body) instead of fetch(); the request goes to the same
handler that `python arena.py` serves over HTTP, so the browser plays by exactly the same
code. Lobbies need a real server (they run in threads) and are not available here."""
import io
import sys

sys.path.insert(0, "/arena")
import arena as A  # noqa: E402

ARENA = A.Arena(["/arena", "/arena/agents"], ["/arena/boards"], [])
_Handler = A.make_handler(ARENA)


class _Request(_Handler):
    def __init__(self, path, body=b""):          # no socket: just the parts the handler reads
        self.path = path
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.code = 200

    def send_response(self, code, message=None):
        self.code = code

    def send_header(self, *a):
        pass

    def end_headers(self):
        pass


def call(method, path, body=""):
    req = _Request(path, body.encode("utf-8") if body else b"")
    (req.do_POST if method == "POST" else req.do_GET)()
    return req.wfile.getvalue().decode("utf-8")
