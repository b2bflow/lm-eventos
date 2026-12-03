"""Separa os textos fixos das páginas do Canva em camadas editáveis do modelo do PDF.

Uso (quando a LM mudar um modelo no Canva; precisa de `pip install pymupdf`, que não vai para o deploy):

    python devtools/build_canva_layers.py <modelo> <PDF exportado do Canva> <página> [<página> ...]

Ex.: python devtools/build_canva_layers.py estrutura "Proposta Comercial.pdf" 2 5

Para cada página: grava `sales/pdf_assets/canva/<modelo>/pagina<N>_sem_texto.jpg` (fundo, fotos e ícones
sem os textos em Montserrat Regular) e guarda os textos em `textos.json` da pasta do modelo, com posição,
tamanho e entrelinha do Canva. O modelo padrão (sales/services/proposal_defaults.py) usa a página sem
texto com essas camadas por cima, então a LM muda missão, telefone, Instagram e endereço no editor de
Configurações. Textos de outras fontes (títulos em Montserrat ExtraLight) ficam na imagem.

Quando cabe, o texto vira parágrafo com quebra automática numa largura que reproduz as linhas do Canva;
senão fica com as quebras de linha do Canva.
"""
import json
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sales" / "pdf_assets" / "canva"
FONT = ROOT / "sales" / "pdf_assets" / "fonts" / "Montserrat-Regular.ttf"
EDITABLE_FONTS = ("Montserrat-Regular",)
ZOOM = 2  # 810x1440 pt -> 1620x2880 px, como as outras páginas
QUALITY = 82
ASCENT = 0.968
NAMES = {2: "Texto da missão", 5: None}
CONTACT_NAMES = ["Telefone", "Instagram", "Endereço"]

measure_font = pymupdf.Font(fontfile=str(FONT))


def width(text: str, size: float, tracking: float = 0.0) -> float:
    return measure_font.text_length(text, fontsize=size) + tracking * max(len(text) - 1, 0)


def editable_spans(page) -> list[dict]:
    """Linhas de texto editável com o espaçamento entre letras e o centro medidos letra a letra no Canva."""
    spans = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                chars = list(span["chars"])
                while chars and not chars[-1]["c"].strip():
                    chars.pop()
                while chars and not chars[0]["c"].strip():
                    chars.pop(0)
                if not chars or span["font"].split("+")[-1] not in EDITABLE_FONTS:
                    continue
                text = "".join(c["c"] for c in chars)
                size = span["size"]
                start = chars[0]["origin"][0]
                tracking = 0.0
                if len(chars) > 1:
                    advances = sum(width(c["c"], size) for c in chars[:-1])
                    tracking = (chars[-1]["origin"][0] - start - advances) / (len(chars) - 1)
                spans.append({"text": text, "size": round(size, 2), "color": f"#{span['color']:06X}",
                              "base": span["origin"][1], "tracking": tracking,
                              "center": start + width(text, size, tracking) / 2})
    return sorted(spans, key=lambda s: s["base"])


def group_blocks(spans: list[dict]) -> list[list[list[dict]]]:
    """Blocos (linhas próximas, mesma fonte) e, dentro de cada bloco, parágrafos (separados por linha em branco)."""
    blocks: list[list[list[dict]]] = []
    for span in spans:
        if blocks:
            last = blocks[-1][-1][-1]
            gap = span["base"] - last["base"]
            step = span["size"] * 1.5
            if span["size"] == last["size"] and span["color"] == last["color"] and gap <= step * 2.2:
                if gap > step:  # linha em branco no meio: novo parágrafo do mesmo bloco
                    blocks[-1].append([span])
                else:
                    blocks[-1][-1].append(span)
                continue
        blocks.append([[span]])
    return blocks


def wrap_width(paragraphs: list[list[dict]], size: float, tracking: float) -> float | None:
    """Largura em que a quebra automática (palavra por palavra) repete as linhas do Canva, ou None."""
    low, high = 0.0, float("inf")
    for lines in paragraphs:
        for i, line in enumerate(lines):
            low = max(low, width(line["text"], size, tracking))
            if i + 1 < len(lines):
                next_word = lines[i + 1]["text"].split()[0]
                high = min(high, width(f"{line['text']} {next_word}", size, tracking))
    if high == float("inf"):
        return None  # uma linha só por parágrafo: nada a reproduzir
    return round((low + high) / 2, 2) if high - low > 0.5 else None


def block_element(paragraphs: list[list[dict]], name: str) -> dict:
    first = paragraphs[0][0]
    size = first["size"]
    lines = [line for paragraph in paragraphs for line in paragraph]
    # Espaçamento entre letras e centro do bloco no Canva (o telefone, por exemplo, tem letras espaçadas e
    # fica 3 pt à esquerda do meio da página)
    tracking = sum(line["tracking"] for line in lines) / len(lines)
    tracking = round(tracking, 3) if abs(tracking) >= 0.01 else 0.0
    center = sum(line["center"] for line in lines) / len(lines)
    steps = [b["base"] - a["base"] for a, b in zip(lines, lines[1:]) if b["base"] - a["base"] < size * 1.6]
    step = round(sum(steps) / len(steps), 2) if steps else round(size * 1.25, 2)
    total_lines = round((lines[-1]["base"] - first["base"]) / step) + 1
    wrap = wrap_width(paragraphs, size, tracking)
    if wrap:
        text = "\n\n".join(" ".join(line["text"] for line in paragraph) for paragraph in paragraphs)
        box = wrap
    else:
        text = "\n\n".join("\n".join(line["text"] for line in paragraph) for paragraph in paragraphs)
        box = max(560.0, max(width(line["text"], size, tracking) for line in lines) + 20)
    return {
        "name": name, "text": text, "font": "Montserrat", "size": size, "color": first["color"],
        "letter_spacing": tracking,
        "x": round(center - box / 2, 2), "y": round(first["base"] - ASCENT * size, 3), "w": round(box, 2),
        "h": round(total_lines * step + 2, 2), "line_height": round(step / size, 4), "wrap": bool(wrap),
    }


def clear_text(page):
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["text"].strip() and span["font"].split("+")[-1] in EDITABLE_FONTS:
                    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)


def build(model: str, source: str, numbers: list[int]):
    folder = OUT / model
    texts_path = folder / "textos.json"
    texts = json.loads(texts_path.read_text(encoding="utf-8")) if texts_path.exists() else {}
    for number in numbers:
        doc = pymupdf.open(source)
        page = doc[number - 1]
        blocks = group_blocks(editable_spans(page))
        elements = []
        for i, paragraphs in enumerate(blocks):
            if number == 5:
                name = CONTACT_NAMES[i] if i < len(CONTACT_NAMES) else f"Texto {i + 1}"
            else:
                name = NAMES.get(number) or f"Texto {i + 1}"
            elements.append(block_element(paragraphs, name))
        clear_text(page)
        image = folder / f"pagina{number}_sem_texto.jpg"
        page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM)).save(str(image), jpg_quality=QUALITY)
        texts[f"pagina{number}"] = elements
        print(image.relative_to(OUT.parent), f"{image.stat().st_size // 1024} KB,",
              ", ".join(f"{e['name']} ({'parágrafo' if e['wrap'] else 'linhas do Canva'})" for e in elements))
    texts_path.write_text(json.dumps(texts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2], [int(n) for n in sys.argv[3:]])
