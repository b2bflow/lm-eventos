import { Checkbox } from "@/components/ui/checkbox";
import { Section } from "./CalcFields";

/** Linha da página de orçamento do PDF que pode ser marcada ou desmarcada (backend: sales proposal_pdf
 * build_pdf_context, devolvida na prévia como `pdf_lines`). */
export interface PdfLine {
  group: "info" | "equipe" | "incluso" | "nao_incluso";
  /** "grupo.chave", a mesma de `inputs.pdf_lines`. */
  key: string;
  text: string;
  /** Marcada pela regra (o que o PDF mostraria sem mexer). */
  default: boolean;
  selected: boolean;
}

const GROUPS: [PdfLine["group"], string][] = [
  ["info", "Cabeçalho e condições"],
  ["equipe", "Equipe"],
  ["incluso", "Incluso"],
  ["nao_incluso", "Não está incluso"],
];

interface Props {
  lines: PdfLine[];
  /** O que a pessoa mudou (chave → vai ou não no PDF); o resto segue a regra. */
  choices: Record<string, boolean>;
  onChange: (choices: Record<string, boolean>) => void;
}

/** Escolhe o que aparece na página de orçamento do PDF: incluso, não incluso, equipe, local, horário e condições.
 * Itens e total vêm da calculadora e sempre aparecem. */
export function PdfLinesSection({ lines, choices, onChange }: Props) {
  const checked = (line: PdfLine) => choices[line.key] ?? line.default;
  const toggle = (line: PdfLine, value: boolean) => {
    const next = { ...choices };
    // Só guarda o que difere da regra: se a proposta mudar (ex.: entra forração), o padrão acompanha
    if (value === line.default) delete next[line.key];
    else next[line.key] = value;
    onChange(next);
  };
  const changed = lines.some((line) => line.key in choices);

  return (
    <Section title="O que aparece no PDF"
      action={changed && (
        <button type="button" className="text-xs text-muted-foreground hover:text-foreground" onClick={() => onChange({})}>
          Voltar ao padrão
        </button>
      )}>
      <p className="text-xs text-muted-foreground -mt-1 mb-3">
        Página de orçamento: marque o que deve aparecer e desmarque o que não deve. Itens e total sempre aparecem.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-4">
        {GROUPS.map(([group, title]) => {
          const items = lines.filter((line) => line.group === group);
          if (!items.length) return null;
          return (
            <fieldset key={group} className="space-y-1.5 min-w-0">
              <legend className="text-xs font-medium text-foreground mb-1.5">{title}</legend>
              {items.map((line) => {
                const id = `pdf-${line.key}`;
                return (
                  <div key={line.key} className="flex items-start gap-2">
                    <Checkbox id={id} checked={checked(line)} onCheckedChange={(v) => toggle(line, v === true)}
                      className="mt-0.5 shrink-0" />
                    <label htmlFor={id} title={line.text}
                      className="text-sm leading-snug cursor-pointer line-clamp-2 min-w-0 break-words">
                      {line.text}
                    </label>
                  </div>
                );
              })}
            </fieldset>
          );
        })}
      </div>
    </Section>
  );
}
