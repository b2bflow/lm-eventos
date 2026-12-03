import { memo, useMemo } from "react";
import { ImageOff } from "lucide-react";
import { apiUrl } from "@/hooks/useProposalTemplates";
import { FONT_CSS, fillText, isVisible, itemSections, layoutItems, layoutText, type Line } from "./layout";
import type {
  EditorMeta, ImageElement, ItemsElement, SampleData, ShapeElement, TemplateElement, TemplatePage, TextElement, Variant,
} from "./types";
import "./fonts.css";

const TOKEN_SPLIT = /(\{[a-z0-9_]+\})/;
const IS_TOKEN = /^\{[a-z0-9_]+\}$/;
const TOKEN_COLOR = "#7DD3FC";

interface ElementProps {
  el: TemplateElement;
  meta: EditorMeta;
  data: SampleData | undefined;
  assets: Record<string, string>;
  showTokens: boolean;
  interactive: boolean;
  onPointerDown?: (e: React.PointerEvent, el: TemplateElement) => void;
  onDoubleClick?: (el: TemplateElement) => void;
}

function TextLines({ lines, font, color, el, showTokens }: {
  lines: Line[]; font: string; color: string; el: { x: number; y: number; w: number; h: number }; showTokens?: boolean;
}) {
  const css = FONT_CSS[font] ?? FONT_CSS.Helvetica;
  return (
    <svg className="absolute left-0 top-0 overflow-visible pointer-events-none" width={el.w} height={el.h}>
      {lines.map((line, i) => (
        <text
          key={i}
          x={line.x - el.x}
          y={line.base - el.y}
          className="pdf-text"
          fill={color}
          style={{
            fontFamily: css.family,
            fontWeight: css.weight,
            fontSize: line.size,
            letterSpacing: line.tracking ? `${line.tracking}px` : undefined,
          }}
        >
          {showTokens
            ? line.text.split(TOKEN_SPLIT).map((part, j) =>
                IS_TOKEN.test(part) ? <tspan key={j} fill={TOKEN_COLOR}>{part}</tspan> : part)
            : line.text}
        </text>
      ))}
    </svg>
  );
}

function EmptyHint({ label }: { label: string }) {
  return (
    <div className="absolute inset-0 flex items-center justify-center border border-dashed border-sky-300/70 text-sky-200/80"
         style={{ fontSize: 14 }}>
      <span className="px-1 truncate">{label}</span>
    </div>
  );
}

function TextView({ el, meta, data, showTokens, interactive }: ElementProps & { el: TextElement }) {
  const text = showTokens || !data ? el.text : fillText(el.text, data.fields);
  const lines = useMemo(() => (text.trim() ? layoutText(el, text, meta) : []), [el, text, meta]);
  return (
    <>
      <TextLines lines={lines} font={el.font} color={el.color} el={el} showTokens={showTokens} />
      {interactive && !lines.length && <EmptyHint label={el.name || "Texto vazio nesta proposta"} />}
    </>
  );
}

function ItemsView({ el, meta, data, interactive }: ElementProps & { el: ItemsElement }) {
  const rows = useMemo(() => (data ? layoutItems(el, itemSections(el, data, meta), meta) : []), [el, data, meta]);
  const titles = rows.filter((r) => r.kind === "title");
  const items = rows.filter((r) => r.kind === "item");
  return (
    <>
      {[...new Set(titles.map((r) => r.font))].map((font) => (
        <TextLines key={`t-${font}`} lines={titles.filter((r) => r.font === font)} font={font} color={el.title_color} el={el} />
      ))}
      {[...new Set(items.map((r) => r.font))].map((font) => (
        <TextLines key={`i-${font}`} lines={items.filter((r) => r.font === font)} font={font} color={el.item_color} el={el} />
      ))}
      {interactive && !rows.length && <EmptyHint label="Lista de itens" />}
    </>
  );
}

function ImageView({ el, assets }: ElementProps & { el: ImageElement }) {
  const url = el.asset ? assets[el.asset] : undefined;
  if (!url) {
    return (
      <div className="absolute inset-0 flex items-center justify-center bg-white/10 text-white/70 border border-dashed border-white/40"
           style={{ borderRadius: el.radius }}>
        <ImageOff style={{ width: Math.min(48, el.w / 3), height: Math.min(48, el.h / 3) }} />
      </div>
    );
  }
  return (
    <img
      src={apiUrl(url)}
      alt=""
      draggable={false}
      className="absolute inset-0 h-full w-full select-none pointer-events-none"
      style={{ objectFit: el.fit === "stretch" ? "fill" : el.fit, borderRadius: el.radius }}
    />
  );
}

function ShapeView({ el }: ElementProps & { el: ShapeElement }) {
  const stroke = el.stroke && el.stroke_width > 0 ? el.stroke : "none";
  const common = { fill: el.fill ?? "none", stroke, strokeWidth: el.stroke_width };
  const radius = Math.min(el.radius, el.w / 2, el.h / 2);
  return (
    <svg className="absolute left-0 top-0 overflow-visible pointer-events-none" width={el.w} height={el.h}>
      {el.shape === "ellipse"
        ? <ellipse cx={el.w / 2} cy={el.h / 2} rx={el.w / 2} ry={el.h / 2} {...common} />
        : <rect x={0} y={0} width={el.w} height={el.h} rx={radius} ry={radius} {...common} />}
    </svg>
  );
}

export const ElementView = memo(function ElementView(props: ElementProps) {
  const { el, interactive, onPointerDown, onDoubleClick } = props;
  let body: React.ReactNode = null;
  if (el.type === "text") body = <TextView {...props} el={el} />;
  else if (el.type === "items") body = <ItemsView {...props} el={el} />;
  else if (el.type === "image") body = <ImageView {...props} el={el} />;
  else if (el.type === "shape") body = <ShapeView {...props} el={el} />;
  return (
    <div
      data-element-id={el.id}
      className="absolute"
      style={{
        left: el.x,
        top: el.y,
        width: el.w,
        height: el.h,
        opacity: el.opacity,
        cursor: interactive ? (el.locked ? "default" : "move") : undefined,
        pointerEvents: interactive ? "auto" : "none",
      }}
      onPointerDown={interactive && onPointerDown ? (e) => onPointerDown(e, el) : undefined}
      onDoubleClick={interactive && onDoubleClick ? () => onDoubleClick(el) : undefined}
    >
      {body}
    </div>
  );
});

interface PageViewProps {
  page: TemplatePage;
  width: number;
  height: number;
  meta: EditorMeta;
  data: SampleData | undefined;
  variant: Variant;
  assets: Record<string, string>;
  showTokens?: boolean;
  interactive?: boolean;
  onElementPointerDown?: (e: React.PointerEvent, el: TemplateElement) => void;
  onElementDoubleClick?: (el: TemplateElement) => void;
}

/** Página do modelo como no PDF: fundo esticado na página inteira e as camadas por cima, na ordem. */
export const PageView = memo(function PageView({
  page, width, height, meta, data, variant, assets, showTokens = false, interactive = false,
  onElementPointerDown, onElementDoubleClick,
}: PageViewProps) {
  const background = page.background ? assets[page.background] : undefined;
  return (
    <div className="relative overflow-hidden select-none" style={{ width, height, background: page.background_color ?? "#ffffff" }}>
      {background && (
        <img src={apiUrl(background)} alt="" draggable={false}
             className="absolute inset-0 h-full w-full pointer-events-none select-none" style={{ objectFit: "fill" }} />
      )}
      {page.elements.map((el) =>
        isVisible(el, variant) ? (
          <ElementView
            key={el.id}
            el={el}
            meta={meta}
            data={data}
            assets={assets}
            showTokens={showTokens}
            interactive={interactive}
            onPointerDown={onElementPointerDown}
            onDoubleClick={onElementDoubleClick}
          />
        ) : null,
      )}
    </div>
  );
});
