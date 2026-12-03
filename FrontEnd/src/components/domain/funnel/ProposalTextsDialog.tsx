import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Eye, Loader2, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import api from "@/services/api";
import { formatBRL } from "@/lib/format";
import { proposalModeLabel } from "@/constants/mappings";
import type { Proposal } from "@/hooks/useFunnel";

/** Bloco da página do orçamento: título (sai em maiúsculas) e linhas; `inline` junta as linhas com " · ". */
interface TextSection { title: string; items: string[]; inline: boolean }

/** Tudo o que a plataforma escreve no PDF (backend: sales/services/proposal_texts.py). */
interface ProposalTexts {
  cover_name: string;
  cover_date: string;
  mission?: string[];
  header: string[];
  sections: TextSection[];
  payment: string[];
  total_label: string;
  total: string;
  invoice_note: string;
  validity: string;
  cancellation: string;
  issued_day?: string;
}
type TextKey = keyof ProposalTexts;

interface TextsState {
  version: number;
  mode: string;
  total_value: number;
  texts: ProposalTexts;
  defaults: ProposalTexts;
  edited: TextKey[];
  can_edit_total: boolean;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const errorDetail = (e: unknown) => (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;

/** Só o que ficou diferente do padrão vai para o backend: o resto continua seguindo a regra do PDF. */
function changedTexts(form: ProposalTexts, defaults: ProposalTexts): Partial<ProposalTexts> {
  return Object.fromEntries(
    (Object.keys(defaults) as TextKey[]).filter((k) => !same(form[k], defaults[k])).map((k) => [k, form[k]]),
  );
}

function Group({ title, hint, changed, onRestore, children }: {
  title: string; hint?: string; changed: boolean; onRestore: () => void; children: React.ReactNode;
}) {
  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">{title}</h3>
          {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        </div>
        {changed && (
          <Button type="button" size="sm" variant="ghost" className="h-7 shrink-0 text-xs text-muted-foreground" onClick={onRestore}>
            <RotateCcw className="w-3.5 h-3.5 mr-1" /> Restaurar padrão
          </Button>
        )}
      </div>
      {children}
    </section>
  );
}

function LinesField({ lines, onChange, max, maxLength, multiline, label }: {
  lines: string[]; onChange: (lines: string[]) => void; max: number; maxLength: number; multiline?: boolean; label: string;
}) {
  const set = (i: number, value: string) => onChange(lines.map((l, j) => (j === i ? value : l)));
  return (
    <div className="space-y-1.5">
      {lines.map((line, i) => (
        <div key={i} className="flex items-start gap-1.5">
          {multiline ? (
            <Textarea value={line} maxLength={maxLength} rows={2} aria-label={`${label} ${i + 1}`}
              onChange={(e) => set(i, e.target.value)} className="min-h-0" />
          ) : (
            <Input value={line} maxLength={maxLength} aria-label={`${label} ${i + 1}`} onChange={(e) => set(i, e.target.value)} />
          )}
          <Button type="button" size="icon" variant="ghost" className="h-9 w-9 shrink-0 text-muted-foreground hover:text-rose-600"
            title="Tirar a linha" onClick={() => onChange(lines.filter((_, j) => j !== i))}>
            <X className="w-4 h-4" />
          </Button>
        </div>
      ))}
      {lines.length < max && (
        <Button type="button" size="sm" variant="ghost" className="h-7 text-xs" onClick={() => onChange([...lines, ""])}>
          <Plus className="w-3.5 h-3.5 mr-1" /> Adicionar linha
        </Button>
      )}
    </div>
  );
}

function SectionsField({ sections, onChange }: { sections: TextSection[]; onChange: (sections: TextSection[]) => void }) {
  const patch = (i: number, value: Partial<TextSection>) => onChange(sections.map((s, j) => (j === i ? { ...s, ...value } : s)));
  const move = (i: number, to: number) => {
    const next = [...sections];
    [next[i], next[to]] = [next[to], next[i]];
    onChange(next);
  };
  return (
    <div className="space-y-2">
      {sections.map((section, i) => (
        <div key={i} className="rounded-xl border border-border/60 bg-card p-3 space-y-2">
          <div className="flex items-center gap-1.5">
            <Input value={section.title} maxLength={60} aria-label={`Título do bloco ${i + 1}`} placeholder="Título do bloco"
              className="font-semibold uppercase tracking-wide" onChange={(e) => patch(i, { title: e.target.value })} />
            <Button type="button" size="icon" variant="ghost" className="h-9 w-9 shrink-0" title="Subir o bloco"
              disabled={i === 0} onClick={() => move(i, i - 1)}><ArrowUp className="w-4 h-4" /></Button>
            <Button type="button" size="icon" variant="ghost" className="h-9 w-9 shrink-0" title="Descer o bloco"
              disabled={i === sections.length - 1} onClick={() => move(i, i + 1)}><ArrowDown className="w-4 h-4" /></Button>
            <Button type="button" size="icon" variant="ghost" className="h-9 w-9 shrink-0 text-muted-foreground hover:text-rose-600"
              title="Tirar o bloco do PDF" onClick={() => onChange(sections.filter((_, j) => j !== i))}>
              <Trash2 className="w-4 h-4" />
            </Button>
          </div>
          {section.inline && <p className="text-xs text-muted-foreground">No PDF as linhas saem juntas, separadas por " · ".</p>}
          <LinesField label={`Linha do bloco ${section.title || i + 1}`} lines={section.items} max={80} maxLength={300}
            onChange={(items) => patch(i, { items })} />
        </div>
      ))}
      {sections.length < 20 && (
        <Button type="button" size="sm" variant="outline" onClick={() => onChange([...sections, { title: "", items: [""], inline: false }])}>
          <Plus className="w-4 h-4 mr-1" /> Adicionar bloco
        </Button>
      )}
    </div>
  );
}

/** "Abrir e editar" da aba Propostas: os textos do PDF da proposta, editados nela mesma (sem nova versão). */
export function ProposalTextsDialog({ proposal, leadId, onClose }: { proposal: Proposal | null; leadId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const id = proposal?.id ?? null;
  const { data, isLoading, isError } = useQuery({
    queryKey: ["proposal-texts", id],
    queryFn: async () => (await api.get<TextsState>(`/sales/proposals/${id}/texts/`)).data,
    enabled: !!id,
    staleTime: 0,
    gcTime: 0,
  });
  const [form, setForm] = useState<ProposalTexts | null>(null);
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  useEffect(() => { setForm(data ? data.texts : null); }, [data]);

  const defaults = data?.defaults;
  const set = <K extends TextKey>(key: K, value: ProposalTexts[K]) => setForm((f) => (f ? { ...f, [key]: value } : f));
  const changed = (key: TextKey) => !!form && !!defaults && !same(form[key], defaults[key]);
  const restore = (...keys: TextKey[]) => defaults && setForm((f) => f && keys.reduce((acc, k) => ({ ...acc, [k]: defaults[k] }), f));
  const dirty = !!form && !!data && !same(form, data.texts);
  const anyEdited = !!form && !!defaults && Object.keys(changedTexts(form, defaults)).length > 0;

  const save = async () => {
    if (!form || !defaults || !id) return;
    setSaving(true);
    try {
      await api.put(`/sales/proposals/${id}/texts/`, { texts: changedTexts(form, defaults) });
      toast.success(`Textos da proposta v${data?.version} salvos.`);
      queryClient.invalidateQueries({ queryKey: ["proposals", leadId] });
      queryClient.invalidateQueries({ queryKey: ["lead-timeline", leadId] });
      queryClient.removeQueries({ queryKey: ["proposal-texts", id] });
      onClose();
    } catch (e) {
      toast.error(errorDetail(e) || "Não foi possível salvar os textos.");
    } finally {
      setSaving(false);
    }
  };

  // PDF com o que está no formulário, sem salvar (aba nova aberta antes do pedido: bloqueador de pop-up)
  const preview = async () => {
    if (!form || !defaults || !id) return;
    setPreviewing(true);
    const win = window.open("", "_blank");
    try {
      const { data: pdf } = await api.post<Blob>(`/sales/proposals/${id}/texts/preview/`,
        { texts: changedTexts(form, defaults) }, { responseType: "blob" });
      const url = URL.createObjectURL(pdf);
      if (win) win.location.href = url;
      else window.location.href = url;
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      win?.close();
      // Erro com responseType blob: o detalhe vem dentro do Blob
      const blob = (e as { response?: { data?: Blob } })?.response?.data;
      const detail = blob instanceof Blob ? await blob.text().then((t) => { try { return JSON.parse(t).detail; } catch { return null; } }) : null;
      toast.error(detail || "Não foi possível gerar a prévia.");
    } finally {
      setPreviewing(false);
    }
  };

  return (
    <Dialog open={!!proposal} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-3xl max-h-[92vh] p-0 sm:p-0 gap-0 flex flex-col overflow-hidden">
        <DialogHeader className="p-5 pb-3 border-b border-border/60 text-left">
          <DialogTitle>
            Proposta v{proposal?.version} · {proposal ? proposalModeLabel(proposal.mode, proposal.inputs?.wedding) : ""}
          </DialogTitle>
          <DialogDescription>
            Os textos que saem no PDF. Alterar aqui muda só esta proposta: não recalcula valores nem gera nova versão.
          </DialogDescription>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {isError ? (
            <p className="text-sm text-rose-600">Não foi possível abrir os textos desta proposta.</p>
          ) : isLoading || !form || !data || !defaults ? (
            <div className="flex justify-center py-10"><Loader2 className="w-5 h-5 animate-spin text-muted-foreground" /></div>
          ) : (
            <>
              <Group title="Capa" changed={changed("cover_name") || changed("cover_date")} onRestore={() => restore("cover_name", "cover_date")}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="texts-cover-name" className="text-xs">Nome</Label>
                    <Input id="texts-cover-name" value={form.cover_name} maxLength={40} className="uppercase"
                      onChange={(e) => set("cover_name", e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="texts-cover-date" className="text-xs">Data</Label>
                    <Input id="texts-cover-date" value={form.cover_date} maxLength={40} onChange={(e) => set("cover_date", e.target.value)} />
                  </div>
                </div>
              </Group>

              {form.mission && (
                <Group title="Missão (página 2)" changed={changed("mission")} onRestore={() => restore("mission")}>
                  <LinesField label="Parágrafo da missão" lines={form.mission} max={8} maxLength={500} multiline
                    onChange={(mission) => set("mission", mission)} />
                </Group>
              )}

              <Group title="Cabeçalho do orçamento" hint="Data, local, horário: uma linha por texto."
                changed={changed("header")} onRestore={() => restore("header")}>
                <LinesField label="Linha do cabeçalho" lines={form.header} max={8} maxLength={150} onChange={(header) => set("header", header)} />
              </Group>

              <Group title="Itens e blocos" hint="Títulos e linhas da página do orçamento. Os títulos saem em maiúsculas."
                changed={changed("sections")} onRestore={() => restore("sections")}>
                <SectionsField sections={form.sections} onChange={(sections) => set("sections", sections)} />
              </Group>

              <Group title="Forma de pagamento" changed={changed("payment")} onRestore={() => restore("payment")}>
                <LinesField label="Forma de pagamento" lines={form.payment} max={2} maxLength={150} onChange={(payment) => set("payment", payment)} />
              </Group>

              <Group title="Total" changed={changed("total_label") || changed("total")} onRestore={() => restore("total_label", "total")}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="texts-total-label" className="text-xs">Rótulo</Label>
                    <Input id="texts-total-label" value={form.total_label} maxLength={30} onChange={(e) => set("total_label", e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="texts-total" className="text-xs">Valor escrito</Label>
                    <Input id="texts-total" value={form.total} maxLength={40} disabled={!data.can_edit_total}
                      onChange={(e) => set("total", e.target.value)} />
                  </div>
                </div>
                <p className={cn("text-xs", changed("total") ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground")}>
                  Valor da proposta no funil: {formatBRL(data.total_value)}. Mudar o texto não muda esse valor
                  {data.can_edit_total ? "" : " (só a Erica altera o valor escrito)"}; para recalcular, use a calculadora.
                </p>
              </Group>

              <Group title="Condições" hint="Texto vazio tira a linha do PDF."
                changed={changed("invoice_note") || changed("validity") || changed("cancellation") || changed("issued_day")}
                onRestore={() => restore("invoice_note", "validity", "cancellation", ...(form.issued_day !== undefined ? ["issued_day" as const] : []))}>
                <div className="space-y-3">
                  <div className="space-y-1">
                    <Label htmlFor="texts-invoice" className="text-xs">Nota fiscal</Label>
                    <Input id="texts-invoice" value={form.invoice_note} maxLength={300} placeholder="Não sai no PDF" onChange={(e) => set("invoice_note", e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="texts-validity" className="text-xs">Validade</Label>
                    <Textarea id="texts-validity" value={form.validity} maxLength={300} rows={2} className="min-h-0" placeholder="Não sai no PDF"
                      onChange={(e) => set("validity", e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="texts-cancellation" className="text-xs">Cancelamento</Label>
                    <Textarea id="texts-cancellation" value={form.cancellation} maxLength={600} rows={2} className="min-h-0" placeholder="Não sai no PDF"
                      onChange={(e) => set("cancellation", e.target.value)} />
                  </div>
                  {form.issued_day !== undefined && (
                    <div className="space-y-1 sm:w-1/2">
                      <Label htmlFor="texts-issued-day" className="text-xs">Data (rodapé: "Data: ...")</Label>
                      <Input id="texts-issued-day" value={form.issued_day} maxLength={40} onChange={(e) => set("issued_day", e.target.value)} />
                    </div>
                  )}
                </div>
              </Group>
            </>
          )}
        </div>

        {/* Uma linha só também no celular: o formulário fica com a maior parte da tela */}
        <DialogFooter className="p-3 sm:p-4 border-t border-border/60 flex-row items-center justify-between gap-2 sm:justify-between sm:space-x-0">
          <Button type="button" variant="ghost" className="text-muted-foreground px-2 sm:px-4" disabled={!anyEdited || saving}
            onClick={() => defaults && setForm(defaults)} title="Volta todos os textos para os da regra (salve para valer)">
            <RotateCcw className="w-4 h-4 sm:mr-1" /><span className="hidden sm:inline">Restaurar tudo</span>
          </Button>
          <div className="flex gap-2">
            <Button type="button" variant="outline" className="px-3 sm:px-4" disabled={!form || previewing} onClick={preview}>
              {previewing ? <Loader2 className="w-4 h-4 mr-1 animate-spin" /> : <Eye className="w-4 h-4 mr-1" />}
              <span className="sm:hidden">Prévia</span><span className="hidden sm:inline">Pré-visualizar PDF</span>
            </Button>
            <Button type="button" variant="ghost" onClick={onClose}>Cancelar</Button>
            <Button type="button" disabled={!dirty || saving} onClick={save}>
              {saving && <Loader2 className="w-4 h-4 mr-1 animate-spin" />} Salvar
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
