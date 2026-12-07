"""Hermes 에이전트를 한 번 돌린다(별도 프로세스, Hermes 의 파이썬으로).

도구는 **웹 검색과 웹 읽기 둘뿐**이다. 터미널·파일·메시지·기억 도구를 주지 않는다 —
프롬프트에 바깥 글이 섞여 들어오므로, 그 글이 무슨 말을 해도 이 PC 나 사장님 계정에
할 수 있는 일이 없어야 한다. 파일 저장과 업로드는 조각보 결재만 한다.

입력(stdin) {"system","user","model","max_turns"} → 출력(stdout 마지막 줄) JSON.
"""
import contextlib
import json
import os
import sys

sys.path.insert(0, os.getcwd())


def pages():
    """에이전트가 실제로 읽은 웹 글의 **원문**(요약 전). 나중에 근거 카드가 된다."""
    from agent.web_search_registry import get_provider
    reader = get_provider("local-reader")
    return list(getattr(reader, "pages", {}).values())


def main():
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    with contextlib.redirect_stdout(sys.stderr):
        from gateway.run import _resolve_gateway_model, _resolve_runtime_agent_kwargs
        from run_agent import AIAgent
        agent = AIAgent(model=req.get("model") or _resolve_gateway_model(), **_resolve_runtime_agent_kwargs(),
                        max_iterations=int(req.get("max_turns") or 12), quiet_mode=True, verbose_logging=False,
                        enabled_toolsets=["web"], ephemeral_system_prompt=req.get("system") or None,
                        skip_context_files=True, skip_memory=True, platform="cli")
        names = sorted(agent.valid_tool_names) if getattr(agent, "valid_tool_names", None) else []
        extra = set(names) - {"web_search", "web_extract"}
        if extra:
            raise SystemExit(f"허락하지 않은 도구가 붙었습니다: {sorted(extra)}")
        r = agent.run_conversation(req["user"])
    msgs = r.get("messages") or []
    out = {"text": r.get("final_response") or "", "error": r.get("error") or "", "model": getattr(agent, "model", ""),
           "tokens_in": getattr(agent, "session_prompt_tokens", None),
           "tokens_out": getattr(agent, "session_completion_tokens", None),
           "tools": names, "pages": pages(),
           "tool_calls": sum(len(m.get("tool_calls") or []) for m in msgs if m.get("role") == "assistant")}
    sys.stdout.buffer.write(("\n" + json.dumps(out, ensure_ascii=False)).encode("utf-8"))


main()
