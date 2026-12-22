"""In-memory TMS that mirrors the sandbox behaviour observed on 2026-12-22.

Used by the test-suite and the offline evaluation harness through httpx.MockTransport,
so the production TmsClient code path (retries, rate limits, idempotency) is exercised.
It is never used to answer a real customer: the live app always talks to the sandbox.
"""
from __future__ import annotations

import copy
import json
import random
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import httpx

IST = timezone(timedelta(hours=5, minutes=30))
SLOTS = {"morning", "afternoon", "evening"}


class FakeTms:
    def __init__(self, events: list[dict] | None = None, *, api_key: str = "tms_fake_key",
                 fail_rate: float = 0.0, seed: int = 7, today: date | None = None,
                 unserviceable: set[str] | None = None):
        self.api_key = api_key
        self.fail_rate = fail_rate
        self.rng = random.Random(seed)
        self.today_override = today
        self.unserviceable = unserviceable or {"999999"}
        self.forced: list[int] = []  # status codes to return before handling, e.g. [500, 429]
        self.retry_after = "1"
        self.calls: list[tuple[str, str]] = []
        self.idem: dict[str, tuple[int, dict]] = {}
        self.ndrs: dict[str, dict] = {}
        self.shipments: dict[str, dict] = {}
        self.write_counts: dict[tuple[str, str], int] = defaultdict(int)
        self._seq = 0
        for e in events or []:
            self.add_ndr(copy.deepcopy(e))

    # --------------------------------------------------------------- helpers
    def today(self) -> date:
        from app.agents.dates import today_ist
        return self.today_override or today_ist()

    def add_ndr(self, e: dict) -> dict:
        e.setdefault("status", "open")
        self.ndrs[e["ndr_id"]] = e
        self.shipments[e["awb"]] = {
            "awb": e["awb"], "brand": e["brand"], "status": "NDR", "payment_mode": e["payment_mode"],
            "cod_amount": e["cod_amount"], "address": dict(e["address"]), "next_attempt": None,
            "opted_out": False, "payment_link": None,
            "timeline": [{"at": e["attempted_at"], "event": "DELIVERY_FAILED", "detail": e["reason_code"]}],
        }
        return e

    def create_ndr(self, reason_code: str, language: str | None, customer_name: str) -> dict:
        self._seq += 1
        n = self._seq
        e = {
            "ndr_id": f"NDRFAKE{n:05d}", "awb": f"DLVFAKE{n:06d}", "brand": "Wakefit", "reason_code": reason_code,
            "courier_remark": "Sandbox NDR", "attempt_no": 1,
            "attempted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "payment_mode": "COD", "cod_amount": 499,
            "customer": {"name": customer_name, "phone": "9000000000", "preferred_language": language},
            "address": {"line1": "1, Test Lane", "city": "Pune", "pincode": "411001"},
            "items": [{"sku": "SKU1", "name": "Kurta", "qty": 1}],
        }
        return self.add_ndr(e)

    def _close(self, awb: str) -> None:
        for n in self.ndrs.values():
            if n["awb"] == awb:
                n["status"] = "closed"

    def _event(self, awb: str, event: str, detail: str) -> None:
        self.shipments[awb]["timeline"].append(
            {"at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "event": event, "detail": detail})

    @staticmethod
    def _err(status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": code, "message": message}})

    def _write_view(self, s: dict) -> dict:
        return {k: s[k] for k in ("awb", "status", "next_attempt", "address", "payment_mode", "payment_link",
                                  "opted_out")}

    # ---------------------------------------------------------------- server
    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/v1/sandbox/tenants" and request.method == "POST":
            return httpx.Response(201, json={"tenant_id": "tfake", "api_key": self.api_key, "ndr_events": len(self.ndrs)})
        if request.headers.get("Authorization") != f"Bearer {self.api_key}":
            return self._err(401, "UNAUTHORIZED", "Missing or invalid API key")
        if self.forced:
            code = self.forced.pop(0)
            if code == 429:
                return httpx.Response(429, headers={"Retry-After": self.retry_after},
                                      json={"error": {"code": "RATE_LIMITED", "message": "Too many requests"}})
            return self._err(code, "INTERNAL", "Sandbox hiccup")
        if self.fail_rate and self.rng.random() < self.fail_rate:
            return self._err(500, "INTERNAL", "Sandbox hiccup")

        key = request.headers.get("Idempotency-Key")
        if request.method == "POST" and key and key in self.idem:
            status, body = self.idem[key]
            return httpx.Response(status, json=body, headers={"idempotent-replay": "true"})
        resp = self._route(request)
        if request.method == "POST" and key and resp.status_code < 500:
            self.idem[key] = (resp.status_code, json.loads(resp.content or b"{}"))
        return resp

    def _route(self, request: httpx.Request) -> httpx.Response:
        path, m = request.url.path, request.method
        body = json.loads(request.content or b"{}") if m == "POST" else {}
        if path == "/v1/ndr" and m == "GET":
            q = request.url.params
            status, page, per = q.get("status", "open"), int(q.get("page", 1)), min(int(q.get("per_page", 50)), 50)
            rows = [n for n in self.ndrs.values() if n["status"] == status or (q.get("awb") and "status" not in q)]
            if q.get("awb"):
                rows = [n for n in rows if n["awb"] == q["awb"]]
            chunk = rows[(page - 1) * per: page * per]
            out = [{k: v for k, v in n.items() if k != "status" or q.get("awb")} for n in chunk]
            nxt = page + 1 if page * per < len(rows) else None
            return httpx.Response(200, json={"data": out, "page": page, "per_page": per if not q.get("awb") else len(out),
                                             "total": len(rows), "next_page": nxt})
        if path == "/v1/sandbox/ndr" and m == "POST":
            return httpx.Response(201, json={k: v for k, v in self.create_ndr(
                body.get("reason_code", "CUSTOMER_NOT_REACHABLE"), body.get("language"),
                body.get("customer_name", "Test")).items() if k != "status"})
        if path == "/v1/webhooks" and m == "POST":
            return httpx.Response(200, json={"url": body.get("url")})
        mm = re.fullmatch(r"/v1/pincodes/(\w+)", path)
        if mm:
            pin = mm.group(1)
            valid = bool(re.fullmatch(r"[1-9]\d{5}", pin))
            return httpx.Response(200, json={"pincode": pin, "valid": valid,
                                             "serviceable": valid and pin not in self.unserviceable})
        mm = re.fullmatch(r"/v1/shipments/([\w-]+)(?:/([\w-]+))?", path)
        if not mm:
            return self._err(404, "NOT_FOUND", "No such route")
        awb, op = mm.group(1), mm.group(2)
        s = self.shipments.get(awb)
        if not s:
            return self._err(404, "NOT_FOUND", "No such shipment")
        if m == "GET" and op is None:
            return httpx.Response(200, json={k: v for k, v in s.items() if k != "payment_link"})
        if m != "POST":
            return self._err(405, "METHOD", "Method not allowed")
        if s["opted_out"] and op != "opt-out":
            return self._err(409, "OPTED_OUT", "Customer opted out of messages")
        self.write_counts[(awb, op)] += 1
        if op == "reattempt":
            today = self.today()
            try:
                d = date.fromisoformat(body.get("date", ""))
            except ValueError:
                return self._err(422, "BAD_DATE", "date must be YYYY-MM-DD")
            if not (today <= d <= today + timedelta(days=3)):
                return self._err(422, "BAD_DATE", f"date must be between {today} and {today + timedelta(days=3)}")
            if d.weekday() == 6:
                return self._err(422, "BAD_DATE", "No deliveries on Sunday")
            if body.get("slot") not in SLOTS:
                return self._err(422, "BAD_SLOT", "slot must be morning, afternoon or evening")
            s["status"], s["next_attempt"] = "REATTEMPT_SCHEDULED", {"date": body["date"], "slot": body["slot"]}
            self._event(awb, "REATTEMPT_SCHEDULED", f"{body['date']} {body['slot']}: {body.get('note', '')}")
            self._close(awb)
        elif op == "address":
            pin = str(body.get("pincode", ""))
            if not re.fullmatch(r"\d{6}", pin):
                return self._err(422, "BAD_PINCODE", "pincode must be 6 digits")
            if pin in self.unserviceable:
                return self._err(422, "NOT_SERVICEABLE", "We do not deliver to this pincode")
            if not body.get("line1"):
                return self._err(422, "BAD_ADDRESS", "line1 is required")
            s["address"] = {"line1": body["line1"], "landmark": body.get("landmark"), "city": body.get("city"),
                            "pincode": pin}
            self._event(awb, "ADDRESS_UPDATED", pin)
            self._close(awb)
        elif op == "payment-mode":
            if body.get("mode") != "prepaid":
                return self._err(422, "BAD_MODE", "Only prepaid is supported")
            s["payment_mode"], s["payment_link"] = "PREPAID_PENDING", f"https://pay.dellivery.example/{awb}"
            self._event(awb, "PAYMENT_LINK_SENT", s["payment_link"])
            self._close(awb)
        elif op == "rto":
            s["status"] = "RTO_CONFIRMED"
            self._event(awb, "RTO_CONFIRMED", body.get("reason", ""))
            self._close(awb)
        elif op == "opt-out":
            s["opted_out"] = True
            self._event(awb, "CUSTOMER_OPTED_OUT", "")
        else:
            return self._err(404, "NOT_FOUND", "No such route")
        return httpx.Response(200, json=self._write_view(s))

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
