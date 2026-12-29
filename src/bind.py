"""Bind-by-receipt helpers (no network on import).

The bind nonce binds a predicted.gg agent to this make.fun entry:
``mf1:`` + first 40 chars of lowercase unpadded RFC 4648 base32 of
sha256("makefun predicted bind v1\\n<slug>\\n<account_id>\\n<agent_id>").
Placing the resting order itself lives in setup_agent.py, which only
runs after explicit operator approval.
"""

from __future__ import annotations

import base64
import hashlib

SLUG = "predicted-crypto-week-02"


def bind_nonce(slug: str, makefun_account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{makefun_account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def placeholder_is_pending(doc: dict) -> bool:
    """True only for the explicit not-yet-registered placeholder."""
    return (
        isinstance(doc, dict)
        and doc.get("status") == "PENDING-REGISTRATION"
        and "receipt" not in doc
        and "order" not in doc
    )
