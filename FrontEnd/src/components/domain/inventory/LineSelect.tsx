import { useState } from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectSeparator, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useInventoryLines } from "@/hooks/useSales";
import { MAX_LINE_LENGTH, lineKey } from "./constants";

const NEW_LINE = "__nova_linha__";

/** Dropdown de linha do estoque com "Nova linha" no fim: vira um campo de texto e Enter (ou sair do campo)
 * confirma. Nome que já existe, mesmo sem acento ou com outra caixa, escolhe a linha existente. A linha
 * nova só é gravada junto com o item ou o kit (o backend faz a mesma checagem). */
export function LineSelect({ value, onChange, disabled }: {
  value: string; onChange: (line: string) => void; disabled?: boolean;
}) {
  const { data: lines = [] } = useInventoryLines();
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState("");
  const unsaved = !!value && !lines.includes(value);

  const finish = (save: boolean) => {
    const name = draft.replace(/\s+/g, " ").trim();
    setAdding(false);
    setDraft("");
    if (!save || !name) return;
    onChange(lines.find((l) => lineKey(l) === lineKey(name)) ?? name);
  };

  if (adding) {
    return (
      <div className="flex items-center gap-1">
        <Input autoFocus value={draft} maxLength={MAX_LINE_LENGTH} placeholder="Nome da nova linha"
          aria-label="Nome da nova linha" onChange={(e) => setDraft(e.target.value)} onBlur={() => finish(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              finish(true);
            }
          }} />
        {/* mousedown sem tirar o foco: o clique cancela em vez de o blur confirmar */}
        <Button type="button" size="icon" variant="ghost" className="shrink-0 h-9 w-9" title="Cancelar nova linha"
          onMouseDown={(e) => e.preventDefault()} onClick={() => finish(false)}>
          <X className="w-4 h-4" />
        </Button>
      </div>
    );
  }

  return (
    <Select value={value} disabled={disabled} onValueChange={(next) => (next === NEW_LINE ? setAdding(true) : onChange(next))}>
      <SelectTrigger><SelectValue placeholder="Escolha a linha" /></SelectTrigger>
      <SelectContent>
        {lines.map((l) => <SelectItem key={l} value={l}>{l}</SelectItem>)}
        {unsaved && (
          <SelectItem value={value}>
            {value} <span className="ml-1 text-[11px] text-primary">nova</span>
          </SelectItem>
        )}
        <SelectSeparator />
        <SelectItem value={NEW_LINE} className="text-primary focus:text-primary">
          <span className="inline-flex items-center gap-1.5"><Plus className="w-3.5 h-3.5" /> Nova linha</span>
        </SelectItem>
      </SelectContent>
    </Select>
  );
}
