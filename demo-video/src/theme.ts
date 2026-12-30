import type React from 'react';

export const COLORS = {
  bg: '#09090B',
  surface: '#111827',
  surfaceAlt: '#18181B',
  surfaceDeep: '#0B0F17',
  border: 'rgba(255,255,255,0.08)',
  borderStrong: 'rgba(255,255,255,0.16)',
  text: '#F8FAFC',
  textMuted: '#94A3B8',
  textDim: '#64748B',
  emerald: '#10B981',
  emeraldSoft: 'rgba(16,185,129,0.14)',
  amber: '#F59E0B',
  amberSoft: 'rgba(245,158,11,0.14)',
  rose: '#F43F5E',
  roseSoft: 'rgba(244,63,94,0.14)',
  indigo: '#6366F1',
  indigoSoft: 'rgba(99,102,241,0.16)',
  cyan: '#06B6D4',
  cyanSoft: 'rgba(6,182,212,0.15)',
} as const;

export const FONTS = {
  sans: "'Inter', 'Segoe UI', system-ui, -apple-system, BlinkMacSystemFont, sans-serif",
  mono: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', Consolas, ui-monospace, monospace",
} as const;

export const TOTAL_FRAMES = 9450; // 315s = 5:15 @ 30fps
export const FPS = 30;

export interface ChapterMeta {
  index: string;
  label: string;
  scopeBadge: string;
  scopeColor: string;
  caption: string;
  start: number;
  duration: number;
  accent: string;
}

export const CHAPTERS: ChapterMeta[] = [
  {
    index: '01',
    label: 'VISION',
    scopeBadge: 'ARCHITECTURE OVERVIEW',
    scopeColor: COLORS.indigo,
    caption: 'Dental clinics lose hours across fragmented legacy tools — GFI Dental OS unifies operations behind strict AI & tenant boundaries.',
    start: 0,
    duration: 1050,
    accent: COLORS.indigo,
  },
  {
    index: '02',
    label: 'DSO GOVERNANCE',
    scopeBadge: 'IMPLEMENTED • UI PREVIEW',
    scopeColor: COLORS.cyan,
    caption: 'A same-origin Next.js BFF, HttpOnly cookies, CSRF checks, and DB-backed RBAC isolate every DSO clinic across a unified command center.',
    start: 1050,
    duration: 1200,
    accent: COLORS.cyan,
  },
  {
    index: '03',
    label: 'VOICE & TRIAGE',
    scopeBadge: 'SIMULATED • EGRESS GATED',
    scopeColor: COLORS.amber,
    caption: 'Simulated AI receptionist triage flow — external voice and LLM egress stay disabled by default until explicit clinic opt-in.',
    start: 2250,
    duration: 1200,
    accent: COLORS.indigo,
  },
  {
    index: '04',
    label: 'CLINICAL AI',
    scopeBadge: 'SIMULATED PROTOTYPE',
    scopeColor: COLORS.amber,
    caption: 'Interactive 32-tooth odontogram maps to treatment plans; radiograph diagnostics shown here are clearly labeled prototype simulations.',
    start: 3450,
    duration: 1200,
    accent: COLORS.cyan,
  },
  {
    index: '05',
    label: 'REPORTING & HANDOFF',
    scopeBadge: 'DRAFT / ADVISORY AGENTS',
    scopeColor: COLORS.amber,
    caption: 'ECAH sweeps, LangGraph corrective-RAG, and CDT claims pre-audit generate draft-only handoffs with human review required.',
    start: 4650,
    duration: 1200,
    accent: COLORS.amber,
  },
  {
    index: '06',
    label: 'RLS & OUTBOX DLQ',
    scopeBadge: 'IMPLEMENTED & VERIFIED',
    scopeColor: COLORS.emerald,
    caption: 'PostgreSQL 17 forced RLS, SKIP LOCKED outbox workers, live queue lag metrics, and single/bulk audited DLQ replay keep workflows resilient.',
    start: 5850,
    duration: 1500,
    accent: COLORS.emerald,
  },
  {
    index: '07',
    label: 'SECURITY & CI',
    scopeBadge: 'VERIFIED CI GATES',
    scopeColor: COLORS.emerald,
    caption: '191 passed tests, Ruff security lint, Bandit static analysis, live PG17 RLS isolation, and Next.js production builds gate every merge.',
    start: 7350,
    duration: 1200,
    accent: COLORS.emerald,
  },
  {
    index: '08',
    label: 'ROADMAP & CLOSE',
    scopeBadge: 'ROADMAP CLEARLY LABELED',
    scopeColor: COLORS.indigo,
    caption: 'An honest engineering foundation today with a clear roadmap toward OIDC/MFA, live clearinghouse EDI, and compliance certification.',
    start: 8550,
    duration: 900,
    accent: COLORS.indigo,
  },
];

export const cardStyle: React.CSSProperties = {
  background: 'linear-gradient(180deg, rgba(24,24,27,0.92) 0%, rgba(17,24,39,0.86) 100%)',
  border: `1px solid ${COLORS.border}`,
  borderRadius: 16,
  boxShadow: '0 24px 64px rgba(0,0,0,0.48), inset 0 1px 0 rgba(255,255,255,0.05)',
};

export const glassStyle: React.CSSProperties = {
  backgroundColor: 'rgba(13,17,26,0.78)',
  border: `1px solid ${COLORS.borderStrong}`,
  borderRadius: 14,
  backdropFilter: 'blur(12px)',
  boxShadow: '0 18px 46px rgba(0,0,0,0.45)',
};

export function sceneEnvelope(frame: number, duration: number, fadeIn = 22, fadeOut = 22): number {
  if (frame < 0 || frame > duration) return 0;
  const inAlpha = fadeIn > 0 ? Math.min(1, frame / fadeIn) : 1;
  const outAlpha = fadeOut > 0 ? Math.min(1, (duration - frame) / fadeOut) : 1;
  return Math.max(0, Math.min(inAlpha, outAlpha));
}
