"""What the judge's calls cost: since block AW, the one ledger of the application
(engine/core/claude.py), shared with the Redactor and with Claude looking at the
cameras; the cap of D3 applies to their sum. Kept for the tools that read it."""
from __future__ import annotations

from engine.core import claude


def spent(conn=None) -> tuple[float, float, int]:
    """(total $, last hour $, requests) of the one ledger."""
    total, hour, n, _ = claude.spent()
    return total, hour, n


def over_cap(conn=None) -> str:
    """'' when the cap leaves room, else the Romanian reason."""
    total, hour, _ = spent()
    if total >= claude.CAP_TOTAL_USD:
        return f"plafonul total de {claude.CAP_TOTAL_USD:.0f} $ e atins"
    if hour >= claude.CAP_HOUR_USD:
        return f"plafonul de {claude.CAP_HOUR_USD:.0f} $ pe oră e atins"
    return ""
