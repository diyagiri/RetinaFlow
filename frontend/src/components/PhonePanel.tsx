import { useEffect, useRef, useState } from "react";
import { api, fmtDate, type Message } from "../api";

/** Mock phone: shows the SMS / WhatsApp messages RetinaFlow would send. Nothing is really sent. */
export default function PhonePanel({ onClose, patientId }: { onClose?: () => void; patientId?: number }) {
  const [msgs, setMsgs] = useState<Message[]>([]);

  useEffect(() => {
    const load = () =>
      api.get<Message[]>(`/api/messages?limit=12${patientId ? `&patient_id=${patientId}` : ""}`).then(setMsgs).catch(() => {});
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [patientId]);

  // keep the newest message in view
  const list = useRef<HTMLDivElement>(null);
  const newest = msgs[0]?.id;
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [newest]);

  const inline = !onClose;
  return (
    <div className={inline ? "" : "fixed bottom-4 right-4 z-30"}>
      <div className="w-[300px] rounded-[2rem] border-[6px] border-slate-800 bg-slate-800 shadow-2xl">
        <div className="flex items-center justify-between rounded-t-[1.6rem] bg-slate-100 px-4 py-2 text-xs text-slate-600">
          <span>Messages {patientId ? "" : "(all patients)"}</span>
          {onClose && <button onClick={onClose} aria-label="Close phone" className="text-slate-500 hover:text-slate-900">✕</button>}
        </div>
        <div ref={list} className="h-[380px] space-y-2 overflow-y-auto rounded-b-[1.6rem] bg-[#e5ddd5] p-3">
          {msgs.length === 0 && <p className="mt-10 text-center text-xs text-slate-600">No messages yet</p>}
          {[...msgs].reverse().map((m) => (
            <div key={m.id} className="message-in max-w-[92%] rounded-lg bg-white p-2 text-[13px] leading-snug shadow-sm">
              <div className="mb-1 flex justify-between gap-2 text-[10px] uppercase tracking-wide text-slate-500">
                <span>{m.channel} → {m.to}</span>
                <span>{fmtDate(m.created_at, true)}</span>
              </div>
              {m.body}
            </div>
          ))}
        </div>
      </div>
      <p className="mt-1 text-center text-[11px] text-slate-500">Simulated · no SMS provider is used</p>
    </div>
  );
}
