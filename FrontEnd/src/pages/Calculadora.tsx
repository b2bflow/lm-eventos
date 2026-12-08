import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Building2, CalendarHeart, DoorOpen, Heart, Loader2, Mic2, Minus, Package, Plus, Save, Send, SlidersHorizontal, UserRound, X } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { PriceSettings } from "@/components/features/settings/PriceSettings";
import { PageShell } from "@/components/shared/PageShell";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import api from "@/services/api";
import { cn } from "@/lib/utils";
import { formatBRL, phoneDisplay } from "@/lib/format";
import { PRODUCT_LABELS } from "@/constants/mappings";
import { isAdminUser, useCurrentUser, useLead } from "@/hooks/useFunnel";
import { useCatalog, useProposal, type CatalogItem, type InventoryRow, type QuoteResult } from "@/hooks/useSales";
import { QuoteSummary } from "@/components/domain/sales/QuoteSummary";
import { EventFormFields } from "@/components/domain/sales/EventFormFields";
import { SingleProductFields } from "@/components/domain/sales/SingleProductFields";
import { TimeVenueFields } from "@/components/domain/sales/TimeVenueFields";
import { PdfLinesSection, type PdfLine } from "@/components/domain/sales/PdfLinesSection";
import { ContactPicker } from "@/components/domain/contacts/ContactPicker";
import { InventoryItemDialog } from "@/components/domain/inventory/InventoryItemDialog";
import {
  answeredYes, emptyEvent, emptySingleProduct, emptyTimeVenue, eventInputs, fillTimeVenue, parseTimeRange, singleProductInputs,
  soundTierFor, timeVenueFromInputs, timeVenueInputs, toIsoDay, withServiceDefaults,
  type EventForm, type SingleProductForm, type TimeVenue,
} from "@/lib/quoteForms";

type Mode = "porta" | "corporativo" | "show" | "casamento" | "social" | "produto_unico";
/** Modo da proposta no backend: casamento é uma proposta social (mesmos preços, regras e formulário) marcada
 * com `inputs.wedding`, que deixa o PDF com o texto de casamento. */
type ApiMode = Exclude<Mode, "casamento">;
const apiMode = (m: Mode): ApiMode => (m === "casamento" ? "social" : m);
/** Formulário de evento usado pelo modo: show usa o do corporativo (mesmo cálculo; o PDF é o de estrutura) e
 * casamento o do social. */
const eventVariant = (m: Mode): "corporativo" | "social" => (m === "corporativo" || m === "show" ? "corporativo" : "social");
const isWeddingText = (value: unknown) => typeof value === "string" && /casamento/i.test(value);

const PORTA_LINES = ["Q30", "Q15", "Acessórios"];
// Forma de pagamento: as opções vêm do catálogo (backend sales/payment.py); enquanto carrega, só o padrão
const DEFAULT_PAYMENT = "a_definir";
const PAYMENT_FALLBACK = [{ key: DEFAULT_PAYMENT, label: "A definir" }];
const MODES: Mode[] = ["porta", "corporativo", "show", "casamento", "social", "produto_unico"];
const API_MODES: ApiMode[] = ["porta", "corporativo", "show", "social", "produto_unico"];

/** Valores editados na proposta, por modo: preço unitário por item, valor final e as linhas do PDF marcadas ou
 * desmarcadas ({"incluso.projeto": true}; o que não está aqui segue a regra). */
type Edits = { prices: Record<string, number>; finalTotal: number | null; pdfLines: Record<string, boolean> };
const noEdits = (): Record<ApiMode, Edits> =>
  Object.fromEntries(API_MODES.map((m) => [m, { prices: {}, finalTotal: null, pdfLines: {} }])) as Record<ApiMode, Edits>;

function useDebounced<T>(value: T, delay: number) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(t);
  }, [value, delay]);
  return debounced;
}

const MODE_INFO: Record<Mode, { label: string; hint: string; icon: typeof DoorOpen }> = {
  porta: { label: "Locação de porta", hint: "Peças retiradas e devolvidas", icon: DoorOpen },
  corporativo: { label: "Corporativo", hint: "Evento de empresa", icon: Building2 },
  show: { label: "Show", hint: "Show ou apresentação: campos do corporativo, PDF de estrutura", icon: Mic2 },
  casamento: { label: "Casamento", hint: "Proposta com o modelo e o texto de casamento", icon: Heart },
  social: { label: "Social", hint: "Aniversário, 15 anos, formatura...", icon: CalendarHeart },
  produto_unico: { label: "Produto único", hint: "Um item avulso", icon: Package },
};

function QtyStepper({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <div className="flex items-center rounded-lg border border-border/60 bg-background shrink-0">
      <button type="button" className="w-8 h-9 grid place-items-center text-muted-foreground hover:text-foreground disabled:opacity-30"
        disabled={value <= 0} onClick={() => onChange(Math.max(0, value - 1))} aria-label="Diminuir"><Minus className="w-3.5 h-3.5" /></button>
      <input type="number" min={0} value={value || ""} placeholder="0" aria-label="Quantidade"
        onChange={(e) => onChange(Math.max(0, Number(e.target.value) || 0))}
        className="w-12 h-9 bg-transparent text-center text-sm tabular-nums outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none" />
      <button type="button" className="w-8 h-9 grid place-items-center text-muted-foreground hover:text-foreground"
        onClick={() => onChange(value + 1)} aria-label="Aumentar"><Plus className="w-3.5 h-3.5" /></button>
    </div>
  );
}

export default function Calculadora() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const leadId = params.get("lead");
  const proposalId = params.get("proposal");

  const { data: catalog } = useCatalog();
  const { data: lead } = useLead(leadId);
  const { data: baseProposal } = useProposal(proposalId);
  const { data: me } = useCurrentUser();
  const isAdmin = isAdminUser(me);
  const canEditStock = isAdmin || me?.role === "porta"; // mesma regra do Estoque (backend: _can_edit)

  // C7: atalho "definir preço" abre a mesma ficha de preço do Estoque (só admin).
  const [priceItemId, setPriceItemId] = useState<string | null>(null);
  const openPriceEditor = async (item: CatalogItem) => {
    try {
      const rows = (await api.get<InventoryRow[]>("/inventory/items/", { params: { line: item.line } })).data;
      const row = rows.find((r) => r.code === item.code);
      if (row) setPriceItemId(row.id);
      else toast.error("Item não está no Estoque. Cadastre-o no Estoque para definir o preço.");
    } catch {
      toast.error("Não foi possível abrir o item.");
    }
  };

  // "Alterar valores": custos operacionais (mesmos da aba Valores de Configurações), só admin.
  const [costsOpen, setCostsOpen] = useState(false);

  const [mode, setMode] = useState<Mode>("porta");
  const [pickup, setPickup] = useState("");
  const [returnDate, setReturnDate] = useState("");
  // Horário e local do evento na locação de porta (vão para o PDF, como nos outros modos)
  const [portaPlace, setPortaPlace] = useState<TimeVenue>(emptyTimeVenue);
  const [items, setItems] = useState<Record<string, number>>({});
  const [events, setEvents] = useState<Record<"corporativo" | "social", EventForm>>(() => ({
    corporativo: emptyEvent("corporativo"), social: emptyEvent("social"),
  }));
  const [single, setSingle] = useState<SingleProductForm>(emptySingleProduct);
  const [itemFilter, setItemFilter] = useState("Q30");
  const [edits, setEdits] = useState<Record<ApiMode, Edits>>(noEdits);
  // Valores dos itens no PDF: desligado por padrão (o PDF lista só os itens e o total)
  const [showItemPrices, setShowItemPrices] = useState(false);
  // Forma de pagamento do PDF (todas as propostas): "A definir" por padrão
  const [paymentMethod, setPaymentMethod] = useState(DEFAULT_PAYMENT);
  const patchEdits = (patch: Partial<Edits>) =>
    setEdits((e) => ({ ...e, [apiMode(mode)]: { ...e[apiMode(mode)], ...patch } }));
  const editing = {
    onPrice: (code: string, value: number | null) => {
      const prices = { ...edits[apiMode(mode)].prices };
      if (value === null) delete prices[code];
      else prices[code] = value;
      patchEdits({ prices });
    },
    onFinalTotal: (value: number | null) => patchEdits({ finalTotal: value }),
  };
  const patchEvent = (variant: "corporativo" | "social") => (patch: Partial<EventForm>) =>
    setEvents((e) => ({ ...e, [variant]: { ...e[variant], ...patch } }));

  // Pré-preenche com a qualificação do lead só o que ainda está vazio: escolher o cliente depois de
  // digitar datas, quantidades, horário, local ou som não pode apagar nada.
  useEffect(() => {
    if (!lead || proposalId) return;
    const q = lead.qualification || {};
    const attachmentKinds = new Set((lead.attachments || []).map((a) => a.kind));
    const placed = (form: TimeVenue) => !!form.start_time || !!form.end_time || !!form.venue;
    const touched = (form: EventForm) => !!form.sound_system || placed(form) || form.guests > 0;
    const pristine = !pickup && !returnDate && !Object.values(items).some((v) => v > 0) && !placed(portaPlace)
      && !touched(events.corporativo) && !touched(events.social) && !Object.values(single.items).some((v) => v > 0)
      && !placed(single);
    if (pristine) {
      if (lead.product === "corporativo") setMode("corporativo");
      if (lead.product === "show") setMode("show");
      // Casamento pelo tipo de celebração do lead (digitado ou coletado pela IA)
      const wedding = [lead.celebration_type, q.tipo_evento, q.tipo_celebracao].some(isWeddingText);
      if (lead.product === "social" || (!lead.product && wedding)) setMode(wedding ? "casamento" : "social");
      if (lead.product === "produto_unico") setMode("produto_unico");
      if (lead.product === "estrutura_porta" || lead.product === "estrutura_montagem") setMode("porta");
    }
    setPickup((v) => v || toIsoDay(q.data_retirada) || "");
    setReturnDate((v) => v || toIsoDay(q.data_devolucao) || "");
    const eventDay = toIsoDay(lead.event_date);
    // Horário coletado pela IA (texto livre) vira início e término; o público do lead vira a faixa de som (efeito abaixo)
    const hours = parseTimeRange([q.horario_evento, q.horario].find((v) => typeof v === "string" && !!v.trim()));
    // Local do lead (digitado no card ou coletado pela IA)
    const venue = [lead.venue, q.local].find((v): v is string => typeof v === "string" && !!v.trim())
      ?.trim().slice(0, 100) || "";
    const leadPlace = { ...hours, venue };
    const fromLead = (form: EventForm): EventForm => ({
      ...fillTimeVenue(form, leadPlace), event_date: form.event_date || eventDay,
      guests: form.sound_system ? 0 : form.guests || lead.guest_count || 0,
    });
    setPortaPlace((p) => fillTimeVenue(p, leadPlace));
    setEvents((e) => ({
      corporativo: fromLead(e.corporativo),
      social: touched(e.social) ? fromLead(e.social) : {
        ...fromLead(e.social),
        dj: q.dj === undefined ? e.social.dj : answeredYes(q.dj),
        ceremony_sound: answeredYes(q.cerimonia) || e.social.ceremony_sound,
        has_project: answeredYes(q.projeto) || attachmentKinds.has("projeto"),
        competitor_quote: answeredYes(q.orcamento_concorrente) || attachmentKinds.has("orcamento_concorrente"),
      },
    }));
    setSingle((f) => ({
      ...fillTimeVenue(f, leadPlace),
      event_date: f.event_date || toIsoDay(q.data_uso) || eventDay,
      delivery: f.delivery === "retirada" && typeof q.forma_entrega === "string" && /entreg/i.test(q.forma_entrega) ? "entrega" : f.delivery,
      assembly: answeredYes(q.precisa_montagem) || f.assembly,
    }));
    // Só ao trocar de lead; o estado atual é lido para não sobrescrever o que já foi digitado.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lead, proposalId]);

  // O campo de pessoas saiu da calculadora: o público do lead ou de proposta antiga vira a faixa de som
  // (a mesma que o backend usaria), sem sobrescrever uma faixa já escolhida.
  useEffect(() => {
    const tiers = catalog?.sound_tiers;
    if (!tiers || !(events.corporativo.guests > 0 || events.social.guests > 0)) return;
    const resolve = (form: EventForm): EventForm => form.guests > 0
      ? { ...form, guests: 0, sound_system: form.sound_system || soundTierFor(form.guests, tiers) }
      : form;
    setEvents((e) => ({ corporativo: resolve(e.corporativo), social: resolve(e.social) }));
  }, [catalog, events.corporativo.guests, events.social.guests]);

  // Abrindo uma proposta existente: carrega as entradas (salvar gera nova versão)
  useEffect(() => {
    if (!baseProposal) return;
    const inputs = baseProposal.inputs as Record<string, unknown>;
    setShowItemPrices(inputs.show_item_prices === true);
    // Proposta salva antes da opção conta como "A definir"
    setPaymentMethod(typeof inputs.payment_method === "string" && inputs.payment_method ? inputs.payment_method : DEFAULT_PAYMENT);
    setEdits((e) => ({
      ...e,
      [baseProposal.mode]: {
        prices: (inputs.price_overrides as Record<string, number>) || {},
        finalTotal: typeof inputs.final_total === "number" ? inputs.final_total : null,
        pdfLines: (inputs.pdf_lines as Record<string, boolean>) || {},
      },
    }));
    if (baseProposal.mode === "porta") {
      setMode("porta");
      setPickup(String(inputs.pickup_date || ""));
      setReturnDate(String(inputs.return_date || ""));
      setPortaPlace(timeVenueFromInputs(inputs));
      const list = (inputs.items as { code: string; qty: number }[]) || [];
      setItems(Object.fromEntries(list.map((i) => [i.code, i.qty])));
    } else if (baseProposal.mode === "corporativo" || baseProposal.mode === "show" || baseProposal.mode === "social") {
      const variant = baseProposal.mode === "social" ? "social" : "corporativo";
      // Proposta salva antes da aba Casamento (sem `wedding`): segue o tipo de celebração do lead, como o PDF
      const wedding = variant === "social"
        && (typeof inputs.wedding === "boolean" ? inputs.wedding : isWeddingText(lead?.celebration_type));
      setMode(wedding ? "casamento" : baseProposal.mode as Mode);
      setEvents((e) => ({ ...e, [variant]: { ...emptyEvent(variant), ...withServiceDefaults(inputs as Partial<EventForm>) } }));
    } else if (baseProposal.mode === "produto_unico") {
      setMode("produto_unico");
      const list = (inputs.items as { code: string; qty: number }[]) || [];
      setSingle({
        ...emptySingleProduct(), ...(inputs as Partial<SingleProductForm>), ...timeVenueFromInputs(inputs),
        end_date: String(inputs.end_date || ""), items: Object.fromEntries(list.map((i) => [i.code, i.qty])),
      });
    }
  }, [baseProposal, lead?.celebration_type]);

  const inputs = useMemo(() => {
    const { prices, finalTotal, pdfLines } = edits[apiMode(mode)];
    const edited = {
      ...(Object.keys(prices).length ? { price_overrides: prices } : {}),
      ...(finalTotal !== null ? { final_total: finalTotal } : {}),
      ...(Object.keys(pdfLines).length ? { pdf_lines: pdfLines } : {}),
      show_item_prices: showItemPrices,
      payment_method: paymentMethod,
    };
    if (mode === "porta") {
      return {
        pickup_date: pickup, return_date: returnDate,
        items: Object.entries(items).filter(([, q]) => q > 0).map(([code, qty]) => ({ code, qty })),
        ...timeVenueInputs(portaPlace),
        ...edited,
      };
    }
    if (mode === "produto_unico") return { ...singleProductInputs(single, isAdmin), ...edited };
    const variant = eventVariant(mode);
    // Social diz sempre se é casamento: a aba escolhida decide o texto do PDF, não o tipo de celebração do lead
    const wedding = variant === "social" ? { wedding: mode === "casamento" } : {};
    return { ...eventInputs(variant, events[variant], isAdmin), ...wedding, ...edited };
  }, [mode, pickup, returnDate, portaPlace, items, events, single, isAdmin, edits, showItemPrices, paymentMethod]);

  // Modo e entradas esperam juntos: trocar de modo não manda as entradas do modo anterior (400 piscando)
  const debounced = useDebounced({ mode, inputs }, 500);
  // A data é opcional em todos os tipos (sem ela o PDF diz "a definir"): porta e produto único esperam só os itens
  const ready = mode === "porta" || mode === "produto_unico"
    ? (inputs as { items: unknown[] }).items.length > 0
    : true;

  const preview = useQuery({
    queryKey: ["quote-preview", debounced.mode, debounced.inputs, leadId, proposalId],
    queryFn: async () =>
      (await api.post<QuoteResult>("/sales/proposals/calculate/", {
        mode: apiMode(debounced.mode), inputs: debounced.inputs, customer_id: leadId || undefined, replaces: proposalId || undefined,
      })).data,
    enabled: ready && debounced.mode === mode && debounced.inputs === inputs,
    retry: false,
  });
  // Linhas do PDF da última prévia do modo: continuam na tela enquanto a próxima prévia calcula (marcar uma linha
  // também recalcula)
  const [pdfLineOptions, setPdfLineOptions] = useState<{ mode: Mode; lines: PdfLine[] } | null>(null);
  useEffect(() => {
    const lines = (preview.data as { pdf_lines?: PdfLine[] } | undefined)?.pdf_lines;
    if (lines) setPdfLineOptions({ mode: debounced.mode, lines });
    // A prévia é do modo em `debounced` (a consulta só roda com ele igual ao modo da tela)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preview.data]);
  const previewError = (preview.error as { response?: { data?: { detail?: string } } } | null)?.response?.data?.detail;

  const errorDetail = (error: unknown) => (error as { response?: { data?: { detail?: string } } }).response?.data?.detail;
  const afterSave = () => {
    queryClient.invalidateQueries({ queryKey: ["proposals", leadId] });
    queryClient.invalidateQueries({ queryKey: ["funnel"] });
    queryClient.invalidateQueries({ queryKey: ["lead", leadId] });  // popup: produto, data e local vindos da proposta
    navigate(`/funil?lead=${leadId}`);
  };
  const createProposal = async () =>
    (await api.post<{ id: string; status: string; version: number }>("/sales/proposals/", {
      customer_id: leadId, mode: apiMode(mode), inputs, replaces: proposalId || undefined,
    })).data;

  const save = useMutation({
    mutationFn: createProposal,
    onSuccess: (proposal) => {
      toast.success(proposal.status === "aguardando_aprovacao"
        ? `Proposta v${proposal.version} salva e enviada para aprovação da Erica.`
        : `Proposta v${proposal.version} salva.`);
      afterSave();
    },
    onError: (error) => toast.error(errorDetail(error) || "Não foi possível salvar."),
  });

  // Salva e já manda o PDF no WhatsApp do cliente: a proposta entra no card como enviada.
  const saveAndSend = useMutation({
    mutationFn: async () => {
      const proposal = await createProposal();
      try {
        await api.post(`/sales/proposals/${proposal.id}/send-whatsapp/`, {});
        return { proposal, sendError: null as string | null };
      } catch (error) {
        return { proposal, sendError: errorDetail(error) || "Não foi possível enviar no WhatsApp." };
      }
    },
    onSuccess: ({ proposal, sendError }) => {
      if (sendError) toast.error(`Proposta v${proposal.version} salva, mas não foi enviada: ${sendError}`);
      else toast.success(`Proposta v${proposal.version} enviada no WhatsApp do cliente.`);
      afterSave();
    },
    onError: (error) => toast.error(errorDetail(error) || "Não foi possível salvar."),
  });
  const busy = save.isPending || saveAndSend.isPending;

  const allPortaItems = (catalog?.items || []).filter((i) => PORTA_LINES.includes(i.line));
  const portaItems = allPortaItems.filter((i) => i.line === itemFilter);
  const selectedPorta = allPortaItems.filter((i) => (items[i.code] || 0) > 0);
  const lineCount = (line: string) => allPortaItems.filter((i) => i.line === line && (items[i.code] || 0) > 0).length;

  return (
    <PageShell
      title="Calculadora de proposta"
      maxWidthClassName="max-w-7xl"
      actions={isAdmin && (
        <Button variant="outline" className="gap-2" onClick={() => setCostsOpen(true)}>
          <SlidersHorizontal className="w-4 h-4" /> Alterar valores
        </Button>
      )}
    >
      {/* Para quem e qual tipo de proposta */}
      {/* Cinco tipos de proposta: lado a lado com o cliente só em tela larga; as abas quebram linha se não couberem */}
      <div className="glass rounded-2xl border border-border/50 p-3 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          {lead ? (
            <div className="flex items-center gap-3 min-w-0 rounded-xl border border-border/60 bg-card px-3 py-2">
              <span className="w-8 h-8 rounded-full bg-primary/10 text-primary grid place-items-center shrink-0"><UserRound className="w-4 h-4" /></span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-foreground truncate">{lead.name || phoneDisplay(lead.phone)}</span>
                <span className="block text-xs text-muted-foreground truncate">
                  {phoneDisplay(lead.phone)}{lead.product ? ` · ${PRODUCT_LABELS[lead.product]}` : ""}
                </span>
              </span>
              <Button variant="ghost" size="icon" className="h-7 w-7 shrink-0" title="Trocar cliente" onClick={() => setParams({})}><X className="w-4 h-4" /></Button>
            </div>
          ) : (
            <ContactPicker onPick={(contact) => setParams({ lead: contact.id })} />
          )}
          {baseProposal ? (
            <StatusBadge tone="info" className="whitespace-normal">Editando a proposta v{baseProposal.version}: salvar gera uma nova versão</StatusBadge>
          ) : !leadId ? (
            <span className="text-xs text-muted-foreground">Sem cliente, a calculadora só simula.</span>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-1 rounded-xl bg-muted p-1 xl:shrink-0">
          {MODES.map((m) => {
            const info = MODE_INFO[m];
            const Icon = info.icon;
            return (
              <button key={m} type="button" onClick={() => setMode(m)} title={info.hint}
                className={cn("flex-1 flex items-center justify-center gap-1 rounded-lg px-2.5 py-1.5 text-sm font-medium transition-colors whitespace-nowrap",
                  mode === m ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
                <Icon className="hidden xl:block w-4 h-4 shrink-0" /> {info.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_380px] gap-4 items-start">
        <div className="glass rounded-2xl border border-border/50 p-4 sm:p-5 space-y-4">
          <div>
            <h2 className="text-base font-semibold text-foreground">{MODE_INFO[mode].label}</h2>
            <p className="text-xs text-muted-foreground">Sem desconto pela SDR: qualquer exceção vai para a Erica.</p>
          </div>
          {mode === "porta" ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label className="text-xs">Retirada (opcional)</Label>
                  <Input type="date" value={pickup} onChange={(e) => setPickup(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Devolução (opcional)</Label>
                  <Input type="date" value={returnDate} min={pickup || undefined} onChange={(e) => setReturnDate(e.target.value)} />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">Período base: 1 final de semana (até 7 dias). Acima disso, multiplica por semana e vai para aprovação.</p>
              <TimeVenueFields idPrefix="porta" value={portaPlace} onChange={(patch) => setPortaPlace((p) => ({ ...p, ...patch }))} />

              <section className="border-t border-border/50 pt-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Peças</h3>
                  {selectedPorta.length > 0 && (
                    <button type="button" className="text-xs text-muted-foreground hover:text-foreground" onClick={() => setItems({})}>
                      Limpar seleção ({selectedPorta.length})
                    </button>
                  )}
                </div>
                <div className="flex items-center gap-1 border-b border-border/50">
                  {PORTA_LINES.map((line) => {
                    const count = lineCount(line);
                    return (
                      <button key={line} type="button" onClick={() => setItemFilter(line)}
                        className={cn("px-3 py-2 text-sm -mb-px border-b-2 transition-colors",
                          itemFilter === line ? "border-primary text-foreground font-medium" : "border-transparent text-muted-foreground hover:text-foreground")}>
                        {line}
                        {count > 0 && <span className="ml-1.5 rounded-full bg-primary/10 text-primary px-1.5 text-[11px] tabular-nums">{count}</span>}
                      </button>
                    );
                  })}
                </div>
                <ul className="rounded-xl border border-border/50 divide-y divide-border/50 overflow-hidden">
                  {portaItems.map((item) => {
                    const qty = items[item.code] || 0;
                    return (
                      <li key={item.code} className={cn("flex items-center justify-between gap-3 px-3 py-2 bg-card", qty > 0 && "bg-primary/5")}>
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-foreground">{item.name}</p>
                          <p className="text-xs text-muted-foreground">
                            {item.sale_price === null ? (
                              <>
                                <span className="text-amber-600 dark:text-amber-400">sem preço (vai para aprovação)</span>
                                {isAdmin && (
                                  <button type="button" className="ml-1.5 font-medium text-primary hover:underline"
                                    onClick={() => openPriceEditor(item)}>definir preço</button>
                                )}
                              </>
                            ) : `${formatBRL(item.sale_price)} / peça`}
                            {item.note ? ` · ${item.note}` : ""}
                          </p>
                        </div>
                        <QtyStepper value={qty} onChange={(v) => setItems({ ...items, [item.code]: v })} />
                      </li>
                    );
                  })}
                </ul>
              </section>
            </>
          ) : mode === "produto_unico" ? (
            <SingleProductFields form={single} onChange={(patch) => setSingle((f) => ({ ...f, ...patch }))}
              catalog={catalog} isAdmin={isAdmin} />
          ) : (
            <EventFormFields key={mode} variant={eventVariant(mode)} form={events[eventVariant(mode)]}
              onChange={patchEvent(eventVariant(mode))}
              catalog={catalog} isAdmin={isAdmin} canEditStock={canEditStock} />
          )}
          {ready && pdfLineOptions?.mode === mode && (
            <PdfLinesSection lines={pdfLineOptions.lines} choices={edits[apiMode(mode)].pdfLines}
              onChange={(pdfLines) => patchEdits({ pdfLines })} />
          )}
        </div>

        <div className="space-y-3 lg:sticky lg:top-0">
          {mode === "porta" && selectedPorta.length > 0 && (
            <div className="glass rounded-2xl border border-border/50 p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">Selecionado</h3>
              <ul className="space-y-1 text-sm">
                {selectedPorta.map((i) => (
                  <li key={i.code} className="flex justify-between gap-2">
                    <span className="truncate text-foreground">{i.name}</span>
                    <span className="tabular-nums text-muted-foreground shrink-0">{items[i.code]}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <QuoteSummary result={ready ? preview.data : undefined} loading={preview.isFetching} error={ready ? previewError : null}
            editing={editing} />
          <div className="glass rounded-2xl border border-border/50 px-4 py-3 space-y-1.5">
            <Label htmlFor="payment-method" className="text-sm">Forma de pagamento</Label>
            <Select value={paymentMethod} onValueChange={setPaymentMethod}>
              <SelectTrigger id="payment-method" className="h-auto min-h-10 text-left [&>span]:line-clamp-none"><SelectValue /></SelectTrigger>
              <SelectContent>
                {(catalog?.payment_methods ?? PAYMENT_FALLBACK).map((option) => (
                  <SelectItem key={option.key} value={option.key}>{option.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="glass rounded-2xl border border-border/50 px-4 py-3 flex items-center justify-between gap-3">
            <Label htmlFor="show-item-prices" className="text-sm cursor-pointer">
              Mostrar valores dos itens na proposta
              <span className="block text-xs font-normal text-muted-foreground">Desligado, o PDF lista os itens e só o total.</span>
            </Label>
            <Switch id="show-item-prices" checked={showItemPrices} onCheckedChange={setShowItemPrices} />
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Button className="flex-1" size="lg" variant={preview.data?.locked ? "default" : "outline"}
              disabled={!leadId || !ready || !preview.data || busy} onClick={() => save.mutate()}>
              {save.isPending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Save className="w-4 h-4 mr-2" />}
              {preview.data?.requires_meeting ? "Salvar e chamar a Erica" : preview.data?.locked ? "Salvar e pedir aprovação" : "Salvar proposta"}
            </Button>
            {!preview.data?.locked && (
              <Button className="flex-1" size="lg" disabled={!leadId || !ready || !preview.data || busy}
                onClick={() => saveAndSend.mutate()}>
                {saveAndSend.isPending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Send className="w-4 h-4 mr-2" />}
                Enviar ao cliente
              </Button>
            )}
          </div>
          {!leadId && <p className="text-xs text-muted-foreground text-center">Escolha o cliente acima para salvar.</p>}
        </div>
      </div>
      {isAdmin && (
        <InventoryItemDialog itemId={priceItemId} onClose={() => setPriceItemId(null)} canEdit canEditPrice myId={me?.id} />
      )}
      {isAdmin && (
        <Dialog open={costsOpen} onOpenChange={setCostsOpen}>
          <DialogContent className="sm:max-w-2xl max-h-[90vh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle>Custos operacionais</DialogTitle>
              <DialogDescription>
                Carga, montagem, frete, equipe e técnicos. Valem para todas as propostas novas; campo vazio volta ao padrão.
              </DialogDescription>
            </DialogHeader>
            <PriceSettings only={["operational_costs"]} onSaved={() => setCostsOpen(false)} />
          </DialogContent>
        </Dialog>
      )}
    </PageShell>
  );
}
