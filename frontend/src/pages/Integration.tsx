import { useState } from "react";
import { api, fmtDate } from "../api";
import { ErrorNote, PageHeader, useApi } from "../components/ui";

type Ev = { id: number; at: string; direction: "in" | "out"; system: string; standard: string; kind: string; status: string; summary: string };
type Status = { fhir: { configured: boolean; url: string; reachable: boolean }; orthanc: { configured: boolean; url: string; reachable: boolean } };

function Conn({ name, s, off }: { name: string; s: Status["fhir"]; off: string }) {
  const ok = s.configured && s.reachable;
  return (
    <div className="card flex-1 p-4 text-sm">
      <div className="flex items-center justify-between">
        <span className="font-medium">{name}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${ok ? "bg-green-50 text-green-800" : "bg-slate-100 text-slate-600"}`}>
          {ok ? "● Connected" : s.configured ? "● Unreachable" : "○ Not configured"}
        </span>
      </div>
      <p className="mt-1 text-xs text-slate-500">{s.configured ? s.url : off}</p>
    </div>
  );
}

export default function Integration() {
  const [events, error, reload] = useApi(() => api.get<Ev[]>("/api/integration/events?limit=80"));
  const [status] = useApi(() => api.get<Status>("/api/integration/status"));
  const [open, setOpen] = useState<{ id: number; payload: unknown } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  async function show(id: number) {
    const e = await api.get<{ payload: unknown }>(`/api/integration/events/${id}`);
    setOpen({ id, payload: e.payload });
  }

  async function replay() {
    const r = await api.post<{ sent: number }>("/api/integration/replay-camera?n=2");
    setMsg(`Camera simulator sent ${r.sent * 2} DICOM images for ${r.sent} patients.`);
    reload();
  }

  async function syncOrders() {
    try {
      const r = await api.post<{ orders_created: number }>("/api/integration/sync-orders");
      setMsg(`${r.orders_created} new screening orders pulled from the FHIR server.`);
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  return (
    <div>
      <PageHeader title="Integration console" subtitle="Every message exchanged with the hospital's systems. RetinaFlow speaks DICOM and HL7 FHIR R4, so it sits beside any record system.">
        <button className="btn-secondary" onClick={replay}>Replay camera simulator</button>
        {status?.fhir.configured && <button className="btn-secondary" onClick={syncOrders}>Sync orders from FHIR</button>}
        <button className="btn-secondary" onClick={reload}>Refresh</button>
      </PageHeader>
      <ErrorNote error={error} />
      {msg && <div className="mb-3 rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-800 ring-1 ring-brand-100">{msg}</div>}
      {status && (
        <div className="mb-4 flex flex-col gap-3 sm:flex-row">
          <Conn name="Hospital record system (HAPI FHIR server)" s={status.fhir} off="Start docker compose to connect; messages are logged here meanwhile." />
          <Conn name="PACS (Orthanc)" s={status.orthanc} off="Start docker compose to connect; the camera simulator posts DICOM directly meanwhile." />
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
        <div className="card max-h-[75vh] divide-y divide-slate-100 overflow-y-auto">
          {events?.map((e) => (
            <button key={e.id} onClick={() => show(e.id)} className={`block w-full px-4 py-2.5 text-left text-sm hover:bg-slate-50 ${open?.id === e.id ? "bg-brand-50" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${e.direction === "in" ? "bg-sky-100 text-sky-800" : "bg-violet-100 text-violet-800"}`}>{e.direction === "in" ? "IN" : "OUT"}</span>
                  <span className="font-medium">{e.standard}</span>
                  <span className="text-slate-600">{e.kind}</span>
                </span>
                <span className="text-xs text-slate-500">{fmtDate(e.at, true)}</span>
              </div>
              <p className="mt-0.5 text-xs text-slate-600">
                <span className={e.status === "error" ? "font-semibold text-red-700" : e.status === "ok" ? "text-green-700" : "text-slate-500"}>{e.status}</span> · {e.summary}
              </p>
            </button>
          ))}
        </div>
        <div className="card sticky top-20 h-fit p-4">
          <p className="label mb-2">Raw message</p>
          {open ? (
            <pre className="max-h-[70vh] overflow-auto rounded bg-slate-900 p-3 text-xs text-slate-100">{JSON.stringify(open.payload, null, 2)}</pre>
          ) : <p className="text-sm text-slate-500">Select a message to see the DICOM header or FHIR JSON.</p>}
        </div>
      </div>
    </div>
  );
}
