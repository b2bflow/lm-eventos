"""PDF da proposta comercial, desenhado a partir de um modelo editável (Configurações > Modelos de proposta).

Um modelo é uma lista de páginas; cada página tem uma imagem de fundo (as páginas exportadas do Canva em
`sales/pdf_assets/canva/<modelo>/pagina<N>.jpg`, ver `devtools/build_canva_pages.py`, ou uma imagem enviada
no editor) e camadas por cima: textos com campos da calculadora ({cliente}, {total}... ver FIELDS), imagens,
formas e a lista de itens da proposta. Os modelos padrão (proposal_defaults.default_template) reproduzem os
três do Canva da LM: porta e produto único usam o de estrutura; corporativo o corporativo; social o de
casamento (evento social que não é casamento usa o texto genérico da missão: ver is_wedding).

Incluso, não incluso, equipe, local, horário e condições podem ser marcados e desmarcados na calculadora
(`inputs.pdf_lines`; a lista com o padrão de cada linha volta na prévia como `pdf_lines`). Os textos editados
numa proposta (proposal_texts) trocam os valores dos campos e os blocos da lista de itens.

Se os itens não cabem no quadro, a lista diminui até caber (ITEM_SCALES); um texto com "diminuir para caber"
encolhe até caber na caixa (até MIN_FIT). Linha de texto que só tem campos vazios some ("Desconto: {desconto}"
sem desconto). Um texto com `grow` (o cabeçalho do orçamento) que tem mais linhas do que cabem na caixa deixa
a última no lugar e sobe até `grow` pt antes de diminuir; com `split`, uma linha que encolheria para menos de
SPLIT_MIN do tamanho vai para linhas separadas nos " · " (a forma de pagamento).

Valores dos itens: só aparecem com `inputs.show_item_prices` (desligado por padrão). Ligado, cada item
sai com quantidade, preço unitário e subtotal (o preço editado na proposta, se houver), e um bloco de
valores mostra itens, serviços, nota e ajustes antes do total.

`build_pdf_context` e o desenho são puros (testáveis sem banco): o modelo e o leitor de imagens chegam como
parâmetro. ReportLab não depende de bibliotecas nativas (WeasyPrint exigiria GTK/Pango na imagem de deploy).
O editor do painel (FrontEnd proposal-editor/layout.ts) repete as mesmas contas de quebra de linha e de
encolher para mostrar a página igual ao PDF: mudou aqui, mude lá.
"""
import re
from collections import OrderedDict
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from reportlab import rl_config
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas

from sales.formatting import event_time_label, format_brl
from sales.payment import payment_lines
from sales.services.proposal_defaults import (  # noqa: F401 (MISSION_* importados por quem usava daqui)
    ITEM_LABELS, ITEM_PARTS, MISSION_CASAMENTO, MISSION_CORPORATIVO, MISSION_ESTRUTURA, MISSION_SOCIAL, MODE_MODELS,
    PAGE_SIZE, default_template, is_wedding, mission_text,
)

# As páginas do Canva entram como JPEG (~1,4 MB por PDF). Com ASCII85 ligado (padrão do ReportLab), cada
# byte passa por um laço em Python puro (sem o acelerador em C): segundos de CPU por PDF em produção,
# segurando os outros pedidos. Sem ele o JPEG vai binário no PDF, como é o normal.
rl_config.useA85 = 0

ASSETS = Path(__file__).resolve().parent.parent / "pdf_assets"
CANVA = ASSETS / "canva"
VENUE_MAX = 100  # local do evento digitado na calculadora (a linha "Local" do PDF encolhe para caber)
PAGE = PAGE_SIZE

MODE_TITLES = {
    "porta": "Locação de estrutura",
    "corporativo": "Evento corporativo",
    "social": "Evento social",
    "produto_unico": "Locação de equipamento",
    "show": "Show",
}
# Modos de evento (data do evento, mais de um dia, nota fiscal opcional): show é calculado como o corporativo
EVENT_MODES = ("corporativo", "social", "show")


BLOCK_ORDER = OrderedDict(
    (key, ITEM_LABELS[key]) for key in ("estrutura", "palco", "som", "iluminacao", "video", "outros")
)

# Custos operacionais que aparecem como serviço da equipe
TEAM_COSTS = OrderedDict([
    ("montagem", "Montagem"),
    ("desmontagem", "Desmontagem"),
    ("adicional_noturno", "Desmontagem na mesma noite"),
    ("tecnico_som", "Técnico de som"),
    ("tecnico_banda", "Técnico de banda"),
    ("tecnico_luz", "Técnico de luz"),
    ("dj", "DJ"),
])

# Linhas de "Incluso" e "Não está incluso" que podem ir na página de orçamento (chave -> texto). A regra de
# build_pdf_context marca as do caso; a calculadora marca e desmarca qualquer uma (inputs.pdf_lines).
INCLUDED_LINES = OrderedDict([
    ("transporte", "Transporte, carga e descarga em Goiânia"),
    ("entrega_local", "Entrega e retirada no local"),
    ("deslocamento", "Deslocamento até o local do evento"),
    ("montagem", "Montagem e desmontagem"),
    ("alimentacao", "Alimentação da equipe"),
    ("tecnico_led", "Técnico do painel de LED"),
    ("projeto", "Projeto"),
    ("forracao", "Forração do palco"),
    ("nota_fiscal", "Nota fiscal"),
])
NOT_INCLUDED_LINES = OrderedDict([
    ("montagem", "Montagem e desmontagem"),
    ("transporte", "Transporte: retirada e devolução pelo cliente na LM"),
    ("alimentacao", "Alimentação da equipe"),
    ("forracao", "Forração"),
    ("projeto", "Projeto"),
    ("deslocamento", "Deslocamento fora de Goiânia"),
    ("nota_fiscal", "Nota fiscal"),
])
PDF_LINE_GROUPS = ("equipe", "incluso", "nao_incluso", "info")

NUMBER_WORDS = {1: "um", 2: "dois", 3: "três", 4: "quatro", 5: "cinco", 6: "seis", 7: "sete", 8: "oito",
                9: "nove", 10: "dez", 15: "quinze", 30: "trinta"}

MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro")


def _day(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        text = value[:10]
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
    return None


def _fmt_day(value) -> str:
    day = _day(value)
    return day.strftime("%d/%m/%Y") if day else "a definir"


def _long_day(value) -> str:
    day = _day(value)
    return f"{day.day:02d} de {MONTHS[day.month - 1]} de {day.year}" if day else ""


def _event_end(inputs: dict, start) -> date | None:
    """Último dia do evento de mais de um dia (calculadora: chave "mais de um dia" + fim); None = um dia só."""
    first, last = _day(start), _day(inputs.get("end_date"))
    return last if first and last and last > first else None


def _event_time(inputs: dict, qualification: dict) -> str:
    """Horário do evento: o da calculadora (início e término) ou o que a IA coletou na qualificação."""
    value = event_time_label(inputs) or qualification.get("horario") or qualification.get("horario_evento")
    return str(value).strip()[:40] if value and str(value).strip() else "a definir"


def _event_venue(inputs: dict, customer: dict, qualification: dict) -> str:
    """Local do evento: o da calculadora (opcional), o do lead ou o que a IA coletou na qualificação."""
    for value in (inputs.get("venue"), customer.get("venue"), qualification.get("local")):
        if value and str(value).strip():
            return str(value).strip()[:VENUE_MAX]
    return "a definir"


def _fmt_period(start, end: date | None) -> str:
    return f"{_fmt_day(start)} a {_fmt_day(end)}" if end else _fmt_day(start)


def _cover_day(value, model: str) -> str:
    """Data da capa (o dia em que a proposta é emitida), no estilo do Canva: "23 DE JULHO" (corporativo e
    estrutura) ou "15/AGOSTO/2026" (casamento). A data do evento fica na página do orçamento."""
    day = _day(value)
    if not day:
        return ""
    month = MONTHS[day.month - 1].upper()
    if model == "casamento":
        return f"{day.day:02d}/{month}/{day.year}"
    return f"{day.day:02d} DE {month}"


METERS = "mts"  # metro no PDF (pedido do João): "10 mts Passa-cabo", "Torre Q30 5 mts"
# Medida em metros no nome do item ("Torre Q30 5 m", "Gol 3x4 m", "Cabo 10m"); não pega m², m³ nem mm
METERS_RE = re.compile(r"(\d)\s?m(?![\w²³])")


def _meters(text: str) -> str:
    return METERS_RE.sub(rf"\1 {METERS}", text or "")


def _qty(value, unit: str) -> str:
    number = float(value or 0)
    text = f"{int(number):02d}" if number.is_integer() else f"{number:g}".replace(".", ",")
    if unit in ("m²", "metro"):
        return f"{text} {'m²' if unit == 'm²' else METERS}"
    return text


def _validity_text(days: int, valid_until) -> str:
    words = NUMBER_WORDS.get(days)
    span = f"{days:02d} ({words}) dias" if words else f"{days} dias"
    until = f", até {_fmt_day(valid_until)}" if valid_until else ""
    return f"Esta proposta tem validade de {span}{until}."


# Propostas salvas antes do microfone da banda ter nome próprio: a linha é reconhecida pela observação
LEGACY_LINE_NAMES = {("som_mic_sem_fio", "Voz e violão"): "Microfone sem fio (voz e violão)"}


def build_pdf_context(proposal: dict, customer: dict, settings: dict, valid_until=None,
                      issued_at: datetime | None = None) -> dict:
    """Dados da proposta já formatados para o PDF (sem banco: recebe dicionários)."""
    issued_at = issued_at or datetime.utcnow()
    inputs = proposal.get("inputs") or {}
    qualification = customer.get("qualification") or {}
    mode = proposal.get("mode")
    lines = proposal.get("lines") or []
    costs = proposal.get("costs") or []
    codes = {line.get("code") for line in lines}
    cost_codes = {c.get("code") for c in costs}

    show_prices = bool(inputs.get("show_item_prices"))
    periods = int(proposal.get("periods") or 1)

    # Itens por bloco; peças de um kit (gol, grid) aparecem como a estrutura montada
    blocks: "OrderedDict[str, OrderedDict]" = OrderedDict((key, OrderedDict()) for key in BLOCK_ORDER)
    for line in lines:
        block = line.get("block") if line.get("block") in blocks else "outros"
        subtotal = float(line.get("subtotal") or 0)
        if line.get("kit"):
            kit = blocks[block].setdefault(f"kit:{line['kit']}", {"qty": 1, "unit": "unidade", "name": line["kit"],
                                                                  "subtotal": 0.0, "unit_price": None})
            kit["subtotal"] += subtotal
            continue
        # Kit / conjunto de som: o cliente vê as peças ("04 Caixa de som ativa"), não o nome do kit (a não ser
        # que o kit esteja marcado para sair pelo nome). Com preço por item, as peças saem numa linha só com o
        # preço do kit.
        if line.get("components") and not line.get("show_name"):
            kits = float(line.get("qty") or 1)
            if show_prices:
                pieces = ", ".join(f"{_qty(float(c.get('qty') or 0) * kits, c.get('unit') or 'unidade')} {c.get('name')}"
                                   for c in line["components"])
                blocks[block][f"set:{len(blocks[block])}"] = {"text": pieces, "qty": 1, "unit": "unidade",
                                                              "subtotal": subtotal, "unit_price": None}
                continue
            for c in line["components"]:
                entry = blocks[block].setdefault((c.get("code"), c.get("name"), None), {
                    "qty": 0, "unit": c.get("unit") or "unidade", "name": c.get("name"), "subtotal": 0.0,
                    "unit_price": None})
                entry["qty"] += float(c.get("qty") or 0) * kits
            continue
        # Só soma linhas do mesmo item, com o mesmo nome e preço: o microfone da banda não some dentro dos
        # extras e "cada x quantidade" sempre bate com o subtotal
        name = LEGACY_LINE_NAMES.get((line.get("code"), line.get("note")), line.get("name"))
        key = (line.get("code"), name, line.get("unit_price"))
        entry = blocks[block].setdefault(key, {"qty": 0, "unit": line.get("unit") or "unidade", "name": name,
                                               "subtotal": 0.0, "unit_price": line.get("unit_price")})
        entry["qty"] += float(line.get("qty") or 0)
        entry["subtotal"] += subtotal

    def item_text(v: dict) -> str:
        if v.get("text"):
            return f"{_meters(v['text'])}: {format_brl(v['subtotal'])}"
        text = f"{_qty(v['qty'], v['unit'])} {_meters(v['name'])}"
        if not show_prices:
            return text
        unit_price = v["unit_price"] if v["unit_price"] is not None else v["subtotal"]
        if float(v["qty"]) == 1 and periods == 1:
            return f"{text}: {format_brl(v['subtotal'])}"
        weeks = f" x {periods} semanas" if periods > 1 else ""
        per = {"m²": "o m²", "metro": "o metro"}.get(v["unit"], "cada")
        return f"{text}: {format_brl(unit_price)} {per}{weeks} = {format_brl(v['subtotal'])}"

    block_list = [
        {"title": BLOCK_ORDER[key], "items": [item_text(v) for v in items.values()]}
        for key, items in blocks.items() if items
    ]

    # Linhas da página de orçamento que a calculadora deixa marcar e desmarcar: cada uma tem um padrão (a regra
    # abaixo) e `inputs.pdf_lines` ({"grupo.chave": true/false}) troca o que a pessoa mudou
    choices = inputs.get("pdf_lines") if isinstance(inputs.get("pdf_lines"), dict) else {}
    pdf_lines: list[dict] = []

    def pick(group: str, key: str, text: str, default: bool) -> bool:
        full = f"{group}.{key}"
        selected = choices[full] if isinstance(choices.get(full), bool) else default
        pdf_lines.append({"group": group, "key": full, "text": text, "default": default, "selected": selected})
        return selected

    team = []  # (chave, texto) dos serviços da equipe cobrados na proposta
    both = {"montagem", "desmontagem"} <= cost_codes
    if both:
        team.append(("montagem_desmontagem", "Montagem e desmontagem"))
    for code, label in TEAM_COSTS.items():
        if code in cost_codes and not (both and code in ("montagem", "desmontagem")):
            team.append((code, label))
    for cost in costs:
        if cost.get("code") == "mao_de_obra_avulsa":
            team.append(("mao_de_obra_avulsa", cost.get("name") or "Montagem"))
    team = [text for key, text in team if pick("equipe", key, text, True)]
    if team:
        block_list.append({"title": "Equipe", "items": team})

    with_invoice = bool(proposal.get("with_invoice"))
    included_defaults = {
        "transporte": bool(cost_codes & {"carga", "descarga", "frete"}),
        "entrega_local": "entrega_praticavel" in cost_codes,
        "deslocamento": "frete_manual" in cost_codes,
        "montagem": False,
        "alimentacao": "alimentacao" in cost_codes,
        "tecnico_led": "video_led_social" in codes,
        "projeto": "projeto" in cost_codes,
        "forracao": "palco_forrado" in codes,
        "nota_fiscal": with_invoice,
    }
    included = [text for key, text in INCLUDED_LINES.items() if pick("incluso", key, text, included_defaults[key])]

    not_included_defaults = {
        "montagem": mode == "porta" or (mode == "produto_unico" and not inputs.get("assembly")),
        "transporte": mode == "porta" or (mode == "produto_unico" and inputs.get("delivery") != "entrega"),
        "alimentacao": False,
        "forracao": mode != "produto_unico" and "palco_forrado" not in codes,
        "projeto": "projeto" not in cost_codes and mode != "produto_unico",
        "deslocamento": "frete_manual" not in cost_codes,
        "nota_fiscal": not with_invoice and mode in EVENT_MODES,
    }
    not_included = []
    for key, text in NOT_INCLUDED_LINES.items():
        if key == "montagem" and mode == "produto_unico":
            text = "Montagem"  # produto único: montagem avulsa, sem desmontagem
        if pick("nao_incluso", key, text, not_included_defaults[key]):
            not_included.append(text)

    event_day = inputs.get("event_date") or customer.get("event_date") or proposal.get("period_start")
    event_end = _event_end(inputs, event_day) if mode in EVENT_MODES else None
    delivery = ""  # produto único: "Entrega no local" ou "Retirada na LM" (desmarcável)
    if mode == "porta":  # retirada e devolução na LM: fica no "Local" quando for o caso
        header = [f"Retirada: {_fmt_day(inputs.get('pickup_date') or proposal.get('period_start'))}"
                  f" · Devolução: {_fmt_day(inputs.get('return_date'))}"]
    elif mode == "produto_unico":
        use = f"Data de uso: {_fmt_day(inputs.get('event_date') or proposal.get('period_start'))}"
        if inputs.get("end_date"):
            use += f" · Devolução: {_fmt_day(inputs.get('end_date'))}"
        header = [use]
        delivery = "Entrega no local" if inputs.get("delivery") == "entrega" else "Retirada na LM"
        if pick("info", "entrega", delivery, True):
            header.append(delivery)
        else:
            delivery = ""
    else:
        header = [f"Data do evento: {_fmt_period(event_day, event_end)}"]
    # Local e horário do evento em todos os modos ("a definir" quando a calculadora e o lead não têm)
    venue, event_time = _event_venue(inputs, customer, qualification), _event_time(inputs, qualification)
    if not pick("info", "local", f"Local: {venue}", True):
        venue = ""
    if not pick("info", "horario", f"Horário: {event_time}", True):
        event_time = ""
    header += [line for line, value in ((f"Local: {venue}", venue), (f"Horário: {event_time}", event_time)) if value]

    price_summary = []
    if show_prices:
        price_summary.append(f"Itens: {format_brl(proposal.get('items_total') or 0)}")
        if proposal.get("costs_total"):
            price_summary.append(f"Serviços e operação: {format_brl(proposal['costs_total'])}")
        margin_value = (proposal.get("items_total") or 0) + (proposal.get("costs_total") or 0)
        if proposal.get("margin_pct"):
            price_summary.append(f"Margem: {format_brl(margin_value * proposal['margin_pct'])}")
        if proposal.get("invoice_value"):
            price_summary.append(f"Nota fiscal: {format_brl(proposal['invoice_value'])}")
        if proposal.get("discount"):
            price_summary.append(f"Desconto: -{format_brl(proposal['discount'])}")
        if proposal.get("manual_adjustment"):
            adjustment = proposal["manual_adjustment"]
            price_summary.append(f"Ajuste: {'-' if adjustment < 0 else '+'}{format_brl(abs(adjustment))}")

    model = MODE_MODELS.get(mode, "estrutura")
    wedding = is_wedding(mode, inputs, customer.get("celebration_type"))
    title = "Casamento" if wedding else MODE_TITLES.get(mode, "Proposta")
    validity_days = int(settings.get("proposal_validity_days") or 5)
    invoice_note = "Valor sem nota fiscal." if not with_invoice and mode in EVENT_MODES else None
    if invoice_note and not pick("info", "sem_nota", invoice_note, True):
        invoice_note = None
    validity = _validity_text(validity_days, valid_until)
    if not pick("info", "validade", validity, True):
        validity = None
    cancellation = settings.get("cancellation_text") or "Condições de cancelamento a combinar."
    if not pick("info", "cancelamento", cancellation, True):
        cancellation = None
    # Forma de pagamento escolhida na calculadora; proposta antiga, sem a opção, fica com o texto das configurações
    payment = payment_lines(inputs.get("payment_method")) or [
        p for p in (settings.get("payment_terms_text") or "Forma de pagamento a combinar.",
                    settings.get("down_payment_text") or "Sinal a combinar.") if p]
    mission = mission_text(mode, wedding=wedding)
    total_label = "INVESTIMENTO" if mode == "social" else "CUSTO TOTAL"
    cover_name = (customer.get("name") or customer.get("company") or "").upper()

    if mode == "porta":
        main_day = _fmt_day(inputs.get("pickup_date") or proposal.get("period_start"))
    elif mode == "produto_unico":
        main_day = _fmt_day(inputs.get("event_date") or proposal.get("period_start"))
    else:
        main_day = _fmt_period(event_day, event_end)
    if mode == "porta":
        return_day = _fmt_day(inputs.get("return_date"))
    elif mode == "produto_unico" and inputs.get("end_date"):
        return_day = _fmt_day(inputs.get("end_date"))
    else:
        return_day = ""

    def money(key: str) -> str:
        return format_brl(proposal[key]) if proposal.get(key) else ""

    # Campos que o modelo do PDF usa entre chaves ({cliente}); a lista com nomes e grupos está em FIELDS. Os
    # textos editados na proposta (proposal_texts.apply_texts) trocam os valores daqui.
    fields = {
        "cliente": customer.get("name") or customer.get("company") or "",
        "nome_capa": cover_name,
        "empresa": customer.get("company") or "",
        "tipo_celebracao": customer.get("celebration_type") or "",
        "titulo": title,
        "data_evento": main_day,
        "local": venue,
        "horario": event_time,
        "data_retirada": main_day if mode == "porta" else "",
        "data_devolucao": return_day,
        "data_uso": main_day if mode == "produto_unico" else "",
        "entrega": delivery,
        "cabecalho": "\n".join(header),
        "total": format_brl(proposal.get("total")),
        "rotulo_total": total_label,
        "total_itens": format_brl(proposal.get("items_total") or 0),
        "total_servicos": money("costs_total"),
        "desconto": money("discount"),
        "valor_nota_fiscal": money("invoice_value"),
        "resumo_valores": "\n".join(price_summary),
        "data_validade": _fmt_day(valid_until) if valid_until else "",
        "dias_validade": str(validity_days),
        "incluso": " · ".join(included),
        "nao_incluso": " · ".join(not_included),
        "data_emissao_extenso": _long_day(issued_at),
        "versao": str(proposal.get("version") or 1),
    }
    context = {
        "client_name": customer.get("name") or customer.get("company") or "Cliente",
        "company": customer.get("company") if customer.get("name") else None,
        "issued_at": _long_day(issued_at),
        "model": model,
        "variant": proposal_variant(mode, customer.get("celebration_type"), inputs),
        # Capa de todos os modelos: nome do cliente e data de emissão; a data do evento vai na página 4
        "cover_name": cover_name,
        "cover_date": _cover_day(issued_at, model),
        "issued_day": _fmt_day(issued_at),
        "mission": mission,
        "total_label": total_label,
        "version": proposal.get("version") or 1,
        "title": title,
        "mode": mode,
        "header": header,
        "blocks": block_list,
        "included": included,
        "not_included": not_included,
        "payment": payment,
        "total": format_brl(proposal.get("total")),
        "price_summary": price_summary,
        "invoice_note": invoice_note,
        "validity": validity,
        "cancellation": cancellation,
        # O que a calculadora mostra para marcar e desmarcar (grupo, chave, texto, padrão e se vai no PDF)
        "pdf_lines": pdf_lines,
        "fields": {**fields, "data_capa": _cover_day(issued_at, "corporativo"),
                   "data_capa_completa": _cover_day(issued_at, "casamento")},
    }
    return sync_fields(context)


def sync_fields(context: dict) -> dict:
    """Campos que repetem textos do contexto (cabeçalho, pagamento, condições, missão...) a partir dele: os
    textos editados na proposta (proposal_texts.apply_texts) trocam o contexto e passam por aqui."""
    payment = list(context.get("payment") or [])
    notes = (context.get("invoice_note"), context.get("validity"), context.get("cancellation"))
    context["fields"] = {
        **context.get("fields", {}),
        "nome_capa": context.get("cover_name") or "",
        "cabecalho": "\n".join(context.get("header") or []),
        "pagamento": " · ".join(payment),
        "forma_pagamento": payment[0] if payment else "",
        "sinal": payment[1] if len(payment) > 1 else "",
        "rotulo_total": context.get("total_label") or "",
        "total": context.get("total") or "",
        "aviso_nota_fiscal": notes[0] or "",
        "validade": notes[1] or "",
        "cancelamento": notes[2] or "",
        "condicoes": "\n".join(t for t in notes if t),
        "data_emissao": context.get("issued_day") or "",
        "missao": "\n\n".join(context.get("mission") or []),
    }
    return context


def proposal_variant(mode: str | None, celebration_type: str | None = None, inputs: dict | None = None) -> str:
    """Variante da proposta para páginas e camadas que só aparecem em alguns casos (proposal_defaults.VARIANTS)."""
    if mode == "social":
        return "casamento" if is_wedding(mode, inputs, celebration_type) else "social_outros"
    return mode if mode in MODE_MODELS else "corporativo"


# Campos da calculadora que um texto do modelo pode usar entre chaves: (chave, nome, grupo)
FIELDS = [
    ("cliente", "Nome do cliente", "Cliente"),
    ("nome_capa", "Nome da capa (em maiúsculas; pode ser editado na proposta)", "Cliente"),
    ("empresa", "Empresa", "Cliente"),
    ("tipo_celebracao", "Tipo de celebração (social)", "Cliente"),
    ("titulo", "Tipo da proposta (ex.: Evento corporativo)", "Evento"),
    ("data_evento", "Data do evento (ou de retirada / uso)", "Evento"),
    ("local", "Local do evento", "Evento"),
    ("horario", "Horário do evento", "Evento"),
    ("data_retirada", "Data de retirada (porta)", "Evento"),
    ("data_devolucao", "Data de devolução (porta e produto único)", "Evento"),
    ("data_uso", "Data de uso (produto único)", "Evento"),
    ("entrega", "Entrega ou retirada (porta e produto único)", "Evento"),
    ("cabecalho", "Cabeçalho pronto do orçamento (muda com o tipo)", "Evento"),
    ("total", "Valor total", "Valores"),
    ("rotulo_total", "Rótulo do total (INVESTIMENTO / CUSTO TOTAL)", "Valores"),
    ("total_itens", "Total dos itens", "Valores"),
    ("total_servicos", "Serviços e operação", "Valores"),
    ("desconto", "Desconto", "Valores"),
    ("valor_nota_fiscal", "Valor da nota fiscal", "Valores"),
    ("aviso_nota_fiscal", "Aviso \"Valor sem nota fiscal.\"", "Valores"),
    ("resumo_valores", "Resumo de valores (com preço por item)", "Valores"),
    ("pagamento", "Forma de pagamento e sinal (uma linha)", "Condições"),
    ("forma_pagamento", "Forma de pagamento", "Condições"),
    ("sinal", "Sinal", "Condições"),
    ("condicoes", "Condições (nota, validade e cancelamento)", "Condições"),
    ("validade", "Frase da validade", "Condições"),
    ("data_validade", "Válida até", "Condições"),
    ("dias_validade", "Dias de validade", "Condições"),
    ("cancelamento", "Cancelamento", "Condições"),
    ("incluso", "O que está incluso", "Condições"),
    ("nao_incluso", "O que não está incluso", "Condições"),
    ("data_emissao", "Data de emissão (16/10/2026)", "Proposta"),
    ("data_emissao_extenso", "Data de emissão por extenso", "Proposta"),
    ("data_capa", "Data da capa (16 DE OUTUBRO)", "Proposta"),
    ("data_capa_completa", "Data da capa com ano (16/OUTUBRO/2026)", "Proposta"),
    ("versao", "Versão da proposta", "Proposta"),
    ("missao", "Texto da missão (muda com o tipo de evento)", "Proposta"),
]


# --- Desenho -----------------------------------------------------------------------------

# Fontes do editor: as Montserrat do Canva (arquivos em pdf_assets/fonts) e as padrão do PDF
FONTS = {
    "Montserrat": "Montserrat",
    "Montserrat-SemiBold": "Montserrat SemiBold",
    "Helvetica": "Helvetica",
    "Helvetica-Bold": "Helvetica negrito",
    "Times-Roman": "Times",
    "Times-Bold": "Times negrito",
    "Courier": "Courier",
}
FONT_FILES = {"Montserrat": "Montserrat-Regular.ttf", "Montserrat-SemiBold": "Montserrat-SemiBold.ttf"}
FONT_FALLBACK = {"Montserrat": "Helvetica", "Montserrat-SemiBold": "Helvetica-Bold"}

MIN_FIT = 0.3  # texto "diminuir para caber" vai até 30% do tamanho
SPLIT_MIN = 0.65  # com `split`: linha que encolheria abaixo disso vai para linhas separadas nos " · "
FIT_ITERATIONS = 24
ITEM_SCALES = tuple(1 - i * 0.05 for i in range(13))  # lista de itens: de 100% até 40% para caber no quadro
EPS = 0.001
TOKEN_RE = re.compile(r"\{([a-z0-9_]+)\}")


def _font(name: str) -> str:
    """Montserrat (a fonte do Canva) de pdf_assets/fonts; sem o arquivo, Helvetica. Fonte desconhecida: Helvetica."""
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    if name not in FONT_FILES:
        return name if name in FONTS else "Helvetica"
    path = ASSETS / "fonts" / FONT_FILES[name]
    if not path.exists():
        return FONT_FALLBACK[name]
    pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


def font_ascent(name: str) -> float:
    """Altura acima da linha de base, em fração do tamanho (Montserrat 0,968, Helvetica 0,718)."""
    return pdfmetrics.getAscent(_font(name)) / 1000.0


def text_width(text: str, font: str, size: float, tracking: float = 0.0) -> float:
    return pdfmetrics.stringWidth(text, font, size) + tracking * max(len(text) - 1, 0)


def wrap_text(text: str, font: str, size: float, width: float, tracking: float = 0.0) -> list[str]:
    """Quebra por palavras como o simpleSplit do ReportLab; palavra maior que a largura fica sozinha na linha."""
    words = text.split()
    if not words:
        return [""]
    lines, current = [], words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if text_width(candidate, font, size, tracking) <= width + EPS:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def fill_text(text: str, fields: dict) -> str:
    """Troca {campo} pelo valor. Linha que só tem campos vazios some ("Desconto: {desconto}" sem desconto);
    chave que não é campo fica como está."""
    out = []
    for line in (text or "").split("\n"):
        keys = [key for key in TOKEN_RE.findall(line) if key in fields]
        if keys and not any(str(fields[key]).strip() for key in keys):
            continue
        out.append(TOKEN_RE.sub(lambda m: str(fields[m.group(1)]) if m.group(1) in fields else m.group(0), line))
    return "\n".join(out)


def layout_text(el: dict, text: str) -> list[dict]:
    """Linhas de uma camada de texto já posicionadas: [{text, x, base, size, tracking}], base = linha de base
    medida do alto da página. Com `fit`, o texto diminui até caber na altura da caixa (e, com quebra de
    linha, até nenhuma palavra passar da largura); sem quebra, cada linha larga demais encolhe sozinha.

    Sem quebra de linha, dois ajustes opcionais: `split` põe cada parte de uma linha "a · b" na sua linha (em
    SPLIT_MIN do tamanho) quando ela, inteira, ficaria menor que isso; `grow` (alinhada no topo) deixa um texto
    com mais linhas do que cabem na caixa subir até `grow` pt acima dela, com a última linha no lugar da última
    que cabe, e só então diminui letra e entrelinha juntas."""
    font = _font(el.get("font") or "Montserrat")
    size0, line_height = float(el["size"]), float(el["line_height"])
    tracking0 = float(el.get("letter_spacing") or 0)
    width, height = float(el["w"]), float(el["h"])
    wrap, fit = bool(el.get("wrap", True)), bool(el.get("fit", True))
    if el.get("uppercase"):
        text = text.upper()
    paragraphs = text.split("\n")
    ascent = font_ascent(font)

    def too_long(line: str) -> bool:
        return " · " in line and text_width(line, font, size0, tracking0) * SPLIT_MIN > width + EPS

    scale0 = 1.0
    if el.get("split") and fit and not wrap and any(too_long(p) for p in paragraphs):
        paragraphs = [part for p in paragraphs for part in (p.split(" · ") if too_long(p) else [p])]
        scale0 = SPLIT_MIN

    def arrange(scale: float):
        size, tracking = size0 * scale, tracking0 * scale
        lines = [part for paragraph in paragraphs
                 for part in (wrap_text(paragraph, font, size, width, tracking) if wrap else [paragraph])]
        overflow = wrap and any(text_width(line, font, size, tracking) > width + EPS for line in lines)
        return len(lines) * size * line_height <= height + EPS and not overflow, size, tracking, lines

    step0 = size0 * line_height
    fits = max(1, int((height + EPS) // step0))  # linhas que cabem na caixa no tamanho cheio
    grow = float(el.get("grow") or 0)
    if (grow > 0 and scale0 == 1.0 and not wrap and (el.get("valign") or "top") == "top"
            and len(paragraphs) > fits):
        last = float(el["y"]) + ascent * size0 + (fits - 1) * step0
        room = last - (float(el["y"]) - grow)
        size = size0
        if fit:
            size = max(size0 * MIN_FIT, min(size0, room / (ascent + (len(paragraphs) - 1) * line_height)))
        lines, tracking = paragraphs, tracking0 * size / size0
        bases = [last - (len(lines) - 1 - i) * size * line_height for i in range(len(lines))]
    else:
        best = arrange(scale0)
        if fit and not best[0]:
            # Maior tamanho que cabe (busca binária entre 30% e o tamanho de partida); nem 30% cabe: fica em 30%
            lo, hi = MIN_FIT, scale0
            best = arrange(MIN_FIT)
            if best[0]:
                for _ in range(FIT_ITERATIONS):
                    mid = (lo + hi) / 2
                    attempt = arrange(mid)
                    if attempt[0]:
                        lo, best = mid, attempt
                    else:
                        hi = mid
        _, size, tracking, lines = best
        total = len(lines) * size * line_height
        top = float(el["y"]) + {"middle": (height - total) / 2, "bottom": height - total}.get(el.get("valign"), 0.0)
        bases = [top + ascent * size + i * size * line_height for i in range(len(lines))]
    out = []
    for line, base in zip(lines, bases):
        if not line.strip():
            continue
        line_size, line_tracking = size, tracking
        line_width = text_width(line, font, line_size, line_tracking)
        if fit and not wrap and line_width > width:
            shrink = width / line_width
            line_size, line_tracking, line_width = line_size * shrink, line_tracking * shrink, width
        x = float(el["x"]) + {"center": (width - line_width) / 2, "right": width - line_width}.get(el.get("align"), 0.0)
        out.append({"text": line, "x": x, "base": base, "size": line_size, "tracking": line_tracking})
    return out


_BLOCK_KEYS = {**{title: key for key, title in BLOCK_ORDER.items()}, "Equipe": "equipe"}


def item_blocks(el: dict, context: dict) -> list[dict]:
    """Blocos da lista de itens conforme as partes ligadas e os títulos da camada: [{title, items, inline}].
    Incluso e não incluso vão em linha corrida (`inline`), para não tomar o lugar dos itens no quadro. Blocos
    editados na proposta (`context["sections"]`, ver proposal_texts) saem como estão."""
    if context.get("sections") is not None:
        return [{"title": s["title"], "items": list(s["items"]), "inline": bool(s.get("inline"))}
                for s in context["sections"]]
    parts = {**{key: True for key in ITEM_PARTS}, **(el.get("parts") or {})}
    labels = {**ITEM_LABELS, **{k: v for k, v in (el.get("labels") or {}).items() if isinstance(v, str)}}
    blocks = []
    for block in context.get("blocks") or []:
        key = _BLOCK_KEYS.get(block["title"], "outros")
        if parts["equipe" if key == "equipe" else "itens"]:
            blocks.append({"title": labels.get(key, block["title"]), "items": list(block["items"]), "inline": False})
    for key, items in (("incluso", context.get("included")), ("nao_incluso", context.get("not_included"))):
        if parts[key] and items:
            blocks.append({"title": labels[key], "items": list(items), "inline": True})
    if parts["valores"] and context.get("price_summary"):
        blocks.append({"title": labels["valores"], "items": list(context["price_summary"]), "inline": False})
    return blocks


def item_sections(el: dict, context: dict) -> list[dict]:
    """Blocos como saem no PDF: [{title, items}], os em linha corrida com um item só ("a · b · c")."""
    return [{"title": b["title"], "items": [" · ".join(b["items"])] if b["inline"] and b["items"] else b["items"]}
            for b in item_blocks(el, context)]


def layout_items(el: dict, sections: list[dict]) -> list[dict]:
    """Maior escala em que os blocos cabem na caixa: [{kind, text, x, base, size, font}] (títulos e itens)."""
    title_font, item_font = _font(el.get("title_font") or "Montserrat"), _font(el.get("item_font") or "Montserrat")
    width, top = float(el["w"]), float(el["y"])
    rows = []
    for scale in ITEM_SCALES:
        title_size, item_size = float(el["title_size"]) * scale, float(el["item_size"]) * scale
        rows, y = [], top
        for i, section in enumerate(sections):
            if i:
                y += float(el["between"]) * scale
            title = section["title"].upper() if el.get("title_uppercase", True) else section["title"]
            if title.strip():
                for part in wrap_text(title, title_font, title_size, width):
                    rows.append(("title", part, y + font_ascent(title_font) * title_size, title_size, title_font))
                    y += title_size * float(el["title_line_height"])
                y += float(el["after_title"]) * scale
            for text in section["items"]:
                for part in wrap_text(text, item_font, item_size, width):
                    rows.append(("item", part, y + font_ascent(item_font) * item_size, item_size, item_font))
                    y += item_size * float(el["item_line_height"])
        if y - top <= float(el["h"]) + EPS or scale == ITEM_SCALES[-1]:
            break
    out = []
    for kind, text, base, size, font in rows:
        if not text.strip():
            continue
        line_width = text_width(text, font, size)
        x = float(el["x"]) + {"center": (width - line_width) / 2, "right": width - line_width}.get(el.get("align"), 0.0)
        out.append({"kind": kind, "text": text, "x": x, "base": base, "size": size, "font": font})
    return out


def visible(item: dict, variant: str | None) -> bool:
    """Página ou camada aparece nesta variante da proposta (show_in vazio = todas)?"""
    return not item.get("hidden") and (not item.get("show_in") or variant in item["show_in"])


BUILTIN_ASSET_RE = re.compile(r"^canva/[a-z_]+/[a-z0-9_]+\.(jpg|png)$")


def builtin_asset_path(ref: str | None) -> str | None:
    """Imagem que vem com o sistema (páginas do Canva): "canva/<modelo>/<arquivo>"."""
    if not ref or not BUILTIN_ASSET_RE.match(ref):
        return None
    path = ASSETS / ref
    return str(path) if path.exists() else None


def _draw_text_lines(canvas, lines: list[dict], font: str, color: str, height: float, trace: list | None):
    canvas.setFillColor(HexColor(color))
    for line in lines:
        y = height - line["base"]
        if line["tracking"]:
            obj = canvas.beginText(line["x"], y)
            obj.setFont(font, line["size"])
            obj.setCharSpace(line["tracking"])
            obj.textOut(line["text"])
            canvas.drawText(obj)
        else:
            canvas.setFont(font, line["size"])
            canvas.drawString(line["x"], y, line["text"])
        if trace is not None:
            trace.append(line["text"])


def _draw_image(canvas, el: dict, height: float, open_asset):
    path = open_asset(el.get("asset"))
    if not path:
        return
    x, y, w, h = (float(el[k]) for k in ("x", "y", "w", "h"))
    fit = el.get("fit") or "cover"
    if fit == "stretch":
        dx, dy, dw, dh = x, y, w, h
    else:
        image_w, image_h = ImageReader(path).getSize()
        scale = (max if fit == "cover" else min)(w / image_w, h / image_h)
        dw, dh = image_w * scale, image_h * scale
        dx, dy = x + (w - dw) / 2, y + (h - dh) / 2
    radius = min(float(el.get("radius") or 0), w / 2, h / 2)
    if fit == "cover" or radius > 0:
        clip = canvas.beginPath()
        if radius > 0:
            clip.roundRect(x, height - y - h, w, h, radius)
        else:
            clip.rect(x, height - y - h, w, h)
        canvas.clipPath(clip, stroke=0, fill=0)
    mask = "auto" if str(path).lower().endswith(".png") else None
    canvas.drawImage(path, dx, height - dy - dh, width=dw, height=dh, mask=mask)


def _draw_shape(canvas, el: dict, height: float):
    fill, stroke = el.get("fill"), el.get("stroke")
    stroke_width = float(el.get("stroke_width") or 0)
    do_fill, do_stroke = (1 if fill else 0), (1 if stroke and stroke_width > 0 else 0)
    if not (do_fill or do_stroke):
        return
    if do_fill:
        canvas.setFillColor(HexColor(fill))
    if do_stroke:
        canvas.setStrokeColor(HexColor(stroke))
        canvas.setLineWidth(stroke_width)
    x, y, w, h = (float(el[k]) for k in ("x", "y", "w", "h"))
    bottom = height - y - h
    if el.get("shape") == "ellipse":
        canvas.ellipse(x, bottom, x + w, bottom + h, stroke=do_stroke, fill=do_fill)
        return
    radius = min(float(el.get("radius") or 0), w / 2, h / 2)
    if radius > 0:
        canvas.roundRect(x, bottom, w, h, radius, stroke=do_stroke, fill=do_fill)
    else:
        canvas.rect(x, bottom, w, h, stroke=do_stroke, fill=do_fill)


def _draw_element(canvas, el: dict, context: dict, height: float, open_asset, trace: list | None):
    kind = el.get("type")
    canvas.saveState()
    opacity = el.get("opacity")
    opacity = 1.0 if opacity is None else float(opacity)
    if opacity < 1:
        canvas.setFillAlpha(opacity)
        canvas.setStrokeAlpha(opacity)
    if kind == "text":
        text = fill_text(el.get("text") or "", context.get("fields") or {})
        if text.strip():
            _draw_text_lines(canvas, layout_text(el, text), _font(el.get("font") or "Montserrat"),
                             el.get("color") or "#FFFFFF", height, trace)
    elif kind == "items":
        rows = layout_items(el, item_sections(el, context))
        colors = {"title": el.get("title_color") or "#D3986B", "item": el.get("item_color") or "#FFFFFF"}
        for row in rows:
            _draw_text_lines(canvas, [{**row, "tracking": 0}], row["font"], colors[row["kind"]], height, trace)
    elif kind == "image":
        _draw_image(canvas, el, height, open_asset)
    elif kind == "shape":
        _draw_shape(canvas, el, height)
    canvas.restoreState()


def render_pdf(context: dict, template: dict | None = None, compress: bool = True, trace: list | None = None,
               open_asset=None) -> bytes:
    """Desenha o PDF com o modelo (padrão: o do Canva do modo). `open_asset(ref)` devolve o caminho local de uma
    imagem do modelo (padrão: só as que vêm com o sistema). `trace` (lista) recebe cada texto escrito."""
    template = template or default_template(context.get("model") or "estrutura")
    open_asset = open_asset or builtin_asset_path
    width = float(template.get("width") or PAGE_SIZE[0])
    height = float(template.get("height") or PAGE_SIZE[1])
    buffer = BytesIO()
    canvas = pdf_canvas.Canvas(buffer, pagesize=(width, height), pageCompression=1 if compress else 0, invariant=1)
    canvas.setTitle(f"Proposta comercial - {context['client_name']}")
    canvas.setAuthor("LM Eventos")
    variant = context.get("variant")
    drawn = 0
    for page in template.get("pages") or []:
        if not visible(page, variant):
            continue
        if page.get("background_color"):
            canvas.setFillColor(HexColor(page["background_color"]))
            canvas.rect(0, 0, width, height, stroke=0, fill=1)
        background = open_asset(page.get("background")) if page.get("background") else None
        if background:
            canvas.drawImage(background, 0, 0, width=width, height=height,
                             mask="auto" if str(background).lower().endswith(".png") else None)
        for el in page.get("elements") or []:
            if visible(el, variant):
                _draw_element(canvas, el, context, height, open_asset, trace)
        canvas.showPage()
        drawn += 1
    if not drawn:  # todas as páginas escondidas nesta variante: o PDF precisa de uma página
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def file_name(context: dict) -> str:
    safe = "".join(ch for ch in context["client_name"] if ch.isalnum() or ch in " -_").strip().replace(" ", "_")
    return f"Proposta_LM_{safe or 'cliente'}_v{context['version']}.pdf"
