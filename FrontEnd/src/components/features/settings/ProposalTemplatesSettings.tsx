import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Copy, FilePlus2, Loader2, MoreVertical, Palette, Pencil, RotateCcw, Trash2 } from "lucide-react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  apiUrl, useCreateTemplate, useRenameTemplate, useResetTemplate, useSetModeTemplates, useTemplateList,
} from "@/hooks/useProposalTemplates";
import type { ApiError } from "@/services/api";
import type { TemplateSummary } from "@/components/features/proposal-editor/types";

const BLANK = "__blank__";
const errorText = (e: unknown, fallback: string) => (e as ApiError)?.response?.data?.detail || fallback;

function formatDate(iso: string | null) {
  if (!iso) return "";
  const date = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return date.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });
}

/**
 * Aba "Modelos de proposta": os modelos do PDF (os três do Canva e os criados pela LM), qual modelo cada tipo
 * de proposta usa e o botão que abre o editor visual.
 */
export function ProposalTemplatesSettings() {
  const navigate = useNavigate();
  const { data, isLoading, isError } = useTemplateList();
  const create = useCreateTemplate();
  const rename = useRenameTemplate();
  const reset = useResetTemplate();
  const setModes = useSetModeTemplates();
  const [creating, setCreating] = useState<{ name: string; from: string } | null>(null);
  const [renaming, setRenaming] = useState<{ key: string; name: string } | null>(null);
  const [resetting, setResetting] = useState<TemplateSummary | null>(null);

  if (isError) return <p className="p-8 text-center text-sm text-destructive">Não foi possível carregar os modelos.</p>;
  if (isLoading || !data) return <div className="flex justify-center p-8"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>;

  const openEditor = (key: string) => navigate(`/configuracoes/modelos/${key}`);

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-border/50 bg-background/40 p-6 shadow-sm">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold text-foreground">Modelos do PDF da proposta</h3>
            <p className="text-sm text-muted-foreground">
              Edite as páginas como no Canva: troque imagens, mude textos, mova e redimensione, e escolha quais campos
              da calculadora aparecem e onde.
            </p>
          </div>
          <Button className="gap-2" onClick={() => setCreating({ name: "", from: data.templates[0]?.key ?? BLANK })}>
            <FilePlus2 className="h-4 w-4" /> Novo modelo
          </Button>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data.templates.map((t) => (
            <div key={t.key} className="group flex flex-col overflow-hidden rounded-xl border border-border bg-card shadow-sm">
              <button type="button" onClick={() => openEditor(t.key)}
                      className="relative flex h-56 items-center justify-center overflow-hidden bg-muted" title="Abrir editor">
                {t.thumbnail
                  ? <img src={apiUrl(t.thumbnail)} alt="" loading="lazy" className="h-full object-contain transition-transform group-hover:scale-[1.03]" />
                  : <Palette className="h-10 w-10 text-muted-foreground" />}
                <span className="absolute inset-x-0 bottom-0 bg-black/60 py-1.5 text-center text-xs font-medium text-white opacity-0 transition-opacity group-hover:opacity-100">
                  Abrir editor
                </span>
              </button>
              <div className="flex flex-1 flex-col gap-2 p-4">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-semibold">{t.name}</p>
                    <p className="text-xs text-muted-foreground">
                      {t.pages} página(s) · {t.builtin ? (t.customized ? "Canva, editado" : "Padrão do Canva") : "Criado pela LM"}
                      {t.updated_at && ` · ${formatDate(t.updated_at)}${t.updated_by ? ` por ${t.updated_by}` : ""}`}
                    </p>
                  </div>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Opções de ${t.name}`}><MoreVertical className="h-4 w-4" /></Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem onClick={() => openEditor(t.key)}><Palette className="mr-2 h-4 w-4" /> Editar</DropdownMenuItem>
                      <DropdownMenuItem onClick={() => setRenaming({ key: t.key, name: t.name })}><Pencil className="mr-2 h-4 w-4" /> Renomear</DropdownMenuItem>
                      <DropdownMenuItem onClick={() => setCreating({ name: `Cópia de ${t.name}`, from: t.key })}>
                        <Copy className="mr-2 h-4 w-4" /> Duplicar
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      {t.builtin
                        ? <DropdownMenuItem disabled={!t.customized} onClick={() => setResetting(t)}><RotateCcw className="mr-2 h-4 w-4" /> Restaurar padrão</DropdownMenuItem>
                        : <DropdownMenuItem className="text-destructive" onClick={() => setResetting(t)}><Trash2 className="mr-2 h-4 w-4" /> Excluir</DropdownMenuItem>}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
                <div className="flex flex-wrap gap-1">
                  {t.modes.length
                    ? t.modes.map((m) => <Badge key={m} variant="secondary">{data.mode_labels[m] ?? m}</Badge>)
                    : <Badge variant="outline">Sem uso</Badge>}
                </div>
                <Button variant="outline" size="sm" className="mt-auto gap-2" onClick={() => openEditor(t.key)}>
                  <Palette className="h-4 w-4" /> Abrir editor
                </Button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-border/50 bg-background/40 p-6 shadow-sm">
        <h3 className="text-lg font-semibold text-foreground">Modelo de cada tipo de proposta</h3>
        <p className="mb-4 text-sm text-muted-foreground">A calculadora gera o PDF com o modelo escolhido aqui.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          {Object.entries(data.mode_labels).map(([mode, label]) => (
            <div key={mode} className="space-y-1.5">
              <Label>{label}</Label>
              <Select
                value={data.modes[mode]}
                disabled={setModes.isPending}
                onValueChange={(key) => setModes.mutate({ [mode]: key }, {
                  onSuccess: () => toast.success(`${label} agora usa "${data.templates.find((t) => t.key === key)?.name}".`),
                  onError: (e) => toast.error(errorText(e, "Não foi possível trocar o modelo.")),
                })}
              >
                <SelectTrigger aria-label={`Modelo de ${label}`}><SelectValue /></SelectTrigger>
                <SelectContent>
                  {data.templates.map((t) => (
                    <SelectItem key={t.key} value={t.key}>
                      {t.name}{data.default_modes[mode] === t.key ? " (padrão)" : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ))}
        </div>
      </section>

      <Dialog open={!!creating} onOpenChange={(open) => !open && setCreating(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Novo modelo</DialogTitle>
            <DialogDescription>Comece de uma cópia de um modelo existente ou de uma página em branco.</DialogDescription>
          </DialogHeader>
          {creating && (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="template-name">Nome</Label>
                <Input id="template-name" autoFocus value={creating.name} placeholder="Ex.: Formatura"
                       onChange={(e) => setCreating({ ...creating, name: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label>Começar de</Label>
                <Select value={creating.from} onValueChange={(from) => setCreating({ ...creating, from })}>
                  <SelectTrigger aria-label="Começar de"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={BLANK}>Página em branco</SelectItem>
                    {data.templates.map((t) => <SelectItem key={t.key} value={t.key}>Cópia de {t.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreating(null)}>Cancelar</Button>
            <Button disabled={create.isPending} onClick={() => creating && create.mutate(
              { name: creating.name.trim(), copyFrom: creating.from === BLANK ? null : creating.from },
              {
                onSuccess: (info) => {
                  setCreating(null);
                  toast.success("Modelo criado.");
                  if (info.template.key) openEditor(info.template.key);
                },
                onError: (e) => toast.error(errorText(e, "Não foi possível criar o modelo.")),
              },
            )}>
              {create.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Criar e abrir editor
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!renaming} onOpenChange={(open) => !open && setRenaming(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Renomear modelo</DialogTitle></DialogHeader>
          {renaming && (
            <Input autoFocus aria-label="Nome do modelo" value={renaming.name} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} />
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setRenaming(null)}>Cancelar</Button>
            <Button disabled={rename.isPending || !renaming?.name.trim()} onClick={() => renaming && rename.mutate(renaming, {
              onSuccess: () => {
                setRenaming(null);
                toast.success("Nome alterado.");
              },
              onError: (e) => toast.error(errorText(e, "Não foi possível renomear.")),
            })}>Salvar</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={!!resetting} onOpenChange={(open) => !open && setResetting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{resetting?.builtin ? `Restaurar "${resetting?.name}"?` : `Excluir "${resetting?.name}"?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {resetting?.builtin
                ? "O modelo volta a ser igual ao do Canva. A versão editada fica guardada em Versões anteriores, dentro do editor."
                : "Os tipos de proposta que usam este modelo voltam para o padrão do Canva."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancelar</AlertDialogCancel>
            <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                               onClick={() => resetting && reset.mutate(resetting.key, {
                                 onSuccess: () => toast.success(resetting.builtin ? "Modelo restaurado." : "Modelo excluído."),
                                 onError: (e) => toast.error(errorText(e, "Não foi possível concluir.")),
                               })}>
              {resetting?.builtin ? "Restaurar" : "Excluir"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
