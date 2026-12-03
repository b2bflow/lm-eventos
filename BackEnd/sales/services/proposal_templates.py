"""Modelos do PDF da proposta editados em Configurações > Modelos de proposta (editor no estilo do Canva).

Aqui ficam a gravação (com histórico de versões), as imagens enviadas no editor (GridFS, servidas por link
assinado), qual modelo cada modo da calculadora usa e os dados de exemplo do editor. O formato do modelo e os
padrões do Canva estão em proposal_defaults; o desenho em proposal_pdf.

Os três modelos do Canva (estrutura, corporativo, casamento) só viram documento quando alguém os edita:
sem documento vale o padrão, e "Restaurar padrão" apaga o documento (a versão editada fica no histórico).
"""
import copy
import math
import os
import re
import tempfile
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

from bson import ObjectId
from django.core import signing
from PIL import Image, ImageOps

from crm.models.lm_settings_model import LmSettings
from sales.catalog import SOCIAL_BASIC_PACKAGE, merge_price_table
from sales.formatting import format_brl
from sales.models import Proposal, ProposalAsset, ProposalTemplate, ProposalTemplateVersion
from sales.services.proposal_defaults import (
    BUILTIN_TEMPLATES, COMMON_DEFAULTS, ELEMENT_DEFAULTS, ITEM_LABELS, ITEM_PARTS, MODE_LABELS, MODE_MODELS,
    PAGE_DEFAULTS, PAGE_SIZE, VARIANTS, default_template,
)
from sales.services.proposal_pdf import (
    ASSETS, FIELDS, FIT_ITERATIONS, FONTS, ITEM_SCALES, MIN_FIT, SPLIT_MIN, build_pdf_context, builtin_asset_path,
    font_ascent, proposal_variant, render_pdf,
)

MAX_PAGES = 30
MAX_ELEMENTS = 200
MAX_TEXT = 5000
MAX_VERSIONS = 30
MAX_CUSTOM_TEMPLATES = 50
MAX_UPLOAD_MB = 15
MAX_IMAGE_SIDE = 3000  # lado maior da imagem guardada (a página inteira do Canva tem 1620 x 2880)
ASSET_SALT = "lm-proposal-asset"
ASSET_CACHE = Path(os.getenv("PROPOSAL_ASSET_CACHE") or Path(tempfile.gettempdir()) / "lm_proposal_assets")

OBJECT_ID_RE = re.compile(r"^[0-9a-f]{24}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
CUSTOM_KEY_RE = re.compile(r"^m-[0-9a-f]{24}$")

NUMBERS = {  # campo: (mínimo, máximo)
    "x": (-5000, 5000), "y": (-5000, 5000), "w": (1, 5000), "h": (1, 5000), "opacity": (0, 1),
    "size": (2, 400), "line_height": (0.5, 5), "letter_spacing": (-20, 100), "radius": (0, 2500),
    "stroke_width": (0, 200), "title_size": (2, 400), "item_size": (2, 400), "title_line_height": (0.5, 5),
    "item_line_height": (0.5, 5), "after_title": (-200, 500), "between": (-200, 500), "grow": (0, 1500),
}
BOOLEANS = ("hidden", "locked", "uppercase", "wrap", "title_uppercase", "split")
CHOICES = {
    "align": ("left", "center", "right"),
    "valign": ("top", "middle", "bottom"),
    "shape": ("rect", "ellipse"),
}
COLORS = ("color", "title_color", "item_color")
OPTIONAL_COLORS = ("fill", "stroke")


class TemplateNotFound(Exception):
    pass


class TemplateConflict(Exception):
    pass


def _now() -> datetime:
    now = datetime.utcnow()
    return now.replace(microsecond=now.microsecond // 1000 * 1000)  # o Mongo guarda milissegundos


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _user_label(user) -> str | None:
    if not user:
        return None
    full = " ".join(p for p in (getattr(user, "first_name", ""), getattr(user, "last_name", "")) if p).strip()
    return full or getattr(user, "username", None) or getattr(user, "email", None)


def _new_id() -> str:
    return f"el-{ObjectId()}"


# --- Imagens ---------------------------------------------------------------------------------

def asset_url(ref: str) -> str:
    """Link da imagem para o painel (assinado: abre sem login, como o PDF da proposta)."""
    token = signing.Signer(salt=ASSET_SALT).sign(ref).rsplit(":", 1)[1]
    return f"/api/v1/sales/proposal-assets/?ref={quote(ref, safe='')}&t={token}"


def valid_asset_token(ref: str | None, token: str | None) -> bool:
    if not ref or not token:
        return False
    try:
        return signing.Signer(salt=ASSET_SALT).unsign(f"{ref}:{token}") == ref
    except signing.BadSignature:
        return False


def _uploaded(ref: str | None) -> ProposalAsset | None:
    if not isinstance(ref, str) or not OBJECT_ID_RE.match(ref):
        return None
    return ProposalAsset.objects(id=ref).first()


def asset_exists(ref: str | None) -> bool:
    return bool(builtin_asset_path(ref)) or _uploaded(ref) is not None


def asset_path(ref: str | None) -> str | None:
    """Caminho local da imagem para o ReportLab (as enviadas vão para um cache em disco: o PDF embute o JPEG sem
    decodificar quando recebe o arquivo)."""
    path = builtin_asset_path(ref)
    if path:
        return path
    asset = _uploaded(ref)
    if not asset:
        return None
    cached = ASSET_CACHE / f"{ref}{'.png' if asset.content_type == 'image/png' else '.jpg'}"
    if not cached.exists():
        ASSET_CACHE.mkdir(parents=True, exist_ok=True)
        partial = cached.with_name(f"{cached.stem}.{os.getpid()}.part")
        partial.write_bytes(asset.data.read())
        os.replace(partial, cached)
    return str(cached)


def asset_content(ref: str) -> tuple[bytes, str] | None:
    path = builtin_asset_path(ref)
    if path:
        return Path(path).read_bytes(), "image/png" if path.lower().endswith(".png") else "image/jpeg"
    asset = _uploaded(ref)
    if not asset:
        return None
    return asset.data.read(), asset.content_type or "image/jpeg"


def _asset_payload(asset: ProposalAsset) -> dict:
    ref = str(asset.id)
    return {"ref": ref, "url": asset_url(ref), "name": asset.file_name, "width": asset.width, "height": asset.height,
            "created_at": _iso(asset.created_at), "builtin": False}


def save_asset(uploaded, user=None) -> dict:
    """Guarda a imagem enviada no editor. Foto de celular é girada pelo EXIF; maior que MAX_IMAGE_SIDE é
    reduzida; com transparência vira PNG, sem transparência JPEG."""
    if uploaded is None:
        raise ValueError("Envie uma imagem.")
    if getattr(uploaded, "size", 0) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"A imagem passa de {MAX_UPLOAD_MB} MB.")
    raw = uploaded.read()
    try:
        image = Image.open(BytesIO(raw))
        image.load()
    except Exception:
        raise ValueError("O arquivo não é uma imagem. Use JPG, PNG ou WEBP.")
    if image.format not in ("JPEG", "PNG", "WEBP", "GIF", "BMP"):
        raise ValueError("Formato de imagem não aceito. Use JPG, PNG ou WEBP.")
    original_format = image.format
    changed = image.getexif().get(0x0112, 1) not in (None, 1)  # foto de celular "deitada" pelo EXIF
    image = ImageOps.exif_transpose(image)
    alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
    if max(image.size) > MAX_IMAGE_SIDE:
        image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.LANCZOS)
        changed = True
    if original_format == "JPEG" and not changed and image.mode in ("RGB", "L"):
        data, content_type = raw, "image/jpeg"  # JPEG comum: guarda como veio (sem perder qualidade)
    else:
        out = BytesIO()
        if alpha:
            image.convert("RGBA").save(out, "PNG", optimize=True)
            content_type = "image/png"
        else:
            image.convert("RGB").save(out, "JPEG", quality=90, optimize=True)
            content_type = "image/jpeg"
        data = out.getvalue()
    name = os.path.basename(getattr(uploaded, "name", "") or "imagem")[:80] or "imagem"
    asset = ProposalAsset(file_name=name, content_type=content_type, width=image.size[0], height=image.size[1],
                          size=len(data), created_by=_user_label(user))
    asset.data.put(data, content_type=content_type, filename=name)
    asset.save()
    return _asset_payload(asset)


def list_assets(limit: int = 80) -> dict:
    """Imagens para o editor: as enviadas (mais novas primeiro) e as páginas do Canva que vêm com o sistema."""
    uploaded = [_asset_payload(a) for a in ProposalAsset.objects.order_by("-created_at").limit(limit)]
    builtin = []
    for path in sorted((ASSETS / "canva").glob("*/*.jpg")):
        ref = f"canva/{path.parent.name}/{path.name}"
        if builtin_asset_path(ref):
            builtin.append({"ref": ref, "url": asset_url(ref), "builtin": True,
                            "name": f"{BUILTIN_TEMPLATES.get(path.parent.name, path.parent.name)}: {path.stem}"})
    return {"uploaded": uploaded, "builtin": builtin}


# --- Validação -------------------------------------------------------------------------------

def _num(value, default, low, high):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return round(min(max(number, low), high), 3)


def _color(value, default, optional=False):
    if value is None or value == "":
        return None if optional else default
    if isinstance(value, str) and COLOR_RE.match(value):
        return value.upper()
    raise ValueError(f"Cor inválida: {value!r}. Use o formato #RRGGBB.")


def _variants(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v for i, v in enumerate(value) if v in VARIANTS and v not in value[:i]]


class _Cleaner:
    def __init__(self):
        self.ids: set[str] = set()
        self.assets: dict[str, bool] = {}

    def unique_id(self, value, prefix: str = "el") -> str:
        value = value if isinstance(value, str) and ID_RE.match(value) and value not in self.ids else None
        value = value or f"{prefix}-{ObjectId()}"
        self.ids.add(value)
        return value

    def asset(self, ref):
        if ref in (None, ""):
            return None
        if not isinstance(ref, str):
            raise ValueError("Imagem inválida no modelo.")
        if ref not in self.assets:
            self.assets[ref] = asset_exists(ref)
        if not self.assets[ref]:
            raise ValueError("Uma imagem do modelo não existe mais. Troque a imagem e salve de novo.")
        return ref

    def element(self, raw) -> dict:
        if not isinstance(raw, dict):
            raise ValueError("Camada inválida no modelo.")
        kind = raw.get("type")
        if kind not in ELEMENT_DEFAULTS:
            raise ValueError(f"Tipo de camada desconhecido: {kind!r}.")
        el = {"id": self.unique_id(raw.get("id")), "type": kind}
        for field, default in {**COMMON_DEFAULTS, **ELEMENT_DEFAULTS[kind]}.items():
            value = raw.get(field, default)
            if field in NUMBERS:
                el[field] = _num(value, default, *NUMBERS[field])
            elif field in BOOLEANS or (field == "fit" and kind == "text"):
                el[field] = value if isinstance(value, bool) else default
            elif field == "fit":
                el[field] = value if value in ("cover", "contain", "stretch") else default
            elif field in CHOICES:
                el[field] = value if value in CHOICES[field] else default
            elif field in ("font", "title_font", "item_font"):
                el[field] = value if value in FONTS else default
            elif field in COLORS:
                el[field] = _color(value, default)
            elif field in OPTIONAL_COLORS:
                el[field] = _color(value, default, optional=True)
            elif field == "show_in":
                el[field] = _variants(value)
            elif field == "text":
                el[field] = value[:MAX_TEXT] if isinstance(value, str) else ""
            elif field == "name":
                el[field] = value.strip()[:80] if isinstance(value, str) else ""
            elif field == "asset":
                el[field] = self.asset(value)
            elif field == "parts":
                value = value if isinstance(value, dict) else {}
                el[field] = {key: value[key] if isinstance(value.get(key), bool) else True for key in ITEM_PARTS}
            elif field == "labels":
                value = value if isinstance(value, dict) else {}
                el[field] = {k: v[:80] for k, v in value.items() if k in ITEM_LABELS and isinstance(v, str)}
        return el

    def page(self, raw) -> dict:
        if not isinstance(raw, dict):
            raise ValueError("Página inválida no modelo.")
        elements = raw.get("elements") or []
        if not isinstance(elements, list):
            raise ValueError("Camadas inválidas no modelo.")
        if len(elements) > MAX_ELEMENTS:
            raise ValueError(f"Uma página pode ter no máximo {MAX_ELEMENTS} camadas.")
        return {
            "id": self.unique_id(raw.get("id"), "pg"),
            "name": raw["name"].strip()[:80] if isinstance(raw.get("name"), str) else "",
            "background": self.asset(raw.get("background")),
            "background_color": _color(raw.get("background_color"), None, optional=True),
            "show_in": _variants(raw.get("show_in")),
            "hidden": raw.get("hidden") if isinstance(raw.get("hidden"), bool) else False,
            "elements": [self.element(el) for el in elements],
        }


def clean_template(data) -> dict:
    """Confere e normaliza o modelo que veio do editor (campos desconhecidos saem, números ficam nos limites)."""
    if not isinstance(data, dict):
        raise ValueError("Modelo inválido.")
    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("O modelo precisa de pelo menos uma página.")
    if len(pages) > MAX_PAGES:
        raise ValueError(f"O modelo pode ter no máximo {MAX_PAGES} páginas.")
    cleaner = _Cleaner()
    name = data.get("name").strip()[:80] if isinstance(data.get("name"), str) else ""
    return {"name": name or "Modelo sem nome", "width": PAGE_SIZE[0], "height": PAGE_SIZE[1],
            "pages": [cleaner.page(p) for p in pages]}


# --- Modelos ---------------------------------------------------------------------------------

def _with_defaults(page: dict) -> dict:
    """Página gravada com os campos que as camadas ganharam depois (ex.: grow, split) no valor padrão."""
    elements = [{**copy.deepcopy({**COMMON_DEFAULTS, **ELEMENT_DEFAULTS.get(el.get("type"), {})}), **el}
                for el in page.get("elements") or [] if isinstance(el, dict)]
    return {**copy.deepcopy(PAGE_DEFAULTS), **page, "elements": elements}


def _doc_template(doc: ProposalTemplate) -> dict:
    return {"key": doc.key, "name": doc.name, "width": doc.width or PAGE_SIZE[0], "height": doc.height or PAGE_SIZE[1],
            "pages": [_with_defaults(p) for p in copy.deepcopy(list(doc.pages or [])) if isinstance(p, dict)]}


def _custom_keys() -> set[str]:
    return {d.key for d in ProposalTemplate.objects(key__startswith="m-").only("key")}


def get_template(key: str) -> dict:
    doc = ProposalTemplate.objects(key=key).first()
    if doc:
        return _doc_template(doc)
    if key in BUILTIN_TEMPLATES:
        return default_template(key)
    raise TemplateNotFound("Modelo não encontrado.")


def _asset_refs(template: dict) -> set[str]:
    refs = set()
    for page in template.get("pages") or []:
        if page.get("background"):
            refs.add(page["background"])
        refs.update(el["asset"] for el in page.get("elements") or [] if el.get("type") == "image" and el.get("asset"))
    return refs


def mode_templates() -> dict:
    """Modelo usado por cada modo da calculadora (o escolhido em Configurações ou o padrão do Canva)."""
    configured = LmSettings.get().proposal_templates or {}
    available = set(BUILTIN_TEMPLATES) | _custom_keys()
    return {mode: configured[mode] if configured.get(mode) in available else default
            for mode, default in MODE_MODELS.items()}


def template_info(key: str) -> dict:
    doc = ProposalTemplate.objects(key=key).first()
    if not doc and key not in BUILTIN_TEMPLATES:
        raise TemplateNotFound("Modelo não encontrado.")
    template = _doc_template(doc) if doc else default_template(key)
    return {
        "template": template,
        "builtin": key in BUILTIN_TEMPLATES,
        "customized": doc is not None,
        "updated_at": _iso(doc.updated_at) if doc else None,
        "updated_by": doc.updated_by if doc else None,
        "assets": {ref: asset_url(ref) for ref in _asset_refs(template)},
        "modes": [mode for mode, chosen in mode_templates().items() if chosen == key],
    }


def list_templates() -> dict:
    docs = {d.key: d for d in ProposalTemplate.objects}
    custom = sorted((k for k in docs if k not in BUILTIN_TEMPLATES), key=lambda k: docs[k].created_at or datetime.min)
    mapping = mode_templates()
    items = []
    for key in [*BUILTIN_TEMPLATES, *custom]:
        doc = docs.get(key)
        template = _doc_template(doc) if doc else default_template(key)
        cover = next((p["background"] for p in template["pages"] if p.get("background") and not p.get("hidden")), None)
        items.append({
            "key": key, "name": template["name"], "builtin": key in BUILTIN_TEMPLATES, "customized": doc is not None,
            "updated_at": _iso(doc.updated_at) if doc else None, "updated_by": doc.updated_by if doc else None,
            "pages": len(template["pages"]), "thumbnail": asset_url(cover) if cover else None,
            "modes": [mode for mode, chosen in mapping.items() if chosen == key],
        })
    return {"templates": items, "modes": mapping, "mode_labels": MODE_LABELS,
            "default_modes": dict(MODE_MODELS)}


def _archive(doc: ProposalTemplate, user, reason: str):
    ProposalTemplateVersion(key=doc.key, name=doc.name, width=doc.width, height=doc.height, pages=list(doc.pages or []),
                            edited_at=doc.updated_at, edited_by=doc.updated_by, saved_at=_now(),
                            saved_by=_user_label(user), reason=reason).save()
    for old in ProposalTemplateVersion.objects(key=doc.key).order_by("-saved_at").skip(MAX_VERSIONS):
        old.delete()


def save_template(key: str, data, user=None, base_updated_at=..., ) -> dict:
    """Grava o modelo. `base_updated_at` = o `updated_at` que o editor carregou (None = estava no padrão); se
    alguém gravou depois, recusa (TemplateConflict) em vez de apagar o trabalho do outro."""
    doc = ProposalTemplate.objects(key=key).first()
    if not doc and key not in BUILTIN_TEMPLATES:
        raise TemplateNotFound("Modelo não encontrado.")
    clean = clean_template(data)
    if base_updated_at is not ...:
        current = _iso(doc.updated_at) if doc else None
        if (base_updated_at or None) != current:
            raise TemplateConflict("Este modelo foi alterado por outra pessoa depois que você abriu. "
                                   "Recarregue para ver a versão atual.")
    if doc:
        _archive(doc, user, "Edição")
    else:
        doc = ProposalTemplate(key=key, created_at=_now())
    doc.name, doc.width, doc.height, doc.pages = clean["name"], clean["width"], clean["height"], clean["pages"]
    doc.updated_at, doc.updated_by = _now(), _user_label(user)
    doc.save()
    return template_info(key)


def rename_template(key: str, name, user=None) -> dict:
    name = name.strip()[:80] if isinstance(name, str) else ""
    if not name:
        raise ValueError("Informe o nome do modelo.")
    doc = ProposalTemplate.objects(key=key).first()
    if not doc:
        if key not in BUILTIN_TEMPLATES:
            raise TemplateNotFound("Modelo não encontrado.")
        base = default_template(key)
        doc = ProposalTemplate(key=key, width=base["width"], height=base["height"], pages=base["pages"],
                               created_at=_now())
    doc.name = name
    doc.updated_at, doc.updated_by = _now(), _user_label(user)
    doc.save()
    return template_info(key)


def create_template(name, copy_from: str | None = None, user=None) -> dict:
    """Novo modelo: cópia de outro (padrão) ou uma página em branco."""
    if len(_custom_keys()) >= MAX_CUSTOM_TEMPLATES:
        raise ValueError(f"Limite de {MAX_CUSTOM_TEMPLATES} modelos criados. Exclua algum antes.")
    if copy_from:
        source = get_template(copy_from)
    else:
        source = {"name": "", "width": PAGE_SIZE[0], "height": PAGE_SIZE[1],
                  "pages": [{"id": "pg-1", **PAGE_DEFAULTS, "name": "Página 1", "background_color": "#111111",
                             "elements": []}]}
    clean = clean_template({**source, "name": name if isinstance(name, str) and name.strip()
                            else f"Cópia de {source['name']}" if copy_from else "Novo modelo"})
    now = _now()
    key = f"m-{ObjectId()}"
    ProposalTemplate(key=key, name=clean["name"], width=clean["width"], height=clean["height"], pages=clean["pages"],
                     created_at=now, updated_at=now, updated_by=_user_label(user)).save()
    return template_info(key)


def reset_template(key: str, user=None) -> dict | None:
    """Modelo do Canva: volta ao padrão. Modelo criado: exclui (os modos que o usavam voltam ao padrão)."""
    doc = ProposalTemplate.objects(key=key).first()
    if key in BUILTIN_TEMPLATES:
        if doc:
            _archive(doc, user, "Antes de restaurar o padrão")
            doc.delete()
        return template_info(key)
    if not doc:
        raise TemplateNotFound("Modelo não encontrado.")
    _archive(doc, user, "Modelo excluído")
    doc.delete()
    settings = LmSettings.get()
    mapping = {mode: chosen for mode, chosen in (settings.proposal_templates or {}).items() if chosen != key}
    if mapping != (settings.proposal_templates or {}):
        settings.proposal_templates = mapping
        settings.save()
    return None


def list_versions(key: str) -> list[dict]:
    if key not in BUILTIN_TEMPLATES and not ProposalTemplate.objects(key=key).first():
        raise TemplateNotFound("Modelo não encontrado.")
    return [{"id": str(v.id), "name": v.name, "pages": len(v.pages or []), "edited_at": _iso(v.edited_at),
             "edited_by": v.edited_by, "saved_at": _iso(v.saved_at), "saved_by": v.saved_by, "reason": v.reason}
            for v in ProposalTemplateVersion.objects(key=key).order_by("-saved_at").limit(MAX_VERSIONS)]


def restore_version(key: str, version_id: str, user=None) -> dict:
    version = (ProposalTemplateVersion.objects(id=version_id, key=key).first()
               if isinstance(version_id, str) and OBJECT_ID_RE.match(version_id) else None)
    if not version:
        raise TemplateNotFound("Versão não encontrada.")
    clean = clean_template({"name": version.name, "pages": version.pages})
    doc = ProposalTemplate.objects(key=key).first()
    if doc:
        _archive(doc, user, "Antes de voltar a uma versão anterior")
    elif key in BUILTIN_TEMPLATES:
        doc = ProposalTemplate(key=key, created_at=_now())
    else:
        raise TemplateNotFound("Modelo não encontrado.")
    doc.name, doc.width, doc.height, doc.pages = clean["name"], clean["width"], clean["height"], clean["pages"]
    doc.updated_at, doc.updated_by = _now(), _user_label(user)
    doc.save()
    return template_info(key)


def set_mode_templates(data, user=None) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Informe o modelo de cada modo.")
    available = set(BUILTIN_TEMPLATES) | _custom_keys()
    mapping = mode_templates()
    for mode, key in data.items():
        if mode not in MODE_MODELS:
            raise ValueError(f"Modo desconhecido: {mode}.")
        if key not in available:
            raise ValueError("Modelo não encontrado.")
        mapping[mode] = key
    settings = LmSettings.get()
    settings.proposal_templates = {mode: key for mode, key in mapping.items() if key != MODE_MODELS[mode]}
    settings.updated_at = datetime.utcnow()
    settings.save()
    return mode_templates()


def template_for_mode(mode: str | None) -> dict:
    """Modelo que o PDF de uma proposta deste modo usa (o escolhido em Configurações, editado ou padrão)."""
    key = (LmSettings.get().proposal_templates or {}).get(mode) or MODE_MODELS.get(mode, "estrutura")
    doc = ProposalTemplate.objects(key=key).first()
    if doc:
        return _doc_template(doc)
    return default_template(key if key in BUILTIN_TEMPLATES else MODE_MODELS.get(mode, "estrutura"))


# --- Editor: dados de exemplo e prévia --------------------------------------------------------

def editor_meta() -> dict:
    """O que o editor precisa para desenhar a página igual ao PDF e montar os menus."""
    return {
        "page": {"width": PAGE_SIZE[0], "height": PAGE_SIZE[1]},
        "fields": [{"key": key, "label": label, "group": group} for key, label, group in FIELDS],
        "fonts": [{"key": key, "label": label, "ascent": font_ascent(key)} for key, label in FONTS.items()],
        "variants": [{"key": key, "label": label} for key, label in VARIANTS.items()],
        "item_parts": [{"key": key, "label": label} for key, label in ITEM_PARTS.items()],
        "item_labels": ITEM_LABELS,
        "element_defaults": {kind: {**COMMON_DEFAULTS, **defaults} for kind, defaults in ELEMENT_DEFAULTS.items()},
        "page_defaults": PAGE_DEFAULTS,
        "fit": {"min_fit": MIN_FIT, "iterations": FIT_ITERATIONS, "item_scales": list(ITEM_SCALES),
                "split_min": SPLIT_MIN},
        "mode_labels": MODE_LABELS,
        "upload_max_mb": MAX_UPLOAD_MB,
    }


SAMPLE_CUSTOMERS = {
    "porta": {"name": "Lucas Andrade"},
    "produto_unico": {"name": "Beatriz Lima"},
    "corporativo": {"name": "Leandro Martins", "company": "Grupo Aurora", "venue": "Centro de Convenções"},
    "casamento": {"name": "Ana Paula e Rafael", "celebration_type": "Casamento", "venue": "Espaço Villa Bella"},
    "social_outros": {"name": "Júlia Ribeiro", "celebration_type": "Aniversário de 15 anos",
                      "venue": "Salão Jardim"},
    "show": {"name": "Banda Horizonte", "venue": "Arena Goiânia"},
}


def _sample_proposal(variant: str, today: date) -> dict:
    table = merge_price_table(None)
    event = (today + timedelta(days=45)).isoformat()
    if variant == "porta":
        lines = [
            {"code": "q30_torre_5m", "name": "Torre Q30 5 m", "block": "estrutura", "qty": 4, "unit": "peça"},
            {"code": "q30_cubo_5_faces", "name": "Cubo 5 faces Q30", "block": "estrutura", "qty": 4, "unit": "unidade"},
            {"code": "q30_sapata", "name": "Sapata Q30", "block": "estrutura", "qty": 4, "unit": "unidade"},
        ]
        return {"mode": "porta", "inputs": {"pickup_date": event, "return_date": (today + timedelta(days=48)).isoformat()},
                "lines": lines, "costs": [], "total": 1240}
    if variant == "produto_unico":
        lines = [{"code": "som_mesa_digital", "name": "Mesa de canais digital", "block": "som", "qty": 1,
                  "unit": "unidade"}]
        return {"mode": "produto_unico", "inputs": {"event_date": event, "delivery": "entrega"}, "lines": lines,
                "costs": [{"code": "frete_manual", "subtotal": 150}], "total": 450}
    if variant in ("corporativo", "show"):
        from sales.services.quote_calculator import CorporateInput, calculate_corporativo
        result = calculate_corporativo(CorporateInput(guests=200, band="voz_violao", extra_mics=2, digital_mixer=1),
                                       table).to_dict()
        return {"mode": variant, "inputs": {"event_date": event, "start_time": "19:00", "end_time": "23:00"},
                "lines": result["lines"], "costs": result["operational"], "items_total": result["items_total"],
                "total": result["total"]}
    from sales.services.quote_calculator import SocialInput, calculate_social
    result = calculate_social(SocialInput(guests=150, **SOCIAL_BASIC_PACKAGE), table).to_dict()
    return {"mode": "social", "inputs": {"event_date": event, "start_time": "20:00", "end_time": "02:00"},
            "lines": result["lines"], "costs": result["operational"], "items_total": result["items_total"],
            "total": 12680, "with_invoice": True}


def sample_context(variant: str | None = None, proposal_id: str | None = None) -> dict:
    """Contexto do PDF para o editor: de uma proposta de verdade ou de um exemplo da variante."""
    if proposal_id:
        proposal = (Proposal.objects(id=proposal_id).first()
                    if isinstance(proposal_id, str) and OBJECT_ID_RE.match(proposal_id) else None)
        if not proposal:
            raise TemplateNotFound("Proposta não encontrada.")
        from sales.services.proposal_service import ProposalService
        return ProposalService().pdf_context(proposal)  # com os textos editados na proposta, como no PDF dela
    variant = variant if variant in VARIANTS else "corporativo"
    today = date.today()
    settings = LmSettings.get().to_dict()
    days = int(settings.get("proposal_validity_days") or 5)
    return build_pdf_context(_sample_proposal(variant, today), SAMPLE_CUSTOMERS[variant], settings,
                             valid_until=datetime.combine(today + timedelta(days=days), datetime.min.time()),
                             issued_at=datetime.combine(today, datetime.min.time()))


def sample_data(variant: str | None = None, proposal_id: str | None = None) -> dict:
    context = sample_context(variant, proposal_id)
    return {"variant": context["variant"], "mode": context["mode"], "fields": context["fields"],
            "blocks": context["blocks"], "included": context["included"], "not_included": context["not_included"],
            "price_summary": context["price_summary"], "sections": context.get("sections")}


def sample_proposals(limit: int = 30) -> list[dict]:
    """Propostas recentes para ver o modelo com dados de verdade no editor."""
    rows = []
    for proposal in Proposal.objects(status__ne="substituida").order_by("-created_at").limit(limit):
        customer = proposal.customer
        name = getattr(customer, "name", None) or getattr(customer, "company", None) or "Cliente"
        rows.append({
            "id": str(proposal.id), "mode": proposal.mode,
            "variant": proposal_variant(proposal.mode, getattr(customer, "celebration_type", None), proposal.inputs),
            "label": f"{name} · v{proposal.version} · {MODE_LABELS.get(proposal.mode, proposal.mode)} · "
                     f"{format_brl(proposal.total)}",
        })
    return rows


def preview_pdf(data, variant: str | None = None, proposal_id: str | None = None) -> bytes:
    """PDF de prévia com o modelo do editor (ainda não gravado)."""
    template = clean_template(data)
    return render_pdf(sample_context(variant, proposal_id), template, open_asset=asset_path)
