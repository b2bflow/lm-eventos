"""O que foi preenchido na calculadora, resumido para o card do funil (proposta atual do lead)."""
from datetime import timedelta

from sales.formatting import event_time_label
from sales.services.proposal_pdf import VENUE_MAX
from sales.services.quote_calculator import fmt_qty

# Linhas cobradas por área ou comprimento mostram a medida depois do nome ("Palco forrado 12 m²")
MEASURE_UNITS = {"m²": "m²", "metro": "m"}
# Sistema de som, kit: uma unidade é o próprio nome ("Som até 150 pessoas")
SINGLE_UNITS = {"sistema", "kit", "conjunto"}


def _item_label(line: dict) -> str:
    name = str(line.get("name") or line.get("code") or "").strip()
    try:
        qty = float(line.get("qty") or 0)
    except (TypeError, ValueError):
        return name
    unit = str(line.get("unit") or "").strip()
    if unit in MEASURE_UNITS:
        return f"{name} {fmt_qty(qty)} {MEASURE_UNITS[unit]}"
    if qty == 1 and unit in SINGLE_UNITS:
        return name
    return f"{fmt_qty(qty)} {name}"


def proposal_card_details(proposal) -> dict:
    """Datas da proposta (evento, retirada/devolução ou uso), horário e local do evento e os itens, na ordem da
    calculadora. `end` só quando passa de um dia. O período salvo já tem a data do lead quando a calculadora
    não tinha data própria."""
    start = proposal.period_start.date() if proposal.period_start else None
    last = (proposal.period_end - timedelta(days=1)).date() if proposal.period_end else None
    inputs = proposal.inputs or {}
    event_time = event_time_label(inputs)
    venue = str(inputs.get("venue") or "").strip()[:VENUE_MAX]
    return {
        "start": start.isoformat() if start else None,
        "end": last.isoformat() if start and last and last > start else None,
        "event_time": event_time or None,
        "venue": venue or None,
        "items": [label for label in (_item_label(line) for line in proposal.lines or []) if label],
    }
