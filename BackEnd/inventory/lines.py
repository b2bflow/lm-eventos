"""Linhas do estoque (Q30, Som, Iluminação...). As fixas são `LINES`; a equipe cria outras na tela de
Estoque, pelo próprio dropdown de linha do item ou do kit. Uma linha criada existe enquanto houver item
ou kit ativo nela (não há cadastro separado). No PDF, item de linha criada sai no bloco "Extra"."""
import re
import unicodedata

from inventory.models import LINES, InventoryItem, InventoryKit

MAX_LINE_LENGTH = 40


def _key(text: str) -> str:
    """Minúsculas, sem acento e sem espaço repetido: "iluminacao" é a mesma linha que "Iluminação"."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip()


def _used_lines(active_only: bool) -> list[str]:
    items = InventoryItem.objects(active=True) if active_only else InventoryItem.objects
    kits = InventoryKit.objects(active=True) if active_only else InventoryKit.objects
    return [line for line in [*items.distinct("line"), *kits.distinct("line")] if isinstance(line, str) and line]


def available_lines() -> list[str]:
    """Linhas fixas na ordem de sempre e depois as criadas pela equipe, em ordem alfabética."""
    seen = {_key(line) for line in LINES}
    extra = []
    for line in sorted(_used_lines(active_only=True), key=_key):
        if _key(line) not in seen:
            seen.add(_key(line))
            extra.append(line)
    return [*LINES, *extra]


def resolve_line(value) -> str:
    """Linha informada no item/kit. Se já existe (mesmo sem acento ou com outra caixa), devolve a
    existente; senão é uma linha nova. ValueError se vazia ou longa demais."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Informe a linha.")
    name = re.sub(r"\s+", " ", value).strip()
    if len(name) > MAX_LINE_LENGTH:
        raise ValueError(f"O nome da linha pode ter até {MAX_LINE_LENGTH} caracteres.")
    key = _key(name)
    for existing in [*LINES, *_used_lines(active_only=False)]:
        if _key(existing) == key:
            return existing
    return name
