"""测试 cancellable_work：同步请求的 Cancellation。

流程：
1. 后台线程发起长耗时 tools/call（固定 requestId 便于取消）
2. 等待数秒后发送 notifications/cancelled
3. 断言不会收到 "Finished without cancellation" 成功结果

说明：取消须使用已知 requestId，故采用原始 HTTP 而非 SDK 封装。
"""

import argparse
import sys
import threading
import time

import httpx

from common import MCP_HEADERS, MCP_URL, init_http_session, parse_sse_response


def test_cancel(duration: int, wait_seconds: float, request_id: int) -> None:
    client = httpx.Client(headers=MCP_HEADERS, timeout=60.0)
    init_http_session(client)

    messages: list[dict] = []
    worker_error: list[BaseException] = []

    def call_worker() -> None:
        try:
            call_body = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {
                    "name": "cancellable_work",
                    "arguments": {"duration": duration},
                },
            }
            with client.stream("POST", MCP_URL, json=call_body) as resp:
                if resp.status_code != 200:
                    raise AssertionError(f"tools/call failed: HTTP {resp.status_code}")
                messages.extend(parse_sse_response(resp))
        except BaseException as exc:
            worker_error.append(exc)

    # 与取消通知并发：主线程负责发 cancel，工作线程阻塞读 SSE
    thread = threading.Thread(target=call_worker, daemon=True)
    thread.start()
    time.sleep(wait_seconds)

    cancel_resp = client.post(
        MCP_URL,
        json={
            "jsonrpc": "2.0",
            "method": "notifications/cancelled",
            "params": {"requestId": request_id, "reason": "functest"},
        },
    )
    if cancel_resp.status_code not in (200, 202):
        raise AssertionError(f"cancel notification failed: HTTP {cancel_resp.status_code}")
    print(f"sent notifications/cancelled for requestId={request_id}")

    thread.join(timeout=15)
    if thread.is_alive():
        raise AssertionError("cancellable_work call did not finish after cancellation")

    for message in messages:
        if not isinstance(message, dict):
            continue
        if "result" in message:
            content = message["result"].get("content", [])
            text = content[0].get("text") if content else ""
            if text == "Finished without cancellation":
                raise AssertionError("call completed successfully after cancellation")
        if "error" in message:
            # 规范：取消后返回错误而非正常结果
            print("received error response:", message["error"])
            return

    if worker_error:
        print("stream ended with worker error:", worker_error[0])
        return

    if not messages:
        # 也可能直接结束流，不返回最终结果
        print("stream ended without final result (cancelled)")
        return

    raise AssertionError(f"unexpected SSE messages after cancel: {messages!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Functional test for cancellable_work")
    parser.add_argument("--duration", type=int, default=30, help="tool duration seconds")
    parser.add_argument(
        "--wait",
        type=float,
        default=2.0,
        help="seconds to wait before sending cancel notification",
    )
    parser.add_argument("--request-id", type=int, default=42, help="JSON-RPC request id")
    args = parser.parse_args()

    try:
        test_cancel(args.duration, args.wait, args.request_id)
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
