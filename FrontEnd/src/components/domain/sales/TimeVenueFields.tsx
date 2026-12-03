import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { TimeVenue } from "@/lib/quoteForms";

interface Props {
  /** Prefixo dos ids dos campos (um por modo da calculadora). */
  idPrefix: string;
  value: TimeVenue;
  onChange: (patch: Partial<TimeVenue>) => void;
}

/** Horário e local do evento na locação de porta e no produto único (no corporativo e no social eles ficam junto
 * das datas, em EventFormFields). Todos opcionais; o PDF mostra "a definir" no que ficar vazio. */
export function TimeVenueFields({ idPrefix, value, onChange }: Props) {
  const id = (name: string) => `${idPrefix}-${name}`;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-3">
        <div className="space-y-1 flex-1 min-w-[10.5rem]">
          <Label htmlFor={id("hora-inicio")} className="text-xs whitespace-nowrap">Início do evento (opcional)</Label>
          <Input id={id("hora-inicio")} type="time" value={value.start_time}
            onChange={(e) => onChange({ start_time: e.target.value })} />
        </div>
        <div className="space-y-1 flex-1 min-w-[10.5rem]">
          <Label htmlFor={id("hora-fim")} className="text-xs whitespace-nowrap">Término do evento (opcional)</Label>
          <Input id={id("hora-fim")} type="time" value={value.end_time} disabled={!value.start_time}
            onChange={(e) => onChange({ end_time: e.target.value })} />
        </div>
      </div>
      <div className="space-y-1">
        <Label htmlFor={id("local")} className="text-xs">Local do evento (opcional)</Label>
        <Input id={id("local")} value={value.venue} maxLength={100} placeholder="Ex.: Chácara Boa Vista, Goiânia"
          onChange={(e) => onChange({ venue: e.target.value })} />
      </div>
    </div>
  );
}
