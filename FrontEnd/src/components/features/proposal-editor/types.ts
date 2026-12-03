/** Modelo do PDF da proposta (mesmo formato de BackEnd/sales/services/proposal_defaults.py). */

export type Variant = "porta" | "produto_unico" | "corporativo" | "casamento" | "social_outros" | "show";
export type Align = "left" | "center" | "right";
export type VAlign = "top" | "middle" | "bottom";

interface ElementBase {
  id: string;
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
  opacity: number;
  hidden: boolean;
  locked: boolean;
  /** Variantes em que a camada aparece; vazio = todas. */
  show_in: Variant[];
}

export interface TextElement extends ElementBase {
  type: "text";
  text: string;
  font: string;
  size: number;
  color: string;
  align: Align;
  valign: VAlign;
  line_height: number;
  letter_spacing: number;
  uppercase: boolean;
  wrap: boolean;
  fit: boolean;
  /** Sem quebra: com mais linhas do que cabem, sobe até tantos pt acima da caixa antes de diminuir. */
  grow: number;
  /** Sem quebra: linha "a · b" que ficaria pequena demais vai para linhas separadas. */
  split: boolean;
}

export interface ImageElement extends ElementBase {
  type: "image";
  asset: string | null;
  fit: "cover" | "contain" | "stretch";
  radius: number;
}

export interface ShapeElement extends ElementBase {
  type: "shape";
  shape: "rect" | "ellipse";
  fill: string | null;
  stroke: string | null;
  stroke_width: number;
  radius: number;
}

export interface ItemsElement extends ElementBase {
  type: "items";
  title_font: string;
  title_size: number;
  title_color: string;
  title_line_height: number;
  title_uppercase: boolean;
  item_font: string;
  item_size: number;
  item_color: string;
  item_line_height: number;
  after_title: number;
  between: number;
  align: Align;
  parts: Record<string, boolean>;
  labels: Record<string, string>;
}

export type TemplateElement = TextElement | ImageElement | ShapeElement | ItemsElement;
export type ElementType = TemplateElement["type"];

export interface TemplatePage {
  id: string;
  name: string;
  background: string | null;
  background_color: string | null;
  show_in: Variant[];
  hidden: boolean;
  elements: TemplateElement[];
}

export interface Template {
  key?: string;
  name: string;
  width: number;
  height: number;
  pages: TemplatePage[];
}

export interface TemplateInfo {
  template: Template;
  builtin: boolean;
  customized: boolean;
  updated_at: string | null;
  updated_by: string | null;
  /** ref da imagem -> link assinado (relativo à API). */
  assets: Record<string, string>;
  modes: string[];
}

export interface TemplateSummary {
  key: string;
  name: string;
  builtin: boolean;
  customized: boolean;
  updated_at: string | null;
  updated_by: string | null;
  pages: number;
  thumbnail: string | null;
  modes: string[];
}

export interface TemplateList {
  templates: TemplateSummary[];
  modes: Record<string, string>;
  mode_labels: Record<string, string>;
  default_modes: Record<string, string>;
}

export interface FieldDef {
  key: string;
  label: string;
  group: string;
}

export interface EditorMeta {
  page: { width: number; height: number };
  fields: FieldDef[];
  fonts: { key: string; label: string; ascent: number }[];
  variants: { key: Variant; label: string }[];
  item_parts: { key: string; label: string }[];
  item_labels: Record<string, string>;
  element_defaults: Record<ElementType, Record<string, unknown>>;
  page_defaults: Record<string, unknown>;
  fit: { min_fit: number; iterations: number; item_scales: number[]; split_min: number };
  mode_labels: Record<string, string>;
  upload_max_mb: number;
}

export interface SampleData {
  variant: Variant;
  mode: string;
  fields: Record<string, string>;
  blocks: { title: string; items: string[] }[];
  included: string[];
  not_included: string[];
  price_summary: string[];
  /** Blocos da lista de itens editados na proposta (Abrir e editar, no funil): saem como estão. */
  sections?: { title: string; items: string[]; inline: boolean }[] | null;
}

export interface SampleProposal {
  id: string;
  mode: string;
  variant: Variant;
  label: string;
}

export interface AssetItem {
  ref: string;
  url: string;
  name: string;
  width?: number;
  height?: number;
  builtin: boolean;
}

export interface TemplateVersion {
  id: string;
  name: string;
  pages: number;
  edited_at: string | null;
  edited_by: string | null;
  saved_at: string | null;
  saved_by: string | null;
  reason: string;
}
