"""Forma de pagamento da proposta, escolhida na calculadora (`inputs.payment_method`).

Cada opção tem o nome do seletor e as partes que o PDF escreve na faixa de pagamento ({pagamento} junta as
partes com " · "; {forma_pagamento} é a primeira e {sinal} a segunda). Com entrada, o restante vai como
segunda parte, para a faixa quebrar em duas linhas quando não cabe em uma.

Proposta sem `payment_method` (salva antes desta opção) segue com os textos de LmSettings
(payment_terms_text e down_payment_text), como sempre saiu.
"""

DEFAULT_PAYMENT = "a_definir"

_REST = "Restante 3 dias antes do evento"

# chave: (nome no seletor, partes no PDF); a ordem é a do seletor
PAYMENT_METHODS: dict[str, tuple[str, list[str]]] = {
    "a_definir": ("A definir", ["Forma de pagamento: a definir"]),
    "pix_a_vista": ("À vista no PIX", ["Forma de pagamento: à vista no PIX"]),
    "entrada_30": ("30% de entrada, restante 3 dias antes do evento", ["Forma de pagamento: 30% de entrada", _REST]),
    "entrada_20": ("20% de entrada, restante 3 dias antes do evento", ["Forma de pagamento: 20% de entrada", _REST]),
    "entrada_50": ("50% de entrada, restante 3 dias antes do evento", ["Forma de pagamento: 50% de entrada", _REST]),
    "boleto": ("Boleto", ["Forma de pagamento: boleto"]),
}


def payment_options() -> list[dict]:
    return [{"key": key, "label": label} for key, (label, _) in PAYMENT_METHODS.items()]


def valid_payment(value) -> bool:
    """Vazio (proposta sem a opção) ou uma das chaves."""
    return value in (None, "") or (isinstance(value, str) and value in PAYMENT_METHODS)


def payment_lines(value) -> list[str] | None:
    """Partes do PDF da opção escolhida; None quando a proposta não tem a opção (vale o texto das configurações)."""
    if value in PAYMENT_METHODS:
        return list(PAYMENT_METHODS[value][1])
    return None


def payment_label(value) -> str | None:
    return PAYMENT_METHODS[value][0] if value in PAYMENT_METHODS else None
