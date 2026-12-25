import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { Category, Urgency } from "../api";
import { glide } from "../glide";

// Urgency colours are always paired with a text label (works for colour-blind users).
const CAT: Record<Category, { label: string; cls: string; dot: string }> = {
  urgent: { label: "Urgent", cls: "bg-red-50 text-red-800 ring-red-200", dot: "bg-red-600" },
  review: { label: "Needs review", cls: "bg-amber-50 text-amber-900 ring-amber-200", dot: "bg-amber-500" },
  normal: { label: "Confident normal", cls: "bg-green-50 text-green-800 ring-green-200", dot: "bg-green-600" },
  ungradable: { label: "Ungradable", cls: "bg-slate-100 text-slate-700 ring-slate-300", dot: "bg-slate-500" },
};

/** The mark is an iris: a ring of fibres around an open pupil. */
export function Logo({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
      <circle cx="16" cy="16" r="10.5" fill="none" stroke="currentColor" strokeWidth="8" strokeDasharray="1.5 1.249" />
      <circle cx="16" cy="16" r="15" fill="none" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  );
}

export function CategoryBadge({ cat }: { cat: Category | null }) {
  if (!cat) return null;
  const c = CAT[cat];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${c.cls}`}>
      <span className={`h-2 w-2 rounded-full ${c.dot}`} />
      {c.label}
    </span>
  );
}

const URG: Record<Urgency, string> = {
  urgent: "bg-red-700 text-white",
  "1_month": "bg-orange-600 text-white",
  "6_months": "bg-amber-500 text-amber-950",
  "12_months": "bg-green-700 text-white",
};
const URG_SHORT: Record<Urgency, string> = { urgent: "Urgent", "1_month": "1 month", "6_months": "6 months", "12_months": "12 months" };

export function UrgencyPill({ u }: { u: Urgency }) {
  return <span className={`whitespace-nowrap rounded px-2 py-0.5 text-xs font-semibold ${URG[u]}`}>{URG_SHORT[u]}</span>;
}

export function QualityBadge({ label }: { label: string }) {
  const good = label === "Good";
  const cataract = label.startsWith("Possible cataract");
  const cls = good ? "bg-green-50 text-green-800 ring-green-200" : cataract ? "bg-violet-50 text-violet-800 ring-violet-200" : "bg-red-50 text-red-800 ring-red-200";
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${cls}`}>
      {good ? "✓" : "!"} {label}
    </span>
  );
}

export function AiTag() {
  return <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-xs font-medium text-indigo-700 ring-1 ring-indigo-200">AI suggestion</span>;
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-3xl font-light tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-600">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">{children}</div>;
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 ring-1 ring-red-200">{error}</div>;
}

/** Load data from the API; returns [data, error, reload, reloadGliding]. The last one moves named elements into place. */
export function useApi<T>(load: () => Promise<T>, deps: unknown[] = []): [T | null, string | null, () => void, () => Promise<void>] {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(() => {
    load().then((d) => { setData(d); setError(null); }).catch((e: Error) => setError(e.message));
  }, deps);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const runGliding = useCallback(() =>
    load().then((d) => glide(() => { setData(d); setError(null); })).catch((e: Error) => setError(e.message)), deps);
  useEffect(run, [run]);
  return [data, error, run, runGliding];
}

export function ProbBar({ probs, labels }: { probs: number[]; labels: string[] }) {
  return (
    <div className="space-y-1">
      {probs.map((p, i) => (
        <div key={i} className="flex items-center gap-2 text-xs">
          <span className="w-28 shrink-0 text-slate-600">{labels[i]}</span>
          <div className="h-2 flex-1 rounded-full bg-slate-100">
            <div className="h-2 rounded-full bg-indigo-500" style={{ width: `${Math.max(p * 100, 1)}%` }} />
          </div>
          <span className="w-9 text-right tabular-nums text-slate-700">{Math.round(p * 100)}%</span>
        </div>
      ))}
    </div>
  );
}
