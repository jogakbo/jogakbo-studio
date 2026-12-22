"""남의 웹사이트가 로컬 API 를 부르지 못하는지. 서버 모듈을 불러 진짜 소켓으로도 확인한다."""
import ast
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared_memory"))
import origin_guard  # noqa: E402

L = "127.0.0.1:9000"


def p(key=False, **h):
    return origin_guard.problem({k.replace("_", "-"): v for k, v in h.items()}, key)


class Rules(unittest.TestCase):
    def test_own_screen_and_tools_pass(self):
        for h in ({"Host": L}, {}, {"Host": L, "Origin": "http://127.0.0.1:9000"},
                  {"Host": "localhost:9000", "Origin": "http://localhost:9000"},
                  {"Host": "localhost:9000", "Origin": "http://127.0.0.1:5174"},
                  {"Host": "[::1]:9000", "Origin": "http://[::1]:9000"},
                  {"Host": "studio:9000"}, {"Host": "192.168.0.5:9000"},
                  {"Host": L, "Sec_Fetch_Site": "same-origin"},
                  {"Host": L, "Sec_Fetch_Site": "none", "Sec_Fetch_Dest": "document"}):
            self.assertEqual(p(**h), "", h)

    def test_other_sites_blocked(self):
        for o in ("https://evil.example", "null", "file://", "http://127.0.0.1:8080",
                  "http://127.0.0.1.evil.example:9000", "http://localhost.evil.example",
                  "chrome-extension://abc", "http://evil.example:5174", "http://[bad"):
            self.assertTrue(p(Host=L, Origin=o), o)
            self.assertTrue(p(True, Host=L, Origin=o), o)

    def test_tags_without_origin_blocked(self):
        for d in ("image", "script", "iframe", "empty"):
            self.assertTrue(p(Host=L, Sec_Fetch_Site="cross-site", Sec_Fetch_Dest=d), d)
        self.assertEqual(p(Host=L, Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="document"), "")

    def test_rebinding_blocked_without_key(self):
        h = {"Host": "evil.example:9000", "Origin": "http://evil.example:9000"}
        self.assertTrue(p(**h))
        self.assertTrue(p(Host="evil.example"))

    def test_tunnel_with_key_passes(self):
        self.assertEqual(p(True, Host="pc.tail1.ts.net", Origin="https://pc.tail1.ts.net"), "")
        self.assertEqual(p(True, Host="pc.tail1.ts.net:443", Origin="https://pc.tail1.ts.net"), "")
        self.assertTrue(p(True, Host="pc.tail1.ts.net", Origin="https://evil.example"))


class Wiring(unittest.TestCase):
    """server.py 의 _guard·do_OPTIONS 만 떼어 진짜 HTTP 로 부른다(서버를 통째로 띄우지 않는다)."""

    @classmethod
    def setUpClass(cls):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.src = src
        want = {"_guard", "do_OPTIONS", "_foreign", "do_GET", "do_POST", "do_PUT", "do_PATCH", "do_DELETE"}
        got = [n for c in ast.parse(src).body if isinstance(c, ast.ClassDef)
               for n in c.body if isinstance(n, ast.FunctionDef) and n.name in want]
        assert {n.name for n in got} == want, {n.name for n in got}
        ns = {"origin_guard": origin_guard, "ACCESS_KEY": "", "sys": sys}

        def resp(h, code, data):
            h.send_response(code)
            h.send_header("Content-Length", "2")
            h.end_headers()
            h.wfile.write(b"{}")
        ns["_json_resp"] = resp
        exec(compile(ast.Module(got, []), "server.py", "exec"), ns)  # noqa: S102
        cls.reached = []
        body = {k: ns[k] for k in want}
        for v in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            body[f"_route_{v}"] = lambda self, v=v: (cls.reached.append(v), resp(self, 200, {}))
        body["log_message"] = lambda self, *a: None
        cls.srv = HTTPServer(("127.0.0.1", 0), type("H", (BaseHTTPRequestHandler,), body))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, verb, path="/api/projects", **h):
        try:
            r = urlopen(Request(self.url + path, method=verb, headers=h), timeout=5)
            return r.status, r.headers
        except HTTPError as e:
            return e.code, e.headers

    def test_every_verb(self):
        for v in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            self.reached.clear()
            self.assertEqual(self.call(v, Origin="https://evil.example")[0], 403, v)
            self.assertEqual(self.reached, [], v)
            self.assertEqual(self.call(v)[0], 200, v)
            self.assertEqual(self.call(v, Origin=self.url)[0], 200, v)

    def test_preflight_gives_nothing(self):
        code, h = self.call("OPTIONS", Origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertIsNone(h.get("Access-Control-Allow-Origin"))

    def test_no_wildcard_left(self):
        self.assertNotIn('"Access-Control-Allow-Origin"', self.src)


if __name__ == "__main__":
    unittest.main()
