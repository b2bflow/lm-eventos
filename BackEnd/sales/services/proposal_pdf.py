"""PDF da proposta comercial, igual aos três modelos do Canva da LM.

Os modelos (estrutura, corporativo e casamento) foram exportados do Canva e cada página virou imagem em
`sales/pdf_assets/canva/<modelo>/pagina<N>.jpg` (ver `devtools/build_canva_pages.py`): capa, missão,
referências, preços e contato. Capa e página de preços vêm sem os textos; a plataforma escreve por cima
nome, data, cabeçalho do evento, itens por bloco, incluso e não incluso, forma de pagamento, total e
condições, nas posições, fontes (Montserrat) e cores do Canva (LAYOUTS). Porta e produto único usam o
modelo de estrutura; corporativo o corporativo; social o de casamento (evento social que não é casamento
usa a missão sem texto, com o texto genérico por cima: ver is_wedding). Para mudar o visual, mude no Canva,
exporte em PDF e rode o script de novo.

Incluso, não incluso, equipe, local, horário e condições podem ser marcados e desmarcados na calculadora
(`inputs.pdf_lines`; a lista com o padrão de cada linha volta na prévia como `pdf_lines`).

Se os itens não cabem no quadro, o texto da página de preços diminui até caber (TEXT_SCALES).

Valores dos itens: só aparecem com `inputs.show_item_prices` (desligado por padrão). Ligado, cada item
sai com quantidade, preço unitário e subtotal (o preço editado na proposta, se houver), e um bloco de
valores mostra itens, serviços, nota e ajustes antes do total.

`build_pdf_context` é pura (testável sem banco) e `render_pdf` desenha com ReportLab, que não
depende de bibliotecas nativas (WeasyPrint exigiria GTK/Pango na imagem de deploy).
"""
from collections import OrderedDict
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from reportlab import rl_config
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas

from sales.formatting import event_time_label, format_brl

# As páginas do Canva entram como JPEG (~1,4 MB por PDF). Com ASCII85 ligado (padrão do ReportLab), cada
# byte passa por um laço em Python puro (sem o acelerador em C): segundos de CPU por PDF em produção,
# segurando os outros pedidos. Sem ele o JPEG vai binário no PDF, como é o normal.
rl_config.useA85 = 0

ASSETS = Path(__file__).resolve().parent.parent / "pdf_assets"
CANVA = ASSETS / "canva"
VENUE_MAX = 100  # local do evento digitado na calculadora (a linha "Local" do PDF encolhe para caber)
PAGE = (810, 1440)  # tamanho da página exportada do Canva (story 9:16)
COPPER = HexColor("#D3986B")
TEXT = white

MODE_TITLES = {
    "porta": "Locação de estrutura",
    "corporativo": "Evento corporativo",
    "social": "Evento social",
    "produto_unico": "Locação de equipamento",
}

# Modelo do Canva usado por cada modo da proposta
MODE_MODELS = {"porta": "estrutura", "produto_unico": "estrutura", "corporativo": "corporativo", "social": "casamento"}


MISSION_ESTRUTURA = [
    "Nossa missão é planejar, organizar e produzir um espetáculo de diferentes linguagens com foco na "
    "excelência e qualidade.",
    "Com atendimento personalizado oferecemos uma ampla gama de serviços para transformar seu evento em "
    "realidade.",
    "Para isso, listamos o que será feito no seu evento nas páginas abaixo.",
    "Tudo o que executamos é impulsionado com excelência e compromisso, desenvolvendo os melhores "
    "resultados do mercado.",
]
MISSION_CORPORATIVO = [
    "Nossa missão é dar vida ao planejamento do seu evento, transformando em realidade.",
    "Proporcionamos um atendimento personalizado e único, garantindo uma experiência inesquecível.",
    "Para isso, listamos o que será feito no seu evento nas páginas abaixo.",
    "Tudo o que executamos é impulsionado com excelência e compromisso, desenvolvendo os melhores "
    "resultados do mercado.",
    "Transformamos o seu evento em um ambiente envolvente e inspirador, onde os participantes possam se "
    "conectar, aprender e compartilhar ideias!",
]
MISSION_CASAMENTO = [
    "Nossa missão é dar vida ao planejamento do seu casamento, transformando o sonho de um dia perfeito "
    "em realidade.",
    "Com atendimento personalizado, queremos que seu casamento seja único e traga as melhores experiências "
    "para você e seus convidados.",
    "Para isso, listamos o que será feito nas páginas abaixo.",
    "Tudo o que fazemos é impulsionado pela excelência e compromisso de desenvolver os melhores serviços "
    "do mercado.",
    "Transformaremos seu casamento em uma experiência inesquecível!",
]
MISSION_SOCIAL = [text.replace("casamento", "evento") for text in MISSION_CASAMENTO]

# Texto da página de missão por modo (os três modelos do Canva); social só diz "casamento" para casamento
MISSION_TEXTS = {
    "porta": MISSION_ESTRUTURA,
    "produto_unico": MISSION_ESTRUTURA,
    "corporativo": MISSION_CORPORATIVO,
    "social": MISSION_SOCIAL,
}


def is_wedding(mode: str | None, inputs: dict | None = None, celebration_type: str | None = None) -> bool:
    """Proposta de casamento: social feita na aba Casamento da calculadora (`inputs.wedding`). Propostas sociais
    salvas antes da aba (sem a chave) seguem o tipo de celebração do lead."""
    if mode != "social":
        return False
    wedding = (inputs or {}).get("wedding")
    if isinstance(wedding, bool):
        return wedding
    return "casamento" in (celebration_type or "").lower()


def mission_text(mode: str | None, celebration_type: str | None = None, wedding: bool | None = None) -> list[str]:
    if wedding is None:
        wedding = is_wedding(mode, None, celebration_type)
    if mode == "social" and wedding:
        return MISSION_CASAMENTO
    return MISSION_TEXTS.get(mode, MISSION_ESTRUTURA)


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

BLOCK_ORDER = OrderedDict([
    ("estrutura", "Estrutura"),
    ("palco", "Palco e praticáveis"),
    ("som", "Sonorização"),
    ("iluminacao", "Iluminação"),
    ("video", "Vídeo"),
    ("outros", "Extra"),
])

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


def _qty(value, unit: str) -> str:
    number = float(value or 0)
    text = f"{int(number):02d}" if number.is_integer() else f"{number:g}".replace(".", ",")
    if unit in ("m²", "metro"):
        return f"{text} {'m²' if unit == 'm²' else 'm'}"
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
            return f"{v['text']}: {format_brl(v['subtotal'])}"
        text = f"{_qty(v['qty'], v['unit'])} {v['name']}"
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
        "nota_fiscal": not with_invoice and mode in ("corporativo", "social"),
    }
    not_included = []
    for key, text in NOT_INCLUDED_LINES.items():
        if key == "montagem" and mode == "produto_unico":
            text = "Montagem"  # produto único: montagem avulsa, sem desmontagem
        if pick("nao_incluso", key, text, not_included_defaults[key]):
            not_included.append(text)

    event_day = inputs.get("event_date") or customer.get("event_date") or proposal.get("period_start")
    event_end = _event_end(inputs, event_day) if mode in ("corporativo", "social") else None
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
        header = [f"Data do evento: {_fmt_period(event_day, event_end)}"]
    # Local e horário do evento em todos os modos ("a definir" quando a calculadora e o lead não têm)
    for key, text in (("local", f"Local: {_event_venue(inputs, customer, qualification)}"),
                      ("horario", f"Horário: {_event_time(inputs, qualification)}")):
        if pick("info", key, text, True):
            header.append(text)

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
    validity_days = int(settings.get("proposal_validity_days") or 5)
    invoice_note = "Valor sem nota fiscal." if not with_invoice and mode in ("corporativo", "social") else None
    if invoice_note and not pick("info", "sem_nota", invoice_note, True):
        invoice_note = None
    validity = _validity_text(validity_days, valid_until)
    cancellation = settings.get("cancellation_text") or "Condições de cancelamento a combinar."
    payment = [settings.get("payment_terms_text") or "Forma de pagamento a combinar.",
               settings.get("down_payment_text") or "Sinal a combinar."]
    return {
        "client_name": customer.get("name") or customer.get("company") or "Cliente",
        "company": customer.get("company") if customer.get("name") else None,
        "issued_at": _long_day(issued_at),
        "model": model,
        # Capa de todos os modelos: nome do cliente e data de emissão; a data do evento vai na página 4
        "cover_name": (customer.get("name") or customer.get("company") or "").upper(),
        "cover_date": _cover_day(issued_at, model),
        "issued_day": _fmt_day(issued_at),
        # Casamento: o texto já está na página do Canva; outro evento social: texto genérico por cima da foto
        "mission_page": "pagina2.jpg" if mode != "social" or wedding else "pagina2_sem_texto.jpg",
        "mission": mission_text(mode, wedding=wedding),
        "total_label": "INVESTIMENTO" if mode == "social" else "CUSTO TOTAL",
        "version": proposal.get("version") or 1,
        "title": "Casamento" if wedding else MODE_TITLES.get(mode, "Proposta"),
        "mode": mode,
        "header": header,
        "blocks": block_list,
        "included": included,
        "not_included": not_included,
        "payment": [p for p in payment if p],
        "total": format_brl(proposal.get("total")),
        "price_summary": price_summary,
        "invoice_note": invoice_note,
        "validity": validity if pick("info", "validade", validity, True) else None,
        "cancellation": cancellation if pick("info", "cancelamento", cancellation, True) else None,
        # O que a calculadora mostra para marcar e desmarcar (grupo, chave, texto, padrão e se vai no PDF)
        "pdf_lines": pdf_lines,
    }


# --- Desenho -----------------------------------------------------------------------------

FONT_FILES = {"Montserrat": "Montserrat-Regular.ttf", "Montserrat-SemiBold": "Montserrat-SemiBold.ttf"}
FONT_FALLBACK = {"Montserrat": "Helvetica", "Montserrat-SemiBold": "Helvetica-Bold"}


def _font(name: str) -> str:
    """Montserrat (a fonte do Canva) de pdf_assets/fonts; sem o arquivo, Helvetica."""
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    path = ASSETS / "fonts" / FONT_FILES[name]
    if not path.exists():
        return FONT_FALLBACK[name]
    pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


# Posições do Canva em pontos, com y medido do alto da página (como no PDF exportado).
# header: linhas de data/local/horário (_header_rows); content: área dos itens no quadro; pill: faixa da forma de
# pagamento; total e terms: valor e condições embaixo; cover_*: linha de base do nome e da data na capa.
LAYOUTS = {
    "estrutura": {
        "header": {"size": 31, "base": 56.8, "step": 42.7},
        "content": {"top": 324.5, "bottom": 1180, "width": 560, "title": 40, "item": 31, "after_title": 17.6,
                    "between": 17.8},
        "pill": {"box": (138.5, 1209.4, 696.9, 1262.4), "size": 27},
        "total": {"base": 1310.7, "size": 35},
        "terms": {"top": 1334.7, "size": 22, "width": 600},
        # A capa de estrutura do Canva não tinha nome nem data: mesmas posições da capa corporativa
        "cover_name": 123.0, "cover_date": 1350.7,
    },
    "corporativo": {
        "header": {"size": 25, "base": 67.2, "step": 34.5},
        "content": {"top": 334.7, "bottom": 1236, "width": 560, "title": 40, "item": 25, "after_title": 14,
                    "between": 17.6},
        "pill": {"box": (151.0, 1248.0, 664.8, 1290.0), "size": 13},
        "total": {"base": 1338.2, "size": 35},
        "terms": {"top": 1353.5, "size": 21.7, "width": 600},
        "cover_name": 123.0, "cover_date": 1350.7,
    },
    "casamento": {
        "header": {"size": 25, "base": 67.2, "step": 34.5},
        "content": {"top": 326.2, "bottom": 1162, "width": 560, "title": 40, "item": 25, "after_title": 0,
                    "between": 11},
        "pill": {"box": (124.5, 1174.2, 662.1, 1220.8), "size": 18},
        "total": {"base": 1264.5, "size": 29},
        "terms": {"top": 1303.7, "size": 15, "width": 560},
        "cover_name": 108.7, "cover_date": 1305.3,
    },
}
ASCENT = 0.968  # linha de base = topo da caixa de texto + ASCENT * tamanho (medido no PDF do Canva)
LEADING = 1.378  # entrelinha dos itens no Canva (42,7 pt para fonte de 31)
TEXT_SCALES = [1 - i * 0.05 for i in range(13)]  # de 100% até 40% para caber no quadro
MISSION = {"top": 376.3, "size": 25, "step": 34.5, "width": 480}
COVER_SIZE = 30
COVER_TRACKING = 2.4  # espaçamento entre letras do nome e da data na capa (medido no Canva)
HEADER_TOP = 16  # alto do texto da 1ª linha do cabeçalho quando ele tem mais de 3 linhas


def _header_rows(count: int, spec: dict) -> list[tuple[float, float]]:
    """(linha de base, tamanho) de cada linha do cabeçalho da página de preços. Até 3 linhas: as posições do
    Canva. Mais que isso (porta e produto único: datas, retirada/entrega, local e horário), fonte e entrelinha
    diminuem juntas para caber entre o alto da página e a 3ª linha do Canva: abaixo dela vem o logo."""
    size, base, step = spec["size"], spec["base"], spec["step"]
    if count <= 3:
        return [(base + i * step, size) for i in range(count)]
    last, ratio = base + 2 * step, step / size
    size = min(size, (last - HEADER_TOP) / (ASCENT + (count - 1) * ratio))
    step = size * ratio
    return [(last - (count - 1 - i) * step, size) for i in range(count)]


class _Writer:
    """Escreve texto centralizado com y medido do alto da página; `trace` guarda o que foi escrito."""

    def __init__(self, canvas, trace: list | None):
        self.canvas = canvas
        self.trace = trace

    def line(self, text: str, base: float, size: float, color=TEXT, font="Montserrat", tracking: float = 0.0,
             max_width: float | None = None):
        font = _font(font)
        width = pdfmetrics.stringWidth(text, font, size) + tracking * max(len(text) - 1, 0)
        if max_width and width > max_width:  # encolhe para caber na largura
            size *= max_width / width
            width = max_width
        self.canvas.setFillColor(color)
        self.canvas.setFont(font, size)
        if tracking:
            obj = self.canvas.beginText((PAGE[0] - width) / 2, PAGE[1] - base)
            obj.setFont(font, size)
            obj.setCharSpace(tracking)
            obj.textOut(text)
            self.canvas.drawText(obj)
        else:
            self.canvas.drawCentredString(PAGE[0] / 2, PAGE[1] - base, text)
        if self.trace is not None:
            self.trace.append(text)


def _wrap(text: str, size: float, width: float, font="Montserrat") -> list[str]:
    return simpleSplit(text, _font(font), size, width) or [""]


def _price_sections(context: dict) -> list[dict]:
    sections = list(context["blocks"])
    # Incluso e não incluso em linha corrida, para não tomar o lugar dos itens no quadro
    for title, items in (("Incluso", context["included"]), ("Não está incluso", context["not_included"])):
        if items:
            sections.append({"title": title, "items": [" · ".join(items)]})
    if context.get("price_summary"):
        sections.append({"title": "Valores", "items": context["price_summary"]})
    return sections


def _layout_sections(sections: list[dict], spec: dict) -> tuple[float, list]:
    """Maior escala em que os blocos cabem no quadro: (escala, [(tipo, texto, linha de base, tamanho)])."""
    available = spec["bottom"] - spec["top"]
    for scale in TEXT_SCALES:
        title, item = spec["title"] * scale, spec["item"] * scale
        rows, y = [], spec["top"]
        for i, section in enumerate(sections):
            if i:
                y += spec["between"] * scale
            rows.append(("title", section["title"].upper(), y + ASCENT * title, title))
            y += title * 1.22 + spec["after_title"] * scale
            for text in section["items"]:
                for part in _wrap(text, item, spec["width"]):
                    rows.append(("item", part, y + ASCENT * item, item))
                    y += item * LEADING
        if y - spec["top"] <= available or scale == TEXT_SCALES[-1]:
            return scale, rows
    raise AssertionError("TEXT_SCALES vazio")


def _draw_page_image(canvas, model: str, name: str):
    canvas.drawImage(str(CANVA / model / name), 0, 0, width=PAGE[0], height=PAGE[1])


def _draw_cover(write: _Writer, context: dict, layout: dict):
    if layout["cover_name"] and context.get("cover_name"):
        write.line(context["cover_name"][:40], layout["cover_name"], COVER_SIZE, COPPER, "Montserrat-SemiBold",
                   COVER_TRACKING, max_width=PAGE[0] - 120)
    if layout["cover_date"] and context.get("cover_date"):
        write.line(context["cover_date"], layout["cover_date"], COVER_SIZE, COPPER, "Montserrat-SemiBold",
                   COVER_TRACKING, max_width=PAGE[0] - 120)


def _draw_mission(write: _Writer, context: dict):
    base = MISSION["top"] + ASCENT * MISSION["size"]
    for paragraph in context["mission"]:
        for part in _wrap(paragraph, MISSION["size"], MISSION["width"]):
            write.line(part, base, MISSION["size"])
            base += MISSION["step"]
        base += MISSION["step"]


def _draw_prices(write: _Writer, context: dict, layout: dict):
    for text, (base, size) in zip(context["header"], _header_rows(len(context["header"]), layout["header"])):
        write.line(text, base, size, max_width=PAGE[0] - 80)

    _, rows = _layout_sections(_price_sections(context), layout["content"])
    for kind, text, base, size in rows:
        write.line(text, base, size, COPPER if kind == "title" else TEXT)

    # Forma de pagamento dentro da faixa: uma linha; se não couber legível, uma linha por texto
    x0, y0, x1, y1 = layout["pill"]["box"]
    size, inner = layout["pill"]["size"], (x1 - x0) - 40
    one_line = " · ".join(context["payment"])
    if pdfmetrics.stringWidth(one_line, _font("Montserrat"), size) * 0.65 <= inner or len(context["payment"]) == 1:
        write.line(one_line, (y0 + y1) / 2 + 0.35 * size, size, max_width=inner)
    else:
        small = min(size * 0.65, (y1 - y0 - 8) / 2.3)
        mid = (y0 + y1) / 2
        for text, base in zip(context["payment"][:2], (mid - 0.15 * small, mid + 1.05 * small)):
            write.line(text, base, small, max_width=inner)

    total = layout["total"]
    write.line(f"{context['total_label']}: {context['total']}", total["base"], total["size"], max_width=PAGE[0] - 100)

    terms = layout["terms"]
    lines = [t for t in (context.get("invoice_note"), context["validity"], context["cancellation"]) if t]
    if context["model"] == "corporativo":
        lines.append(f"Data: {context['issued_day']}")
    size = terms["size"]
    while True:  # diminui até as condições caberem até o fim da página
        parts = [part for text in lines for part in _wrap(text, size, terms["width"])]
        if terms["top"] + len(parts) * size * 1.25 <= PAGE[1] - 8 or size <= 9:
            break
        size -= 0.5
    base = terms["top"] + ASCENT * size
    for part in parts:
        write.line(part, base, size)
        base += size * 1.25


def render_pdf(context: dict, compress: bool = True, trace: list | None = None) -> bytes:
    """Desenha o PDF. `trace` (lista) recebe cada texto escrito por cima do Canva, para os testes."""
    buffer = BytesIO()
    canvas = pdf_canvas.Canvas(buffer, pagesize=PAGE, pageCompression=1 if compress else 0, invariant=1)
    canvas.setTitle(f"Proposta comercial - {context['client_name']}")
    canvas.setAuthor("LM Eventos")
    model = context.get("model") or "estrutura"
    layout = LAYOUTS[model]
    write = _Writer(canvas, trace)

    _draw_page_image(canvas, model, "pagina1.jpg")
    _draw_cover(write, context, layout)
    canvas.showPage()
    _draw_page_image(canvas, model, context.get("mission_page") or "pagina2.jpg")
    if context.get("mission_page") == "pagina2_sem_texto.jpg":
        _draw_mission(write, context)
    canvas.showPage()
    _draw_page_image(canvas, model, "pagina3.jpg")
    canvas.showPage()
    _draw_page_image(canvas, model, "pagina4.jpg")
    _draw_prices(write, context, layout)
    canvas.showPage()
    _draw_page_image(canvas, model, "pagina5.jpg")
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def file_name(context: dict) -> str:
    safe = "".join(ch for ch in context["client_name"] if ch.isalnum() or ch in " -_").strip().replace(" ", "_")
    return f"Proposta_LM_{safe or 'cliente'}_v{context['version']}.pdf"
