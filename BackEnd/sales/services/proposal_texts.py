"""Textos do PDF da proposta editados à mão no funil (popup "Abrir e editar" da aba Propostas).

Tudo o que a plataforma escreve por cima das páginas do Canva pode ser trocado só nesta proposta, sem recalcular
nem gerar nova versão: capa (nome e data), missão escrita (evento social que não é casamento), cabeçalho da
página do orçamento, blocos de itens com os títulos (Estrutura, Q30, Incluso...), forma de pagamento, total e
condições. `Proposal.pdf_texts` guarda só o que ficou diferente do padrão, por campo: o que não foi mexido segue a
regra de sempre (data de emissão, validade, nome do lead...).

Os blocos (`sections`) espelham `proposal_pdf._price_sections`: itens, equipe, "Incluso" e "Não está incluso" em
linha corrida (`inline`) e "Valores". Mude os dois juntos.
"""
from datetime import datetime

from crm.repositories.log_service_repository import ServiceLogRepository
from crm.services.pipeline_service import PermissionDeniedError
from users.permissions import has_role

MISSION_PAGE = "pagina2_sem_texto.jpg"  # só essa página de missão tem o texto escrito pela plataforma

# Campo -> rótulo (histórico do lead e mensagens de erro)
FIELDS = {
    "cover_name": "nome da capa",
    "cover_date": "data da capa",
    "mission": "texto da missão",
    "header": "cabeçalho",
    "sections": "itens e blocos",
    "payment": "forma de pagamento",
    "total_label": "rótulo do total",
    "total": "valor total",
    "invoice_note": "nota fiscal",
    "validity": "validade",
    "cancellation": "cancelamento",
    "issued_day": "data (rodapé)",
}
# Textos que não dependem do cálculo: passam para a nova versão feita na calculadora
CARRY_OVER = ("cover_name", "mission", "payment", "total_label", "cancellation")

LIMITS = {"cover_name": 40, "cover_date": 40, "total_label": 30, "total": 40, "invoice_note": 300, "validity": 300,
          "cancellation": 600, "issued_day": 40}
LIST_LIMITS = {"header": (8, 150), "payment": (2, 150), "mission": (8, 500)}  # (linhas, caracteres por linha)
MAX_SECTIONS, MAX_ITEMS, MAX_TITLE, MAX_ITEM = 20, 80, 60, 300


def editable_texts(context: dict) -> dict:
    """Os textos de um contexto do PDF (build_pdf_context) no formato do editor."""
    sections = [{"title": b["title"], "items": list(b["items"]), "inline": False} for b in context["blocks"]]
    for title, items in (("Incluso", context["included"]), ("Não está incluso", context["not_included"])):
        if items:
            sections.append({"title": title, "items": list(items), "inline": True})
    if context.get("price_summary"):
        sections.append({"title": "Valores", "items": list(context["price_summary"]), "inline": False})
    texts = {
        "cover_name": context.get("cover_name") or "",
        "cover_date": context.get("cover_date") or "",
        "header": list(context["header"]),
        "sections": sections,
        "payment": list(context["payment"]),
        "total_label": context["total_label"],
        "total": context["total"],
        "invoice_note": context.get("invoice_note") or "",
        "validity": context.get("validity") or "",
        "cancellation": context.get("cancellation") or "",
    }
    if context.get("mission_page") == MISSION_PAGE:
        texts["mission"] = list(context["mission"])
    if context.get("model") == "corporativo":  # só o modelo corporativo tem "Data: ..." no rodapé
        texts["issued_day"] = context.get("issued_day") or ""
    return texts


def apply_texts(context: dict, texts: dict | None) -> dict:
    """Contexto do PDF com os textos editados no lugar dos da regra (campo a campo)."""
    if not texts:
        return context
    context = dict(context)
    for key in ("cover_date", "total_label", "total", "issued_day"):
        if key in texts:
            context[key] = texts[key]
    if "cover_name" in texts:
        context["cover_name"] = texts["cover_name"].upper()  # a capa do Canva é em maiúsculas
    for key in ("invoice_note", "validity", "cancellation"):
        if key in texts:
            context[key] = texts[key] or None  # vazio tira a linha
    for key in ("header", "payment"):
        if key in texts:
            context[key] = list(texts[key])
    if "mission" in texts and context.get("mission_page") == MISSION_PAGE:
        context["mission"] = list(texts["mission"])
    if "sections" in texts:
        # Os blocos já vêm prontos: incluso, não incluso e valores ficam dentro deles
        context["blocks"] = [
            {"title": s["title"], "items": [" · ".join(s["items"])] if s.get("inline") and s["items"] else list(s["items"])}
            for s in texts["sections"]
        ]
        context["included"], context["not_included"], context["price_summary"] = [], [], []
    return context


def _clean_lines(key: str, value) -> list[str]:
    count, size = LIST_LIMITS[key]
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError(f"Campo inválido: {FIELDS[key]}.")
    lines = [v.strip() for v in value if v.strip()]
    if len(lines) > count or any(len(v) > size for v in lines):
        raise ValueError(f"{FIELDS[key].capitalize()}: até {count} linhas de {size} caracteres.")
    return lines


def _clean_sections(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > MAX_SECTIONS:
        raise ValueError(f"Itens e blocos: até {MAX_SECTIONS} blocos.")
    sections = []
    for raw in value:
        if not isinstance(raw, dict) or not isinstance(raw.get("title", ""), str) \
                or not isinstance(raw.get("items", []), list) or any(not isinstance(i, str) for i in raw.get("items", [])):
            raise ValueError("Bloco de itens inválido.")
        title = raw.get("title", "").strip()
        items = [i.strip() for i in raw.get("items", []) if i.strip()]
        if len(title) > MAX_TITLE or len(items) > MAX_ITEMS or any(len(i) > MAX_ITEM for i in items):
            raise ValueError(f"Cada bloco: título até {MAX_TITLE} caracteres e até {MAX_ITEMS} linhas de {MAX_ITEM}.")
        if title or items:  # bloco vazio sai do PDF
            sections.append({"title": title, "items": items, "inline": bool(raw.get("inline"))})
    return sections


def clean_texts(raw, defaults: dict) -> dict:
    """Valida o que veio do editor e devolve só os campos diferentes do padrão. Campos que o modelo não tem
    (missão de casamento/estrutura, data do rodapé fora do corporativo) são recusados."""
    if not isinstance(raw, dict):
        raise ValueError("Textos inválidos.")
    cleaned = {}
    for key, value in raw.items():
        if key not in FIELDS or key not in defaults:
            raise ValueError(f"Campo que esta proposta não tem: {key}.")
        if key == "sections":
            value = _clean_sections(value)
        elif key in LIST_LIMITS:
            value = _clean_lines(key, value)
        else:
            if not isinstance(value, str):
                raise ValueError(f"Campo inválido: {FIELDS[key]}.")
            value = value.strip()
            if len(value) > LIMITS[key]:
                raise ValueError(f"{FIELDS[key].capitalize()}: até {LIMITS[key]} caracteres.")
        if key in ("cover_name", "cover_date", "total_label", "total") and not value:
            raise ValueError(f"{FIELDS[key].capitalize()} não pode ficar vazio.")
        if key == "cover_name":
            value = value.upper()
        if value != defaults[key]:
            cleaned[key] = value
    return cleaned


def carry_over(texts: dict | None) -> dict:
    """Textos editados que a nova versão (calculadora) herda: os que não dependem do cálculo."""
    return {k: v for k, v in (texts or {}).items() if k in CARRY_OVER}


class ProposalTextsService:
    """Lê e grava os textos editados do PDF de uma proposta."""

    def __init__(self, proposals=None):
        from sales.services.proposal_service import ProposalService
        self.proposals = proposals or ProposalService()

    def _state(self, proposal, user) -> dict:
        context = self.proposals.pdf_context(proposal, texts={})
        defaults = editable_texts(context)
        edited = {k: v for k, v in (proposal.pdf_texts or {}).items() if k in defaults}
        return {
            "proposal_id": str(proposal.id), "version": proposal.version, "mode": proposal.mode,
            "model": context["model"], "total_value": proposal.total,
            # Os gravados direto (não relidos do PDF): blocos em linha corrida continuam linha a linha
            "texts": {**defaults, **edited}, "defaults": defaults, "edited": sorted(edited),
            "can_edit_total": has_role(user),
        }

    def get(self, proposal_id: str, user=None) -> dict:
        from sales.services.proposal_service import _proposal
        return self._state(_proposal(proposal_id), user)

    def save(self, proposal_id: str, raw, user=None) -> dict:
        from sales.services.proposal_service import _operator, _proposal
        proposal = _proposal(proposal_id)
        defaults = editable_texts(self.proposals.pdf_context(proposal, texts={}))
        texts = clean_texts(raw, defaults)
        before = dict(proposal.pdf_texts or {})
        # O valor total escrito no PDF é preço: só admin troca (a SDR não dá desconto sem a Erica)
        if texts.get("total", defaults["total"]) != before.get("total", defaults["total"]) and not has_role(user):
            raise PermissionDeniedError("Só a Erica (admin) altera o valor total escrito na proposta.")
        changed = sorted(k for k in set(texts) | set(before) if texts.get(k) != before.get(k))
        if changed:
            proposal.pdf_texts = texts
            proposal.updated_at = datetime.utcnow()
            proposal.save()
            ServiceLogRepository.create_log(
                customer=proposal.customer, operator_id=_operator(user), action_type="LEAD_UPDATED",
                description=f"Textos do PDF da proposta v{proposal.version} editados: "
                            f"{', '.join(FIELDS[k] for k in changed)}.",
                metadata={"proposal_id": str(proposal.id), "version": proposal.version, "fields": changed},
            )
        return self._state(proposal, user)

    def preview(self, proposal_id: str, raw, user=None) -> tuple[bytes, str]:
        """PDF com os textos do editor, sem gravar."""
        from sales.services.proposal_pdf import file_name, render_pdf
        from sales.services.proposal_service import _proposal
        proposal = _proposal(proposal_id)
        defaults = editable_texts(self.proposals.pdf_context(proposal, texts={}))
        context = self.proposals.pdf_context(proposal, texts=clean_texts(raw, defaults))
        return render_pdf(context), file_name(context)
