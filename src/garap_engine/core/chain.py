"""3. Chain: RPC pool, tx simulation, gas, swap/bridge planning."""
from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from typing import Any


def _rpc(url: str, method: str, params: list[Any], timeout: float = 15.0) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - operator-configured RPCs only
        payload = json.loads(resp.read().decode())
    if "error" in payload:
        raise RuntimeError(f"RPC error {method}: {payload['error']}")
    return payload.get("result")


@dataclass
class RPCPool:
    endpoints: list[str]
    _idx: int = 0
    health: dict[str, str] = field(default_factory=dict)

    def call(self, method: str, params: list[Any]) -> Any:
        if not self.endpoints:
            raise RuntimeError("RPC pool is empty")
        last: Exception | None = None
        for _ in range(len(self.endpoints)):
            url = self.endpoints[self._idx % len(self.endpoints)]
            self._idx += 1
            try:
                result = _rpc(url, method, params)
                self.health[url] = "ok"
                return result
            except Exception as exc:  # noqa: BLE001 - fail over to next endpoint
                self.health[url] = f"fail: {exc}"
                last = exc
        raise RuntimeError(f"all RPC endpoints failed for {method}: {last}")

    def block_number(self) -> int:
        return int(self.call("eth_blockNumber", []), 16)

    def gas_price_wei(self) -> int:
        return int(self.call("eth_gasPrice", []), 16)

    def simulate_call(self, tx: dict[str, Any], block: str = "latest") -> Any:
        """eth_call simulation. A revert here must stop the real transaction."""
        return self.call("eth_call", [tx, block])

    def estimate_gas(self, tx: dict[str, Any]) -> int:
        return int(self.call("eth_estimateGas", [tx]), 16)


@dataclass
class SwapPlan:
    chain_id: int
    token_in: str
    token_out: str
    amount_in: int
    min_amount_out: int
    deadline_seconds: int = 600
    slippage_bps: int = 50

    def validate(self) -> None:
        if self.amount_in <= 0:
            raise ValueError("amount_in must be > 0")
        if self.min_amount_out <= 0:
            raise ValueError("min_amount_out must be > 0; zero-floor swaps are refused")
        if not (0 <= self.slippage_bps <= 500):
            raise ValueError("slippage_bps out of sane range (0-500)")
        if self.deadline_seconds <= 0 or self.deadline_seconds > 3600:
            raise ValueError("deadline_seconds must be within 1..3600")


def build_swap_plan(chain_id: int, token_in: str, token_out: str, amount_in: int,
                    quoted_out: int, slippage_bps: int = 50) -> SwapPlan:
    min_out = quoted_out * (10_000 - slippage_bps) // 10_000
    plan = SwapPlan(chain_id, token_in, token_out, amount_in, min_out, slippage_bps=slippage_bps)
    plan.validate()
    return plan
