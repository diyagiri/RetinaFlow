import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, type Referral } from "../api";
import { ErrorNote, PageHeader, UrgencyPill, useApi } from "../components/ui";

type Board = { columns: Record<Referral["column"], Referral[]>; counts: Record<string, number> };
const COLS: { key: Referral["column"]; label: string; hint: string; tone: string }[] = [
  { key: "overdue", label: "Overdue", hint: "14+ days, no appointment", tone: "border-t-red-600" },
  { key: "referred", label: "Referred", hint: "Waiting for a booking", tone: "border-t-amber-500" },
  { key: "booked", label: "Appointment booked", hint: "", tone: "border-t-sky-600" },
  { key: "seen", label: "Seen at eye clinic", hint: "Loop closed", tone: "border-t-green-600" },
];

function Card({ r, onDone }: { r: Referral; onDone: (msg: string) => void }) {
  const [busy, setBusy] = useState(false);
  async function act(p: Promise<unknown>, msg: string) {
    setBusy(true);
    try { await p; onDone(msg); } finally { setBusy(false); }
  }
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <Link to={`/report/${r.screening_id}`} className="font-medium hover:underline">{r.patient_name}</Link>
          <div className="text-xs text-slate-500">{r.mrn} · {r.phone}</div>
        </div>
        <UrgencyPill u={r.urgency} />
      </div>
      <p className="mt-2 text-xs text-slate-600">{r.reason}</p>
      <div className="mt-2 flex flex-wrap gap-x-3 text-xs text-slate-500">
        <span className={r.column === "overdue" ? "font-semibold text-red-700" : ""}>{r.days_since_referral} days since referral</span>
        {r.booked_for && r.status === "booked" && <span>Appointment {fmtDate(r.booked_for)}</span>}
        {r.reminders_sent > 0 && <span>{r.reminders_sent} reminder{r.reminders_sent > 1 ? "s" : ""} sent</span>}
      </div>
      {r.status !== "seen" && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {r.status === "referred" && <button disabled={busy} className="btn-secondary px-2 py-1 text-xs" onClick={() => act(api.patch(`/api/referrals/${r.id}`, { status: "booked" }), `${r.patient_name}: appointment booked.`)}>Mark booked</button>}
          <button disabled={busy} className="btn-secondary px-2 py-1 text-xs" onClick={() => act(api.patch(`/api/referrals/${r.id}`, { status: "seen" }), `${r.patient_name}: seen at the eye clinic.`)}>Mark seen</button>
          <button disabled={busy} className="btn-secondary px-2 py-1 text-xs" onClick={() => act(api.post(`/api/referrals/${r.id}/remind`), `Reminder sent to ${r.patient_name} (see the patient phone).`)}>Send reminder</button>
        </div>
      )}
    </div>
  );
}

export default function Referrals() {
  const [board, error, reload] = useApi(() => api.get<Board>("/api/referrals"));
  const [msg, setMsg] = useState<string | null>(null);

  async function runJob() {
    const r = await api.post<{ reminders_sent: number; coordinator_alerts: number }>("/api/referrals/run-reminders");
    setMsg(`Daily job: ${r.reminders_sent} automatic reminders sent, ${r.coordinator_alerts} new overdue alerts.`);
    reload();
  }

  return (
    <div>
      <PageHeader title="Referral tracker" subtitle="Every patient who needs the eye clinic stays here until they are seen. Reminder after 7 days, overdue alert after 14.">
        <button className="btn-secondary" onClick={runJob}>Run daily reminder job</button>
        <a className="btn-secondary" href="/api/referrals/export.csv">Export CSV</a>
      </PageHeader>
      <ErrorNote error={error} />
      {msg && <div className="mb-3 rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-800 ring-1 ring-brand-100">{msg}</div>}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {COLS.map((col) => (
          <section key={col.key} className={`rounded-xl border-t-4 bg-slate-100 p-3 ${col.tone}`}>
            <h2 className="flex items-baseline justify-between font-semibold">
              {col.label} <span className="text-sm tabular-nums text-slate-500">{board?.counts[col.key] ?? 0}</span>
            </h2>
            {col.hint && <p className="mb-2 text-xs text-slate-500">{col.hint}</p>}
            <div className="space-y-2">
              {board?.columns[col.key].map((r) => <Card key={r.id} r={r} onDone={(m) => { setMsg(m); reload(); }} />)}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
