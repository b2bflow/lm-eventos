import re
from decimal import Decimal, ROUND_HALF_UP


def format_brl(value) -> str:
    """12680 -> 'R$ 12.680,00'."""
    amount = Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if amount < 0 else ""
    integer, cents = f"{abs(amount):.2f}".split(".")
    groups = []
    while integer:
        groups.insert(0, integer[-3:])
        integer = integer[:-3]
    return f"{sign}R$ {'.'.join(groups)},{cents}"


CLOCK_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def valid_clock(value) -> bool:
    """Hora no formato do campo de hora da calculadora ("19:00")."""
    return isinstance(value, str) and bool(CLOCK_RE.fullmatch(value))


def format_clock(value: str) -> str:
    """'19:00' -> '19h', '19:30' -> '19h30', '00:00' -> '0h'."""
    hour, minute = value.split(":")
    return f"{int(hour)}h" + ("" if minute == "00" else minute)


def event_time_label(inputs: dict) -> str:
    """Horário do evento salvo na calculadora: início obrigatório e término opcional ("19h às 23h", "19h30").
    Propostas antigas guardavam texto livre em `event_time`; "" = sem horário."""
    start, end = inputs.get("start_time"), inputs.get("end_time")
    if valid_clock(start):
        return f"{format_clock(start)} às {format_clock(end)}" if valid_clock(end) else format_clock(start)
    return str(inputs.get("event_time") or "").strip()[:40]
