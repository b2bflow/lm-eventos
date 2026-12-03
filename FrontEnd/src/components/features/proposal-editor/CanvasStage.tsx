import { useCallback, useEffect, useRef, useState } from "react";
import { PageView } from "./PageView";
import { isVisible } from "./layout";
import { updateElement } from "./editorState";
import { STAGE_PAD, STAGE_PAD_TOP } from "./editorHooks";
import type { EditorMeta, SampleData, Template, TemplateElement, Variant } from "./types";

const PAD = STAGE_PAD;
const PAD_TOP = STAGE_PAD_TOP;
const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"] as const;
type Handle = (typeof HANDLES)[number];
const MIN_SIZE = 4;

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Drag {
  kind: "move" | "resize";
  handle?: Handle;
  id: string;
  type: TemplateElement["type"];
  startX: number;
  startY: number;
  start: Box & { size?: number; letter_spacing?: number };
  moved: boolean;
  targetsX: number[];
  targetsY: number[];
}

interface Guides {
  x: number[];
  y: number[];
}

interface Props {
  template: Template;
  pageIndex: number;
  meta: EditorMeta;
  data: SampleData | undefined;
  variant: Variant;
  assets: Record<string, string>;
  showTokens: boolean;
  zoom: number;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onLive: (update: (t: Template) => Template) => void;
  onCheckpoint: () => void;
  onEditText: (id: string) => void;
  onZoom: (zoom: number) => void;
}

const round = (v: number) => Math.round(v * 10) / 10;

function snap(candidates: number[], targets: number[], threshold: number) {
  let best: { delta: number; at: number } | null = null;
  for (const c of candidates) {
    for (const t of targets) {
      const delta = t - c;
      if (Math.abs(delta) <= threshold && (!best || Math.abs(delta) < Math.abs(best.delta))) best = { delta, at: t };
    }
  }
  return best;
}

/** Área de edição: página no zoom, seleção com alças, arrastar com guias de alinhamento (Alt desliga). */
export function CanvasStage({
  template, pageIndex, meta, data, variant, assets, showTokens, zoom, selectedId, onSelect, onLive, onCheckpoint,
  onEditText, onZoom,
}: Props) {
  const page = template.pages[pageIndex];
  const { width: W, height: H } = template;
  const dragRef = useRef<Drag | null>(null);
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const [guides, setGuides] = useState<Guides>({ x: [], y: [] });
  const [sizeLabel, setSizeLabel] = useState<string | null>(null);
  const viewportRef = useRef<HTMLDivElement>(null);

  const selected = page?.elements.find((el) => el.id === selectedId) ?? null;

  const onPointerMove = useCallback((e: PointerEvent) => {
    const drag = dragRef.current;
    if (!drag) return;
    const z = zoomRef.current;
    let dx = (e.clientX - drag.startX) / z;
    let dy = (e.clientY - drag.startY) / z;
    if (!drag.moved) {
      if (Math.abs(dx) * z < 3 && Math.abs(dy) * z < 3) return;
      drag.moved = true;
      onCheckpoint();
    }
    const { start } = drag;
    if (drag.kind === "move") {
      if (e.shiftKey) {
        if (Math.abs(dx) > Math.abs(dy)) dy = 0;
        else dx = 0;
      }
      let x = start.x + dx;
      let y = start.y + dy;
      const next: Guides = { x: [], y: [] };
      if (!e.altKey) {
        const threshold = 6 / z;
        const sx = snap([x, x + start.w / 2, x + start.w], drag.targetsX, threshold);
        const sy = snap([y, y + start.h / 2, y + start.h], drag.targetsY, threshold);
        if (sx) {
          x += sx.delta;
          next.x.push(sx.at);
        }
        if (sy) {
          y += sy.delta;
          next.y.push(sy.at);
        }
      }
      setGuides(next);
      onLive((t) => updateElement(t, pageIndex, drag.id, { x: round(x), y: round(y) }));
      return;
    }
    const handle = drag.handle!;
    const corner = handle.length === 2;
    let { x, y, w, h } = start;
    if (handle.includes("e")) w = Math.max(MIN_SIZE, start.w + dx);
    if (handle.includes("s")) h = Math.max(MIN_SIZE, start.h + dy);
    if (handle.includes("w")) {
      w = Math.max(MIN_SIZE, start.w - dx);
      x = start.x + start.w - w;
    }
    if (handle.includes("n")) {
      h = Math.max(MIN_SIZE, start.h - dy);
      y = start.y + start.h - h;
    }
    // Cantos: texto e imagem mantêm a proporção (texto também aumenta a letra, como no Canva); Shift inverte
    const lockRatio = corner && ((drag.type === "text" || drag.type === "image") !== e.shiftKey);
    if (lockRatio) {
      const ratio = start.w / start.h;
      if (w / h > ratio) w = h * ratio;
      else h = w / ratio;
      if (handle.includes("w")) x = start.x + start.w - w;
      if (handle.includes("n")) y = start.y + start.h - h;
    }
    const patch: Partial<TemplateElement> & Record<string, number> = { x: round(x), y: round(y), w: round(w), h: round(h) };
    if (drag.type === "text" && corner && lockRatio && start.size) {
      const factor = w / start.w;
      patch.size = Math.max(2, Math.round(start.size * factor * 10) / 10);
      patch.letter_spacing = Math.round((start.letter_spacing ?? 0) * factor * 100) / 100;
    }
    setSizeLabel(`${Math.round(w)} × ${Math.round(h)}`);
    onLive((t) => updateElement(t, pageIndex, drag.id, patch));
  }, [onCheckpoint, onLive, pageIndex]);

  const onPointerUp = useCallback(() => {
    dragRef.current = null;
    setGuides({ x: [], y: [] });
    setSizeLabel(null);
    window.removeEventListener("pointermove", onPointerMove);
  }, [onPointerMove]);

  useEffect(() => () => {
    window.removeEventListener("pointermove", onPointerMove);
    window.removeEventListener("pointerup", onPointerUp);
  }, [onPointerMove, onPointerUp]);

  const startDrag = (e: React.PointerEvent, el: TemplateElement, kind: Drag["kind"], handle?: Handle) => {
    const others = page.elements.filter((o) => o.id !== el.id && isVisible(o, variant));
    dragRef.current = {
      kind, handle, id: el.id, type: el.type, startX: e.clientX, startY: e.clientY, moved: false,
      start: { x: el.x, y: el.y, w: el.w, h: el.h, size: el.type === "text" ? el.size : undefined,
               letter_spacing: el.type === "text" ? el.letter_spacing : undefined },
      targetsX: [0, W / 2, W, ...others.flatMap((o) => [o.x, o.x + o.w / 2, o.x + o.w])],
      targetsY: [0, H / 2, H, ...others.flatMap((o) => [o.y, o.y + o.h / 2, o.y + o.h])],
    };
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp, { once: true });
  };

  const onElementPointerDown = useCallback((e: React.PointerEvent, el: TemplateElement) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    onSelect(el.id);
    if (!el.locked) startDrag(e, el, "move");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onSelect, page, variant, W, H, onPointerMove, onPointerUp]);

  const onElementDoubleClick = useCallback((el: TemplateElement) => {
    if (el.type === "text") onEditText(el.id);
  }, [onEditText]);

  // Ctrl + roda do mouse: zoom
  useEffect(() => {
    const node = viewportRef.current;
    if (!node) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
      onZoom(Math.min(3, Math.max(0.1, zoomRef.current * factor)));
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    return () => node.removeEventListener("wheel", onWheel);
  }, [onZoom]);

  if (!page) return null;
  const hiddenHere = selected && !isVisible(selected, variant);

  return (
    <div ref={viewportRef} className="relative h-full w-full overflow-auto bg-muted/60" onPointerDown={() => onSelect(null)}>
      <div className="relative mx-auto" style={{ width: W * zoom + PAD * 2, height: H * zoom + PAD + PAD_TOP }}>
        <div className="absolute shadow-2xl ring-1 ring-black/10" style={{ left: PAD, top: PAD_TOP, width: W * zoom, height: H * zoom }}
             onPointerDown={(e) => { e.stopPropagation(); onSelect(null); }}>
          <div className="pdf-editor-stage" style={{ width: W, height: H, transform: `scale(${zoom})`, transformOrigin: "0 0",
                                                     ["--zoom" as string]: zoom }}>
            <PageView
              page={page}
              width={W}
              height={H}
              meta={meta}
              data={data}
              variant={variant}
              assets={assets}
              showTokens={showTokens}
              interactive
              onElementPointerDown={onElementPointerDown}
              onElementDoubleClick={onElementDoubleClick}
            />
          </div>

          {guides.x.map((x) => (
            <div key={`gx-${x}`} className="pointer-events-none absolute top-0 bottom-0 w-px bg-fuchsia-500" style={{ left: x * zoom }} />
          ))}
          {guides.y.map((y) => (
            <div key={`gy-${y}`} className="pointer-events-none absolute left-0 right-0 h-px bg-fuchsia-500" style={{ top: y * zoom }} />
          ))}

          {selected && (
            <div
              className={`absolute ${hiddenHere ? "border-dashed" : ""} border-2 border-sky-500 pointer-events-none`}
              style={{ left: selected.x * zoom - 1, top: selected.y * zoom - 1, width: selected.w * zoom + 2,
                       height: selected.h * zoom + 2 }}
            >
              {!selected.locked && !hiddenHere && HANDLES.map((handle) => (
                <div
                  key={handle}
                  onPointerDown={(e) => {
                    if (e.button !== 0) return;
                    e.stopPropagation();
                    startDrag(e, selected, "resize", handle);
                  }}
                  className="pointer-events-auto absolute h-3 w-3 rounded-sm border border-sky-600 bg-white shadow"
                  style={{
                    left: handle.includes("w") ? -7 : handle.includes("e") ? "calc(100% - 5px)" : "calc(50% - 6px)",
                    top: handle.includes("n") ? -7 : handle.includes("s") ? "calc(100% - 5px)" : "calc(50% - 6px)",
                    cursor: `${handle}-resize`,
                  }}
                />
              ))}
              {sizeLabel && (
                <div className="absolute -bottom-7 left-1/2 -translate-x-1/2 whitespace-nowrap rounded bg-slate-900 px-1.5 py-0.5 text-[11px] text-white">
                  {sizeLabel}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
