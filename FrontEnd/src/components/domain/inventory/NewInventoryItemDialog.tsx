import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import api from "@/services/api";
import { BILLING_UNITS } from "./constants";
import { LineSelect } from "./LineSelect";

const empty = (line?: string, name?: string) => ({
  name: name || "", line: line || "Acessórios", billing_unit: "unidade", qty: "", owned: true, price: "",
});

export interface CreatedInventoryItem { id: string; code: string; name: string }

export function NewInventoryItemDialog({ open, onOpenChange, defaultLine, defaultName, onCreated, canEditPrice }: {
  open: boolean; onOpenChange: (open: boolean) => void; defaultLine?: string;
  /** Nome já preenchido (o que foi digitado na busca de Extras da calculadora). */
  defaultName?: string;
  onCreated: (id: string, item: CreatedInventoryItem) => void;
  /** Só a Erica (admin) define preço. */
  canEditPrice?: boolean;
}) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState(empty(defaultLine, defaultName));
  const [saving, setSaving] = useState(false);

  // Cada vez que abre, começa com a linha e o nome de quem abriu
  useEffect(() => {
    if (open) setForm(empty(defaultLine, defaultName));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const close = (next: boolean) => {
    if (!next) setForm(empty(defaultLine));
    onOpenChange(next);
  };

  const create = async () => {
    if (!form.name.trim()) return toast.error("Informe o nome do equipamento.");
    setSaving(true);
    try {
      const { data } = await api.post<CreatedInventoryItem>("/inventory/items/", {
        name: form.name, line: form.line, billing_unit: form.billing_unit, owned: form.owned,
        qty_total: form.owned && form.qty !== "" ? Math.trunc(Number(form.qty)) : null,
        ...(canEditPrice && form.price.trim() ? { sale_price: form.price } : {}),
      });
      toast.success(`${data.name} adicionado ao estoque.`);
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      // A calculadora só reconhece o item quando o catálogo volta com ele
      await queryClient.invalidateQueries({ queryKey: ["sales-catalog"] });
      close(false);
      onCreated(data.id, data);
    } catch (e) {
      toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Não foi possível criar o item.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Novo item no estoque</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1">
            <Label className="text-xs">Nome</Label>
            <Input autoFocus value={form.name} placeholder="ex.: Cubo 45, Torre 2 m, Moving head beam 230W" onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label className="text-xs">Linha</Label>
              <LineSelect value={form.line} onChange={(line) => setForm({ ...form, line })} />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Cobrança por</Label>
              <Select value={form.billing_unit} onValueChange={(billing_unit) => setForm({ ...form, billing_unit })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{BILLING_UNITS.map((u) => <SelectItem key={u} value={u}>{u}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Quantidade</Label>
              <Input type="number" min={0} value={form.qty} disabled={!form.owned} placeholder="não contado"
                onChange={(e) => setForm({ ...form, qty: e.target.value })} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Switch checked={!form.owned} onCheckedChange={(v) => setForm({ ...form, owned: !v })} />
            Terceirizado (não tem quantidade própria)
          </label>
          {canEditPrice ? (
            <div className="space-y-1">
              <Label className="text-xs">Preço de venda (R$ por {form.billing_unit === "metro" ? "peça" : form.billing_unit})</Label>
              <Input inputMode="decimal" value={form.price} placeholder="sem preço" onChange={(e) => setForm({ ...form, price: e.target.value })} />
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Item novo aparece como "sem preço" até a Erica definir o preço.</p>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => close(false)}>Cancelar</Button>
          <Button onClick={create} disabled={saving}>{saving && <Loader2 className="w-4 h-4 animate-spin" />}Adicionar</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
