import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, type Message, type Referral } from "../api";
import PhonePanel from "../components/PhonePanel";
import { ErrorNote, PageHeader, UrgencyPill, useApi } from "../components/ui";

type Board = { columns: Record<Referral["column"], Referral[]>; counts: Record<string, number> };
const COLS: { key: Referral["column"]; label: string; hint: string; empty: string }[] = [
  { key: "overdue", label: "Overdue", hint: "14 days or more without a booking", empty: "Nobody is overdue" },
  { key: "referred", label: "Referred", hint: "Waiting for a booking", empty: "Nobody is waiting" },
  { key: "booked", label: "Booked", hint: "Has an appointment", empty: "No appointments" },
  { key: "seen", label: "Seen", hint: "Reached the eye clinic", empty: "Nobody yet" },
];
const days = (n: number) => (n === 0 ? "today" : n === 1 ? "1 day ago" : `${n} days ago`);

function cardLine(r: Referral) {
  if (r.status === "seen") return `Seen ${fmtDate(r.seen_at)}`;
  if (r.status === "booked") return `Appointment ${fmtDate(r.booked_for)}`;
  return `Referred ${days(r.days_since_referral)}${r.reminders_sent ? `, ${r.reminders_sent} reminder${r.reminders_sent > 1 ? "s" : ""}` : ""}`;
}

type Step = { text: string; when?: string; done: boolean; alert?: boolean };

function timeline(r: Referral, messages: Message[]): Step[] {
  const reminders = messages
    .filter((m) => m.kind === "reminder" && m.created_at >= r.created_at)
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const steps: Step[] = [{ text: "Referred to the eye clinic", when: fmtDate(r.created_at), done: true }];
  reminders.forEach((m) => steps.push({ text: `Reminder sent by ${m.channel === "sms" ? "SMS" : "WhatsApp"}`, when: fmtDate(m.created_at), done: true }));
  if (r.column === "overdue") steps.push({ text: `Overdue: ${r.days_since_referral} days without a booking`, done: true, alert: true });
  if (r.booked_for || r.status !== "seen") steps.push({ text: "Appointment booked", when: r.booked_for ? `for ${fmtDate(r.booked_for)}` : undefined, done: !!r.booked_for });
  steps.push({ text: "Seen at the eye clinic", when: r.seen_at ? fmtDate(r.seen_at) : undefined, done: r.status === "seen" });
  return steps;
}

/** One patient's story, over the board. Sending a reminder turns the panel into the patient's phone. */
function Drawer({ r, onClose, onMoved, onReminded }: {
  r: Referral; onClose: () => void; onMoved: (text: string) => Promise<void>; onReminded: () => void;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [phone, setPhone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const panel = useRef<HTMLElement>(null);

  useEffect(() => {
    api.get<Message[]>(`/api/messages?limit=50&patient_id=${r.patient_id}`).then(setMessages).catch((e: Error) => setErr(e.message));
  }, [r.patient_id, r.reminders_sent]);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    return () => before?.focus({ preventScroll: true });
  }, []);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setErr(null);
    try { await work(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  const move = (status: "booked" | "seen") => act(async () => {
    await api.patch(`/api/referrals/${r.id}`, { status });
    await onMoved(status === "booked" ? `${r.patient_name} has an appointment.` : `${r.patient_name} was seen at the eye clinic.`);
  });
  const remind = () => act(async () => {
    await api.post(`/api/referrals/${r.id}/remind`);
    setPhone(true);
    onReminded();
  });

  return (
    <>
      <div className="fixed inset-0 z-30 bg-mist/60" onClick={onClose} aria-hidden="true" />
      <aside ref={panel} role="dialog" aria-label={r.patient_name} tabIndex={-1} onKeyDown={(e) => e.key === "Escape" && onClose()}
        className="drawer fixed inset-y-0 right-0 z-40 flex w-full max-w-[440px] flex-col overflow-y-auto border-l border-slate-300 bg-white p-7 outline-none">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-3xl font-light tracking-tight">{r.patient_name}</h2>
            <p className="mt-1 text-sm text-slate-600">{r.mrn} · {r.phone}</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="btn-secondary h-11 w-11 shrink-0 p-0">
            <svg viewBox="0 0 16 16" className="h-4 w-4" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="1.6" /></svg>
          </button>
        </div>
        {phone ? (
          <div className="rise my-6 flex flex-1 justify-center"><PhonePanel patientId={r.patient_id} /></div>
        ) : (
          <div className="flex-1">
            <div className="my-5 flex items-start gap-3 text-sm"><UrgencyPill u={r.urgency} /><p>{r.reason}</p></div>
            <ol>
              {timeline(r, messages).map((s, i, all) => (
                <li key={`${s.text}-${i}`} className="relative flex gap-4 pb-6">
                  {i < all.length - 1 && <span className={`absolute left-[6px] top-3 h-full w-px ${all[i + 1].done ? "bg-ink" : "bg-slate-300"}`} />}
                  <span className={`relative mt-1.5 h-[13px] w-[13px] shrink-0 rounded-full border-2 ${s.alert ? "border-red-700 bg-red-700" : s.done ? "border-ink bg-ink" : "border-slate-400 bg-white"}`} />
                  <span className={s.alert ? "font-medium text-red-800" : s.done ? "" : "text-slate-600"}>
                    {s.text}{s.when && <span className="block text-sm text-slate-600">{s.when}</span>}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}
        <ErrorNote error={err} />
        <div className="flex flex-wrap gap-2">
          {r.status === "referred" && <button className={phone ? "btn-primary" : "btn-secondary order-2"} disabled={busy} onClick={() => move("booked")}>Mark booked</button>}
          {r.status === "booked" && <button className="btn-primary" disabled={busy} onClick={() => move("seen")}>Mark seen</button>}
          {r.status !== "seen" && !phone && <button className={r.status === "referred" ? "btn-primary order-1" : "btn-secondary"} disabled={busy} onClick={remind}>Send reminder</button>}
          {r.status === "referred" && !phone && <button className="btn-secondary order-3" disabled={busy} onClick={() => move("seen")}>Mark seen</button>}
          {phone && <button className="btn-secondary" onClick={() => setPhone(false)}>Back to timeline</button>}
          {!phone && <Link className="btn-secondary order-4" to={`/report/${r.screening_id}`}>Open report</Link>}
        </div>
      </aside>
    </>
  );
}

export default function Referrals() {
  const [board, error, reload, reloadGliding] = useApi(() => api.get<Board>("/api/referrals"));
  const [msg, setMsg] = useState<string | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const [moved, setMoved] = useState<number | null>(null);
  const open = board && Object.values(board.columns).flat().find((r) => r.id === openId);

  async function runJob() {
    try {
      const r = await api.post<{ reminders_sent: number; coordinator_alerts: number }>("/api/referrals/run-reminders");
      setMsg(`Daily job: ${r.reminders_sent} automatic reminders sent, ${r.coordinator_alerts} new overdue alerts.`);
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  return (
    <div>
      <PageHeader title="Referral tracker" subtitle="Every patient who needs the eye clinic stays here until they are seen. Reminder after 7 days, overdue alert after 14.">
        <button className="btn-secondary" onClick={runJob}>Run daily reminder job</button>
        <a className="btn-secondary" href="/api/referrals/export.csv">Export CSV</a>
      </PageHeader>
      <ErrorNote error={error} />
      {msg && <div role="status" key={msg} className="rise mb-3 rounded-2xl bg-ink px-5 py-3 text-white">{msg}</div>}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {COLS.map((col) => (
          <section key={col.key} className={`rounded-2xl border-t-[5px] bg-white/70 p-3 ${col.key === "overdue" ? "border-t-ink" : "border-t-slate-300"}`}>
            <h2 className="flex items-baseline justify-between px-1 text-lg font-medium">
              {col.label} <span className="text-2xl font-light tabular-nums">{board?.counts[col.key] ?? 0}</span>
            </h2>
            <p className="mb-3 px-1 text-sm text-slate-600">{col.hint}</p>
            <div className="space-y-2">
              {board?.columns[col.key].map((r) => (
                <button key={r.id} onClick={() => setOpenId(r.id)} style={{ viewTransitionName: `referral-${r.id}` }}
                  className={`block w-full rounded-xl border px-4 py-3 text-left transition hover:border-brand-600 ${col.key === "overdue" ? "border-brand-700 bg-brand-700 text-white hover:bg-brand-800" : "bg-white"} ${moved === r.id ? "border-ink ring-2 ring-ink" : "border-slate-200"}`}>
                  <span className="flex items-start justify-between gap-2"><span className="font-medium">{r.patient_name}</span><UrgencyPill u={r.urgency} /></span>
                  <span className={`text-sm ${col.key === "overdue" ? "text-white" : "text-slate-600"}`}>{cardLine(r)}</span>
                </button>
              ))}
              {board?.columns[col.key].length === 0 && <p className="rounded-xl border border-dashed border-slate-400 px-4 py-4 text-sm text-slate-600">{col.empty}</p>}
            </div>
          </section>
        ))}
      </div>
      {open && (
        <Drawer key={open.id} r={open} onClose={() => setOpenId(null)} onReminded={reload}
          onMoved={async (text) => { setOpenId(null); setMoved(open.id); setMsg(text); await reloadGliding(); }} />
      )}
    </div>
  );
}
