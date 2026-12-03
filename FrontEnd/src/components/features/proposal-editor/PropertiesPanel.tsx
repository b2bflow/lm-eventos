import { useMemo, useRef } from "react";
import {
  AlignCenter, AlignLeft, AlignRight, AlignVerticalJustifyCenter, AlignVerticalJustifyEnd, AlignVerticalJustifyStart,
  ArrowDownToLine, ArrowUpToLine, ChevronDown, ChevronUp, Copy, Eye, EyeOff, ImageUp, Lock, Trash2, Unlock,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { apiUrl } from "@/hooks/useProposalTemplates";
import { cn } from "@/lib/utils";
import { ColorField, FieldRow, NumberField, Section, SwitchRow } from "./fields";
import { useLiveEdit } from "./editorHooks";
import { ELEMENT_LABELS, type LayerMove, updateElement, updatePage } from "./editorState";
import { tokensIn } from "./layout";
import type {
  EditorMeta, ImageElement, ItemsElement, ShapeElement, Template, TemplateElement, TemplatePage, TextElement, Variant,
} from "./types";

type Update = (t: Template) => Template;

export interface PanelActions {
  commit: (update: Update) => void;
  live: (update: Update) => void;
  checkpoint: () => void;
  onDelete: () => void;
  onDuplicate: () => void;
  onLayer: (move: LayerMove) => void;
  onUpload: (file: File, target: "background" | "element") => void;
  onInsertField: (key: string) => void;
}

interface Props extends PanelActions {
  meta: EditorMeta;
  pageIndex: number;
  page: TemplatePage;
  element: TemplateElement | null;
  assets: Record<string, string>;
  textareaRef: React.RefObject<HTMLTextAreaElement>;
}

function IconButton({ label, onClick, children, active, disabled, destructive }: {
  label: string; onClick: () => void; children: React.ReactNode; active?: boolean; disabled?: boolean; destructive?: boolean;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button type="button" size="icon" variant={active ? "secondary" : "ghost"} disabled={disabled} onClick={onClick}
                className={cn("h-8 w-8", destructive && "text-destructive hover:text-destructive")} aria-label={label}>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function FontSelect({ meta, value, onChange }: { meta: EditorMeta; value: string; onChange: (v: string) => void }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="h-8 text-sm"><SelectValue /></SelectTrigger>
      <SelectContent>
        {meta.fonts.map((font) => <SelectItem key={font.key} value={font.key}>{font.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

function AlignButtons({ value, onChange }: { value: string; onChange: (v: "left" | "center" | "right") => void }) {
  const options = [["left", AlignLeft, "Esquerda"], ["center", AlignCenter, "Centro"], ["right", AlignRight, "Direita"]] as const;
  return (
    <div className="flex gap-1">
      {options.map(([key, Icon, label]) => (
        <IconButton key={key} label={label} active={value === key} onClick={() => onChange(key)}><Icon className="h-4 w-4" /></IconButton>
      ))}
    </div>
  );
}

function VariantChecks({ meta, value, onChange }: { meta: EditorMeta; value: Variant[]; onChange: (v: Variant[]) => void }) {
  return (
    <div className="space-y-1.5">
      <p className="text-[11px] text-muted-foreground">
        {value.length ? "Só aparece nas propostas marcadas." : "Aparece em todas as propostas que usam este modelo."}
      </p>
      {meta.variants.map((variant) => (
        <label key={variant.key} className="flex cursor-pointer items-center gap-2 text-sm">
          <Checkbox
            checked={value.includes(variant.key)}
            onCheckedChange={(checked) =>
              onChange(checked ? [...value, variant.key] : value.filter((v) => v !== variant.key))}
          />
          {variant.label}
        </label>
      ))}
    </div>
  );
}

function FieldPicker({ meta, onPick }: { meta: EditorMeta; onPick: (key: string) => void }) {
  const groups = useMemo(() => {
    const out = new Map<string, EditorMeta["fields"]>();
    meta.fields.forEach((f) => out.set(f.group, [...(out.get(f.group) ?? []), f]));
    return [...out.entries()];
  }, [meta.fields]);
  return (
    <Select value="" onValueChange={onPick}>
      <SelectTrigger className="h-8 text-sm"><SelectValue placeholder="Inserir campo da calculadora…" /></SelectTrigger>
      <SelectContent className="max-h-80">
        {groups.map(([group, fields]) => (
          <SelectGroup key={group}>
            <SelectLabel>{group}</SelectLabel>
            {fields.map((f) => <SelectItem key={f.key} value={f.key}>{f.label}</SelectItem>)}
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Painel da direita: propriedades da camada selecionada ou, sem seleção, da página. */
export function PropertiesPanel(props: Props) {
  const { element, page } = props;
  return element ? <ElementProperties {...props} element={element} /> : <PageProperties {...props} page={page} />;
}

function ElementProperties({ meta, pageIndex, element, assets, textareaRef, commit, live, checkpoint, onDelete,
  onDuplicate, onLayer, onUpload, onInsertField }: Props & { element: TemplateElement }) {
  const edit = useLiveEdit(checkpoint);
  const fileRef = useRef<HTMLInputElement>(null);
  const set = (patch: Partial<TemplateElement> & Record<string, unknown>) =>
    commit((t) => updateElement(t, pageIndex, element.id, patch as Partial<TemplateElement>));
  const setLive = (patch: Partial<TemplateElement> & Record<string, unknown>) => {
    edit.touch();
    live((t) => updateElement(t, pageIndex, element.id, patch as Partial<TemplateElement>));
  };
  const num = (label: string, key: string, extra: Partial<Parameters<typeof NumberField>[0]> = {}) => (
    <NumberField label={label} value={(element as unknown as Record<string, number>)[key]} onBegin={edit.begin}
                 onValue={(v) => setLive({ [key]: v })} {...extra} />
  );
  const fieldKeys = new Set(meta.fields.map((f) => f.key));

  return (
    <div className="text-sm">
      <div className="flex items-center gap-1 border-b border-border/60 px-3 py-2">
        <span className="mr-auto truncate text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          {ELEMENT_LABELS[element.type]}
        </span>
        <IconButton label={element.hidden ? "Mostrar no PDF" : "Esconder do PDF"} onClick={() => set({ hidden: !element.hidden })}>
          {element.hidden ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </IconButton>
        <IconButton label={element.locked ? "Destravar" : "Travar posição"} onClick={() => set({ locked: !element.locked })}>
          {element.locked ? <Lock className="h-4 w-4" /> : <Unlock className="h-4 w-4" />}
        </IconButton>
        <IconButton label="Duplicar (Ctrl+D)" onClick={onDuplicate}><Copy className="h-4 w-4" /></IconButton>
        <IconButton label="Excluir (Delete)" onClick={onDelete} destructive><Trash2 className="h-4 w-4" /></IconButton>
      </div>

      <Section title="Nome da camada">
        <Input value={element.name} placeholder={ELEMENT_LABELS[element.type]} className="h-8"
               onFocus={edit.begin} onChange={(e) => setLive({ name: e.target.value })} />
      </Section>

      {element.type === "text" && (
        <TextProps element={element} meta={meta} textareaRef={textareaRef} edit={edit} set={set} setLive={setLive}
                   num={num} fieldKeys={fieldKeys} onInsertField={onInsertField} />
      )}
      {element.type === "items" && <ItemsProps element={element} meta={meta} edit={edit} set={set} setLive={setLive} num={num} />}
      {element.type === "image" && (
        <Section title="Imagem">
          {element.asset && assets[element.asset] && (
            <img src={apiUrl(assets[element.asset])} alt="" className="max-h-40 w-full rounded-md bg-muted object-contain" />
          )}
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
                 onChange={(e) => {
                   const file = e.target.files?.[0];
                   if (file) onUpload(file, "element");
                   e.target.value = "";
                 }} />
          <Button variant="outline" size="sm" className="w-full gap-2" onClick={() => fileRef.current?.click()}>
            <ImageUp className="h-4 w-4" /> Trocar imagem
          </Button>
          <FieldRow label="Encaixe">
            <Select value={element.fit} onValueChange={(v) => set({ fit: v as ImageElement["fit"] })}>
              <SelectTrigger className="h-8"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="cover">Preencher (corta as sobras)</SelectItem>
                <SelectItem value="contain">Conter (imagem inteira)</SelectItem>
                <SelectItem value="stretch">Esticar</SelectItem>
              </SelectContent>
            </Select>
          </FieldRow>
          {num("Cantos arredondados", "radius", { min: 0, suffix: "pt" })}
        </Section>
      )}
      {element.type === "shape" && <ShapeProps element={element} set={set} num={num} />}

      <Section title="Posição e tamanho">
        <div className="grid grid-cols-2 gap-2">
          {num("X", "x", { suffix: "pt" })}
          {num("Y", "y", { suffix: "pt" })}
          {num("Largura", "w", { min: 1, suffix: "pt" })}
          {num("Altura", "h", { min: 1, suffix: "pt" })}
        </div>
        <Button variant="outline" size="sm" className="w-full"
                onClick={() => commit((t) => updateElement(t, pageIndex, element.id, { x: Math.round((t.width - element.w) * 5) / 10 }))}>
          Centralizar na página
        </Button>
      </Section>

      <Section title="Transparência">
        <Slider value={[Math.round(element.opacity * 100)]} min={0} max={100} step={1}
                onPointerDown={edit.begin} onValueChange={([v]) => setLive({ opacity: v / 100 })} />
        <p className="text-right text-[11px] text-muted-foreground">{Math.round(element.opacity * 100)}% visível</p>
      </Section>

      <Section title="Mostrar em">
        <VariantChecks meta={meta} value={element.show_in} onChange={(v) => set({ show_in: v })} />
      </Section>

      <Section title="Ordem das camadas">
        <div className="grid grid-cols-4 gap-1">
          <IconButton label="Trazer para a frente" onClick={() => onLayer("top")}><ArrowUpToLine className="h-4 w-4" /></IconButton>
          <IconButton label="Subir uma" onClick={() => onLayer("up")}><ChevronUp className="h-4 w-4" /></IconButton>
          <IconButton label="Descer uma" onClick={() => onLayer("down")}><ChevronDown className="h-4 w-4" /></IconButton>
          <IconButton label="Enviar para trás" onClick={() => onLayer("bottom")}><ArrowDownToLine className="h-4 w-4" /></IconButton>
        </div>
      </Section>
    </div>
  );
}

type Setter = (patch: Partial<TemplateElement> & Record<string, unknown>) => void;
type NumFn = (label: string, key: string, extra?: Record<string, unknown>) => React.ReactNode;

function TextProps({ element, meta, textareaRef, edit, set, setLive, num, fieldKeys, onInsertField }: {
  element: TextElement; meta: EditorMeta; textareaRef: React.RefObject<HTMLTextAreaElement>;
  edit: ReturnType<typeof useLiveEdit>; set: Setter; setLive: Setter; num: NumFn; fieldKeys: Set<string>;
  onInsertField: (key: string) => void;
}) {
  const unknown = [...new Set(tokensIn(element.text).filter((key) => !fieldKeys.has(key)))];
  const used = [...new Set(tokensIn(element.text).filter((key) => fieldKeys.has(key)))];
  return (
    <>
      <Section title="Texto">
        <Textarea ref={textareaRef} value={element.text} rows={Math.min(10, Math.max(3, element.text.split("\n").length + 1))}
                  className="resize-y font-mono text-xs leading-relaxed" onFocus={edit.begin}
                  onChange={(e) => setLive({ text: e.target.value })} />
        <FieldPicker meta={meta} onPick={onInsertField} />
        {used.length > 0 && (
          <p className="text-[11px] text-muted-foreground">
            Campos da calculadora: {used.map((key) => meta.fields.find((f) => f.key === key)?.label).join(", ")}.
            Uma linha com campos vazios some do PDF.
          </p>
        )}
        {unknown.length > 0 && (
          <p className="text-[11px] text-amber-600">
            Não é campo da calculadora (sai escrito assim): {unknown.map((key) => `{${key}}`).join(", ")}
          </p>
        )}
      </Section>
      <Section title="Letra">
        <FieldRow label="Fonte">
          <FontSelect meta={meta} value={element.font} onChange={(v) => set({ font: v })} />
        </FieldRow>
        <div className="grid grid-cols-2 gap-2">
          {num("Tamanho", "size", { min: 2, step: 0.5, suffix: "pt" })}
          {num("Entrelinha", "line_height", { min: 0.5, step: 0.05 })}
          {num("Espaço entre letras", "letter_spacing", { step: 0.1, className: "col-span-2" })}
        </div>
        <ColorField label="Cor" value={element.color} onChange={(v) => v && set({ color: v })} />
        <FieldRow label="Alinhamento">
          <div className="flex justify-between">
            <AlignButtons value={element.align} onChange={(v) => set({ align: v })} />
            <div className="flex gap-1">
              <IconButton label="Topo" active={element.valign === "top"} onClick={() => set({ valign: "top" })}>
                <AlignVerticalJustifyStart className="h-4 w-4" />
              </IconButton>
              <IconButton label="Meio" active={element.valign === "middle"} onClick={() => set({ valign: "middle" })}>
                <AlignVerticalJustifyCenter className="h-4 w-4" />
              </IconButton>
              <IconButton label="Base" active={element.valign === "bottom"} onClick={() => set({ valign: "bottom" })}>
                <AlignVerticalJustifyEnd className="h-4 w-4" />
              </IconButton>
            </div>
          </div>
        </FieldRow>
        <SwitchRow label="MAIÚSCULAS" checked={element.uppercase} onChange={(v) => set({ uppercase: v })} />
        <SwitchRow label="Quebrar linhas" hint="Passa para a linha de baixo quando chega na largura da caixa"
                   checked={element.wrap} onChange={(v) => set({ wrap: v })} />
        <SwitchRow label="Diminuir para caber" hint="Texto grande demais encolhe até caber na caixa"
                   checked={element.fit} onChange={(v) => set({ fit: v })} />
        {!element.wrap && element.fit && (
          <>
            <SwitchRow label="Dividir nos ·" hint="Uma linha como “forma · sinal” que ficaria pequena demais vai para linhas separadas"
                       checked={element.split} onChange={(v) => set({ split: v })} />
            {num("Se faltar lugar, subir até", "grow", { min: 0, step: 1, suffix: "pt" })}
            <p className="text-[11px] leading-snug text-muted-foreground">
              Mais linhas do que cabem na caixa: a última fica no lugar e o texto sobe até essa distância acima da
              caixa antes de diminuir (0 = não sobe).
            </p>
          </>
        )}
      </Section>
    </>
  );
}

function ItemsProps({ element, meta, edit, set, setLive, num }: {
  element: ItemsElement; meta: EditorMeta; edit: ReturnType<typeof useLiveEdit>; set: Setter; setLive: Setter; num: NumFn;
}) {
  return (
    <>
      <Section title="O que entra na lista">
        <p className="text-[11px] text-muted-foreground">
          Os itens vêm da calculadora. Se não couberem na caixa, a lista inteira diminui até caber.
        </p>
        {meta.item_parts.map((part) => (
          <SwitchRow key={part.key} label={part.label} checked={element.parts[part.key] !== false}
                     onChange={(v) => set({ parts: { ...element.parts, [part.key]: v } })} />
        ))}
      </Section>
      <Section title="Títulos dos blocos">
        <FontSelect meta={meta} value={element.title_font} onChange={(v) => set({ title_font: v })} />
        <div className="grid grid-cols-2 gap-2">
          {num("Tamanho", "title_size", { min: 2, step: 0.5, suffix: "pt" })}
          {num("Entrelinha", "title_line_height", { min: 0.5, step: 0.05 })}
        </div>
        <ColorField label="Cor" value={element.title_color} onChange={(v) => v && set({ title_color: v })} />
        <SwitchRow label="MAIÚSCULAS" checked={element.title_uppercase} onChange={(v) => set({ title_uppercase: v })} />
      </Section>
      <Section title="Itens">
        <FontSelect meta={meta} value={element.item_font} onChange={(v) => set({ item_font: v })} />
        <div className="grid grid-cols-2 gap-2">
          {num("Tamanho", "item_size", { min: 2, step: 0.5, suffix: "pt" })}
          {num("Entrelinha", "item_line_height", { min: 0.5, step: 0.05 })}
        </div>
        <ColorField label="Cor" value={element.item_color} onChange={(v) => v && set({ item_color: v })} />
      </Section>
      <Section title="Espaçamento e alinhamento">
        <div className="grid grid-cols-2 gap-2">
          {num("Depois do título", "after_title", { step: 0.5, suffix: "pt" })}
          {num("Entre blocos", "between", { step: 0.5, suffix: "pt" })}
        </div>
        <AlignButtons value={element.align} onChange={(v) => set({ align: v })} />
      </Section>
      <Section title="Nomes dos blocos">
        <p className="text-[11px] text-muted-foreground">Vazio = nome padrão. Para tirar o título de um bloco, escreva só um espaço.</p>
        {Object.entries(meta.item_labels).map(([key, label]) => (
          <FieldRow key={key} label={label}>
            <Input className="h-8" value={element.labels[key] ?? ""} placeholder={label} onFocus={edit.begin}
                   onChange={(e) => {
                     const labels = { ...element.labels };
                     if (e.target.value === "") delete labels[key];
                     else labels[key] = e.target.value;
                     setLive({ labels });
                   }} />
          </FieldRow>
        ))}
      </Section>
    </>
  );
}

function ShapeProps({ element, set, num }: { element: ShapeElement; set: Setter; num: NumFn }) {
  return (
    <Section title="Forma">
      <div className="grid grid-cols-2 gap-1">
        <Button size="sm" variant={element.shape === "rect" ? "secondary" : "outline"} onClick={() => set({ shape: "rect" })}>Retângulo</Button>
        <Button size="sm" variant={element.shape === "ellipse" ? "secondary" : "outline"} onClick={() => set({ shape: "ellipse" })}>Elipse</Button>
      </div>
      <ColorField label="Preenchimento" value={element.fill} allowNone onChange={(v) => set({ fill: v })} />
      <ColorField label="Borda" value={element.stroke} allowNone onChange={(v) => set({ stroke: v })} />
      <div className="grid grid-cols-2 gap-2">
        {num("Espessura da borda", "stroke_width", { min: 0, step: 0.5, suffix: "pt" })}
        {element.shape === "rect" && num("Cantos", "radius", { min: 0, suffix: "pt" })}
      </div>
    </Section>
  );
}

function PageProperties({ meta, pageIndex, page, assets, commit, live, checkpoint, onUpload }: Props & { page: TemplatePage }) {
  const edit = useLiveEdit(checkpoint);
  const fileRef = useRef<HTMLInputElement>(null);
  const set = (patch: Partial<TemplatePage>) => commit((t) => updatePage(t, pageIndex, (p) => ({ ...p, ...patch })));
  const background = page.background ? assets[page.background] : null;
  return (
    <div className="text-sm">
      <div className="border-b border-border/60 px-3 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        Página {pageIndex + 1}
      </div>
      <Section title="Nome da página">
        <Input className="h-8" value={page.name} placeholder={`Página ${pageIndex + 1}`} onFocus={edit.begin}
               onChange={(e) => {
                 edit.touch();
                 live((t) => updatePage(t, pageIndex, (p) => ({ ...p, name: e.target.value })));
               }} />
      </Section>
      <Section title="Imagem de fundo">
        <p className="text-[11px] text-muted-foreground">
          Ocupa a página inteira (810 × 1440 pt, proporção 9:16). Exporte a página do Canva em PNG ou JPG e envie aqui.
        </p>
        {background && <img src={apiUrl(background)} alt="" className="mx-auto max-h-56 rounded-md border border-border object-contain" />}
        <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
               onChange={(e) => {
                 const file = e.target.files?.[0];
                 if (file) onUpload(file, "background");
                 e.target.value = "";
               }} />
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" size="sm" className="gap-2" onClick={() => fileRef.current?.click()}>
            <ImageUp className="h-4 w-4" /> {page.background ? "Trocar" : "Enviar"}
          </Button>
          <Button variant="outline" size="sm" disabled={!page.background} onClick={() => set({ background: null })}>Remover</Button>
        </div>
        <ColorField label="Cor de fundo" value={page.background_color} allowNone onChange={(v) => set({ background_color: v })} />
      </Section>
      <Section title="Mostrar em">
        <VariantChecks meta={meta} value={page.show_in} onChange={(v) => set({ show_in: v })} />
        <SwitchRow label="Tirar a página do PDF" hint="Fica guardada no modelo, mas não sai na proposta"
                   checked={page.hidden} onChange={(v) => set({ hidden: v })} />
      </Section>
    </div>
  );
}
