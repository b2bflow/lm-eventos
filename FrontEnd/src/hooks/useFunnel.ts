import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import api from "@/services/api";
import type { LeadStage } from "@/constants/mappings";
import { formatDay } from "@/lib/format";

export interface Attachment {
  url: string;
  kind: string;
  name: string;
  received_at?: string | null;
}

/** Proposta atual do lead (última versão), anexada no card do funil. */
export interface CardProposal {
  id: string;
  version: number;
  mode: string;
  status: string;
  status_label: string;
  total: number;
  file_name: string;
  // O que foi preenchido na calculadora (crm pipeline_service._cards -> sales proposal_card)
  /** Primeiro dia: evento, retirada (porta) ou uso (produto único). */
  start?: string | null;
  /** Último dia, só quando passa de um dia: fim do evento ou devolução. */
  end?: string | null;
  event_time?: string | null;
  /** Local do evento digitado na calculadora. */
  venue?: string | null;
  /** Itens da proposta, prontos para mostrar ("Som até 150 pessoas", "Palco forrado 12 m²"). */
  items?: string[];
}

const dayMonth = (iso: string) => formatDay(iso).slice(0, 5);

/** Período "20/03 a 22/03/2027" (ano só no fim quando é o mesmo). */
function dayRange(start: string, end?: string | null): string {
  if (!end) return formatDay(start);
  return start.slice(0, 4) === end.slice(0, 4) ? `${dayMonth(start)} a ${formatDay(end)}` : `${formatDay(start)} a ${formatDay(end)}`;
}

/** Quando é o evento, para o card e a lista do funil: datas e horário da proposta atual (calculadora);
 * sem proposta, a data do evento do lead. */
export function leadWhen(lead: FunnelLead): string | null {
  const p = lead.current_proposal;
  if (p?.start) {
    if (p.mode === "porta") {
      return p.end ? `Retirada ${dayMonth(p.start)} · Devolução ${formatDay(p.end)}` : `Retirada e devolução ${formatDay(p.start)}`;
    }
    if (p.mode === "produto_unico") {
      return p.end ? `Uso ${dayMonth(p.start)} · Devolução ${formatDay(p.end)}` : `Uso ${formatDay(p.start)}`;
    }
    return [dayRange(p.start, p.end), p.event_time].filter(Boolean).join(" · ");
  }
  return lead.event_date ? formatDay(lead.event_date) : null;
}

/** Onde é o evento, para o card do funil: o local da proposta atual (calculadora) ou o do lead. */
export function leadWhere(lead: FunnelLead): string | null {
  return lead.current_proposal?.venue?.trim() || lead.venue?.trim() || null;
}

export interface FunnelLead {
  id: string;
  name: string | null;
  phone: string;
  customer_state_now: LeadStage;
  product?: string | null;
  owner?: string;
  flags: string[];
  ai_qualified_at?: string | null;
  /** Clicou em "Solicitar orçamento" no menu da IA (coluna "Pediu orçamento"). */
  quote_requested_at?: string | null;
  funnel_entered_at?: string | null;
  /** Card na aba "Arquivados" do funil (ganho ou perdido arquivado). */
  funnel_archived_at?: string | null;
  event_date?: string | null;
  event_title?: string | null;
  /** Tipo de celebração (casamento, aniversário...), digitado ou coletado pela IA. */
  celebration_type?: string | null;
  guest_count?: number;
  venue?: string | null;
  quoted_amount?: number;
  contract_value?: number;
  next_step?: string | null;
  next_action_at?: string | null;
  qualification: Record<string, unknown>;
  pending_fields: string[];
  attachments: Attachment[];
  current_proposal?: CardProposal | null;
  human_operator?: boolean;
  needs_erica?: boolean;
  lost_reason?: string | null;
  email?: string | null;
  company?: string | null;
  role?: string | null;
  origin?: string | null;
  qualified_at?: string | null;
  first_contact_at?: string | null;
  last_interaction_at?: string | null;
  updated_at: string;
}

export interface FunnelColumn {
  label: string;
  count: number;
  offset: number;
  has_more: boolean;
  results: FunnelLead[];
}

export type FunnelBoard = Record<LeadStage, FunnelColumn>;

export interface FunnelFilters {
  product?: string;
  owner?: string;
  flag?: string;
  search?: string;
  include_human?: boolean;
  ai_qualified?: boolean;
  /** Aba "Arquivados": só ganhos e perdidos arquivados. */
  archived?: boolean;
}

/** Resultado de um card arquivado (backend: pipeline_service.ARCHIVE_STAGES). */
export type ArchiveResult = "ganho" | "perdido";

export interface TimelineEntry {
  id: string;
  action_type: string;
  description: string;
  operator_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface SdrTask {
  id: string;
  customer_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  type: string;
  label: string;
  title?: string | null;
  due_at: string;
  status: string;
  done_at?: string | null;
}

export interface FunnelListPage {
  count: number;
  offset: number;
  has_more: boolean;
  results: FunnelLead[];
}

/** Tipos de atividade criada à mão na página do lead (crm/models/sdr_task_model.py). */
export const ACTIVITY_TYPES: Record<string, string> = {
  atividade_ligacao: "Ligação",
  atividade_whatsapp: "WhatsApp",
  atividade_reuniao: "Reunião",
  atividade_email: "E-mail",
  atividade_tarefa: "Tarefa",
};

export interface LockReason {
  code: string;
  message: string;
  detail?: string | null;
}

export interface ProposalLine {
  code: string;
  name: string;
  block: string;
  qty: number;
  unit: string;
  unit_price: number | null;
  subtotal: number;
  periods?: number;
  note?: string | null;
  available?: number | null;
  shortage?: boolean;
  owned?: boolean;
  /** Preço da tabela quando o preço da linha foi editado na proposta. */
  catalog_unit_price?: number | null;
  price_overridden?: boolean;
  /** Kit / conjunto de som: as peças (quantidade por kit) que aparecem no PDF no lugar do nome do kit. */
  components?: { code: string; name: string; qty: number; unit: string }[];
  /** Kit marcado para sair no PDF pelo nome, não pelas peças. */
  show_name?: boolean;
}

export interface Proposal {
  id: string;
  customer_id: string;
  customer_name?: string | null;
  version: number;
  mode: string;
  inputs: Record<string, unknown>;
  lines: ProposalLine[];
  costs: { code: string; name: string; subtotal: number }[];
  items_total: number;
  costs_total: number;
  margin_pct: number;
  with_invoice: boolean;
  invoice_value: number;
  manual_adjustment: number;
  total: number;
  status: string;
  status_label: string;
  lock_reasons: LockReason[];
  warnings: string[];
  valid_until: string | null;
  sent_at: string | null;
  created_at: string;
  /** Campos do PDF com texto editado em "Abrir e editar" (backend: sales/services/proposal_texts.py). */
  edited_texts?: string[];
}

const cleanFilters = (filters: FunnelFilters) => {
  const params: Record<string, string> = {};
  if (filters.product) params.product = filters.product;
  if (filters.owner) params.owner = filters.owner;
  if (filters.flag) params.flag = filters.flag;
  if (filters.search) params.search = filters.search;
  if (filters.include_human) params.include_human = "true";
  if (filters.ai_qualified) params.ai_qualified = "true";
  if (filters.archived) params.archived = "true";
  return params;
};

export function useFunnelBoard(filters: FunnelFilters) {
  return useQuery({
    queryKey: ["funnel", filters],
    queryFn: async () => (await api.get<FunnelBoard>("/crm/funnel/", { params: cleanFilters(filters) })).data,
    refetchInterval: 60000,
  });
}

/** Funil em lista: mesmos filtros do quadro, paginado ("Carregar mais"). */
export function useFunnelList(filters: FunnelFilters, enabled: boolean, pageSize = 50) {
  return useInfiniteQuery({
    queryKey: ["funnel", "list", filters],
    queryFn: async ({ pageParam }) =>
      (await api.get<FunnelListPage>("/crm/funnel/list/", { params: { ...cleanFilters(filters), offset: pageParam, limit: pageSize } })).data,
    initialPageParam: 0,
    getNextPageParam: (last) => (last.has_more ? last.offset + last.results.length : undefined),
    enabled,
    refetchInterval: 60000,
  });
}

export async function fetchMoreForStage(stage: LeadStage, offset: number, filters: FunnelFilters) {
  const { data } = await api.get<FunnelBoard>("/crm/funnel/", { params: { ...cleanFilters(filters), stage, offset } });
  return data[stage];
}

export function useLead(id: string | null) {
  return useQuery({
    queryKey: ["lead", id],
    queryFn: async () => (await api.get<FunnelLead>(`/crm/customers/${id}/`)).data,
    enabled: !!id,
  });
}

export function useTimeline(id: string | null) {
  return useQuery({
    queryKey: ["lead-timeline", id],
    queryFn: async () => (await api.get<TimelineEntry[]>(`/crm/customers/${id}/timeline/`)).data,
    enabled: !!id,
  });
}

export function useLeadTasks(id: string | null, status: "pending" | "done" = "pending") {
  return useQuery({
    queryKey: ["lead-tasks", id, status],
    queryFn: async () => (await api.get<SdrTask[]>(`/crm/customers/${id}/tasks/`, { params: { status } })).data,
    enabled: !!id,
  });
}

export function useSdrQueue() {
  return useQuery({
    queryKey: ["sdr-tasks"],
    queryFn: async () => (await api.get<SdrTask[]>("/crm/tasks/")).data,
    refetchInterval: 60000,
  });
}

export function useProposals(customerId: string | null) {
  return useQuery({
    queryKey: ["proposals", customerId],
    queryFn: async () => (await api.get<Proposal[]>("/sales/proposals/", { params: { customer: customerId } })).data,
    enabled: !!customerId,
  });
}

function errorDetail(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || fallback;
}

/** Ações do card: todas invalidam funil, lead, linha do tempo e tarefas. */
export function useLeadActions(id: string | null) {
  const queryClient = useQueryClient();
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["funnel"] });
    queryClient.invalidateQueries({ queryKey: ["lead", id] });
    queryClient.invalidateQueries({ queryKey: ["lead-timeline", id] });
    queryClient.invalidateQueries({ queryKey: ["lead-tasks", id] });
    queryClient.invalidateQueries({ queryKey: ["sdr-tasks"] });
    queryClient.invalidateQueries({ queryKey: ["proposals", id] });
    queryClient.invalidateQueries({ queryKey: ["leads"] });
  };
  const mutation = useMutation({
    mutationFn: (v: { path: string; body?: unknown; method?: "post" | "delete"; success: string; fallback: string; undo?: () => void }) =>
      v.method === "delete" ? api.delete(v.path) : api.post(v.path, v.body),
    onSuccess: (_data, v) => {
      toast.success(v.success, v.undo ? { action: { label: "Desfazer", onClick: v.undo } } : undefined);
      refresh();
    },
    onError: (error, v) => toast.error(errorDetail(error, v.fallback)),
  });
  const post = (path: string, body: unknown, success: string, fallback: string, undo?: () => void) =>
    mutation.mutateAsync({ path, body, success, fallback, undo });
  const unarchive = (leadId?: string) =>
    post(`/crm/customers/${leadId ?? id}/unarchive/`, {}, "Card de volta aos ativos.", "Não foi possível desarquivar o card.");

  return {
    isPending: mutation.isPending,
    changeStage: (body: { stage: LeadStage; lost_reason?: string }, leadId?: string) =>
      post(`/crm/customers/${leadId ?? id}/stage/`, body, "Etapa atualizada.", "Não foi possível mudar a etapa."),
    /** Ganho exige proposta aceita; perdido pede o motivo se o lead ainda não está perdido. */
    archive: (body: { result: ArchiveResult; lost_reason?: string }, leadId?: string) =>
      post(`/crm/customers/${leadId ?? id}/archive/`, body,
        body.result === "ganho" ? "Card arquivado como ganho." : "Card arquivado como perdido.",
        "Não foi possível arquivar o card.", () => unarchive(leadId).catch(() => undefined)),
    unarchive,
    removeFromFunnel: () =>
      post(`/crm/customers/${id}/remove-from-funnel/`, {}, "Card excluído do funil.", "Não foi possível excluir o card do funil."),
    setFlags: (body: { add?: string[]; remove?: string[] }) =>
      post(`/crm/customers/${id}/flags/`, body, "Sinalizações atualizadas.", "Não foi possível alterar as sinalizações."),
    setNextAction: (body: { next_step: string; next_action_at: string | null }) =>
      post(`/crm/customers/${id}/next-action/`, body, "Próxima ação salva.", "Não foi possível salvar a próxima ação."),
    addNote: (text: string) =>
      post(`/crm/customers/${id}/notes/`, { text }, "Nota adicionada.", "Não foi possível salvar a nota."),
    logCall: (body: { outcome: string; notes?: string }) =>
      post(`/crm/customers/${id}/calls/`, body, "Ligação registrada.", "Não foi possível registrar a ligação."),
    createActivity: (body: { type: string; title: string; due_at: string }) =>
      post(`/crm/customers/${id}/tasks/`, body, "Atividade criada.", "Não foi possível criar a atividade."),
    completeTask: (taskId: string) =>
      post(`/crm/tasks/${taskId}/done/`, {}, "Tarefa concluída.", "Não foi possível concluir a tarefa."),
    proposalAction: (proposalId: string, action: "send" | "accept" | "reject" | "approve", extra?: { approve?: boolean; note?: string }) =>
      post(`/sales/proposals/${proposalId}/${action}/`, extra ?? {}, "Proposta atualizada.", "Não foi possível atualizar a proposta."),
    /** Apaga a proposta do banco (o PDF é gerado a partir dela e some junto). */
    deleteProposal: (proposalId: string) =>
      mutation.mutateAsync({ path: `/sales/proposals/${proposalId}/`, method: "delete", success: "Proposta excluída.",
        fallback: "Não foi possível excluir a proposta." }),
    sendProposalWhatsApp: (proposalId: string) =>
      post(`/sales/proposals/${proposalId}/send-whatsapp/`, {}, "Proposta enviada no WhatsApp do cliente.",
        "Não foi possível enviar a proposta pelo WhatsApp."),
  };
}

export function useCurrentUser() {
  return useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await api.get<{ id: number; username: string; first_name: string; is_staff: boolean; role?: string }>("/users/me/")).data,
    staleTime: 5 * 60 * 1000,
  });
}

export function isAdminUser(user?: { is_staff?: boolean; role?: string }) {
  return !!user && (user.is_staff || user.role === "admin");
}
