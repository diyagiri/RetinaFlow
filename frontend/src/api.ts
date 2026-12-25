// Thin typed client for the RetinaFlow API.

export type Role = "technician" | "doctor" | "coordinator" | "it";

export const ROLES: Record<Role, { person: string; title: string }> = {
  technician: { person: "Priya", title: "Screening technician" },
  doctor: { person: "Dr. Rao", title: "Ophthalmologist" },
  coordinator: { person: "Anil", title: "Screening coordinator" },
  it: { person: "Hospital IT", title: "Integration" },
};

let currentRole: Role = (localStorage.getItem("rf-role") as Role) || "doctor";
export function setApiRole(r: Role) {
  currentRole = r;
  localStorage.setItem("rf-role", r);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "X-User": ROLES[currentRole].person,
    "X-Role": currentRole,
    ...(init.headers as Record<string, string>),
  };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      msg = (await res.json()).detail ?? msg;
    } catch {
      /* not JSON */
    }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T,>(p: string) => request<T>(p),
  post: <T,>(p: string, body?: unknown) =>
    request<T>(p, { method: "POST", body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined }),
  patch: <T,>(p: string, body: unknown) => request<T>(p, { method: "PATCH", body: JSON.stringify(body) }),
};

export type Quality = { label: string; score: number; gradable: boolean; issues: string[] };
export type AIResult = {
  mode: "demo" | "model";
  model: string;
  grade: number;
  grade_name: string;
  grade_probs: number[];
  p_referable: number;
  referable: boolean;
  dme_risk: number;
  p_dme: number;
  p_gradable: number;
  confidence: number;
  uncertain: boolean;
  category: Category;
  quality: Quality;
};
export type Category = "urgent" | "review" | "normal" | "ungradable";

export type ImageRow = {
  id: number;
  eye: "L" | "R";
  accepted: boolean;
  source: string;
  uploaded_at: string;
  quality_label: string;
  quality_score: number;
  quality_issues: string[];
  ai: AIResult;
  url: string;
  heatmap_url: string;
};

export type PatientLite = { id: number; name: string; mrn: string; age: number; sex: string; diabetes_years: number; hba1c: number | null };
export type Patient = PatientLite & { phone: string; language: string; village: string; diabetes_type: string };

export type EyeSummary = { image_id: number; grade: number; grade_name: string; p_referable: number; confidence: number; category: Category; quality: string; gradable: boolean };

export type Summary = {
  id: number;
  status: "ordered" | "captured" | "graded" | "signed";
  patient: PatientLite;
  ai_category: Category | null;
  ai_priority: number;
  ai_grade: number | null;
  ai_grade_name: string | null;
  eyes: Partial<Record<"L" | "R", EyeSummary>>;
  waiting_minutes: number;
  created_at: string;
  captured_at: string | null;
  graded_at: string | null;
  signed_at: string | null;
  source: string;
};

export type Prefilled = {
  final_grade_left: number | null;
  final_grade_right: number | null;
  final_dme: boolean;
  final_ungradable: boolean;
  referral_urgency: Urgency;
};
export type Urgency = "urgent" | "1_month" | "6_months" | "12_months";

export type Referral = {
  id: number;
  screening_id: number;
  patient_id: number;
  patient_name: string;
  mrn: string;
  phone: string;
  urgency: Urgency;
  urgency_label: string;
  reason: string;
  status: "referred" | "booked" | "seen";
  column: "referred" | "booked" | "seen" | "overdue";
  created_at: string;
  days_since_referral: number;
  booked_for: string | null;
  seen_at: string | null;
  reminders_sent: number;
  last_reminder_at: string | null;
  coordinator_alerted: boolean;
};

export type Case = Omit<Summary, "patient"> & {
  patient: Patient;
  images: ImageRow[];
  prefilled: Prefilled | null;
  signed: null | (Prefilled & {
    by: string;
    at: string;
    referral_label: string;
    agreed_with_ai: boolean;
    override_reason: string | null;
    note: string | null;
    report_url: string;
  });
  referral: Referral | null;
  previous: { id: number; signed_at: string; worst_grade: number | null }[];
};

export type Message = { id: number; patient_id: number; to: string; channel: string; kind: string; body: string; created_at: string };

export type ModelInfo = {
  mode: "demo" | "model";
  name: string;
  site: string;
  thresholds: Record<string, unknown>;
  metrics?: Record<string, unknown>;
};

export const GRADES = ["No DR", "Mild NPDR", "Moderate NPDR", "Severe NPDR", "Proliferative DR"];
export const URGENCY_LABEL: Record<Urgency, string> = {
  urgent: "Urgent (within 1 week)",
  "1_month": "Within 1 month",
  "6_months": "Within 6 months",
  "12_months": "Rescreen in 12 months",
};

export function referralUrgency(grade: number | null, dme: boolean, ungradable: boolean): Urgency {
  // mirrors backend app/ai/engine.py referral_urgency
  if (ungradable) return "1_month";
  if (grade === null) return "12_months";
  if (grade >= 4) return "urgent";
  if (grade === 3 || dme) return "1_month";
  if (grade === 2) return "6_months";
  return "12_months";
}

export function waited(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${Math.floor(minutes / 1440)} d`;
}

export const years = (n: number) => (n === 1 ? "1 year" : `${n} years`);

export function fmtDate(iso: string | null, withTime = false): string {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, withTime
    ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
    : { day: "numeric", month: "short", year: "numeric" });
}
