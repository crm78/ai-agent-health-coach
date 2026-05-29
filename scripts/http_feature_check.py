"""对运行中的 uvicorn 或本地 TestClient 做全路由冒烟（项目根：python scripts/http_feature_check.py）。"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Callable

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

LIVE = os.getenv("HTTP_CHECK_BASE", "http://127.0.0.1:8080").rstrip("/")
THREAD = "e2e-http-check"
CHAT_TIMEOUT = int(os.getenv("HTTP_CHECK_CHAT_TIMEOUT", "120"))


def _req(
    method: str,
    url: str,
    *,
    data: dict | None = None,
    timeout: float = 15,
) -> tuple[int, Any]:
    body = None
    headers = {}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            return resp.status, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return resp.status, raw


def run_live() -> dict[str, str]:
    results: dict[str, str] = {}
    base = LIVE

    def ok(name: str, cond: bool, detail: str = "") -> None:
        results[name] = "OK" + (f" {detail}" if detail else "") if cond else f"FAIL {detail}"

    try:
        code, j = _req("GET", f"{base}/health", timeout=5)
        ok("GET /health", code == 200 and isinstance(j, dict) and j.get("status") == "ok", str(j))
    except Exception as e:
        results["GET /health"] = f"FAIL {e!r}"
        return results

    try:
        code, j = _req("GET", f"{base}/api", timeout=5)
        ok("GET /api", code == 200 and isinstance(j, dict) and j.get("mode") == "full", str(j)[:80])
    except Exception as e:
        results["GET /api"] = f"FAIL {e!r}"

    for path, desc in [
        (f"{base}/api/profile?thread_id={THREAD}", "GET /api/profile"),
        (f"{base}/api/profile/stats?thread_id={THREAD}", "GET /api/profile/stats"),
        (f"{base}/api/checkin?thread_id={THREAD}&days=7", "GET /api/checkin"),
        (f"{base}/api/checkin/today?thread_id={THREAD}", "GET /api/checkin/today"),
        (f"{base}/api/checkin/dashboard?thread_id={THREAD}", "GET /api/checkin/dashboard"),
        (f"{base}/api/checkin/progress?thread_id={THREAD}&days=7", "GET /api/checkin/progress"),
    ]:
        try:
            code, j = _req("GET", path, timeout=15)
            ok(desc, code == 200, f"code={code}")
        except Exception as e:
            results[desc] = f"FAIL {e!r}"

    try:
        code, j = _req(
            "POST",
            f"{base}/api/profile",
            data={"thread_id": THREAD, "nickname": "e2e昵称"},
            timeout=15,
        )
        ok(
            "POST /api/profile",
            code == 200 and isinstance(j, dict) and "profile" in j,
            str(j)[:100] if j else "",
        )
    except Exception as e:
        results["POST /api/profile"] = f"FAIL {e!r}"

    try:
        code, j = _req(
            "POST",
            f"{base}/api/checkin",
            data={
                "thread_id": THREAD,
                "entry_type": "water",
                "note": "e2e 喝水记录",
            },
            timeout=15,
        )
        ok("POST /api/checkin", code == 200 and isinstance(j, dict) and j.get("ok") is True, str(j))
    except Exception as e:
        results["POST /api/checkin"] = f"FAIL {e!r}"

    try:
        code, body = _req("POST", f"{base}/api/sms/send", data={"phone": "123"}, timeout=10)
        ok("POST /api/sms/send (校验)", code == 422, f"code={code}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        ok("POST /api/sms/send (校验)", e.code == 422, body[:80])
    except Exception as e:
        results["POST /api/sms/send (校验)"] = f"FAIL {e!r}"

    try:
        code, body = _req(
            "POST",
            f"{base}/api/sms/verify",
            data={"phone": "13800138000", "code": "000000"},
            timeout=10,
        )
        ok("POST /api/sms/verify", code == 200, str(body)[:120])
    except Exception as e:
        results["POST /api/sms/verify"] = f"FAIL {e!r}"

    try:
        code, j = _req(
            "POST",
            f"{base}/api/chat",
            data={"query": "只回复两个字：在线", "thread_id": THREAD},
            timeout=float(CHAT_TIMEOUT),
        )
        ans = ""
        if isinstance(j, dict):
            ans = (j.get("answer") or j.get("response") or "")[:200]
        bad = "服务暂时不可用" in ans or "请提供问题" in ans
        ok(
            "POST /api/chat (LLM)",
            code == 200 and bool(ans.strip()) and not bad,
            repr(ans[:80]),
        )
    except Exception as e:
        results["POST /api/chat (LLM)"] = f"FAIL {e!r}"

    try:
        code, j = _req(
            "POST",
            f"{base}/chat",
            data={"query": "只回复：别名", "thread_id": THREAD},
            timeout=float(CHAT_TIMEOUT),
        )
        ans = ""
        if isinstance(j, dict):
            ans = (j.get("answer") or "")[:200]
        ok("POST /chat", code == 200 and bool(ans.strip()), repr(ans[:60]))
    except Exception as e:
        results["POST /chat"] = f"FAIL {e!r}"

    return results


def run_testclient() -> dict[str, str]:
    from fastapi.testclient import TestClient

    import app.main as main_mod

    results: dict[str, str] = {}

    def ok(name: str, cond: bool, detail: str = "") -> None:
        results[name] = "OK" + (f" {detail}" if detail else "") if cond else f"FAIL {detail}"

    with TestClient(main_mod.app) as c:
        r = c.get("/health")
        ok("TC GET /health", r.status_code == 200, r.json())
        r = c.post("/api/chat", json={"query": "回复一个字：测", "thread_id": THREAD})
        j = r.json()
        ans = j.get("answer") or ""
        ok("TC POST /api/chat", r.status_code == 200 and len(ans) > 0, repr(ans[:60]))
    return results


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    print(f"目标: {LIVE}（连接失败则改用 TestClient + lifespan）\n")
    try:
        urllib.request.urlopen(LIVE + "/health", timeout=2)
        results = run_live()
        mode = "live"
    except Exception as e:
        print(f"无法连接 {LIVE}/health: {e!r}\n改用 TestClient。\n")
        results = run_testclient()
        mode = "testclient"

    failed = [k for k, v in results.items() if v.startswith("FAIL")]
    for k, v in sorted(results.items()):
        print(f"{k}: {v}")
    print(f"\n模式: {mode}  失败数: {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
