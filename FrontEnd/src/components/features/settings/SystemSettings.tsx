import { useEffect, useState } from "react";
import { CalendarDays, Link2, Loader2, RefreshCw, Unplug, Users, Zap } from "lucide-react";
import { toast } from "sonner";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import api from "@/services/api";
import { WhatsAppConnection } from "./WhatsAppConnection";

interface GoogleStatus {
  client_configured: boolean;
  connected: boolean;
  calendar_id: string;
  auto_sync: boolean;
  last_sync_at: string | null;
  token_from_env: boolean;
  /** O Google recusou o acesso (expirou ou foi revogado): precisa conectar de novo. */
  rejected: boolean;
  rejected_at: string | null;
  /** Prazo do acesso, quando o Google informa (app em modo de teste: 7 dias). */
  token_expires_at: string | null;
}

function errorDetail(error: unknown, fallback: string) {
  return (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail || fallback;
}

/** Aba Integrações: WhatsApp (Z-API) e Google Agenda (conectar, sincronizar, pausar a leitura automática e desconectar). */
export function SystemSettings() {
  const queryClient = useQueryClient();
  const { data: google, isLoading } = useQuery({
    queryKey: ["agenda-google-status"],
    queryFn: async () => (await api.get<GoogleStatus>("/agenda/google/status/")).data,
  });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["agenda-google-status"] });
    queryClient.invalidateQueries({ queryKey: ["agenda"] });
  };

  const sync = useMutation({
    mutationFn: async () => (await api.post("/agenda/google/sync/")).data,
    onSuccess: () => { toast.success("Agenda sincronizada com o Google."); refresh(); },
    // A falha pode ter sido o Google recusando o acesso: o status passa a mostrar "Conexão expirada".
    onError: (error) => { toast.error(errorDetail(error, "Falha ao sincronizar.")); refresh(); },
  });

  const autoSync = useMutation({
    mutationFn: async (value: boolean) => (await api.patch<GoogleStatus>("/agenda/google/status/", { auto_sync: value })).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["agenda-google-status"], data);
      toast.success(data.auto_sync ? "Sincronização automática ligada." : "Sincronização automática desligada.");
    },
    onError: (error) => toast.error(errorDetail(error, "Não foi possível alterar.")),
  });

  const disconnect = useMutation({
    mutationFn: async () => (await api.post("/agenda/google/disconnect/")).data,
    onSuccess: () => { toast.success("Google Agenda desconectado."); refresh(); },
    onError: (error) => toast.error(errorDetail(error, "Não foi possível desconectar.")),
  });

  const connect = async () => {
    try {
      const { data } = await api.get<{ url: string }>("/agenda/google/connect/");
      window.location.href = data.url;
    } catch (error) {
      toast.error(errorDetail(error, "Não foi possível iniciar a conexão."));
    }
  };

  const confirmDisconnect = () => {
    if (window.confirm("Desconectar o Google Agenda?\n\nO acesso é revogado e os compromissos vindos do Google saem da agenda da plataforma. "
      + "Os agendamentos criados aqui continuam no Google.")) disconnect.mutate();
  };

  if (isLoading || !google) {
    return <div className="flex justify-center p-8"><Loader2 className="animate-spin text-primary w-6 h-6" /></div>;
  }

  const status = google.connected
    ? { tone: "success" as const, label: "Conectado" }
    : google.rejected
      ? { tone: "danger" as const, label: "Conexão expirada" }
      : google.client_configured
        ? { tone: "warning" as const, label: "Não conectado" }
        : { tone: "danger" as const, label: "Falta o client secret no servidor" };

  return (
    <div className="space-y-6">
      <WhatsAppConnection />

      <div className="p-6 rounded-2xl border border-border/50 bg-background/40 backdrop-blur-xl shadow-sm relative overflow-hidden">
        <div className="mb-6 relative z-10 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold text-foreground flex items-center gap-2">
              <CalendarDays className="w-4 h-4 text-sky-500" /> Google Agenda
            </h3>
            <p className="text-sm text-muted-foreground max-w-xl">
              Espelha a agenda da conta Contato LM na página Agenda e cria no Google as reuniões, visitas e bloqueios agendados aqui.
            </p>
          </div>
          <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        </div>

        {google.rejected && (
          <div role="alert" className="relative z-10 mb-6 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-foreground">
            O Google recusou o acesso da plataforma{google.rejected_at ? ` em ${formatDateTime(google.rejected_at)}` : ""}: a conexão
            expirou ou foi revogada. Conecte de novo com a conta Contato LM. Os agendamentos feitos nesse meio tempo vão para o
            Google ao conectar (reuniões online ganham o link do Meet).
          </div>
        )}
        {google.connected && google.token_expires_at && (
          <p className="relative z-10 mb-6 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-foreground">
            O Google deu prazo a este acesso: vale até {formatDateTime(google.token_expires_at)}. Depois disso, é preciso conectar
            de novo (o app do Google Cloud está em modo de teste; publicado, o acesso não expira).
          </p>
        )}

        <dl className="relative z-10 grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm mb-6">
          <div>
            <dt className="text-muted-foreground">Agenda</dt>
            <dd className="text-foreground font-medium">{google.calendar_id === "primary" ? "Principal da conta conectada" : google.calendar_id}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Última sincronização</dt>
            <dd className="text-foreground font-medium">{google.last_sync_at ? formatDateTime(google.last_sync_at) : "Ainda não sincronizou"}</dd>
          </div>
        </dl>

        <div className={cn("relative z-10 flex items-center justify-between gap-4 rounded-xl border border-border/50 bg-secondary/30 p-4 mb-6",
          !google.connected && "opacity-60")}>
          <div>
            <Label htmlFor="google-auto-sync" className="font-semibold cursor-pointer">Sincronização automática</Label>
            <p className="text-xs text-muted-foreground">
              Lê o Google a cada 10 minutos. Desligada, a agenda só atualiza pelo botão Sincronizar agora.
            </p>
          </div>
          <Switch id="google-auto-sync" checked={google.auto_sync} disabled={!google.connected || autoSync.isPending}
            onCheckedChange={(value) => autoSync.mutate(value)} />
        </div>

        <div className="relative z-10 flex flex-wrap justify-end gap-2">
          {google.connected ? (
            <>
              <Button variant="outline" onClick={() => sync.mutate()} disabled={sync.isPending}>
                <RefreshCw className={cn("w-4 h-4 mr-2", sync.isPending && "animate-spin")} /> Sincronizar agora
              </Button>
              <Button variant="destructive" onClick={confirmDisconnect} disabled={disconnect.isPending || google.token_from_env}
                title={google.token_from_env ? "A conexão vem da variável GOOGLE_REFRESH_TOKEN do servidor" : undefined}>
                <Unplug className="w-4 h-4 mr-2" /> Desconectar
              </Button>
            </>
          ) : (
            <Button onClick={connect} disabled={!google.client_configured}>
              <Link2 className="w-4 h-4 mr-2" /> {google.rejected ? "Conectar de novo" : "Conectar Google Agenda"}
            </Button>
          )}
        </div>
        {google.token_from_env && google.connected && (
          <p className="relative z-10 mt-3 text-right text-xs text-muted-foreground">
            Conectado pela variável GOOGLE_REFRESH_TOKEN do servidor: para desconectar, remova-a no Easypanel.
          </p>
        )}
      </div>

      <AiSwitch />
      <AttendanceGroup />
    </div>
  );
}

/** Chave global da IA: desligada, ninguém recebe resposta automática (nem o menu de boas-vindas). */
function AiSwitch() {
  const queryClient = useQueryClient();
  const { data: config } = useQuery({
    queryKey: ["system-config"],
    queryFn: async () => (await api.get<{ ai_active: boolean }>("/chat/configuracoes/")).data,
  });
  const toggle = useMutation({
    // Só ai_active: o backend mantém as demais chaves salvas.
    mutationFn: async (value: boolean) => (await api.post<{ ai_active: boolean }>("/chat/configuracoes/", { ai_active: value })).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["system-config"], data);
      toast.success(data.ai_active ? "IA ligada para todos os atendimentos." : "IA desligada: as mensagens ficam para a equipe.");
    },
    onError: () => toast.error("Não foi possível alterar a IA."),
  });

  return (
    <div className="p-6 rounded-2xl border border-border/50 bg-background/40 backdrop-blur-xl shadow-sm flex flex-wrap items-center justify-between gap-4">
      <div>
        <h3 className="text-lg font-semibold text-foreground flex items-center gap-2">
          <Zap className="w-4 h-4 text-purple-500" /> Inteligência Artificial
        </h3>
        <p className="text-sm text-muted-foreground max-w-xl">
          Desligada, a IA não responde nenhum cliente e o menu de boas-vindas não é enviado: as mensagens chegam no WhatsApp da plataforma para a equipe.
        </p>
      </div>
      <div className="flex items-center gap-2 bg-secondary/30 p-2 rounded-lg border border-border/50">
        <Label htmlFor="ai-active" className="text-xs font-bold cursor-pointer">IA ativa globalmente</Label>
        <Switch id="ai-active" checked={config?.ai_active ?? false} disabled={!config || toggle.isPending}
          onCheckedChange={(value) => toggle.mutate(value)} />
      </div>
    </div>
  );
}

interface WhatsAppGroup {
  id: string;
  name: string;
}

/** Grupo de atendimento (Marcelo e Erica): recebe um aviso a cada lead qualificado pela IA. */
function AttendanceGroup() {
  const queryClient = useQueryClient();
  const { data: settings } = useQuery({
    queryKey: ["lm-settings"],
    queryFn: async () => (await api.get<{ ai_leads_group?: string }>("/crm/settings/")).data,
  });
  const [value, setValue] = useState("");
  const [groups, setGroups] = useState<WhatsAppGroup[] | null>(null);
  useEffect(() => setValue(settings?.ai_leads_group ?? ""), [settings?.ai_leads_group]);

  const search = useMutation({
    mutationFn: async () => (await api.get<WhatsAppGroup[]>("/crm/settings/whatsapp-groups/")).data,
    onSuccess: (data) => {
      setGroups(data);
      if (!data.length) toast.info("O número da LM não está em nenhum grupo.");
    },
    onError: (error) => toast.error(errorDetail(error, "Não foi possível buscar os grupos.")),
  });
  const save = useMutation({
    mutationFn: async (group: string) => (await api.patch("/crm/settings/", { ai_leads_group: group })).data,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["lm-settings"] });
      toast.success(value ? "Grupo de atendimento salvo." : "Aviso no grupo desligado.");
    },
    onError: (error) => toast.error(errorDetail(error, "Não foi possível salvar o grupo.")),
  });
  const current = groups?.find((g) => g.id === value);
  const changed = value.trim() !== (settings?.ai_leads_group ?? "");

  return (
    <div className="p-6 rounded-2xl border border-border/50 bg-background/40 backdrop-blur-xl shadow-sm space-y-4">
      <div>
        <h3 className="text-lg font-semibold text-foreground flex items-center gap-2">
          <Users className="w-4 h-4 text-primary" /> Grupo de atendimento
        </h3>
        <p className="text-sm text-muted-foreground max-w-xl">
          A cada lead qualificado pela IA, o grupo recebe um resumo com nome, telefone, evento e o link do card.
          Vazio, o aviso não é enviado.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Input value={value} onChange={(e) => setValue(e.target.value)} placeholder="Id do grupo (ex.: 1203...-group)"
          className="max-w-sm bg-secondary/30 border-border/50" aria-label="Id do grupo de atendimento" />
        <Button variant="outline" onClick={() => search.mutate()} disabled={search.isPending} className="gap-2">
          {search.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
          Buscar grupos
        </Button>
        <Button onClick={() => save.mutate(value.trim())} disabled={!changed || save.isPending}>Salvar</Button>
      </div>
      {current && <p className="text-xs text-muted-foreground">Selecionado: {current.name}</p>}
      {groups && groups.length > 0 && (
        <ul className="grid gap-1 sm:grid-cols-2">
          {groups.map((g) => (
            <li key={g.id}>
              <button type="button" onClick={() => setValue(g.id)}
                className={cn("w-full text-left text-sm rounded-lg border px-3 py-2 hover:bg-secondary/50",
                  g.id === value ? "border-primary bg-primary/5" : "border-border/50")}>
                <span className="font-medium">{g.name}</span>
                <span className="block text-xs text-muted-foreground truncate">{g.id}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
