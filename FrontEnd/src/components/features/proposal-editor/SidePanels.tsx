import { useMemo, useRef, useState } from "react";
import {
  ChevronDown, ChevronUp, Circle, Copy, Eye, EyeOff, ImagePlus, ListOrdered, Lock, Minus, Plus, Search, Square, Trash2,
  Type, Unlock,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiUrl, useAssets } from "@/hooks/useProposalTemplates";
import { cn } from "@/lib/utils";
import { PageView } from "./PageView";
import { isVisible } from "./layout";
import { layerName } from "./editorState";
import type { AssetItem, EditorMeta, SampleData, Template, TemplateElement, Variant } from "./types";

interface PagesProps {
  template: Template;
  pageIndex: number;
  meta: EditorMeta;
  data: SampleData | undefined;
  variant: Variant;
  assets: Record<string, string>;
  onSelectPage: (index: number) => void;
  onAddPage: () => void;
  onDuplicatePage: (index: number) => void;
  onDeletePage: (index: number) => void;
  onMovePage: (from: number, to: number) => void;
}

const THUMB_WIDTH = 104;

/** Miniaturas das páginas, na ordem do PDF. */
export function PagesPanel({
  template, pageIndex, meta, data, variant, assets, onSelectPage, onAddPage, onDuplicatePage, onDeletePage, onMovePage,
}: PagesProps) {
  const scale = THUMB_WIDTH / template.width;
  const variantLabel = (key: string) => meta.variants.find((v) => v.key === key)?.label ?? key;
  return (
    <div className="space-y-2 p-3">
      {template.pages.map((page, index) => {
        const inPdf = isVisible(page, variant);
        return (
          <div key={page.id}
               className={cn("group flex gap-2 rounded-lg border p-2 transition-colors",
                 index === pageIndex ? "border-primary bg-primary/5" : "border-transparent hover:bg-muted/60")}>
            <button type="button" onClick={() => onSelectPage(index)} className="relative shrink-0 overflow-hidden rounded border border-border"
                    style={{ width: THUMB_WIDTH, height: template.height * scale }} title="Abrir página">
              <div style={{ transform: `scale(${scale})`, transformOrigin: "0 0", width: template.width, height: template.height }}>
                <PageView page={page} width={template.width} height={template.height} meta={meta} data={data}
                          variant={variant} assets={assets} />
              </div>
              {!inPdf && (
                <div className="absolute inset-0 flex items-center justify-center bg-background/70 text-[10px] font-medium">
                  Fora desta proposta
                </div>
              )}
            </button>
            <div className="flex min-w-0 flex-1 flex-col">
              <span className="text-xs font-semibold">{index + 1}. {page.name || `Página ${index + 1}`}</span>
              <span className="mt-0.5 text-[11px] text-muted-foreground">{page.elements.length} camada(s)</span>
              {page.hidden && <Badge variant="outline" className="mt-1 w-fit text-[10px]">Fora do PDF</Badge>}
              {!page.hidden && page.show_in.length > 0 && (
                <span className="mt-1 text-[10px] leading-tight text-amber-600">Só: {page.show_in.map(variantLabel).join(", ")}</span>
              )}
              <div className="mt-auto flex flex-wrap gap-0.5 pt-1 opacity-70 group-hover:opacity-100">
                <Button size="icon" variant="ghost" className="h-6 w-6" title="Subir" disabled={index === 0}
                        onClick={() => onMovePage(index, index - 1)}><ChevronUp className="h-3.5 w-3.5" /></Button>
                <Button size="icon" variant="ghost" className="h-6 w-6" title="Descer" disabled={index === template.pages.length - 1}
                        onClick={() => onMovePage(index, index + 1)}><ChevronDown className="h-3.5 w-3.5" /></Button>
                <Button size="icon" variant="ghost" className="h-6 w-6" title="Duplicar página"
                        onClick={() => onDuplicatePage(index)}><Copy className="h-3.5 w-3.5" /></Button>
                <Button size="icon" variant="ghost" className="h-6 w-6 text-destructive hover:text-destructive" title="Excluir página"
                        disabled={template.pages.length === 1} onClick={() => onDeletePage(index)}><Trash2 className="h-3.5 w-3.5" /></Button>
              </div>
            </div>
          </div>
        );
      })}
      <Button variant="outline" className="w-full gap-2" onClick={onAddPage}><Plus className="h-4 w-4" /> Nova página</Button>
    </div>
  );
}

interface InsertProps {
  meta: EditorMeta;
  data: SampleData | undefined;
  hasTextSelected: boolean;
  onAddText: (kind: "title" | "text") => void;
  onAddShape: (shape: "rect" | "ellipse" | "line") => void;
  onAddItems: () => void;
  onUploadImage: (file: File) => void;
  onAddAsset: (asset: AssetItem, asBackground: boolean) => void;
  onInsertField: (key: string) => void;
  uploading: boolean;
}

/** Elementos para pôr na página, campos da calculadora e imagens já enviadas. */
export function InsertPanel({
  meta, data, hasTextSelected, onAddText, onAddShape, onAddItems, onUploadImage, onAddAsset, onInsertField, uploading,
}: InsertProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const assets = useAssets();
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out = new Map<string, EditorMeta["fields"]>();
    meta.fields
      .filter((f) => !q || f.label.toLowerCase().includes(q) || f.key.includes(q))
      .forEach((f) => out.set(f.group, [...(out.get(f.group) ?? []), f]));
    return [...out.entries()];
  }, [meta.fields, query]);

  const tile = "flex flex-col items-center justify-center gap-1 rounded-lg border border-border bg-background p-2 text-xs hover:border-primary hover:bg-primary/5";
  return (
    <div className="space-y-5 p-3">
      <div>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">Elementos</h4>
        <div className="grid grid-cols-3 gap-2">
          <button type="button" className={tile} onClick={() => onAddText("title")}>
            <Type className="h-5 w-5" /> Título
          </button>
          <button type="button" className={tile} onClick={() => onAddText("text")}>
            <Type className="h-4 w-4" /> Texto
          </button>
          <button type="button" className={tile} disabled={uploading} onClick={() => fileRef.current?.click()}>
            <ImagePlus className="h-5 w-5" /> {uploading ? "Enviando…" : "Imagem"}
          </button>
          <button type="button" className={tile} onClick={() => onAddShape("rect")}>
            <Square className="h-5 w-5" /> Retângulo
          </button>
          <button type="button" className={tile} onClick={() => onAddShape("ellipse")}>
            <Circle className="h-5 w-5" /> Círculo
          </button>
          <button type="button" className={tile} onClick={() => onAddShape("line")}>
            <Minus className="h-5 w-5" /> Linha
          </button>
          <button type="button" className={cn(tile, "col-span-3 flex-row")} onClick={onAddItems}>
            <ListOrdered className="h-5 w-5" /> Lista de itens da proposta
          </button>
        </div>
        <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
               onChange={(e) => {
                 const file = e.target.files?.[0];
                 if (file) onUploadImage(file);
                 e.target.value = "";
               }} />
      </div>

      <div>
        <h4 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">Campos da calculadora</h4>
        <p className="mb-2 text-[11px] text-muted-foreground">
          {hasTextSelected
            ? "Clique para inserir no texto selecionado, onde está o cursor."
            : "Clique para criar um texto com o campo. Ele é preenchido com os dados de cada proposta."}
        </p>
        <div className="relative mb-2">
          <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar campo" className="h-8 pl-7 text-xs" />
        </div>
        <div className="space-y-3">
          {groups.map(([group, fields]) => (
            <div key={group}>
              <p className="mb-1 text-[11px] font-medium text-muted-foreground">{group}</p>
              <div className="space-y-1">
                {fields.map((field) => (
                  <button key={field.key} type="button" onClick={() => onInsertField(field.key)}
                          className="w-full rounded-md border border-border/70 px-2 py-1.5 text-left hover:border-primary hover:bg-primary/5">
                    <span className="block text-xs font-medium">{field.label}</span>
                    <span className="block truncate font-mono text-[10px] text-sky-600">{`{${field.key}}`}</span>
                    {data?.fields[field.key] && (
                      <span className="block truncate text-[10px] text-muted-foreground">ex.: {data.fields[field.key].split("\n")[0]}</span>
                    )}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">Imagens</h4>
        {!assets.data && <p className="text-[11px] text-muted-foreground">Carregando…</p>}
        {assets.data && (
          <div className="space-y-3">
            {[{ title: "Enviadas", list: assets.data.uploaded }, { title: "Páginas do Canva", list: assets.data.builtin }].map(({ title, list }) =>
              list.length > 0 && (
                <div key={title}>
                  <p className="mb-1 text-[11px] font-medium text-muted-foreground">{title}</p>
                  <div className="grid grid-cols-3 gap-1.5">
                    {list.map((asset) => (
                      <div key={asset.ref} className="group relative overflow-hidden rounded border border-border bg-muted">
                        <button type="button" title={`${asset.name}: adicionar como imagem`} onClick={() => onAddAsset(asset, false)}
                                className="block aspect-[9/16] w-full">
                          <img src={apiUrl(asset.url)} alt="" loading="lazy" className="h-full w-full object-cover" />
                        </button>
                        <button type="button" onClick={() => onAddAsset(asset, true)}
                                className="absolute inset-x-0 bottom-0 bg-black/70 py-0.5 text-[10px] text-white opacity-0 group-hover:opacity-100">
                          Usar de fundo
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
          </div>
        )}
      </div>
    </div>
  );
}

interface LayersProps {
  elements: TemplateElement[];
  selectedId: string | null;
  variant: Variant;
  onSelect: (id: string) => void;
  onToggle: (id: string, key: "hidden" | "locked") => void;
}

/** Camadas da página, de cima (frente) para baixo (fundo), como no Photoshop. */
export function LayersPanel({ elements, selectedId, variant, onSelect, onToggle }: LayersProps) {
  const list = [...elements].reverse();
  return (
    <div className="space-y-1 p-3">
      {!list.length && <p className="p-2 text-xs text-muted-foreground">Página sem camadas. Use "Inserir" para adicionar.</p>}
      {list.map((el) => {
        const outOfVariant = !el.hidden && el.show_in.length > 0 && !el.show_in.includes(variant);
        return (
          <div key={el.id}
               className={cn("flex items-center gap-1 rounded-md border px-2 py-1.5 text-xs",
                 el.id === selectedId ? "border-primary bg-primary/10" : "border-transparent hover:bg-muted")}>
            <button type="button" onClick={() => onSelect(el.id)} className={cn("min-w-0 flex-1 truncate text-left",
              (el.hidden || outOfVariant) && "text-muted-foreground line-through")}>
              <span className="mr-1 text-[10px] uppercase text-muted-foreground">
                {el.type === "text" ? "T" : el.type === "image" ? "Img" : el.type === "items" ? "Itens" : "Forma"}
              </span>
              {layerName(el)}
            </button>
            {outOfVariant && <span className="text-[10px] text-amber-600" title="Não aparece na variante que você está vendo">outra variante</span>}
            <Button size="icon" variant="ghost" className="h-6 w-6" title={el.hidden ? "Mostrar" : "Esconder"}
                    onClick={() => onToggle(el.id, "hidden")}>
              {el.hidden ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            </Button>
            <Button size="icon" variant="ghost" className="h-6 w-6" title={el.locked ? "Destravar" : "Travar"}
                    onClick={() => onToggle(el.id, "locked")}>
              {el.locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5 opacity-40" />}
            </Button>
          </div>
        );
      })}
    </div>
  );
}
