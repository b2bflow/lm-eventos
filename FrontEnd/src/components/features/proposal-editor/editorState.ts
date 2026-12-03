import type { EditorMeta, ElementType, Template, TemplateElement, TemplatePage } from "./types";

/** Histórico do editor (desfazer/refazer): cada mudança guarda o modelo anterior. Arrastar só guarda uma vez. */
export interface HistoryState {
  past: Template[];
  present: Template;
  future: Template[];
}

export type HistoryAction =
  | { type: "commit"; update: (t: Template) => Template }
  | { type: "live"; update: (t: Template) => Template }
  | { type: "checkpoint" }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "reset"; template: Template };

const LIMIT = 100;

export function historyReducer(state: HistoryState, action: HistoryAction): HistoryState {
  switch (action.type) {
    case "commit": {
      const next = action.update(state.present);
      if (next === state.present) return state;
      return { past: [...state.past.slice(-LIMIT + 1), state.present], present: next, future: [] };
    }
    case "live": {
      const next = action.update(state.present);
      return next === state.present ? state : { ...state, present: next };
    }
    case "checkpoint":
      return { past: [...state.past.slice(-LIMIT + 1), state.present], present: state.present, future: [] };
    case "undo":
      if (!state.past.length) return state;
      return { past: state.past.slice(0, -1), present: state.past[state.past.length - 1], future: [state.present, ...state.future] };
    case "redo":
      if (!state.future.length) return state;
      return { past: [...state.past, state.present], present: state.future[0], future: state.future.slice(1) };
    case "reset":
      return { past: [], present: action.template, future: [] };
  }
}

export function newId(prefix = "el") {
  return `${prefix}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
}

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value));

export function makeElement(meta: EditorMeta, type: ElementType, fields: Partial<TemplateElement> = {}): TemplateElement {
  return { ...clone(meta.element_defaults[type]), id: newId(), type, ...fields } as TemplateElement;
}

export function makePage(meta: EditorMeta, fields: Partial<TemplatePage> = {}): TemplatePage {
  return { ...clone(meta.page_defaults), id: newId("pg"), name: "", background: null, background_color: "#111111",
           show_in: [], hidden: false, elements: [], ...fields } as TemplatePage;
}

export function updatePage(t: Template, index: number, update: (page: TemplatePage) => TemplatePage): Template {
  return { ...t, pages: t.pages.map((page, i) => (i === index ? update(page) : page)) };
}

export function updateElement(t: Template, pageIndex: number, id: string, patch: Partial<TemplateElement>): Template {
  return updatePage(t, pageIndex, (page) => ({
    ...page,
    elements: page.elements.map((el) => (el.id === id ? ({ ...el, ...patch } as TemplateElement) : el)),
  }));
}

export function addElement(t: Template, pageIndex: number, el: TemplateElement): Template {
  return updatePage(t, pageIndex, (page) => ({ ...page, elements: [...page.elements, el] }));
}

export function removeElement(t: Template, pageIndex: number, id: string): Template {
  return updatePage(t, pageIndex, (page) => ({ ...page, elements: page.elements.filter((el) => el.id !== id) }));
}

export function copyOf(el: TemplateElement, offset = 20): TemplateElement {
  return { ...clone(el), id: newId(), x: el.x + offset, y: el.y + offset, name: el.name ? `${el.name} (cópia)` : "" };
}

export type LayerMove = "up" | "down" | "top" | "bottom";

export function moveLayer(t: Template, pageIndex: number, id: string, move: LayerMove): Template {
  return updatePage(t, pageIndex, (page) => {
    const list = [...page.elements];
    const from = list.findIndex((el) => el.id === id);
    if (from < 0) return page;
    const to = move === "top" ? list.length - 1 : move === "bottom" ? 0 : move === "up" ? Math.min(list.length - 1, from + 1)
      : Math.max(0, from - 1);
    if (to === from) return page;
    const [el] = list.splice(from, 1);
    list.splice(to, 0, el);
    return { ...page, elements: list };
  });
}

export function duplicatePage(page: TemplatePage): TemplatePage {
  const copy = clone(page);
  return { ...copy, id: newId("pg"), name: page.name ? `${page.name} (cópia)` : "",
           elements: copy.elements.map((el) => ({ ...el, id: newId() })) };
}

export function movePage(t: Template, from: number, to: number): Template {
  if (to < 0 || to >= t.pages.length || from === to) return t;
  const pages = [...t.pages];
  const [page] = pages.splice(from, 1);
  pages.splice(to, 0, page);
  return { ...t, pages };
}

export const ELEMENT_LABELS: Record<ElementType, string> = {
  text: "Texto",
  image: "Imagem",
  shape: "Forma",
  items: "Lista de itens",
};

export function layerName(el: TemplateElement) {
  if (el.name) return el.name;
  if (el.type === "text") return el.text.split("\n")[0].slice(0, 40) || "Texto";
  if (el.type === "shape") return el.shape === "ellipse" ? "Elipse" : "Retângulo";
  return ELEMENT_LABELS[el.type];
}
