"""Where a record comes from, and what kind of conversation it is.

Record source (one per NDR, derived from ids and import path, nothing extra is stored):
  dataset     one of the 2,000 NDR events of the challenge pack. The TMS sandbox gives every key its own copy with its own
              prefix: row n is NDR<prefix><n> and DLV<prefix><100000 + n - 1>
  evaluation  created for a test and opened through the evaluation API
  sandbox     any other NDR of the TMS sandbox, created on request (POST /v1/sandbox/ndr)
  live        an NDR of a real TMS
  demo        scripts/import_demo.py; only shown when asked for

Conversation scope:
  operational a customer contacted by the sync, the desk or WhatsApp
  simulation  somebody of ours typing as the customer, in the customer chat or the desk's simulator. Real agent, TMS sandbox
  evaluation  the evaluation API. Often a gold scenario being replayed: never a customer interaction
  demo        demo records
"""
from __future__ import annotations

from sqlalchemy import and_, case, func, literal

from app.core.config import get_settings
from app.models.entities import Conversation, NdrEvent, Shipment

SANDBOX_HOSTS = ("d2fx6o52qv8n2b.cloudfront.net",)
ORIGINS = ("dataset", "evaluation", "sandbox", "live", "demo")
SCOPES = {"operational": ("live", "whatsapp"), "simulation": ("simulator",), "evaluation": ("eval",), "demo": ("demo",)}


def is_sandbox() -> bool:
    return any(h in get_settings().tms_base_url for h in SANDBOX_HOSTS)


def scope_of(source: str) -> str:
    return next((k for k, v in SCOPES.items() if source in v), "operational")


def origin_column():
    """SQL expression for the record source; needs NdrEvent and Shipment in the query."""
    awb, ndr = Shipment.awb, NdrEvent.ndr_id
    n_awb, n_ndr = func.length(awb), func.length(ndr)
    dataset = and_(literal(is_sandbox()), awb.like("DLV%"), ndr.like("NDR%"), n_awb == n_ndr + 1, n_awb > 9,
                   func.substr(awb, 1, 3) == "DLV", func.substr(awb, 4, n_awb - 9) == func.substr(ndr, 4, n_ndr - 8),
                   func.substr(awb, n_awb - 5, 3).in_(["100", "101"]))
    return case((NdrEvent.source == "demo", "demo"), (dataset, "dataset"), (NdrEvent.source == "eval", "evaluation"),
                (literal(is_sandbox()), "sandbox"), else_="live")


def conversation_scope(scope: str | None):
    """Condition on Conversation.source; without a scope everything except the demo records."""
    if scope in SCOPES:
        return Conversation.source.in_(SCOPES[scope])
    return Conversation.source != "demo"
