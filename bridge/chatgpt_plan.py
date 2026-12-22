"""ChatGPT 플랜 연결 — 공식 'Sign in with ChatGPT' 로 구독 사용량을 쓴다.

OpenAI 가 오픈소스·로컬 설치 앱에 열어 둔 경로만 쓴다(2026-12 확인):
https://developers.openai.com/siwc/token-sharing-open-source
비공식 ChatGPT 주소(backend-api)는 쓰지 않는다. 유료·원격 앱으로 내놓으려면 따로 신청해야 한다.

로그인은 **사람이 자기 브라우저에서** 한다. 조각보는 암호를 보지 않는다. 같은 PC 가
아니라 폰 등에서 로그인하면 마지막에 `127.0.0.1` 주소가 열리지 않는데, 그 주소를
그대로 붙여 넣으면 이어진다(finish).

토큰은 저장소 밖 사용자 폴더에 둔다. 로그·화면·주소에 토큰을 싣지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import providers
import atomic_file      # providers 가 shared_memory 를 길에 넣는다

AUTH = "https://auth.openai.com"
AUTHORIZE = f"{AUTH}/api/accounts/authorize"
TOKEN = f"{AUTH}/api/accounts/oauth/token"
API = "https://api.openai.com/v1"
NEED = "chatgpt.tokens.use.direct"
SCOPE = f"openid profile email offline_access resource.invoke {NEED}"
PORTS = (1455, 54321, 54322)
STORE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Jogakbo" / "chatgpt.json"
USAGE_URL = "https://chatgpt.com/settings/usage"

_LOCK = threading.RLock()
_PENDING: dict = {}


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f)
    atomic_file.replace(tmp, STORE)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _form(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read()).get("error")
        except Exception:  # noqa: BLE001
            code = ""
        code = code.get("code") if isinstance(code, dict) else code
        raise providers.ProviderError(f"ChatGPT 로그인 서버 HTTP {e.code} {code or ''}".strip()) from None


# ── 로그인 ──────────────────────────────────────────────────────────────
def start() -> dict:
    """브라우저에서 열 주소를 만든다. 이 PC 에서 열면 자동으로 이어진다."""
    with _LOCK:
        d = _load()
        # 이 PC 의 이름표. 첫 로그인 전에 정해 두고 계속 쓴다(문서 요구).
        if not d.get("host_id"):
            d["host_id"] = f"urn:uuid:{uuid.uuid4()}"
            _save(d)
        verifier = _b64(secrets.token_bytes(48))
        httpd = None
        for port in PORTS:
            try:
                httpd = HTTPServer(("127.0.0.1", port), _Callback)
                break
            except OSError:
                continue
        redirect = f"http://127.0.0.1:{httpd.server_port if httpd else PORTS[0]}/auth/callback"
        _PENDING.clear()
        _PENDING.update(state=_b64(secrets.token_bytes(24)), nonce=_b64(secrets.token_bytes(24)),
                        verifier=verifier, redirect=redirect, at=time.time(),
                        client_id=d.get("client_id") or "", error="")
        q = {"client_id": d.get("client_id") or "dynamic_agent_client",
             "ext_agent_host_id": d["host_id"], "response_type": "code", "redirect_uri": redirect,
             "scope": SCOPE, "resource": API, "state": _PENDING["state"], "nonce": _PENDING["nonce"],
             "code_challenge_method": "S256",
             "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest())}
        if d.get("client_id"):
            q.update({k: v for k, v in (("id_token_hint", d.get("id_token")),
                                        ("login_hint", d.get("email"))) if v})
        else:
            q["agent_name_hint"] = "Jogakbo"
        if httpd:
            threading.Thread(target=_serve, args=(httpd,), daemon=True).start()
        return {"url": f"{AUTHORIZE}?{urllib.parse.urlencode(q)}"}


def _serve(httpd: HTTPServer) -> None:
    httpd.timeout = 5
    end = time.time() + 600
    while time.time() < end and _PENDING.get("state"):
        httpd.handle_request()
    httpd.server_close()


class _Callback(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if not self.path.startswith("/auth/callback"):
            self.send_error(404)
            return
        try:
            finish(self.path)
            msg = "ChatGPT 플랜을 연결했습니다. 이 창을 닫고 조각보로 돌아가세요."
        except Exception as e:  # noqa: BLE001
            msg = f"연결하지 못했습니다: {e}"
        # 오류 문구에 주소에서 온 글자가 섞일 수 있어 HTML 이 아니라 글로 보낸다.
        body = msg.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):     # 주소에 로그인 코드가 있다. 기록하지 않는다
        pass


def _verify_id(token: str, client_id: str, nonce: str) -> dict:
    """ID 토큰의 서명·발급자·대상·만료·nonce 를 확인한다."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    h64, p64, s64 = token.split(".")
    head, body = json.loads(_unb64(h64)), json.loads(_unb64(p64))
    if head.get("alg") != "RS256":
        raise providers.ProviderError("ID 토큰 서명 방식을 알 수 없습니다")
    conf = providers._get(f"{AUTH}/.well-known/openid-configuration", timeout=15)  # noqa: SLF001
    keys = providers._get(conf["jwks_uri"], timeout=15)["keys"]                     # noqa: SLF001
    k = next((k for k in keys if k.get("kid") == head.get("kid")), None)
    if not k:
        raise providers.ProviderError("ID 토큰의 서명 열쇠를 찾지 못했습니다")
    pub = rsa.RSAPublicNumbers(int.from_bytes(_unb64(k["e"]), "big"),
                               int.from_bytes(_unb64(k["n"]), "big")).public_key()
    pub.verify(_unb64(s64), f"{h64}.{p64}".encode(), padding.PKCS1v15(), hashes.SHA256())
    aud = body.get("aud")
    aud = aud if isinstance(aud, list) else [aud]
    if (body.get("iss") != conf["issuer"] or client_id not in aud
            or body.get("exp", 0) < time.time() - 60 or body.get("nonce") != nonce):
        raise providers.ProviderError("ID 토큰이 이번 로그인과 맞지 않습니다")
    return body


def _keep(d: dict, t: dict) -> dict:
    d.update({k: t[k] for k in ("access_token", "refresh_token", "id_token") if t.get(k)})
    d["expires_at"] = time.time() + int(t.get("expires_in") or 3600)
    if t.get("scope"):
        d["scopes"] = t["scope"].split()
    return d


def finish(callback_url: str) -> dict:
    """로그인 뒤 돌아온 주소로 마무리한다. 폰에서 로그인했으면 그 주소를 붙여 넣는다."""
    with _LOCK:
        q = {k: v[0] for k, v in urllib.parse.parse_qs(
            urllib.parse.urlparse(callback_url.strip()).query).items()}
        pend = dict(_PENDING)
        if not pend.get("state") or time.time() - pend["at"] > 900:
            raise providers.ProviderError("진행 중인 로그인이 없습니다 — 처음부터 다시 눌러 주세요")
        if not secrets.compare_digest(q.get("state", "").encode(), pend["state"].encode()):
            raise providers.ProviderError("이번 로그인에서 온 주소가 아닙니다")
        try:
            if q.get("error"):
                raise providers.ProviderError("로그인을 취소했거나 허락하지 않았습니다")
            cid = pend["client_id"] or q.get("client_id") or ""
            if not cid or (pend["client_id"] and q.get("client_id", cid) != cid):
                raise providers.ProviderError("등록 정보가 맞지 않습니다")
            t = _form(TOKEN, {"grant_type": "authorization_code", "client_id": cid,
                              "code": q.get("code", ""), "code_verifier": pend["verifier"],
                              "redirect_uri": pend["redirect"], "resource": API})
            who = _verify_id(t["id_token"], cid, pend["nonce"])
            d = _load()
            if d.get("subject") and d["subject"] != who["sub"]:
                raise providers.ProviderError("전에 연결한 계정과 다릅니다 — 먼저 연결을 끊어 주세요")
            d.update(client_id=cid, subject=who["sub"], email=who.get("email") or "")
            _save(_keep(d, t))
        except Exception as e:
            _PENDING.update(state="", error=str(e)[:200])
            raise
        _PENDING.update(state="", error="")
        return state()


def state() -> dict:
    d = _load()
    return {"connected": bool(d.get("refresh_token")), "email": d.get("email") or "",
            "plan_ok": NEED in (d.get("scopes") or []),
            "pending": bool(_PENDING.get("state")), "error": _PENDING.get("error") or "",
            "usage_url": USAGE_URL}


def logout() -> dict:
    with _LOCK:
        d = _load()
        revoked = not d.get("refresh_token")
        if not revoked:
            try:
                conf = providers._get(f"{AUTH}/.well-known/openid-configuration", timeout=15)  # noqa: SLF001
                _form(conf["revocation_endpoint"], {
                    "token": d["refresh_token"], "token_type_hint": "refresh_token",
                    "client_id": d["client_id"]})
                revoked = True
            except Exception:  # noqa: BLE001
                pass                                  # 아래 revoked=False 로 화면에 알린다
        # 계정을 바꿔 연결할 수 있게 등록 정보도 지운다. PC 이름표는 남긴다.
        _save({"host_id": d.get("host_id")} if d.get("host_id") else {})
        return {**state(), "revoked": revoked}


# ── 호출 ────────────────────────────────────────────────────────────────
def _access() -> str:
    with _LOCK:                       # 갱신 토큰은 쓸 때마다 바뀐다. 둘이 동시에 쓰면 끊긴다
        d = _load()
        if not d.get("refresh_token"):
            raise providers.ProviderError("ChatGPT 에 로그인하지 않았습니다")
        if NEED not in (d.get("scopes") or []):
            raise providers.ProviderError("ChatGPT 플랜 사용을 허락하지 않은 로그인입니다 — 다시 연결해 주세요")
        if time.time() > d.get("expires_at", 0) - 120:
            d = _keep(d, _form(TOKEN, {"grant_type": "refresh_token", "client_id": d["client_id"],
                                       "refresh_token": d["refresh_token"], "resource": API}))
            _save(d)
        return d["access_token"]


def models() -> dict:
    if not state()["connected"]:
        return {"ready": False, "why": "ChatGPT 로 로그인하면 쓸 수 있습니다", "models": []}
    rows = providers._get(f"{API}/models", {"Authorization": f"Bearer {_access()}"}, 15)["models"]  # noqa: SLF001
    return {"ready": True, "why": "", "models": [
        {"id": m["slug"], "label": m.get("display_name") or m["slug"], "available": True}
        for m in rows if m.get("visibility") == "list"]}


_WHY = {"subscription_sharing_usage_limit_exceeded": f"ChatGPT 플랜 한도에 닿았습니다 — {USAGE_URL} 에서 확인",
        "subscription_sharing_user_not_eligible": "이 ChatGPT 계정은 플랜 사용을 나눠 쓸 수 없습니다",
        "subscription_sharing_usage_unavailable": "ChatGPT 가 사용량을 확인하지 못했습니다 — 잠시 뒤 다시"}


def run(model: str, messages: list[dict], extra: dict) -> "providers.Result":
    if not model:
        raise providers.ProviderError("ChatGPT 플랜: 모델을 고르지 않았습니다")
    # temperature·max_output_tokens 는 이 경로가 받지 않는다(문서의 제한 목록). 그래서 안 보낸다.
    body = {"model": model, "store": False, "stream": True,
            "instructions": "\n\n".join(m["content"] for m in messages if m["role"] == "system"),
            "input": [{"role": m["role"], "content": m["content"]}
                      for m in messages if m["role"] != "system"]}
    req = urllib.request.Request(f"{API}/responses", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {_access()}",
                                          "Content-Type": "application/json"})

    def fail(err: dict, status: str = "") -> providers.ProviderError:
        code = str((err or {}).get("code") or "")
        return providers.ProviderError("ChatGPT: " + (_WHY.get(code) or
                                                      f"{status} {code} {str((err or {}).get('message') or '')[:160]}".strip()))
    text: list[str] = []
    try:
        with urllib.request.urlopen(req, timeout=providers.TIMEOUT) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                ev = json.loads(line[5:])
                kind, resp = ev.get("type"), ev.get("response") or {}
                if kind == "response.output_text.delta":
                    text.append(ev.get("delta") or "")
                elif kind == "response.completed":
                    u = resp.get("usage") or {}
                    if not text:
                        raise providers.ProviderError("ChatGPT: 빈 응답")
                    return providers.Result("".join(text), resp.get("model") or model,
                                            u.get("input_tokens"), u.get("output_tokens"), "stop")
                elif kind == "response.incomplete":
                    return providers.Result("".join(text), resp.get("model") or model, None, None, "length")
                elif kind in ("response.failed", "error"):
                    raise fail(resp.get("error") or ev.get("error") or ev)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
        except ValueError:
            d = {}
        raise fail(d.get("error") if isinstance(d.get("error"), dict) else {"message": d.get("detail")},
                   f"HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise providers.ProviderError(f"ChatGPT 연결 실패: {e.reason}") from None
    raise providers.ProviderError("ChatGPT: 답이 끝나기 전에 끊겼습니다")
