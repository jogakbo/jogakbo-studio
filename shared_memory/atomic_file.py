# -*- coding: utf-8 -*-
"""임시 파일을 진짜 파일로 바꿔 끼우기 — 윈도우에서 잠깐 막히면 다시 해 본다.

윈도우는 다른 프로세스가 그 파일을 **읽고 있는 순간**에는 바꿔 끼우기를 거절한다(WinError 5·32).
서버와 디스패처, 백신이 같은 JSON 을 읽으므로 드물게 겹치고, 그때 저장이 통째로 실패했다
(사랑방 대화방 저장, 2026-12-22 로그 점검에서 확인). 겹치는 시간은 수 밀리초라 조금 뒤에 하면 된다.
"""
from __future__ import annotations

import os
import time

WAITS = (0.02, 0.05, 0.1, 0.2, 0.4)      # 다 합쳐 0.8초쯤. 그래도 안 되면 진짜 문제다


def replace(tmp, dst) -> None:
    """os.replace 와 같다. PermissionError 만 몇 번 다시 해 보고, 끝내 안 되면 그대로 올린다."""
    for wait in WAITS:
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, dst)
