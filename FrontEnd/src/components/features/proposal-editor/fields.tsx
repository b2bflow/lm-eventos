import { useEffect, useRef, useState } from "react";
import { COLOR_SWATCHES } from "./editorHooks";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";

export function FieldRow({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("space-y-1", className)}>
      <Label className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</Label>
      {children}
    </div>
  );
}

export function NumberField({
  label, value, onBegin, onValue, step = 1, min, max, suffix, className,
}: {
  label: string; value: number; onBegin: () => void; onValue: (v: number) => void; step?: number; min?: number;
  max?: number; suffix?: string; className?: string;
}) {
  const [text, setText] = useState(String(value));
  const focused = useRef(false);
  useEffect(() => {
    if (!focused.current) setText(String(Math.round(value * 100) / 100));
  }, [value]);
  return (
    <FieldRow label={label} className={className}>
      <div className="relative">
        <Input
          type="number"
          inputMode="decimal"
          step={step}
          min={min}
          max={max}
          value={text}
          className="h-8 pr-7 text-sm"
          onFocus={() => {
            focused.current = true;
            onBegin();
          }}
          onBlur={() => {
            focused.current = false;
            setText(String(Math.round(value * 100) / 100));
          }}
          onChange={(e) => {
            setText(e.target.value);
            const number = Number(e.target.value.replace(",", "."));
            if (e.target.value.trim() !== "" && Number.isFinite(number)) {
              onValue(Math.min(max ?? Infinity, Math.max(min ?? -Infinity, number)));
            }
          }}
        />
        {suffix && <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[11px] text-muted-foreground">{suffix}</span>}
      </div>
    </FieldRow>
  );
}

export function ColorField({
  label, value, onChange, allowNone = false,
}: { label: string; value: string | null; onChange: (v: string | null) => void; allowNone?: boolean }) {
  const [text, setText] = useState(value ?? "");
  useEffect(() => setText(value ?? ""), [value]);
  return (
    <FieldRow label={label}>
      <div className="flex items-center gap-2">
        <label className="relative h-8 w-8 shrink-0 cursor-pointer overflow-hidden rounded-md border border-border"
               style={{ background: value ?? "transparent" }} title="Escolher cor">
          {!value && <span className="absolute inset-0 bg-[linear-gradient(45deg,transparent_45%,#ef4444_45%,#ef4444_55%,transparent_55%)]" />}
          <input type="color" className="absolute inset-0 h-full w-full cursor-pointer opacity-0" value={value ?? "#FFFFFF"}
                 onChange={(e) => onChange(e.target.value.toUpperCase())} />
        </label>
        <Input
          value={text}
          placeholder={allowNone ? "sem cor" : "#FFFFFF"}
          className="h-8 font-mono text-xs uppercase"
          onChange={(e) => {
            const next = e.target.value.trim();
            setText(next);
            if (/^#[0-9a-fA-F]{6}$/.test(next)) onChange(next.toUpperCase());
            else if (allowNone && next === "") onChange(null);
          }}
        />
      </div>
      <div className="flex flex-wrap gap-1 pt-1">
        {allowNone && (
          <button type="button" title="Sem cor" onClick={() => onChange(null)}
                  className="relative h-5 w-5 rounded border border-border bg-[linear-gradient(45deg,transparent_45%,#ef4444_45%,#ef4444_55%,transparent_55%)]" />
        )}
        {COLOR_SWATCHES.map((color) => (
          <button key={color} type="button" title={color} onClick={() => onChange(color)}
                  className={cn("h-5 w-5 rounded border border-border", value === color && "ring-2 ring-primary ring-offset-1")}
                  style={{ background: color }} />
        ))}
      </div>
    </FieldRow>
  );
}

export function SwitchRow({ label, hint, checked, onChange }: {
  label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-3 py-1">
      <span className="text-sm leading-tight">
        {label}
        {hint && <span className="block text-[11px] text-muted-foreground">{hint}</span>}
      </span>
      <Switch checked={checked} onCheckedChange={onChange} className="mt-0.5 scale-90" />
    </label>
  );
}

export function Section({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="space-y-3 border-b border-border/60 px-4 py-4 last:border-b-0">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-foreground/80">{title}</h4>
        {aside}
      </div>
      {children}
    </section>
  );
}
