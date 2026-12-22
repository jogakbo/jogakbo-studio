"""다른 웹사이트가 이 PC 의 스튜디오를 부르지 못하게 거른다 (2026-12-22).

이 PC 에서 온 요청은 로그인 없이 통과한다. 그런데 브라우저로 연 남의 웹페이지가 보내는 요청도
"이 PC 에서 온 요청"이다. 그래서 두 가지를 본다.

1. Host — 우리 이름이 아니면 거절한다. 남의 도메인을 127.0.0.1 로 돌려 놓는 공격(DNS rebinding)은
   Origin 과 Host 가 같아서 2번만으로는 못 막는다. 열쇠가 있으면 로그인이 이 일을 대신한다.
2. Origin · Sec-Fetch-Site — 브라우저가 붙이는 "어디서 부르나". 우리 화면이 아니면 거절한다.

브라우저가 아닌 호출(상태 스크립트·텔레그램·curl)은 두 머리말이 없으므로 그대로 지나간다.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# vite 개발 서버. /api 를 넘기면서 Host 를 바꾸므로 Origin 과 Host 가 다르다.
_DEV_PORTS = {5174}


def _split(host: str) -> tuple[str, int | None]:
    try:
        u = urlsplit("//" + host.strip())
        return (u.hostname or "").rstrip(".").lower(), u.port
    except ValueError:
        return "?", None


def _own_name(name: str) -> bool:
    """남이 도메인으로 등록할 수 없는 이름인가. 점 없는 이름은 도커 안의 서비스 이름이다."""
    if not name or name in _LOOPBACK or name.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return "." not in name and name != "?"


def problem(headers, has_key: bool) -> str:
    """거절할 까닭. 괜찮으면 빈 문자열."""
    host, port = _split(headers.get("Host") or "")
    if not has_key and not _own_name(host):
        return "모르는 주소로 들어온 요청입니다. 밖에서 쓰려면 접속 열쇠를 먼저 설정하세요"

    origin = (headers.get("Origin") or "").strip()
    if origin:
        try:
            o = urlsplit(origin)
            name, oport = (o.hostname or "").lower(), o.port
        except ValueError:
            return "다른 웹사이트에서 온 요청입니다"
        default = {"http": 80, "https": 443}.get(o.scheme)
        if default is None:                     # "null", file://, 확장 프로그램
            return "다른 웹사이트에서 온 요청입니다"
        # 터널은 https 를 풀어서 넘기므로 Host 에 포트가 없으면 Origin 쪽 기본값으로 본다.
        if name == host and (oport or default) == (port or default):
            return ""
        if name in _LOOPBACK and host in _LOOPBACK and (
                oport in _DEV_PORTS or (oport or default) == port):
            return ""
        return "다른 웹사이트에서 온 요청입니다"

    # <img>·<script>·<iframe> 은 Origin 을 붙이지 않는다. 주소창에 뜨는 이동(document)만 봐준다.
    if (headers.get("Sec-Fetch-Site") or "").lower() == "cross-site" and \
            (headers.get("Sec-Fetch-Dest") or "").lower() != "document":
        return "다른 웹사이트에서 온 요청입니다"
    return ""
