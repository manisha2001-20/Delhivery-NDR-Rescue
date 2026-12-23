"""Check a public deployment (Render API + Vercel console) against docs/DEPLOYMENT.md section 5.

Read-only except one rejected write. Prints PASS/FAIL per check; exit code 1 if any fails.

    python scripts/deploy_check.py --api https://<api>.onrender.com --web https://<console>.vercel.app
    python scripts/deploy_check.py --api ... --web ... --snapshot before.json     # save state
    (redeploy the API in Render)
    python scripts/deploy_check.py --api ... --web ... --compare before.json      # persistence check

The live sandbox run (check 3 in the doc) stays a separate step: scripts/live_smoke.py --api <api>.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time

import httpx

results: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> bool:
    results.append((ok, name, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    return ok


def wake(c: httpx.Client, api: str) -> None:
    t0 = time.time()
    while time.time() - t0 < 180:  # the free plan sleeps; the first call can take about a minute
        try:
            if c.get(api + "/api/health/live").status_code == 200:
                check(True, "API live", f"{time.time() - t0:.0f} s to answer")
                return
        except httpx.HTTPError:
            pass
        time.sleep(5)
    check(False, "API live", "no 200 from /api/health/live within 180 s")


def state(c: httpx.Client, api: str) -> dict:
    conv = c.get(api + "/api/conversations", params={"page_size": 5}).json()
    ships = c.get(api + "/api/shipments", params={"page_size": 1}).json()
    return {"conversations": conv["total"], "latest_ids": [i["id"] for i in conv["items"]],
            "shipments": ships["total"]}


def web_checks(c: httpx.Client, api: str, web: str, page: httpx.Response) -> None:
    check(page.status_code == 200 and "<div id=\"root\"" in page.text, "Console page served", f"HTTP {page.status_code}")
    deep = c.get(web + "/shipments")
    check(deep.status_code == 200 and "<div id=\"root\"" in deep.text, "Deep links rewritten to the SPA", f"HTTP {deep.status_code}")
    scripts = re.findall(r'src="(/assets/[^"]+\.js)"', page.text)
    bundle = "".join(c.get(web + p).text for p in scripts)
    check(api in bundle, "Console built with this API URL (VITE_API_URL)",
          "found" if api in bundle else f"{api} not in the bundle: set VITE_API_URL and redeploy")

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--web", required=True)
    ap.add_argument("--snapshot", help="save conversation/shipment counts to this file")
    ap.add_argument("--compare", help="compare with a snapshot saved before a redeploy")
    ap.add_argument("--commit", help="the Git commit the API should be running (checked against /api/health)")
    a = ap.parse_args()
    api, web = a.api.rstrip("/"), a.web.rstrip("/")
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        wake(c, api)

        h = c.get(api + "/api/health")
        db = (h.json().get("checks") or {}).get("database") or {} if h.headers.get("content-type", "").startswith("application/json") else {}
        check(h.status_code == 200 and db.get("dialect") == "postgresql",
              "Readiness on PostgreSQL", f"HTTP {h.status_code}, dialect {db.get('dialect')}, revision {db.get('revision')}")
        if a.commit:
            live = (h.json() if h.status_code == 200 else {}).get("commit") or ""
            check(bool(live) and (a.commit.startswith(live) or live.startswith(a.commit)),
                  "API runs the expected commit", f"live {live or 'not reported (deployed before /api/health had it)'}")

        r = c.get(api + "/api/health/live")
        want = ["x-content-type-options", "x-frame-options", "referrer-policy", "x-request-id"]
        missing = [k for k in want if k not in r.headers]
        check(not missing, "Security headers", "missing " + ", ".join(missing) if missing else "all four present")

        check(c.post(api + "/api/sync").status_code == 401, "Write without ops token is refused (401)")
        check(c.post(api + "/api/webhooks/tms", json={"awb": "X"}).status_code == 401,
              "Unauthenticated TMS webhook is refused (401)")
        check(c.post(api + "/api/eval/conversations", json={}).status_code == 422,
              "Evaluation API validates input (422)")

        pre = c.options(api + "/api/metrics/overview",
                        headers={"Origin": web, "Access-Control-Request-Method": "GET"})
        allowed = pre.headers.get("access-control-allow-origin")
        check(pre.status_code == 200 and allowed == web, "CORS allows the console origin",
              f"HTTP {pre.status_code}, allow-origin {allowed!r} (CORS_ORIGINS must equal {web})")
        foreign = c.get(api + "/api/metrics/overview", headers={"Origin": "https://not-the-console.example"})
        check("access-control-allow-origin" not in foreign.headers, "CORS refuses other origins")

        ov = c.get(api + "/api/metrics/overview")
        check(ov.status_code == 200, "Dashboard metrics", f"HTTP {ov.status_code}")
        try:
            s = state(c, api)
            check(True, "Console reads", f"{s['shipments']} shipments, {s['conversations']} conversations")
        except Exception as exc:  # noqa: BLE001
            s = None
            check(False, "Console reads", repr(exc)[:200])

        try:
            page = c.get(web + "/")
        except httpx.HTTPError as exc:
            check(False, "Console page served", f"{web} unreachable ({type(exc).__name__}): deploy the console first")
            page = None
        if page is not None:
            web_checks(c, api, web, page)

        if a.snapshot and s:
            open(a.snapshot, "w", encoding="utf-8").write(json.dumps(s, indent=1))
            print(f"snapshot saved to {a.snapshot}")
        if a.compare and s:
            before = json.load(open(a.compare, encoding="utf-8"))
            kept = s["conversations"] >= before["conversations"] and set(before["latest_ids"]) <= set(
                i["id"] for i in c.get(api + "/api/conversations", params={"page_size": 200}).json()["items"])
            check(kept, "Data persisted across redeploy",
                  f"conversations {before['conversations']} -> {s['conversations']}, shipments {before['shipments']} -> {s['shipments']}")

    failed = [n for ok, n, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed" + (": failed " + "; ".join(failed) if failed else ""))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
