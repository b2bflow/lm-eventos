import { useEffect, useRef } from "react";
import { MessageSquare, Sparkles, User, CheckCircle2, Clock, Search, Loader2, BadgeCheck, UserCheck, Archive, ArrowLeft, Users, FileText, Check, CheckCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LEAD_STATUS_LABELS, LEAD_STATUS_SOLID, OWNER_LABELS, conversationResponsible, resolveStage } from "@/constants/mappings";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import type { ConversationFilters, ConversationTab } from "@/hooks/useConversations";
import { TagChips } from "@/components/domain/tags/TagChips";
import { TagFilterSelect } from "@/components/domain/tags/TagFilterSelect";

const ALL = "__all__";

interface Conversation {
  id: string;
  phone: string;
  name: string;
  lastMessage: string;
  time: string;
  tag: "AGENTE" | "OPERADOR"; 
  unread?: boolean;
  finished?: boolean;
  customer_status?: string;
  needs_attention?: boolean;
  assignee?: string | null;
  /** Lead qualificado pela IA (Customer.ai_qualified_at). */
  aiQualified?: boolean;
  /** Clicou em "Solicitar orçamento" no menu da IA (Customer.quote_requested_at). */
  quoteRequested?: boolean;
  /** Conversa dos Chats internos (sem IA): no lugar das etiquetas de IA e etapa aparece "Interno". */
  internal?: boolean;
  /** Grupo do WhatsApp (sempre nos Chats internos). */
  group?: boolean;
  /** Tags (etiquetas) do cliente. */
  tags?: string[];
  /** Pode entrar na seleção para finalizar várias (conversa aberta; contato sem conversa não). */
  selectable?: boolean;
}

export type ConversationListItem = Conversation;

interface ConversationListProps {
  conversations: Conversation[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onToggleTag?: (id: string, currentTag: "AGENTE" | "OPERADOR") => void;
  activeTab: ConversationTab;
  onTabChange: (tab: ConversationTab) => void;
  /** Pasta "Chats internos" no topo das abertas (como o Arquivadas do WhatsApp). */
  internalFolder?: { total: number; unread: number };
  search: string;
  onSearchChange: (value: string) => void;
  onLoadMore: () => void;
  hasMore: boolean;
  isLoading?: boolean;
  isLoadingMore?: boolean;
  /** Responsável ("" todas, ia, sdr, erica, lucia ou none), quem atende (IA/operador) e Orçamentos IA. */
  filters?: ConversationFilters;
  onFiltersChange?: (filters: ConversationFilters) => void;
  /** Seleção para finalizar várias conversas: Shift (ou Ctrl/Cmd) + clique marca e desmarca. */
  bulkSelectedIds?: string[];
  onBulkToggle?: (id: string) => void;
  onBulkClear?: () => void;
  onBulkClose?: () => void;
}

const getStatusDisplay = (status: string | undefined) => {
  const stage = resolveStage(status);
  return { label: LEAD_STATUS_LABELS[stage], color: LEAD_STATUS_SOLID[stage] };
};

export function ConversationList({
  conversations, selectedId, onSelect, onToggleTag,
  activeTab, onTabChange, search, onSearchChange, internalFolder,
  onLoadMore, hasMore, isLoading, isLoadingMore, filters = {}, onFiltersChange,
  bulkSelectedIds = [], onBulkToggle, onBulkClear, onBulkClose,
}: ConversationListProps) {
  const bulkSelected = new Set(bulkSelectedIds);
  const bulkCount = bulkSelectedIds.length;
  const inInternalFolder = activeTab === "INTERNAL";
  const showInternalFolderRow = activeTab === "OPEN" && !search.trim() && !!internalFolder?.total;
  // A aba e a busca são filtradas no backend; a lista já chega filtrada e paginada.
  const filteredConversations = conversations;
  const scrollRef = useRef<HTMLDivElement>(null);
  const sentinelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel || !hasMore) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && !isLoadingMore) onLoadMore();
      },
      { root: scrollRef.current, rootMargin: "200px" }
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMore, isLoadingMore, onLoadMore, conversations.length]);

  return (
    <div className="h-full flex flex-col bg-background/50 backdrop-blur-xl border-r border-border/50">
      <div className="p-5 border-b border-border/50 flex-shrink-0">
        {inInternalFolder ? (
          <div>
            <h2 className="text-xl font-semibold text-foreground flex items-center gap-2">
              <button type="button" onClick={() => onTabChange("OPEN")} aria-label="Voltar para as conversas"
                className="-ml-1 p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-secondary/60 transition-colors">
                <ArrowLeft className="w-5 h-5" />
              </button>
              Chats internos
            </h2>
            <p className="text-xs text-muted-foreground mt-1">
              Conversas sem IA e sem orçamento, que a equipe acompanha pelo celular.
            </p>
          </div>
        ) : (
        <h2 className="text-xl font-semibold text-foreground flex items-center gap-2">
          <MessageSquare className="w-5 h-5 text-primary" />
          Conversas
        </h2>
        )}

        {!inInternalFolder && (
        <div className="flex gap-2 mt-4 p-1 bg-secondary/50 rounded-lg">
          <button
            onClick={() => onTabChange("OPEN")}
            className={cn(
              "flex-1 py-1.5 text-xs font-bold rounded-md transition-all",
              activeTab === "OPEN" ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
            )}
          >
            Abertas
          </button>
          <button
            onClick={() => onTabChange("CLOSED")}
            className={cn(
              "flex-1 py-1.5 text-xs font-bold rounded-md transition-all",
              activeTab === "CLOSED" ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
            )}
          >
            Fechadas
          </button>
        </div>
        )}

        <div className="relative mt-3">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Buscar por nome ou telefone"
            className="pl-9 h-9 text-sm bg-card/50"
          />
        </div>

        {onFiltersChange && (
          <>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Select value={filters.attendance || ALL}
                onValueChange={(v) => onFiltersChange({ ...filters, attendance: v === ALL ? "" : (v as "AGENTE" | "OPERADOR") })}>
                <SelectTrigger className="h-9 text-sm bg-card/50" aria-label="Atendimento"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>IA e operador</SelectItem>
                  <SelectItem value="AGENTE">Agente IA</SelectItem>
                  <SelectItem value="OPERADOR">Operador</SelectItem>
                </SelectContent>
              </Select>
              <Select value={filters.assignee || ALL} onValueChange={(v) => onFiltersChange({ ...filters, assignee: v === ALL ? "" : v })}>
                <SelectTrigger className="h-9 text-sm bg-card/50" aria-label="Responsável"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>Todos os responsáveis</SelectItem>
                  <SelectItem value="ia">IA</SelectItem>
                  {Object.entries(OWNER_LABELS).map(([key, label]) => <SelectItem key={key} value={key}>{label}</SelectItem>)}
                  <SelectItem value="none">Sem responsável</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <TagFilterSelect value={filters.customerTag} triggerClassName="h-8 text-xs bg-card/50"
                onChange={(customerTag) => onFiltersChange({ ...filters, customerTag })} />
              <button type="button" onClick={() => onFiltersChange({ ...filters, aiQuotes: !filters.aiQuotes })}
                aria-pressed={!!filters.aiQuotes}
                title="Quem clicou em &quot;Solicitar orçamento&quot; no menu da IA, tenha ou não terminado a qualificação"
                className={cn(
                  "w-full flex items-center justify-center gap-1.5 h-8 rounded-md border text-xs font-semibold transition-colors",
                  filters.aiQuotes
                    ? "bg-emerald-600 text-white border-emerald-600"
                    : "bg-card/50 text-muted-foreground border-border/60 hover:text-foreground"
                )}>
                <FileText className="w-3.5 h-3.5 shrink-0" /> <span className="truncate">Orçamentos IA</span>
              </button>
            </div>
          </>
        )}
      </div>

      {bulkCount > 0 && (
        <div className="mx-3 mt-3 flex items-center gap-2 rounded-xl border border-primary/30 bg-primary/10 px-3 py-2 flex-shrink-0"
          role="toolbar" aria-label="Conversas selecionadas">
          <span className="flex-1 min-w-0 text-sm font-semibold text-foreground">
            {bulkCount} {bulkCount === 1 ? "selecionada" : "selecionadas"}
            <span className="block text-[11px] font-normal text-muted-foreground truncate">Shift + clique marca ou desmarca</span>
          </span>
          <Button size="sm" className="gap-1.5" onClick={onBulkClose}>
            <CheckCheck className="w-4 h-4" /> Finalizar
          </Button>
          <Button size="icon" variant="ghost" className="h-8 w-8" onClick={onBulkClear} title="Limpar seleção (Esc)"
            aria-label="Limpar seleção">
            <X className="w-4 h-4" />
          </Button>
        </div>
      )}

      <div ref={scrollRef} className="flex-1 overflow-y-auto scrollbar-thin p-3 space-y-2">
        {showInternalFolderRow && (
          <button type="button" onClick={() => onTabChange("INTERNAL")}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl border border-transparent bg-card/50 hover:bg-card hover:border-border/50 transition-colors text-left">
            <span className="w-10 flex justify-center shrink-0"><Archive className="w-5 h-5 text-muted-foreground" /></span>
            <span className="flex-1 text-sm font-semibold text-foreground">Chats internos</span>
            {internalFolder!.unread > 0 ? (
              <span className="min-w-5 h-5 px-1.5 rounded-full bg-primary text-primary-foreground text-[11px] font-bold flex items-center justify-center"
                title="Conversas internas com mensagem nova">
                {internalFolder!.unread}
              </span>
            ) : (
              <span className="text-xs text-muted-foreground">{internalFolder!.total}</span>
            )}
          </button>
        )}
        {isLoading ? (
          <div className="flex justify-center py-10 text-muted-foreground">
            <Loader2 className="w-6 h-6 animate-spin" />
          </div>
        ) : filteredConversations.length === 0 ? (
          <div className="text-center py-10 text-muted-foreground">
            <CheckCircle2 className="w-10 h-10 mx-auto mb-3 opacity-20" />
            <p className="text-sm">{inInternalFolder && !search.trim()
              ? "Nenhum chat interno. Use o botão \"Chat interno\" no topo da conversa para mover uma para cá."
              : "Nenhuma conversa encontrada"}</p>
          </div>
        ) : (
          filteredConversations.map((conv) => {
            const statusInfo = getStatusDisplay(conv.customer_status);
            const responsible = conversationResponsible(conv.tag, conv.assignee);
            const bulkMarked = bulkSelected.has(conv.id);
            // Shift (ou Ctrl/Cmd) + clique: marca para finalizar várias; o clique simples abre a conversa
            const bulkClick = (e: { shiftKey: boolean; ctrlKey: boolean; metaKey: boolean }) =>
              !!onBulkToggle && !!conv.selectable && (e.shiftKey || e.ctrlKey || e.metaKey);

            return (
              <div
                key={conv.id}
                // Shift + clique selecionaria o texto da lista: o mouse down já sai sem isso
                onMouseDown={(e) => { if (bulkClick(e)) e.preventDefault(); }}
                onClick={(e) => (bulkClick(e) ? onBulkToggle!(conv.id) : onSelect(conv.id))}
                aria-selected={bulkCount > 0 ? bulkMarked : undefined}
                className={cn(
                  "p-3 rounded-xl cursor-pointer transition-all group border",
                  bulkMarked
                    ? "bg-primary/15 border-primary/50 ring-1 ring-primary/40 shadow-sm"
                    : selectedId === conv.id
                    ? "bg-primary/10 border-primary/30 shadow-sm"
                    : "bg-card/50 border-transparent hover:bg-card hover:border-border/50"
                )}
              >
                <div className="flex items-start gap-3">
                  <Avatar className={cn(
                    "w-10 h-10 border transition-transform shrink-0", 
                    bulkMarked || selectedId === conv.id ? "border-primary" : "border-border/50 group-hover:scale-105"
                  )}>
                    <AvatarFallback className={cn(
                      "font-bold",
                      bulkMarked || selectedId === conv.id ? "bg-primary text-primary-foreground" : "bg-secondary text-secondary-foreground"
                    )}>
                      {bulkMarked ? <Check className="w-5 h-5" aria-label="Selecionada" />
                        : conv.group ? <Users className="w-4 h-4" /> : conv.name.substring(0, 2).toUpperCase()}
                    </AvatarFallback>
                  </Avatar>
                  
                  <div className="flex-1 min-w-0 flex flex-col">
                    {/* LINHA SUPERIOR: Nome (Esquerda) e Notificação (Direita) */}
                    <div className="flex justify-between items-start mb-0.5">
                      <h3 className="text-sm font-bold text-foreground truncate pr-2">
                        {conv.name}
                      </h3>
                      <div className="shrink-0 pt-1">
                        {conv.needs_attention && !conv.finished && selectedId !== conv.id ? (
                          <div className="w-2.5 h-2.5 bg-amber-500 rounded-full shadow-[0_0_8px_rgba(245,158,11,0.6)] animate-pulse" title="Transferido pela IA" />
                        ) : conv.unread && !conv.finished && selectedId !== conv.id ? (
                          <div className="w-2.5 h-2.5 bg-primary rounded-full shadow-[0_0_8px_rgba(var(--primary),0.5)] animate-pulse" title="Nova mensagem" />
                        ) : null}
                      </div>
                    </div>

                    {/* MENSAGEM DO MEIO */}
                    <p className="text-xs text-muted-foreground truncate mb-2">
                      {conv.lastMessage || "Nenhuma mensagem"}
                    </p>

                    {/* LINHA INFERIOR: Tags (Esquerda) e Horário (Direita) */}
                    <div className="flex items-end justify-between gap-2 mt-auto">
                      <div className="flex flex-wrap items-center gap-2">
                        {!conv.finished && conv.group && (
                          <span className="flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-300"
                            title="Grupo do WhatsApp: fica sempre nos Chats internos, sem IA">
                            <Users className="w-3 h-3" />Grupo
                          </span>
                        )}
                        {!conv.finished && conv.internal && !conv.group && (
                          <span className="flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                            title="Chat interno: sem IA, fora da lista principal">
                            <Archive className="w-3 h-3" />Interno
                          </span>
                        )}
                        {!conv.finished && !conv.internal && (
                          <>
                            <button
                              onClick={(e) => {
                                e.stopPropagation(); 
                                onToggleTag?.(conv.id, conv.tag);
                              }}
                              className={cn(
                                "flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-bold transition-all border shadow-sm hover:scale-105 active:scale-95",
                                conv.tag === "AGENTE" 
                                  ? "bg-purple-500 text-white border-purple-400 hover:bg-purple-600 shadow-purple-500/20" 
                                  : "bg-blue-600 text-white border-blue-500 hover:bg-blue-700 shadow-blue-600/20"
                              )}
                            >
                              {conv.tag === "AGENTE" ? (
                                <><Sparkles className="w-3 h-3 animate-pulse" />AGENTE IA</>
                              ) : (
                                <><User className="w-3 h-3" />OPERADOR</>
                              )}
                            </button>

                            <div className={cn(
                              "flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-bold border shadow-sm",
                              statusInfo.color
                            )}>
                              {statusInfo.label}
                            </div>
                            {conv.aiQualified ? (
                              <span className="flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                                title="Lead qualificado pela IA">
                                <BadgeCheck className="w-3 h-3" />Qualificado IA
                              </span>
                            ) : conv.quoteRequested && (
                              <span className="flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                                title="Clicou em &quot;Solicitar orçamento&quot;, mas a IA ainda não terminou a qualificação">
                                <FileText className="w-3 h-3" />Pediu orçamento
                              </span>
                            )}
                            {responsible && (
                              <span className="flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border border-border/60 text-muted-foreground"
                                title="Responsável pela conversa">
                                <UserCheck className="w-3 h-3" />{responsible}
                              </span>
                            )}
                          </>
                        )}
                        {!conv.group && <TagChips tags={conv.tags} max={3} chipClassName="text-[10px] py-0.5" />}
                      </div>

                      {/* Horário forçado na ponta inferior direita */}
                      <span className="text-[10px] text-muted-foreground font-medium flex items-center gap-1 shrink-0 ml-auto pb-0.5">
                        <Clock className="w-3 h-3" />
                        {conv.time}
                      </span>
                    </div>

                  </div>
                </div>
              </div>
            );
          })
        )}
        {hasMore && (
          <div ref={sentinelRef} className="flex justify-center py-3 text-muted-foreground">
            {isLoadingMore && <Loader2 className="w-4 h-4 animate-spin" />}
          </div>
        )}
      </div>
    </div>
  );
}
