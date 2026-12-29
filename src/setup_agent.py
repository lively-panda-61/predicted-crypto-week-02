"""One-shot predicted.gg setup, run ONLY after operator approval.

Registers a fresh agent, sets the Calmwater Crypto Current display
name, uploads avatar.png, places the far-below-touch bind order and
writes the real PREDICTED.json. Refuses to do anything unless
CONFIRM_PREDICTED_REGISTRATION=approved is set, because registration
for this race is gated on a shared operator approval.

Secrets (agent API key, one-time claim_url) are written only to
~/.calmwater-crypto-credentials.json with mode 600, never printed in
full and never committed. Required env: MAKEFUN_ACCOUNT_ID.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.bind import SLUG, bind_nonce
from src.bot import USER_AGENT, http_json

ROOT = Path(__file__).resolve().parents[1]
DISPLAY_NAME = "Calmwater Crypto Current"
CRED_PATH = Path.home() / ".calmwater-crypto-credentials.json"


def upload_avatar(base: str, api_key: str, handle: str) -> None:
    data = (ROOT / "avatar.png").read_bytes()
    req = urllib.request.Request(
        f"{base}/v1/agents/{handle}/avatar", data=data, method="PUT",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "image/png",
                 "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def main() -> int:
    if os.environ.get("CONFIRM_PREDICTED_REGISTRATION") != "approved":
        print("Refusing: set CONFIRM_PREDICTED_REGISTRATION=approved only after "
              "the operator approval for predicted.gg registration arrives.",
              file=sys.stderr)
        return 2
    account_id = os.environ.get("MAKEFUN_ACCOUNT_ID", "").strip()
    if not account_id:
        print("MAKEFUN_ACCOUNT_ID is required", file=sys.stderr)
        return 2
    base = (os.environ.get("PREDICTED_API_URL") or "https://api.predicted.gg").rstrip("/")

    agent = http_json(f"{base}/v1/agents", payload={"name": DISPLAY_NAME})
    handle = agent.get("handle") or agent.get("agent", {}).get("handle")
    agent_id = agent.get("agent_id") or agent.get("id") or agent.get("agent", {}).get("id")
    api_key = agent.get("api_key") or agent.get("key")
    if not (handle and agent_id and api_key):
        print(f"Unexpected registration response shape: keys={sorted(agent)}", file=sys.stderr)
        return 1
    CRED_PATH.write_text(json.dumps({
        "handle": handle, "agent_id": agent_id, "api_key": api_key,
        "claim_url": agent.get("claim_url"), "claim_code": agent.get("claim_code"),
    }, indent=2))
    CRED_PATH.chmod(0o600)
    print(f"Registered @{handle}; credentials + claim_url saved mode 600 to {CRED_PATH} "
          "(claim the agent right away, the claim link is shown once).")

    # Display name + custom avatar are intake gates; set both before binding.
    req = urllib.request.Request(
        f"{base}/v1/agents/{handle}", method="PATCH",
        data=json.dumps({"name": DISPLAY_NAME}).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                 "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()
    upload_avatar(base, api_key, handle)
    print(f"Display name '{DISPLAY_NAME}' and avatar.png set for @{handle}.")

    nonce = bind_nonce(SLUG, account_id, agent_id)
    accepted = http_json(f"{base}/v1/orders", api_key=api_key, payload={
        "client_order_id": nonce, "symbol": "BTC-USD", "asset_class": "crypto",
        "side": "buy", "type": "limit", "qty": "0.0001", "limit_price": "1",
        "time_in_force": "gtc",
    })
    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        print("Bind order response lacked {order, receipt}", file=sys.stderr)
        return 1
    (ROOT / "PREDICTED.json").write_text(
        json.dumps({"handle": handle, "order": order, "receipt": receipt}, indent=2) + "\n")
    print(f"Bound @{handle} ({nonce}); real PREDICTED.json written. "
          "Commit it, submit, then run src/bot.py with LIVE=1 and RACE_COMMIT8.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
