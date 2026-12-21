import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { ErrorNote, PageHeader, useApi } from "../components/ui";

type Dash = {
  window_days: number;
  screened: number;
  signed: number;
  awaiting_review: number;
  technical_failure_rate: number;
  photos_flagged_at_capture: number;
  referable: number;
  funnel: { stage: string; count: number }[];
  overdue: number;
  follow_up_rate: number | null;
  follow_up_rate_30d: number | null;
  median_hours_to_result: number | null;
  median_hours_to_result_urgent: number | null;
  doctor_ai_agreement: number | null;
  batch_signed_share: number;
  reading_hours_saved: number;
  assumptions: { minutes_per_full_read: number; minutes_per_batch_read: number };
  weekly: { week: string; screened: number; referable: number }[];
  grade_distribution: { grade: string; count: number }[];
};

// Categorical slots 1-2 of the dataviz reference palette (validated, light mode)
const SERIES_1 = "#257de0";
const SERIES_2 = "#f47230";
const AXIS = { fontSize: 12, fill: "#475569" };
const pct = (x: number | null) => (x === null ? "–" : `${Math.round(x * 100)}%`);

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="card p-4">
      <p className="label">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{value}</p>
      {note && <p className="mt-0.5 text-xs text-slate-500">{note}</p>}
    </div>
  );
}

export default function Dashboard() {
  const [days, setDays] = useState(60);
  const [d, error] = useApi(() => api.get<Dash>(`/api/dashboard?days=${days}`), [days]);
  const [table, setTable] = useState(false);

  return (
    <div>
      <PageHeader title="Program dashboard" subtitle="Outcomes of the screening program, not just activity.">
        <select aria-label="Time range" value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm">
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={60}>Last 60 days</option>
        </select>
        <button className="btn-secondary" onClick={() => setTable((t) => !t)}>{table ? "Show charts" : "Show as table"}</button>
      </PageHeader>
      <ErrorNote error={error} />
      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Patients screened" value={String(d.screened)} note={`${d.awaiting_review} waiting for the doctor`} />
            <Tile label="Referred patients seen" value={pct(d.follow_up_rate_30d ?? d.follow_up_rate)} note={`${d.overdue} overdue · published baseline 12-52%`} />
            <Tile label="Median time to result" value={d.median_hours_to_result === null ? "–" : `${d.median_hours_to_result} h`} note={`Urgent cases: ${d.median_hours_to_result_urgent ?? "–"} h · baseline up to 7 days`} />
            <Tile label="Technical failures" value={pct(d.technical_failure_rate)} note={`${d.photos_flagged_at_capture} photos flagged at capture`} />
            <Tile label="Doctor agrees with AI" value={pct(d.doctor_ai_agreement)} note="Tracked to catch over-trust or drift" />
            <Tile label="Signed as batch normals" value={pct(d.batch_signed_share)} />
            <Tile label="Reading time saved" value={`${d.reading_hours_saved} h`}
              note={`Assumes ${d.assumptions.minutes_per_full_read} min per full read, ${d.assumptions.minutes_per_batch_read} min per batch confirm`} />
            <Tile label="Referable patients" value={String(d.referable)} />
          </div>

          {table ? (
            <div className="card mt-5 overflow-x-auto p-4 text-sm">
              <table className="w-full">
                <thead className="text-left text-xs uppercase text-slate-500"><tr><th>Week starting</th><th>Screened</th><th>Referable</th></tr></thead>
                <tbody>{d.weekly.map((w) => <tr key={w.week} className="border-t border-slate-100"><td className="py-1">{w.week}</td><td>{w.screened}</td><td>{w.referable}</td></tr>)}</tbody>
              </table>
              <table className="mt-4 w-full">
                <thead className="text-left text-xs uppercase text-slate-500"><tr><th>Stage</th><th>Patients</th></tr></thead>
                <tbody>{d.funnel.map((f) => <tr key={f.stage} className="border-t border-slate-100"><td className="py-1">{f.stage}</td><td>{f.count}</td></tr>)}</tbody>
              </table>
            </div>
          ) : (
            <div className="mt-5 grid gap-5 lg:grid-cols-2">
              <section className="card p-4">
                <h2 className="mb-1 font-semibold">From screening to the eye clinic</h2>
                <p className="mb-3 text-xs text-slate-500">Each stage is where patients are usually lost.</p>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={d.funnel} layout="vertical" margin={{ left: 30, right: 30 }}>
                    <CartesianGrid horizontal={false} stroke="#e2e8f0" />
                    <XAxis type="number" tick={AXIS} allowDecimals={false} />
                    <YAxis type="category" dataKey="stage" tick={AXIS} width={130} />
                    <Tooltip cursor={{ fill: "#f1f5f9" }} />
                    <Bar dataKey="count" name="Patients" fill={SERIES_1} radius={[0, 4, 4, 0]} barSize={22} label={{ position: "right", fontSize: 12, fill: "#334155" }} />
                  </BarChart>
                </ResponsiveContainer>
              </section>
              <section className="card p-4">
                <h2 className="mb-1 font-semibold">Weekly volume</h2>
                <p className="mb-3 text-xs text-slate-500">Patients screened and those with referable disease.</p>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={d.weekly} barGap={2}>
                    <CartesianGrid vertical={false} stroke="#e2e8f0" />
                    <XAxis dataKey="week" tick={AXIS} />
                    <YAxis tick={AXIS} allowDecimals={false} />
                    <Tooltip cursor={{ fill: "#f1f5f9" }} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="screened" name="Screened" fill={SERIES_1} radius={[4, 4, 0, 0]} />
                    <Bar dataKey="referable" name="Referable" fill={SERIES_2} radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </section>
              <section className="card p-4 lg:col-span-2">
                <h2 className="mb-3 font-semibold">Signed grades (worse eye)</h2>
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={d.grade_distribution}>
                    <CartesianGrid vertical={false} stroke="#e2e8f0" />
                    <XAxis dataKey="grade" tick={AXIS} />
                    <YAxis tick={AXIS} allowDecimals={false} />
                    <Tooltip cursor={{ fill: "#f1f5f9" }} />
                    <Bar dataKey="count" name="Patients" fill={SERIES_1} radius={[4, 4, 0, 0]} barSize={48} />
                  </BarChart>
                </ResponsiveContainer>
              </section>
            </div>
          )}
          <p className="mt-4 text-xs text-slate-500">All numbers come from the simulated hospital in this demo. Baselines are from the published studies cited on the welcome screen.</p>
        </>
      )}
    </div>
  );
}
