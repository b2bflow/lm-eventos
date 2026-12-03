"""Modelos padrão do PDF da proposta (os três do Canva da LM) no formato do editor de modelos.

Um modelo é {key, name, width, height, pages}. Cada página tem uma imagem de fundo (as páginas exportadas do
Canva em `sales/pdf_assets/canva/<modelo>/`, ou uma imagem enviada no editor) e camadas (`elements`)
desenhadas por cima, na ordem da lista (a primeira fica embaixo). Posições em pontos com y medido do alto da
página, como no PDF do Canva; os valores daqui reproduzem o PDF de antes do editor.

Tipos de camada:
- text: texto com campos da calculadora entre chaves ({cliente}, {total}... ver proposal_pdf.FIELDS);
- image: imagem do Canva ou enviada no editor;
- shape: retângulo ou elipse (cor, borda, cantos arredondados);
- items: lista de itens da proposta por bloco, com equipe, incluso, não incluso e valores; diminui até caber.

`show_in` (página ou camada) limita a variantes da proposta (VARIANTS); vazio = todas.

Missão e contato: os textos do Canva viram camadas editáveis por cima da página sem texto
(`pagina<N>_sem_texto.jpg` + `textos.json` da pasta do modelo, gerados por devtools/build_canva_layers.py).
Sem esses arquivos, a página do Canva entra inteira, com o texto na imagem.
"""
import json
from pathlib import Path

CANVA_DIR = Path(__file__).resolve().parent.parent / "pdf_assets" / "canva"
PAGE_SIZE = (810.0, 1440.0)  # tamanho da página exportada do Canva (story 9:16)
COPPER = "#D3986B"
WHITE = "#FFFFFF"

# Modelo usado por cada modo da calculadora quando a LM não escolheu outro em Configurações
MODE_MODELS = {"porta": "estrutura", "produto_unico": "estrutura", "corporativo": "corporativo", "social": "casamento",
               "show": "estrutura"}
BUILTIN_TEMPLATES = {
    "estrutura": "Estrutura (porta, produto único e show)",
    "corporativo": "Corporativo",
    "casamento": "Casamento e social",
}
MODE_LABELS = {"porta": "Porta", "produto_unico": "Produto único", "corporativo": "Corporativo", "social": "Social",
               "show": "Show"}

# Variantes da proposta para mostrar/esconder páginas e camadas (o social se divide em casamento e o resto)
VARIANTS = {
    "porta": "Porta (locação de estrutura)",
    "produto_unico": "Produto único",
    "corporativo": "Corporativo",
    "casamento": "Social: casamento",
    "social_outros": "Social: outros eventos",
    "show": "Show",
}

ASCENT = 0.968  # linha de base = topo da caixa de texto + ASCENT * tamanho (Montserrat, medido no Canva)
LEADING = 1.378  # entrelinha dos itens no Canva (42,7 pt para fonte de 31)

# Posições do Canva em pontos, com y medido do alto da página (como no PDF exportado).
# header: linhas de data/local/horário; content: área dos itens dentro do quadro; pill: faixa da forma de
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
MISSION = {"top": 376.3, "size": 25, "step": 34.5, "width": 480}  # missão genérica do social (não casamento)
HEADER_TOP = 16  # alto do texto da 1ª linha do cabeçalho do orçamento quando ele tem mais de 3 linhas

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

# Texto da missão por modo (campo {missao}); social só diz "casamento" para casamento
MISSION_TEXTS = {
    "porta": MISSION_ESTRUTURA,
    "produto_unico": MISSION_ESTRUTURA,
    "show": MISSION_ESTRUTURA,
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


COVER_SIZE = 30
COVER_TRACKING = 2.4  # espaçamento entre letras do nome e da data na capa (medido no Canva)

# Lista de itens: partes que entram e títulos de cada bloco (editáveis na camada)
ITEM_PARTS = {
    "itens": "Itens por bloco",
    "equipe": "Equipe",
    "incluso": "Incluso",
    "nao_incluso": "Não incluso",
    "valores": "Resumo de valores (quando a proposta mostra preço por item)",
}
ITEM_LABELS = {
    "estrutura": "Estrutura",
    "palco": "Palco e praticáveis",
    "som": "Sonorização",
    "iluminacao": "Iluminação",
    "video": "Vídeo",
    "outros": "Extra",
    "equipe": "Equipe",
    "incluso": "Incluso",
    "nao_incluso": "Não está incluso",
    "valores": "Valores",
}

COMMON_DEFAULTS = {"name": "", "x": 0.0, "y": 0.0, "w": 200.0, "h": 100.0, "opacity": 1.0, "hidden": False,
                   "locked": False, "show_in": []}
ELEMENT_DEFAULTS = {
    "text": {"text": "", "font": "Montserrat", "size": 25.0, "color": WHITE, "align": "center", "valign": "top",
             "line_height": 1.25, "letter_spacing": 0.0, "uppercase": False, "wrap": True, "fit": True,
             "grow": 0.0, "split": False},
    "image": {"asset": None, "fit": "cover", "radius": 0.0},
    "shape": {"shape": "rect", "fill": COPPER, "stroke": None, "stroke_width": 0.0, "radius": 0.0},
    "items": {"title_font": "Montserrat", "title_size": 40.0, "title_color": COPPER, "title_line_height": 1.22,
              "title_uppercase": True, "item_font": "Montserrat", "item_size": 25.0, "item_color": WHITE,
              "item_line_height": LEADING, "after_title": 14.0, "between": 17.6, "align": "center",
              "parts": {key: True for key in ITEM_PARTS}, "labels": {}},
}
PAGE_DEFAULTS = {"name": "", "background": None, "background_color": None, "show_in": [], "hidden": False}


def element(kind: str, element_id: str, **fields) -> dict:
    data = {"id": element_id, "type": kind, **COMMON_DEFAULTS, **ELEMENT_DEFAULTS[kind], **fields}
    if kind == "items":
        data["parts"] = {**ELEMENT_DEFAULTS["items"]["parts"], **fields.get("parts", {})}
        data["labels"] = dict(fields.get("labels", {}))
    data["show_in"] = list(data["show_in"])
    return data


def page(page_id: str, name: str, background: str | None, elements=(), **fields) -> dict:
    return {"id": page_id, **PAGE_DEFAULTS, "name": name, "background": background, **fields,
            "elements": list(elements)}


def _text(element_id: str, name: str, text: str, x: float, y: float, w: float, h: float, size: float, **fields):
    return element("text", element_id, name=name, text=text, x=round(x, 3), y=round(y, 3), w=round(w, 3),
                   h=round(h, 3), size=size, **fields)


def _cover(key: str, layout: dict) -> dict:
    # Nome e data de emissão em uma linha cada, encolhendo se não couberem (a largura de antes era a página
    # menos 120 pt, centralizada)
    style = dict(font="Montserrat-SemiBold", color=COPPER, letter_spacing=COVER_TRACKING, wrap=False)
    top = ASCENT * COVER_SIZE
    date_field = "{data_capa_completa}" if key == "casamento" else "{data_capa}"
    return page("capa", "Capa", f"canva/{key}/pagina1.jpg", [
        _text("capa-nome", "Nome do cliente", "{nome_capa}", 60, layout["cover_name"] - top, 690, 40, COVER_SIZE,
              uppercase=True, **style),
        _text("capa-data", "Data de emissão", date_field, 60, layout["cover_date"] - top, 690, 40, COVER_SIZE,
              **style),
    ])


def _canva_layers(key: str, number: int) -> list[dict] | None:
    """Textos de uma página do Canva como camadas (textos.json), ou None se a página sem texto não existe."""
    if not (CANVA_DIR / key / f"pagina{number}_sem_texto.jpg").exists():
        return None
    try:
        specs = json.loads((CANVA_DIR / key / "textos.json").read_text(encoding="utf-8")).get(f"pagina{number}")
    except (OSError, ValueError):
        return None
    if not specs:
        return None
    return [{"name": s["name"], "text": s["text"], "x": s["x"], "y": s["y"], "w": s["w"], "h": s["h"],
             "size": s["size"], "color": s.get("color", WHITE), "line_height": s["line_height"],
             "letter_spacing": s.get("letter_spacing", 0.0), "wrap": bool(s.get("wrap"))} for s in specs]


def _layer(element_id: str, spec: dict, **fields) -> dict:
    return _text(element_id, spec["name"], spec["text"], spec["x"], spec["y"], spec["w"], spec["h"], spec["size"],
                 color=spec["color"], line_height=spec["line_height"], letter_spacing=spec["letter_spacing"],
                 wrap=spec["wrap"], **fields)


def _generic_social_mission(**fields) -> dict:
    """Missão do evento social que não é casamento (sem referência no Canva): mesma posição de antes. Usa o campo
    {missao} (o texto "seu evento"), que a proposta pode editar no funil."""
    return _text("missao-texto-outros", "Texto da missão (outros eventos)", "{missao}",
                 (810 - MISSION["width"]) / 2, MISSION["top"], MISSION["width"], 1000, MISSION["size"],
                 line_height=MISSION["step"] / MISSION["size"], **fields)


def _mission_pages(key: str) -> list[dict]:
    layers = _canva_layers(key, 2)
    others = [v for v in VARIANTS if v != "casamento"]
    if key != "casamento":
        if not layers:
            return [page("missao", "Missão", f"canva/{key}/pagina2.jpg")]
        return [page("missao", "Missão", f"canva/{key}/pagina2_sem_texto.jpg",
                     [_layer("missao-texto", spec) for spec in layers])]
    if not layers:
        # Sem as camadas do Canva: o texto do casamento fica na imagem e os outros eventos usam a página sem
        # texto com a missão genérica ("seu evento") por cima
        return [
            page("missao", "Missão (casamento)", "canva/casamento/pagina2.jpg", show_in=["casamento"]),
            page("missao-outros", "Missão (outros eventos)", "canva/casamento/pagina2_sem_texto.jpg",
                 [_generic_social_mission()], show_in=others),
        ]
    # Uma página só: o texto do casamento (do Canva) e o dos outros eventos sociais, cada um na sua variante
    return [page("missao", "Missão", "canva/casamento/pagina2_sem_texto.jpg", [
        *[_layer("missao-texto", {**spec, "name": "Texto da missão (casamento)"}, show_in=["casamento"])
          for spec in layers[:1]],
        _generic_social_mission(show_in=others),
    ])]


CONTACT_IDS = {"Telefone": "contato-telefone", "Instagram": "contato-instagram", "Endereço": "contato-endereco"}


def _contact_page(key: str) -> dict:
    layers = _canva_layers(key, 5)
    if not layers:
        return page("contato", "Contato", f"canva/{key}/pagina5.jpg")
    return page("contato", "Contato", f"canva/{key}/pagina5_sem_texto.jpg", [
        _layer(CONTACT_IDS.get(spec["name"], f"contato-{i + 1}"), spec) for i, spec in enumerate(layers)
    ])


def _price_page(key: str, layout: dict) -> dict:
    header, content, pill = layout["header"], layout["content"], layout["pill"]
    total, terms = layout["total"], layout["terms"]
    # Cabeçalho pronto (datas, retirada/entrega, local e horário, conforme o tipo e as linhas marcadas na
    # calculadora): 3 linhas nas posições do Canva; com mais, sobe até HEADER_TOP (abaixo vem o logo)
    header_top = header["base"] - ASCENT * header["size"]
    x0, y0, x1, y1 = pill["box"]
    inner = (x1 - x0) - 40  # a forma de pagamento ficava centralizada na página, com 20 pt de folga de cada lado
    terms_text = "{condicoes}" + ("\nData: {data_emissao}" if key == "corporativo" else "")
    return page("orcamento", "Orçamento", f"canva/{key}/pagina4.jpg", [
        _text("orcamento-cabecalho", "Cabeçalho", "{cabecalho}", 40, header_top, 730, 3 * header["step"] + 2,
              header["size"], line_height=header["step"] / header["size"], wrap=False,
              grow=round(header_top - HEADER_TOP, 3)),
        element("items", "orcamento-itens", name="Itens da proposta", x=(810 - content["width"]) / 2,
                y=content["top"], w=content["width"], h=round(content["bottom"] - content["top"], 2),
                title_size=content["title"], item_size=content["item"], after_title=content["after_title"],
                between=content["between"]),
        # Linha de base de antes: meio da faixa + 0,35 x tamanho = centralizado com entrelinha 1,236. Texto longo
        # demais para uma linha legível: forma de pagamento e sinal em duas linhas menores (split)
        _text("orcamento-pagamento", "Forma de pagamento", "{pagamento}", 405 - inner / 2, y0, inner, y1 - y0,
              pill["size"], valign="middle", line_height=1.236, wrap=False, split=True),
        _text("orcamento-total", "Total", "{rotulo_total}: {total}", 50, total["base"] - ASCENT * total["size"], 710,
              round(total["size"] * 1.3, 2), total["size"], wrap=False),
        _text("orcamento-condicoes", "Condições", terms_text, (810 - terms["width"]) / 2, terms["top"],
              terms["width"], PAGE_SIZE[1] - 8 - terms["top"], terms["size"], line_height=1.25),
    ])


def default_template(key: str) -> dict:
    """Modelo padrão (o do Canva) de `key`; chave desconhecida usa o de estrutura."""
    if key not in LAYOUTS:
        key = "estrutura"
    layout = LAYOUTS[key]
    pages = [
        _cover(key, layout),
        *_mission_pages(key),
        page("referencias", "Referências", f"canva/{key}/pagina3.jpg"),
        _price_page(key, layout),
        _contact_page(key),
    ]
    return {"key": key, "name": BUILTIN_TEMPLATES[key], "width": PAGE_SIZE[0], "height": PAGE_SIZE[1],
            "pages": pages}
