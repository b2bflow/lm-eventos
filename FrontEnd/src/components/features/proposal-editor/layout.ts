/**
 * Mesmas contas do PDF (BackEnd/sales/services/proposal_pdf.py: fill_text, wrap_text, layout_text,
 * item_sections, layout_items) para o editor mostrar a página como ela sai no PDF. Mudou lá, mude aqui.
 *
 * As larguras vêm do canvas do navegador com a mesma fonte do PDF (Montserrat de /fonts), somando a largura
 * de cada letra (o ReportLab não usa kerning nem ligaduras).
 */
import type { EditorMeta, ItemsElement, SampleData, TextElement, Variant } from "./types";

export const FONT_CSS: Record<string, { family: string; weight: number }> = {
  Montserrat: { family: "PdfMontserrat", weight: 400 },
  "Montserrat-SemiBold": { family: "PdfMontserratSemiBold", weight: 400 },
  Helvetica: { family: "Helvetica, Arial, sans-serif", weight: 400 },
  "Helvetica-Bold": { family: "Helvetica, Arial, sans-serif", weight: 700 },
  "Times-Roman": { family: "'Times New Roman', Times, serif", weight: 400 },
  "Times-Bold": { family: "'Times New Roman', Times, serif", weight: 700 },
  Courier: { family: "'Courier New', Courier, monospace", weight: 400 },
};

const EPS = 0.001;
const TOKEN_RE = /\{([a-z0-9_]+)\}/g;

let measureContext: CanvasRenderingContext2D | null = null;
let widthCache = new Map<string, Map<string, number>>();

/** Esquece as larguras medidas (chamar depois que as fontes carregarem). */
export function resetMeasurements() {
  widthCache = new Map();
}

function cssFont(font: string) {
  return FONT_CSS[font] ?? FONT_CSS.Helvetica;
}

function charWidth(font: string, ch: string) {
  let map = widthCache.get(font);
  if (!map) {
    map = new Map();
    widthCache.set(font, map);
  }
  let width = map.get(ch);
  if (width === undefined) {
    measureContext ??= document.createElement("canvas").getContext("2d");
    if (!measureContext) return 600;
    const css = cssFont(font);
    measureContext.font = `${css.weight} 1000px ${css.family}`;
    width = measureContext.measureText(ch).width;
    map.set(ch, width);
  }
  return width;
}

export function textWidth(text: string, font: string, size: number, tracking = 0) {
  let sum = 0;
  let count = 0;
  for (const ch of text) {
    sum += charWidth(font, ch);
    count += 1;
  }
  return (sum * size) / 1000 + tracking * Math.max(count - 1, 0);
}

export function wrapText(text: string, font: string, size: number, width: number, tracking = 0): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) return [""];
  const lines: string[] = [];
  let current = words[0];
  for (const word of words.slice(1)) {
    const candidate = `${current} ${word}`;
    if (textWidth(candidate, font, size, tracking) <= width + EPS) current = candidate;
    else {
      lines.push(current);
      current = word;
    }
  }
  lines.push(current);
  return lines;
}

/** {campo} -> valor; linha que só tem campos vazios some; chave que não é campo fica como está. */
export function fillText(text: string, fields: Record<string, string>) {
  const out: string[] = [];
  for (const line of (text || "").split("\n")) {
    const keys = [...line.matchAll(TOKEN_RE)].map((m) => m[1]).filter((key) => key in fields);
    if (keys.length && !keys.some((key) => String(fields[key]).trim())) continue;
    out.push(line.replace(TOKEN_RE, (match, key: string) => (key in fields ? String(fields[key]) : match)));
  }
  return out.join("\n");
}

export function tokensIn(text: string) {
  return [...(text || "").matchAll(TOKEN_RE)].map((m) => m[1]);
}

export interface Line {
  text: string;
  x: number;
  base: number;
  size: number;
  tracking: number;
}

export function fontAscent(meta: EditorMeta, font: string) {
  return meta.fonts.find((f) => f.key === font)?.ascent ?? meta.fonts.find((f) => f.key === "Helvetica")?.ascent ?? 0.718;
}

function alignOffset(align: string, room: number) {
  if (align === "center") return room / 2;
  if (align === "right") return room;
  return 0;
}

export function layoutText(el: TextElement, rawText: string, meta: EditorMeta): Line[] {
  const font = el.font in FONT_CSS ? el.font : "Helvetica";
  const { size: size0, line_height: lineHeight, w: width, h: height } = el;
  const tracking0 = el.letter_spacing || 0;
  const text = el.uppercase ? rawText.toUpperCase() : rawText;
  let paragraphs = text.split("\n");
  const ascent = fontAscent(meta, font);

  // split: linha "a · b" que inteira ficaria menor que split_min vai para linhas separadas, nesse tamanho
  const splitMin = meta.fit.split_min;
  const tooLong = (line: string) => line.includes(" · ") && textWidth(line, font, size0, tracking0) * splitMin > width + EPS;
  let scale0 = 1;
  if (el.split && el.fit && !el.wrap && paragraphs.some(tooLong)) {
    paragraphs = paragraphs.flatMap((p) => (tooLong(p) ? p.split(" · ") : [p]));
    scale0 = splitMin;
  }

  const arrange = (scale: number) => {
    const size = size0 * scale;
    const tracking = tracking0 * scale;
    const lines = paragraphs.flatMap((p) => (el.wrap ? wrapText(p, font, size, width, tracking) : [p]));
    const overflow = el.wrap && lines.some((line) => textWidth(line, font, size, tracking) > width + EPS);
    const ok = lines.length * size * lineHeight <= height + EPS && !overflow;
    return { ok, size, tracking, lines };
  };

  const step0 = size0 * lineHeight;
  const fits = Math.max(1, Math.floor((height + EPS) / step0)); // linhas que cabem na caixa no tamanho cheio
  let size: number;
  let tracking: number;
  let lines: string[];
  let bases: number[];
  if ((el.grow || 0) > 0 && scale0 === 1 && !el.wrap && (el.valign || "top") === "top" && paragraphs.length > fits) {
    // grow: a última linha fica no lugar da última que cabe e o texto sobe até `grow` pt acima da caixa
    const last = el.y + ascent * size0 + (fits - 1) * step0;
    const room = last - (el.y - el.grow);
    size = el.fit ? Math.max(size0 * meta.fit.min_fit, Math.min(size0, room / (ascent + (paragraphs.length - 1) * lineHeight))) : size0;
    tracking = (tracking0 * size) / size0;
    lines = paragraphs;
    const step = size * lineHeight;
    bases = lines.map((_, i) => last - (lines.length - 1 - i) * step);
  } else {
    let best = arrange(scale0);
    if (el.fit && !best.ok) {
      let lo = meta.fit.min_fit;
      let hi = scale0;
      best = arrange(lo);
      if (best.ok) {
        for (let i = 0; i < meta.fit.iterations; i += 1) {
          const mid = (lo + hi) / 2;
          const attempt = arrange(mid);
          if (attempt.ok) {
            lo = mid;
            best = attempt;
          } else hi = mid;
        }
      }
    }
    ({ size, tracking, lines } = best);
    const total = lines.length * size * lineHeight;
    const top = el.y + (el.valign === "middle" ? (height - total) / 2 : el.valign === "bottom" ? height - total : 0);
    const fitted = size;
    bases = lines.map((_, i) => top + ascent * fitted + i * fitted * lineHeight);
  }
  const out: Line[] = [];
  lines.forEach((line, i) => {
    if (!line.trim()) return;
    let lineSize = size;
    let lineTracking = tracking;
    let lineWidth = textWidth(line, font, lineSize, lineTracking);
    if (el.fit && !el.wrap && lineWidth > width) {
      const shrink = width / lineWidth;
      lineSize *= shrink;
      lineTracking *= shrink;
      lineWidth = width;
    }
    out.push({
      text: line,
      x: el.x + alignOffset(el.align, width - lineWidth),
      base: bases[i],
      size: lineSize,
      tracking: lineTracking,
    });
  });
  return out;
}

const BLOCK_KEYS: Record<string, string> = {
  Estrutura: "estrutura",
  "Palco e praticáveis": "palco",
  Sonorização: "som",
  Iluminação: "iluminacao",
  Vídeo: "video",
  Extra: "outros",
  Equipe: "equipe",
};

export interface Section {
  title: string;
  items: string[];
}

interface Block extends Section {
  inline: boolean;
}

/** Blocos da lista (incluso e não incluso em linha corrida); os editados na proposta saem como estão. */
function itemBlocks(el: ItemsElement, data: SampleData, meta: EditorMeta): Block[] {
  if (data.sections) return data.sections.map((s) => ({ title: s.title, items: [...s.items], inline: !!s.inline }));
  const parts: Record<string, boolean> = { ...Object.fromEntries(meta.item_parts.map((p) => [p.key, true])), ...el.parts };
  const labels: Record<string, string> = { ...meta.item_labels, ...el.labels };
  const blocks: Block[] = [];
  for (const block of data.blocks) {
    const key = BLOCK_KEYS[block.title] ?? "outros";
    if (parts[key === "equipe" ? "equipe" : "itens"]) {
      blocks.push({ title: labels[key] ?? block.title, items: [...block.items], inline: false });
    }
  }
  if (parts.incluso && data.included.length) blocks.push({ title: labels.incluso, items: [...data.included], inline: true });
  if (parts.nao_incluso && data.not_included.length) {
    blocks.push({ title: labels.nao_incluso, items: [...data.not_included], inline: true });
  }
  if (parts.valores && data.price_summary.length) blocks.push({ title: labels.valores, items: [...data.price_summary], inline: false });
  return blocks;
}

export function itemSections(el: ItemsElement, data: SampleData, meta: EditorMeta): Section[] {
  return itemBlocks(el, data, meta).map((b) => ({
    title: b.title,
    items: b.inline && b.items.length ? [b.items.join(" · ")] : b.items,
  }));
}

export interface ItemRow extends Line {
  kind: "title" | "item";
  font: string;
}

export function layoutItems(el: ItemsElement, sections: Section[], meta: EditorMeta): ItemRow[] {
  const titleFont = el.title_font in FONT_CSS ? el.title_font : "Helvetica";
  const itemFont = el.item_font in FONT_CSS ? el.item_font : "Helvetica";
  const width = el.w;
  const top = el.y;
  const scales = meta.fit.item_scales;
  let rows: [ItemRow["kind"], string, number, number, string][] = [];
  for (const scale of scales) {
    const titleSize = el.title_size * scale;
    const itemSize = el.item_size * scale;
    rows = [];
    let y = top;
    sections.forEach((section, i) => {
      if (i) y += el.between * scale;
      const title = el.title_uppercase ? section.title.toUpperCase() : section.title;
      if (title.trim()) {
        for (const part of wrapText(title, titleFont, titleSize, width)) {
          rows.push(["title", part, y + fontAscent(meta, titleFont) * titleSize, titleSize, titleFont]);
          y += titleSize * el.title_line_height;
        }
        y += el.after_title * scale;
      }
      for (const text of section.items) {
        for (const part of wrapText(text, itemFont, itemSize, width)) {
          rows.push(["item", part, y + fontAscent(meta, itemFont) * itemSize, itemSize, itemFont]);
          y += itemSize * el.item_line_height;
        }
      }
    });
    if (y - top <= el.h + EPS || scale === scales[scales.length - 1]) break;
  }
  return rows
    .filter(([, text]) => text.trim())
    .map(([kind, text, base, size, font]) => ({
      kind,
      text,
      base,
      size,
      font,
      tracking: 0,
      x: el.x + alignOffset(el.align, width - textWidth(text, font, size)),
    }));
}

export function isVisible(item: { hidden?: boolean; show_in?: Variant[] }, variant: Variant) {
  return !item.hidden && (!item.show_in?.length || item.show_in.includes(variant));
}

/** Espera as fontes do PDF carregarem no navegador (as larguras dependem delas). */
export async function loadPdfFonts() {
  await Promise.all([
    document.fonts.load("16px PdfMontserrat"),
    document.fonts.load("16px PdfMontserratSemiBold"),
  ]);
  resetMeasurements();
}
