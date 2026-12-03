import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  ArrowLeft, Braces, FileText, History, Layers, Loader2, Maximize, MoreHorizontal, PanelsTopLeft, Plus, Redo2, RotateCcw,
  Save, Trash2, Undo2, ZoomIn, ZoomOut,
} from "lucide-react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  previewTemplatePdf, useAssets, useEditorMeta, useResetTemplate, useRestoreVersion, useSampleData, useSampleProposals,
  useSaveTemplate, useTemplate, useTemplateVersions, useUploadAsset,
} from "@/hooks/useProposalTemplates";
import type { ApiError } from "@/services/api";
import { CanvasStage } from "./CanvasStage";
import { STAGE_PAD as PAD, STAGE_PAD_TOP as PAD_TOP } from "./editorHooks";
import {
  addElement, copyOf, duplicatePage, historyReducer, makeElement, makePage, moveLayer, movePage, removeElement,
  updateElement, updatePage, type LayerMove,
} from "./editorState";
import { loadPdfFonts } from "./layout";
import { PropertiesPanel } from "./PropertiesPanel";
import { InsertPanel, LayersPanel, PagesPanel } from "./SidePanels";
import type { AssetItem, Template, TemplateElement, TemplateInfo, Variant } from "./types";

const MODE_VARIANT: Record<string, Variant> = {
  porta: "porta", produto_unico: "produto_unico", corporativo: "corporativo", social: "casamento", show: "show",
};
const SAMPLE = "exemplo";

const errorText = (e: unknown, fallback: string) => (e as ApiError)?.response?.data?.detail || fallback;

function isTyping(target: EventTarget | null) {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || !!el.closest("[role=listbox],[role=menu],[role=dialog]");
}

const formatDate = (iso: string | null) =>
  iso ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).toLocaleString("pt-BR", {
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  }) : "";

/** Editor de modelos do PDF da proposta, no estilo do Canva: páginas, camadas, campos da calculadora. */
export function ProposalEditor({ templateKey }: { templateKey: string }) {
  const navigate = useNavigate();
  const meta = useEditorMeta();
  const info = useTemplate(templateKey);
  const save = useSaveTemplate(templateKey);
  const reset = useResetTemplate();
  const restore = useRestoreVersion(templateKey);
  const upload = useUploadAsset();
  const library = useAssets();

  const [fontsReady, setFontsReady] = useState(false);
  const [history, dispatch] = useReducer(historyReducer, null, () => ({
    past: [], present: { name: "", width: 810, height: 1440, pages: [] } as Template, future: [],
  }));
  const template = history.present;
  const [loaded, setLoaded] = useState(false);
  const [savedJson, setSavedJson] = useState("");
  const [baseUpdatedAt, setBaseUpdatedAt] = useState<string | null>(null);
  const [extraAssets, setExtraAssets] = useState<Record<string, string>>({});
  const [pageIndex, setPageIndex] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [leftTab, setLeftTab] = useState("pages");
  const [variant, setVariant] = useState<Variant>("corporativo");
  const [source, setSource] = useState(SAMPLE);
  const [showTokens, setShowTokens] = useState(false);
  const [zoom, setZoom] = useState(0.4);
  const [preview, setPreview] = useState<{ url: string | null; loading: boolean } | null>(null);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [confirm, setConfirm] = useState<null | "leave" | "reset" | "reload">(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const clipboard = useRef<TemplateElement | null>(null);

  const proposals = useSampleProposals(true);
  const sample = useSampleData(variant, source === SAMPLE ? null : source);
  const versions = useTemplateVersions(templateKey, versionsOpen);

  useEffect(() => {
    loadPdfFonts().finally(() => setFontsReady(true));
  }, []);

  const applyInfo = useCallback((data: TemplateInfo) => {
    dispatch({ type: "reset", template: data.template });
    setSavedJson(JSON.stringify(data.template));
    setBaseUpdatedAt(data.updated_at);
    setPageIndex((i) => Math.min(i, data.template.pages.length - 1));
    setSelectedId(null);
  }, []);

  useEffect(() => {
    if (info.data && !loaded) {
      applyInfo(info.data);
      setLoaded(true);
      const mode = info.data.modes[0];
      if (mode && MODE_VARIANT[mode]) setVariant(MODE_VARIANT[mode]);
    }
  }, [info.data, loaded, applyInfo]);

  const assets = useMemo(() => {
    const map: Record<string, string> = { ...(info.data?.assets ?? {}), ...extraAssets };
    for (const item of [...(library.data?.uploaded ?? []), ...(library.data?.builtin ?? [])]) map[item.ref] ??= item.url;
    return map;
  }, [info.data?.assets, extraAssets, library.data]);

  const dirty = loaded && JSON.stringify(template) !== savedJson;
  const page = template.pages[pageIndex];
  const selected = page?.elements.find((el) => el.id === selectedId) ?? null;

  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (!dirty) return;
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  // Seleção some quando a camada some (desfazer, trocar de página)
  useEffect(() => {
    if (selectedId && !page?.elements.some((el) => el.id === selectedId)) setSelectedId(null);
  }, [page, selectedId]);

  const commit = useCallback((update: (t: Template) => Template) => dispatch({ type: "commit", update }), []);
  const live = useCallback((update: (t: Template) => Template) => dispatch({ type: "live", update }), []);
  const checkpoint = useCallback(() => dispatch({ type: "checkpoint" }), []);

  const fitZoom = useCallback(() => {
    const node = stageRef.current;
    if (!node || !template.width) return;
    const z = Math.min((node.clientHeight - PAD - PAD_TOP) / template.height, (node.clientWidth - PAD * 2) / template.width);
    setZoom(Math.max(0.1, Math.min(2, Math.floor(z * 100) / 100)));
  }, [template.width, template.height]);

  // A página acompanha o tamanho da tela até a pessoa mexer no zoom ("Ajustar à tela" volta a acompanhar)
  const [autoFit, setAutoFit] = useState(true);
  const manualZoom = useCallback((update: number | ((z: number) => number)) => {
    setAutoFit(false);
    setZoom(update);
  }, []);
  useEffect(() => {
    const node = stageRef.current;
    if (!loaded || !fontsReady || !autoFit || !node) return;
    fitZoom();
    const observer = new ResizeObserver(() => fitZoom());
    observer.observe(node);
    return () => observer.disconnect();
  }, [loaded, fontsReady, autoFit, fitZoom]);

  // --- Ações ---------------------------------------------------------------------------------

  const addAndSelect = useCallback((el: TemplateElement) => {
    commit((t) => addElement(t, pageIndex, el));
    setSelectedId(el.id);
  }, [commit, pageIndex]);

  const centered = (w: number, h: number) => ({ x: Math.round((template.width - w) / 2), y: Math.round((template.height - h) / 2), w, h });

  const addText = (kind: "title" | "text") => {
    if (!meta.data) return;
    addAndSelect(makeElement(meta.data, "text", kind === "title"
      ? { ...centered(640, 90), name: "Título", text: "Seu título", size: 60, color: "#D3986B" }
      : { ...centered(520, 80), name: "Texto", text: "Digite seu texto", size: 25 }));
    setLeftTab("layers");
  };

  const addShape = (shape: "rect" | "ellipse" | "line") => {
    if (!meta.data) return;
    if (shape === "line") addAndSelect(makeElement(meta.data, "shape", { ...centered(400, 3), name: "Linha", fill: "#D3986B" }));
    else addAndSelect(makeElement(meta.data, "shape", { ...centered(shape === "rect" ? 300 : 220, shape === "rect" ? 200 : 220), shape }));
  };

  const addItems = () => {
    if (!meta.data) return;
    addAndSelect(makeElement(meta.data, "items", { x: 125, y: 330, w: 560, h: 850, name: "Itens da proposta" }));
  };

  const imageBox = (asset: { width?: number; height?: number }) => {
    const ratio = asset.width && asset.height ? asset.width / asset.height : 1;
    let w = template.width * 0.6;
    let h = w / ratio;
    if (h > template.height * 0.5) {
      h = template.height * 0.5;
      w = h * ratio;
    }
    return centered(Math.round(w), Math.round(h));
  };

  const applyAsset = (asset: AssetItem, target: "background" | "element" | "new") => {
    setExtraAssets((prev) => ({ ...prev, [asset.ref]: asset.url }));
    if (target === "background") {
      commit((t) => updatePage(t, pageIndex, (p) => ({ ...p, background: asset.ref })));
      setSelectedId(null);
    } else if (target === "element" && selected?.type === "image") {
      commit((t) => updateElement(t, pageIndex, selected.id, { asset: asset.ref }));
    } else if (meta.data) {
      addAndSelect(makeElement(meta.data, "image", { ...imageBox(asset), asset: asset.ref, name: asset.name || "Imagem" }));
    }
  };

  const uploadFile = (file: File, target: "background" | "element" | "new") => {
    const max = meta.data?.upload_max_mb ?? 15;
    if (file.size > max * 1024 * 1024) {
      toast.error(`A imagem passa de ${max} MB.`);
      return;
    }
    upload.mutate(file, {
      onSuccess: (asset) => applyAsset(asset, target),
      onError: (e) => toast.error(errorText(e, "Não foi possível enviar a imagem.")),
    });
  };

  const insertField = (key: string) => {
    if (!meta.data) return;
    const token = `{${key}}`;
    if (selected?.type === "text") {
      const area = textareaRef.current;
      const text = selected.text;
      const start = area ? area.selectionStart : text.length;
      const end = area ? area.selectionEnd : text.length;
      commit((t) => updateElement(t, pageIndex, selected.id, { text: text.slice(0, start) + token + text.slice(end) }));
      requestAnimationFrame(() => {
        area?.focus();
        area?.setSelectionRange(start + token.length, start + token.length);
      });
      return;
    }
    const label = meta.data.fields.find((f) => f.key === key)?.label ?? key;
    addAndSelect(makeElement(meta.data, "text", { ...centered(560, 60), name: label, text: token, size: 25, wrap: false }));
  };

  const deleteSelected = () => {
    if (!selected) return;
    commit((t) => removeElement(t, pageIndex, selected.id));
    setSelectedId(null);
  };

  const duplicateSelected = () => {
    if (!selected) return;
    addAndSelect(copyOf(selected));
  };

  const layer = (move: LayerMove) => selected && commit((t) => moveLayer(t, pageIndex, selected.id, move));

  const addPage = () => {
    if (!meta.data) return;
    const next = makePage(meta.data, { name: `Página ${template.pages.length + 1}` });
    commit((t) => ({ ...t, pages: [...t.pages.slice(0, pageIndex + 1), next, ...t.pages.slice(pageIndex + 1)] }));
    setPageIndex(pageIndex + 1);
    setSelectedId(null);
  };

  const doSave = () => {
    if (!dirty || save.isPending) return;
    const sent = template;
    save.mutate({ template: sent, baseUpdatedAt }, {
      onSuccess: (data) => {
        setSavedJson(JSON.stringify(sent));
        setBaseUpdatedAt(data.updated_at);
        setExtraAssets((prev) => ({ ...prev, ...data.assets }));
        toast.success("Modelo salvo. As próximas propostas já saem com ele.");
      },
      onError: (e) => {
        if ((e as ApiError)?.response?.status === 409) setConfirm("reload");
        toast.error(errorText(e, "Não foi possível salvar o modelo."));
      },
    });
  };

  const openPreview = async () => {
    setPreview({ url: null, loading: true });
    try {
      const blob = await previewTemplatePdf(template, variant, source === SAMPLE ? null : source);
      setPreview({ url: URL.createObjectURL(blob), loading: false });
    } catch (e) {
      setPreview(null);
      let detail = "Não foi possível gerar a prévia.";
      const data = (e as { response?: { data?: Blob } })?.response?.data;
      if (data instanceof Blob) {
        try {
          detail = JSON.parse(await data.text()).detail || detail;
        } catch { /* corpo não é JSON */ }
      }
      toast.error(detail);
    }
  };

  const closePreview = () => {
    if (preview?.url) URL.revokeObjectURL(preview.url);
    setPreview(null);
  };

  // Atalhos de teclado
  const keyHandler = useRef<(e: KeyboardEvent) => void>(() => undefined);
  keyHandler.current = (e: KeyboardEvent) => {
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (mod && key === "s") {
      e.preventDefault();
      doSave();
      return;
    }
    if (isTyping(e.target) || preview || versionsOpen || confirm) return;
    if (mod && key === "z") {
      e.preventDefault();
      dispatch({ type: e.shiftKey ? "redo" : "undo" });
    } else if (mod && key === "y") {
      e.preventDefault();
      dispatch({ type: "redo" });
    } else if (mod && key === "d" && selected) {
      e.preventDefault();
      duplicateSelected();
    } else if (mod && key === "c" && selected) {
      clipboard.current = selected;
    } else if (mod && key === "v" && clipboard.current) {
      e.preventDefault();
      addAndSelect(copyOf(clipboard.current));
    } else if ((e.key === "Delete" || e.key === "Backspace") && selected) {
      e.preventDefault();
      deleteSelected();
    } else if (e.key === "Escape") {
      setSelectedId(null);
    } else if (selected && !selected.locked && e.key.startsWith("Arrow")) {
      e.preventDefault();
      const step = e.shiftKey ? 10 : 1;
      const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
      const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
      commit((t) => updateElement(t, pageIndex, selected.id, { x: selected.x + dx, y: selected.y + dy }));
    }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keyHandler.current(e);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (meta.isError || info.isError) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
        {errorText(info.error ?? meta.error, "Não foi possível abrir o modelo.")}
        <Button variant="outline" onClick={() => navigate("/configuracoes?tab=modelos")}>Voltar para Configurações</Button>
      </div>
    );
  }
  if (!meta.data || !loaded || !fontsReady || !page) {
    return <div className="flex h-screen items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-primary" /></div>;
  }
  const metaData = meta.data;
  const variantLabel = (key: string) => metaData.variants.find((v) => v.key === key)?.label ?? key;
  const modeLabels = (info.data?.modes ?? []).map((m) => metaData.mode_labels[m] ?? m);

  return (
    <div className="flex h-screen w-full flex-col overflow-hidden bg-background">
      {/* Tela pequena (celular): o editor precisa de espaço; o trabalho não se perde se a janela aumentar */}
      <div className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-background p-6 text-center md:hidden">
        <p className="text-sm font-medium">O editor de modelos precisa de uma tela maior.</p>
        <p className="text-xs text-muted-foreground">Abra em um computador ou aumente a janela.</p>
        <Button variant="outline" size="sm" onClick={() => (dirty ? setConfirm("leave") : navigate("/configuracoes?tab=modelos"))}>
          Voltar para Configurações
        </Button>
      </div>
      {/* Barra de cima */}
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border/60 bg-background px-3">
        <Button variant="ghost" size="sm" className="gap-1.5" onClick={() => (dirty ? setConfirm("leave") : navigate("/configuracoes?tab=modelos"))}>
          <ArrowLeft className="h-4 w-4" /> <span className="hidden md:inline">Configurações</span>
        </Button>
        <div className="mx-1 h-6 w-px bg-border" />
        <Input
          value={template.name}
          onFocus={checkpoint}
          onChange={(e) => live((t) => ({ ...t, name: e.target.value }))}
          className="h-8 w-32 min-w-0 border-transparent bg-transparent font-semibold hover:border-border focus:border-border md:w-44 xl:w-56"
          aria-label="Nome do modelo"
        />
        <div className="flex min-w-0 items-center gap-1">
          {modeLabels.length > 0
            ? <Badge variant="secondary" className="hidden truncate xl:inline-flex">Usado em: {modeLabels.join(", ")}</Badge>
            : <Badge variant="outline" className="hidden xl:inline-flex">Não usado por nenhum tipo de proposta</Badge>}
          {dirty && <Badge className="shrink-0 bg-amber-500 hover:bg-amber-500">Não salvo</Badge>}
        </div>

        <div className="ml-auto flex items-center gap-1.5">
          <Tooltip>
            <TooltipTrigger asChild>
              <Button size="icon" variant="ghost" className="h-8 w-8" aria-label="Desfazer" disabled={!history.past.length}
                      onClick={() => dispatch({ type: "undo" })}>
                <Undo2 className="h-4 w-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Desfazer (Ctrl+Z)</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button size="icon" variant="ghost" className="h-8 w-8" aria-label="Refazer" disabled={!history.future.length}
                      onClick={() => dispatch({ type: "redo" })}>
                <Redo2 className="h-4 w-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Refazer (Ctrl+Y)</TooltipContent>
          </Tooltip>
          <div className="flex items-center rounded-md border border-border">
            <Button size="icon" variant="ghost" className="hidden h-8 w-8 lg:inline-flex" aria-label="Diminuir zoom"
                    onClick={() => manualZoom((z) => Math.max(0.1, Math.round((z - 0.1) * 10) / 10))}>
              <ZoomOut className="h-4 w-4" />
            </Button>
            <span className="hidden w-11 text-center text-xs tabular-nums lg:inline">{Math.round(zoom * 100)}%</span>
            <Button size="icon" variant="ghost" className="hidden h-8 w-8 lg:inline-flex" aria-label="Aumentar zoom"
                    onClick={() => manualZoom((z) => Math.min(3, Math.round((z + 0.1) * 10) / 10))}>
              <ZoomIn className="h-4 w-4" />
            </Button>
            <Button size="icon" variant="ghost" className="h-8 w-8" title="Ajustar à tela" aria-label="Ajustar à tela"
                    onClick={() => { setAutoFit(true); fitZoom(); }}>
              <Maximize className="h-4 w-4" />
            </Button>
          </div>
          <Button variant="outline" size="sm" className="gap-1.5" onClick={openPreview}>
            <FileText className="h-4 w-4" /> <span className="hidden md:inline">Ver PDF</span>
          </Button>
          <Button size="sm" className="gap-1.5" disabled={!dirty || save.isPending} onClick={doSave}>
            {save.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} <span className="hidden sm:inline">Salvar</span>
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button size="icon" variant="ghost" className="h-8 w-8" aria-label="Mais opções"><MoreHorizontal className="h-4 w-4" /></Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={() => setVersionsOpen(true)}><History className="mr-2 h-4 w-4" /> Versões anteriores</DropdownMenuItem>
              {info.data?.builtin && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem disabled={!info.data.customized} onClick={() => setConfirm("reset")}>
                    <RotateCcw className="mr-2 h-4 w-4" /> Restaurar o padrão do Canva
                  </DropdownMenuItem>
                </>
              )}
              {info.data && !info.data.builtin && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem className="text-destructive" onClick={() => setConfirm("reset")}>
                    <Trash2 className="mr-2 h-4 w-4" /> Excluir modelo
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* Esquerda: páginas, inserir, camadas */}
        <aside className="flex w-56 shrink-0 flex-col border-r border-border/60 bg-card xl:w-72">
          <Tabs value={leftTab} onValueChange={setLeftTab} className="flex min-h-0 flex-1 flex-col">
            <TabsList className="m-2 grid grid-cols-3">
              <TabsTrigger value="pages" className="gap-1 text-xs"><PanelsTopLeft className="h-3.5 w-3.5" /> Páginas</TabsTrigger>
              <TabsTrigger value="insert" className="gap-1 text-xs"><Plus className="h-3.5 w-3.5" /> Inserir</TabsTrigger>
              <TabsTrigger value="layers" className="gap-1 text-xs"><Layers className="h-3.5 w-3.5" /> Camadas</TabsTrigger>
            </TabsList>
            <div className="min-h-0 flex-1 overflow-y-auto">
              <TabsContent value="pages" className="mt-0">
                <PagesPanel
                  template={template} pageIndex={pageIndex} meta={metaData} data={sample.data} variant={variant} assets={assets}
                  onSelectPage={(i) => { setPageIndex(i); setSelectedId(null); }}
                  onAddPage={addPage}
                  onDuplicatePage={(i) => {
                    commit((t) => ({ ...t, pages: [...t.pages.slice(0, i + 1), duplicatePage(t.pages[i]), ...t.pages.slice(i + 1)] }));
                    setPageIndex(i + 1);
                    setSelectedId(null);
                  }}
                  onDeletePage={(i) => {
                    commit((t) => ({ ...t, pages: t.pages.filter((_, j) => j !== i) }));
                    setPageIndex(Math.max(0, Math.min(pageIndex, template.pages.length - 2)));
                    setSelectedId(null);
                  }}
                  onMovePage={(from, to) => {
                    commit((t) => movePage(t, from, to));
                    if (pageIndex === from) setPageIndex(to);
                  }}
                />
              </TabsContent>
              <TabsContent value="insert" className="mt-0">
                <InsertPanel
                  meta={metaData} data={sample.data} hasTextSelected={selected?.type === "text"}
                  onAddText={addText} onAddShape={addShape} onAddItems={addItems}
                  onUploadImage={(file) => uploadFile(file, "new")}
                  onAddAsset={(asset, asBackground) => applyAsset(asset, asBackground ? "background" : "new")}
                  onInsertField={insertField} uploading={upload.isPending}
                />
              </TabsContent>
              <TabsContent value="layers" className="mt-0">
                <LayersPanel
                  elements={page.elements} selectedId={selectedId} variant={variant}
                  onSelect={setSelectedId}
                  onToggle={(id, key) => {
                    const el = page.elements.find((e) => e.id === id);
                    if (el) commit((t) => updateElement(t, pageIndex, id, { [key]: !el[key] }));
                  }}
                />
              </TabsContent>
            </div>
          </Tabs>
        </aside>

        {/* Centro: a página, com a barra de visualização por cima */}
        <main ref={stageRef} className="relative min-w-0 flex-1">
          <div className="absolute inset-x-2 top-3 z-10 mx-auto flex w-fit max-w-full flex-wrap items-center justify-center gap-1.5 rounded-xl border border-border/60 bg-background/95 p-1.5 shadow-md">
            <Select value={variant} onValueChange={(v) => { setVariant(v as Variant); if (source !== SAMPLE) setSource(SAMPLE); }}>
              <SelectTrigger className="h-8 w-44 text-xs xl:w-64" aria-label="Ver como"
                             title="Algumas páginas e camadas só aparecem em certos tipos de proposta">
                <span className="mr-1 shrink-0 text-muted-foreground">Ver como:</span><SelectValue />
              </SelectTrigger>
              <SelectContent>
                {metaData.variants.map((v) => <SelectItem key={v.key} value={v.key}>{v.label}</SelectItem>)}
              </SelectContent>
            </Select>
            <Select value={source} onValueChange={(value) => {
              setSource(value);
              const proposal = proposals.data?.find((p) => p.id === value);
              if (proposal) setVariant(proposal.variant);
            }}>
              <SelectTrigger className="h-8 w-44 text-xs xl:w-56" aria-label="Dados" title="Dados usados para preencher os campos">
                <span className="mr-1 shrink-0 text-muted-foreground">Dados:</span><SelectValue />
              </SelectTrigger>
              <SelectContent className="max-h-80">
                <SelectItem value={SAMPLE}>Exemplo</SelectItem>
                {!!proposals.data?.length && (
                  <SelectGroup>
                    <SelectLabel>Propostas recentes</SelectLabel>
                    {proposals.data.map((p) => <SelectItem key={p.id} value={p.id}>{p.label}</SelectItem>)}
                  </SelectGroup>
                )}
              </SelectContent>
            </Select>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button size="sm" variant={showTokens ? "secondary" : "ghost"} className="h-8 gap-1.5 text-xs"
                        onClick={() => setShowTokens((v) => !v)}>
                  <Braces className="h-4 w-4" /> Campos
                </Button>
              </TooltipTrigger>
              <TooltipContent>{showTokens ? "Mostrar os valores" : "Mostrar os nomes dos campos ({cliente}, {total}...)"}</TooltipContent>
            </Tooltip>
          </div>
          <CanvasStage
            template={template} pageIndex={pageIndex} meta={metaData} data={sample.data} variant={variant} assets={assets}
            showTokens={showTokens} zoom={zoom} selectedId={selectedId} onSelect={setSelectedId}
            onLive={live} onCheckpoint={checkpoint} onZoom={manualZoom}
            onEditText={() => requestAnimationFrame(() => textareaRef.current?.focus())}
          />
          <div className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-background/90 px-3 py-1 text-[11px] text-muted-foreground shadow">
            Página {pageIndex + 1} de {template.pages.length}
            {!(!page.hidden && (!page.show_in.length || page.show_in.includes(variant))) && " · não sai nesta proposta"}
            {" · "}Arraste para mover · Alt solta as guias · Shift trava a direção
          </div>
        </main>

        {/* Direita: propriedades */}
        <aside className="w-64 shrink-0 overflow-y-auto border-l border-border/60 bg-card xl:w-80">
          <PropertiesPanel
            meta={metaData} pageIndex={pageIndex} page={page} element={selected} assets={assets} textareaRef={textareaRef}
            commit={commit} live={live} checkpoint={checkpoint}
            onDelete={deleteSelected} onDuplicate={duplicateSelected} onLayer={layer}
            onUpload={(file, target) => uploadFile(file, target)} onInsertField={insertField}
          />
          {!selected && (
            <p className="px-4 pb-4 text-[11px] text-muted-foreground">
              Clique numa camada da página para editar. Você está vendo como fica para: {variantLabel(variant)}.
            </p>
          )}
        </aside>
      </div>

      {/* Prévia do PDF */}
      <Dialog open={!!preview} onOpenChange={(open) => !open && closePreview()}>
        <DialogContent className="flex h-[92vh] max-w-4xl flex-col">
          <DialogHeader>
            <DialogTitle>Prévia do PDF</DialogTitle>
            <DialogDescription>
              Com as alterações ainda não salvas, preenchido com {source === SAMPLE ? `o exemplo de ${variantLabel(variant)}` : "a proposta escolhida"}.
            </DialogDescription>
          </DialogHeader>
          <div className="min-h-0 flex-1 overflow-hidden rounded-md border border-border bg-muted">
            {preview?.loading && <div className="flex h-full items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-primary" /></div>}
            {preview?.url && <iframe src={preview.url} title="Prévia do PDF" className="h-full w-full" />}
          </div>
          {preview?.url && (
            <a href={preview.url} download="previa-proposta.pdf" className="self-end text-sm text-primary underline-offset-4 hover:underline">
              Baixar PDF
            </a>
          )}
        </DialogContent>
      </Dialog>

      {/* Versões */}
      <Dialog open={versionsOpen} onOpenChange={setVersionsOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Versões anteriores</DialogTitle>
            <DialogDescription>Cada vez que o modelo é salvo, a versão anterior fica guardada aqui (as 30 últimas).</DialogDescription>
          </DialogHeader>
          <div className="max-h-[60vh] space-y-2 overflow-y-auto">
            {versions.isLoading && <Loader2 className="mx-auto h-5 w-5 animate-spin text-primary" />}
            {versions.data?.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma versão anterior ainda.</p>}
            {versions.data?.map((v) => (
              <div key={v.id} className="flex items-center gap-3 rounded-lg border border-border p-3 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{v.name} · {v.pages} página(s)</p>
                  <p className="text-xs text-muted-foreground">
                    {v.edited_at ? `Salva em ${formatDate(v.edited_at)}${v.edited_by ? ` por ${v.edited_by}` : ""}` : "Padrão"}
                    {" · "}{v.reason}{v.saved_at ? ` em ${formatDate(v.saved_at)}` : ""}
                  </p>
                </div>
                <Button size="sm" variant="outline" disabled={restore.isPending}
                        onClick={() => restore.mutate(v.id, {
                          onSuccess: (data) => {
                            applyInfo(data);
                            setVersionsOpen(false);
                            toast.success("Modelo voltou para essa versão.");
                          },
                          onError: (e) => toast.error(errorText(e, "Não foi possível voltar para essa versão.")),
                        })}>
                  Usar esta
                </Button>
              </div>
            ))}
          </div>
          {dirty && <p className="text-xs text-amber-600">Você tem alterações não salvas: voltar a uma versão descarta essas alterações.</p>}
        </DialogContent>
      </Dialog>

      <AlertDialog open={!!confirm} onOpenChange={(open) => !open && setConfirm(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {confirm === "leave" && "Sair sem salvar?"}
              {confirm === "reset" && (info.data?.builtin ? "Restaurar o padrão do Canva?" : "Excluir este modelo?")}
              {confirm === "reload" && "O modelo foi alterado por outra pessoa"}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {confirm === "leave" && "As alterações que você fez neste modelo serão perdidas."}
              {confirm === "reset" && (info.data?.builtin
                ? "O modelo volta a ser igual ao do Canva. A versão atual fica guardada em Versões anteriores."
                : "Os tipos de proposta que usam este modelo voltam para o padrão do Canva.")}
              {confirm === "reload" && "Recarregue para ver a versão atual. Suas alterações daqui serão descartadas."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancelar</AlertDialogCancel>
            <AlertDialogAction
              className={confirm !== "reload" ? "bg-destructive text-destructive-foreground hover:bg-destructive/90" : undefined}
              onClick={async () => {
                if (confirm === "leave") navigate("/configuracoes?tab=modelos");
                if (confirm === "reload") {
                  const fresh = await info.refetch();
                  if (fresh.data) applyInfo(fresh.data);
                }
                if (confirm === "reset") {
                  reset.mutate(templateKey, {
                    onSuccess: (data) => {
                      if ("template" in data) {
                        applyInfo(data);
                        toast.success("Modelo restaurado para o padrão do Canva.");
                      } else {
                        toast.success("Modelo excluído.");
                        navigate("/configuracoes?tab=modelos");
                      }
                    },
                    onError: (e) => toast.error(errorText(e, "Não foi possível concluir.")),
                  });
                }
                setConfirm(null);
              }}
            >
              {confirm === "leave" ? "Sair sem salvar" : confirm === "reload" ? "Recarregar" : info.data?.builtin ? "Restaurar" : "Excluir"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
