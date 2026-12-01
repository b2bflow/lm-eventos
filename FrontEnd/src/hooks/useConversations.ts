import { useCallback, useEffect } from "react";
import { InfiniteData, QueryClient, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import api from "@/services/api";
import { groupSenderName, normalizeChatMessageContent, parseMediaContent, toChatMessage, type ChatMessage } from "@/lib/chatMessage";

export interface Conversa {
  final_customer_status?: string;
  past_conversations?: { id: string; created_at: string; status: string; final_customer_status?: string }[];
  id: string;
  customer: string;
  customer_name: string;
  customer_phone: string;
  last_message_content: string;
  last_interaction_at: string;
  status: "OPEN" | "CLOSED" | "ARCHIVED";
  tag: string;
  unread_count?: number;
  customer_status?: string;
  needs_attention?: boolean;
  assignee?: "sdr" | "erica" | "lucia" | null;
  handover_by_name?: string | null;
  handover_at?: string | null;
  customer_product?: string | null;
  customer_human_operator?: boolean;
  customer_ai_qualified_at?: string | null;
  /** Clicou em "Solicitar orçamento" no menu da IA (lead atual). */
  customer_quote_requested_at?: string | null;
  customer_funnel_entered_at?: string | null;
  /** Tags (etiquetas) do cliente: chaves do catálogo (useTags). */
  customer_tags?: string[];
  /** Contato nos Chats internos (fora da lista principal, sem IA). */
  customer_internal_chat?: boolean;
  /** Grupo do WhatsApp: sempre nos Chats internos; customer_phone é o id do grupo na Z-API. */
  customer_whatsapp_group?: boolean;
}

export interface CursorPage<T> {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
  total?: number;
  /** Só na lista de abertas sem busca: conversas dos Chats internos (para a linha da pasta). */
  internal?: { total: number; unread: number };
}

/** INTERNAL = pasta "Chats internos" (abertas dos contatos marcados como internos). */
export type ConversationTab = "OPEN" | "CLOSED" | "INTERNAL";
export type ConversationsData = InfiniteData<CursorPage<Conversa>, string | null>;
export type MessagesData = InfiniteData<CursorPage<ChatMessage>, string | null>;

/** Evento `new_message` emitido pelo backend via Socket.IO. */
export interface NewMessageEvent {
  id: string;
  conversation_id?: string;
  conversation?: string;
  content: string;
  direction: "INCOMING" | "OUTGOING" | "INTERNAL";
  role: string;
  message_type?: string;
  media_url?: string | null;
  buttons?: { id: string; label: string }[] | null;
  author_name?: string | null;
  raw_metadata?: Record<string, unknown> | null;
  created_at: string;
  deletable?: boolean;
  deleted?: boolean;
}

const PAGE_SIZE = 20;
const MESSAGES_PAGE_SIZE = 30;

/** Filtros da lista além da aba e da busca: responsável, quem atende (IA/operador) e Orçamentos IA. */
export interface ConversationFilters {
  assignee?: string;
  attendance?: "" | "AGENTE" | "OPERADOR";
  /** "Orçamentos IA": clicou em "Solicitar orçamento" no menu da IA (qualificado ou não). */
  aiQuotes?: boolean;
  /** Só clientes com esta tag (chave do catálogo). */
  customerTag?: string;
}

export const conversationsKey = (tab: ConversationTab, search: string, filters: ConversationFilters = {}) =>
  ["conversations", { tab, search, ...filters }] as const;

async function fetchConversations(tab: ConversationTab, search: string, cursor: string | null,
  filters: ConversationFilters = {}) {
  const params: Record<string, string | number> = { page_size: PAGE_SIZE, status: tab === "INTERNAL" ? "OPEN" : tab };
  if (tab === "INTERNAL") params.internal = "1";
  if (search) params.search = search;
  if (filters.assignee) params.assignee = filters.assignee;
  if (filters.attendance) params.tag = filters.attendance;
  if (filters.aiQuotes) params.ai_quotes = "true";
  if (filters.customerTag) params.customer_tag = filters.customerTag;
  if (cursor) params.cursor = cursor;
  const { data } = await api.get<CursorPage<Conversa>>("/chat/conversations/", { params });
  return data;
}

/** Junta as páginas removendo repetidos por id (a primeira ocorrência, mais recente, vence). */
export function flattenUnique<T extends { id: string }>(data?: InfiniteData<CursorPage<T>, unknown>): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const page of data?.pages ?? []) {
    for (const item of page.results) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      out.push(item);
    }
  }
  return out;
}

function previewFromEvent(event: NewMessageEvent): string {
  const text = previewText(event);
  // Grupo: como no WhatsApp, a prévia diz quem mandou ("Carlos: ...").
  const sender = groupSenderName(event.raw_metadata);
  return event.direction === "INCOMING" && sender ? `${sender.split(" ")[0]}: ${text}` : text;
}

function previewText(event: NewMessageEvent): string {
  const parsed = parseMediaContent(event.content, event.message_type, event.media_url);
  const caption = (label: string) => (parsed.text && parsed.text !== label ? `${label} ${parsed.text}` : label);
  if (parsed.type === "image") return caption("[Imagem]");
  if (parsed.type === "file") return "[Arquivo]";
  if (parsed.type === "video") return caption("[Vídeo]");
  if (parsed.type === "audio") return caption("[Áudio]");
  return normalizeChatMessageContent(event.content);
}

/**
 * Aplica uma mensagem nova a todas as listas de conversas em cache: atualiza a conversa e a leva
 * para o topo da primeira página. Se a conversa ainda não foi carregada, recarrega a lista.
 */
export function applyNewMessageToConversations(queryClient: QueryClient, event: NewMessageEvent) {
  const conversationId = event.conversation_id || event.conversation;
  if (!conversationId) return;
  // Nota interna e eventos da equipe não mudam a prévia nem a ordem da lista; o evento de troca
  // IA/operador (inclusive a resposta pelo próprio WhatsApp) só atualiza a etiqueta.
  if (event.direction === "INTERNAL") {
    const mode = event.raw_metadata?.mode;
    if (mode === "AGENTE" || mode === "OPERADOR") patchConversationInCache(queryClient, conversationId, { tag: mode });
    return;
  }
  let missing = false;

  queryClient.setQueriesData<ConversationsData>({ queryKey: ["conversations"] }, (old) => {
    if (!old?.pages?.length) return old;
    let found: Conversa | undefined;
    const pages = old.pages.map((page) => ({
      ...page,
      results: page.results.filter((c) => {
        if (c.id === conversationId) {
          found = c;
          return false;
        }
        return true;
      }),
    }));
    if (!found) {
      missing = true;
      return old;
    }
    const updated: Conversa = {
      ...found,
      last_message_content: previewFromEvent(event),
      last_interaction_at: event.created_at,
      unread_count: (found.unread_count || 0) + (event.direction === "INCOMING" ? 1 : 0),
    };
    pages[0] = { ...pages[0], results: [updated, ...pages[0].results] };
    return { ...old, pages };
  });

  if (missing) refreshFirstConversationPages(queryClient);
}

/** Altera campos de uma conversa em todas as listas em cache (ex.: marcar como lida). */
export function patchConversationInCache(queryClient: QueryClient, id: string, patch: Partial<Conversa>) {
  queryClient.setQueriesData<ConversationsData>({ queryKey: ["conversations"] }, (old) => {
    if (!old?.pages) return old;
    return {
      ...old,
      pages: old.pages.map((page) => ({
        ...page,
        results: page.results.map((c) => (c.id === id ? { ...c, ...patch } : c)),
      })),
    };
  });
}

/** Tira uma conversa de todas as listas em cache (ex.: ao finalizar). */
export function removeConversationFromCache(queryClient: QueryClient, id: string) {
  queryClient.setQueriesData<ConversationsData>({ queryKey: ["conversations"] }, (old) => {
    if (!old?.pages) return old;
    return {
      ...old,
      pages: old.pages.map((page) => ({ ...page, results: page.results.filter((c) => c.id !== id) })),
    };
  });
}

// Cada recarga ganha um número; a resposta de uma recarga mais antiga que a última é descartada
// (ex.: polling que saiu antes de finalizar uma conversa traria ela de volta para a lista).
let refreshGeneration = 0;

/** Descarta as recargas em andamento: chamar antes de alterar a lista de forma otimista. */
export function discardPendingConversationRefreshes() {
  refreshGeneration++;
}

/**
 * Recarrega só a primeira página de cada lista em uso na tela e tira das páginas seguintes as
 * conversas que voltaram nela (subiram para o topo). Evita refazer todas as páginas já roladas.
 * Listas inativas (outra aba, buscas antigas) são refeitas pelo react-query quando voltam à tela.
 */
export async function refreshFirstConversationPages(queryClient: QueryClient) {
  const generation = ++refreshGeneration;
  const queries = queryClient.getQueriesData<ConversationsData>({ queryKey: ["conversations"], type: "active" });
  await Promise.all(
    queries.map(async ([key, data]) => {
      if (!data?.pages?.length) return;
      const { tab, search, ...filters } = (key[1] ?? {}) as { tab?: ConversationTab; search?: string } & ConversationFilters;
      const fresh = await fetchConversations(tab ?? "OPEN", search ?? "", null, filters);
      if (generation !== refreshGeneration) return;
      const freshIds = new Set(fresh.results.map((c) => c.id));
      queryClient.setQueryData<ConversationsData>(key, (old) => {
        if (!old) return old;
        const rest = old.pages.slice(1).map((page) => ({
          ...page,
          results: page.results.filter((c) => !freshIds.has(c.id)),
        }));
        // Mantém o cursor da primeira página antiga para não pular itens já paginados.
        return { ...old, pages: [{ ...fresh, next_cursor: old.pages[0].next_cursor, has_more: old.pages[0].has_more }, ...rest] };
      });
    })
  );
}

export function useConversations(tab: ConversationTab, search: string, filters: ConversationFilters = {}) {
  const queryClient = useQueryClient();
  const query = useInfiniteQuery({
    queryKey: conversationsKey(tab, search, filters),
    queryFn: ({ pageParam }) => fetchConversations(tab, search, pageParam, filters),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
  });

  const refresh = useCallback(() => refreshFirstConversationPages(queryClient), [queryClient]);

  useEffect(() => {
    const timer = window.setInterval(refresh, 30000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  return {
    ...query,
    conversations: flattenUnique(query.data),
    total: query.data?.pages[0]?.total,
    internalFolder: query.data?.pages[0]?.internal,
  };
}

export const messagesKey = (conversationId: string | null, scope: "conversation" | "customer") =>
  ["messages", conversationId, scope] as const;

export function useMessages(conversationId: string | null, customerId: string | undefined, fullHistory: boolean) {
  const scope = fullHistory ? "customer" : "conversation";
  const query = useInfiniteQuery({
    queryKey: messagesKey(conversationId, scope),
    queryFn: async ({ pageParam }) => {
      const params: Record<string, string | number> = { page_size: MESSAGES_PAGE_SIZE };
      if (fullHistory && customerId) params.customer = customerId;
      else params.conversation = conversationId as string;
      if (pageParam) params.cursor = pageParam;
      const { data } = await api.get<CursorPage<unknown>>("/chat/messages/", { params });
      return { ...data, results: data.results.map(toChatMessage) } as CursorPage<ChatMessage>;
    },
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
    enabled: !!conversationId && (!fullHistory || !!customerId),
  });

  // Página 0 = mais recentes; as seguintes são mais antigas. Exibe em ordem cronológica.
  const messages: ChatMessage[] = [];
  const seen = new Set<string>();
  const pages = query.data?.pages ?? [];
  for (let i = pages.length - 1; i >= 0; i--) {
    for (const m of pages[i].results) {
      if (seen.has(m.id)) continue;
      seen.add(m.id);
      messages.push(m);
    }
  }
  return { ...query, messages };
}

/** Acrescenta uma mensagem recebida por socket ao fim da conversa em cache. */
export function appendMessageToCache(queryClient: QueryClient, event: NewMessageEvent) {
  const conversationId = event.conversation_id || event.conversation;
  if (!conversationId) return;
  const message = toChatMessage(event);
  queryClient.setQueryData<MessagesData>(messagesKey(conversationId, "conversation"), (old) => {
    if (!old?.pages?.length) return old;
    if (old.pages.some((p) => p.results.some((m) => m.id === message.id))) return old;
    const pages = [...old.pages];
    pages[0] = { ...pages[0], results: [...pages[0].results, message] };
    return { ...old, pages };
  });
}

/** Troca no cache uma mensagem já exibida que mudou (evento `message_updated`, ex.: apagada). */
export function replaceMessageInCache(queryClient: QueryClient, event: NewMessageEvent) {
  const message = toChatMessage(event);
  queryClient.setQueriesData<MessagesData>({ queryKey: ["messages"] }, (old) => {
    if (!old?.pages?.length) return old;
    if (!old.pages.some((p) => p.results.some((m) => m.id === message.id))) return old;
    return {
      ...old,
      pages: old.pages.map((p) => ({
        ...p,
        results: p.results.map((m) => (m.id === message.id ? { ...message, conversation: m.conversation } : m)),
      })),
    };
  });
}
