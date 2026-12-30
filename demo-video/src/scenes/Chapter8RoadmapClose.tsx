import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const ROADMAP = [
  { status: 'TODAY · VERIFIED', color: COLORS.emerald, title: 'Multi-Tenant Core & Reliability', items: ['FastAPI + Next.js 16 BFF + CSRF', 'PostgreSQL 17 Forced RLS', 'Outbox Worker + DLQ Replay API/UI', '191 passed tests + CI gates'] },
  { status: 'ROADMAP · NEXT', color: COLORS.cyan, title: 'Enterprise Auth & Scale', items: ['Distributed Redis rate limiting', 'SSO / OIDC & MFA enrollment', 'HNSW/IVFFlat pgvector tuning', 'Live docker compose boot in CI'] },
  { status: 'ROADMAP · FUTURE', color: COLORS.indigo, title: 'Clinical & Compliance Certification', items: ['Live payer clearinghouse EDI', 'Opt-in live AI/voice evals', 'Penetration testing & BAA review', 'HIPAA / DPDP readiness audit'] },
];

export const Chapter8RoadmapClose: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 900, 22, 32);

  // Phase 1 (0..480): Enterprise roadmap clearly distinguishing Today vs Roadmap
  // Phase 2 (450..900): Executive closing card
  const phase1Opacity = interpolate(frame, [0, 22, 440, 490], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const phase2Opacity = interpolate(frame, [460, 510, 875, 900], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const closeSpring = spring({ frame: Math.max(0, frame - 465), fps, config: { damping: 16, stiffness: 105 } });

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', opacity: envelope }}>
      {/* Phase 1: Roadmap */}
      {frame < 500 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '74px 72px 88px',
            opacity: phase1Opacity,
          }}
        >
          <div style={{ textAlign: 'center', marginBottom: 44 }}>
            <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.indigo, fontWeight: 700, marginBottom: 10 }}>
              PLATFORM VISION &amp; ENTERPRISE ROADMAP
            </div>
            <h2 style={{ margin: 0, fontSize: 54, fontWeight: 700, letterSpacing: '-0.03em' }}>
              Honest Scope Today. Clear Path to DSO Scale.
            </h2>
          </div>

          <div style={{ width: 1700, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 28 }}>
            {ROADMAP.map((col, idx) => {
              const s = spring({ frame: Math.max(0, frame - (20 + idx * 24)), fps, config: { damping: 16, stiffness: 110 } });
              return (
                <div
                  key={col.title}
                  style={{
                    ...cardStyle,
                    padding: '32px 30px',
                    borderTop: `3px solid ${col.color}`,
                    opacity: s,
                    transform: `translateY(${interpolate(s, [0, 1], [28, 0])}px)`,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 18,
                  }}
                >
                  <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 700, letterSpacing: '0.16em', color: col.color }}>
                    {col.status}
                  </span>
                  <div style={{ fontSize: 26, fontWeight: 700, color: COLORS.text }}>{col.title}</div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 12, paddingTop: 12, borderTop: `1px solid ${COLORS.border}` }}>
                    {col.items.map((item) => (
                      <div key={item} style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 17, color: COLORS.textMuted }}>
                        <span style={{ width: 7, height: 7, borderRadius: '50%', backgroundColor: col.color, flexShrink: 0 }} />
                        <span>{item}</span>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Phase 2: Executive Close */}
      {frame >= 455 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '0 100px 60px',
            opacity: phase2Opacity,
          }}
        >
          <div
            style={{
              ...cardStyle,
              width: 1260,
              padding: '74px 86px',
              borderRadius: 28,
              textAlign: 'center',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              border: '1px solid rgba(99,102,241,0.42)',
              boxShadow: '0 36px 96px rgba(0,0,0,0.62), 0 0 80px rgba(99,102,241,0.18), 0 0 80px rgba(16,185,129,0.12)',
              transform: `scale(${interpolate(closeSpring, [0, 1], [0.95, 1])})`,
            }}
          >
            <div
              style={{
                width: 84,
                height: 84,
                borderRadius: 22,
                background: 'linear-gradient(135deg, #6366F1 0%, #06B6D4 55%, #10B981 100%)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: FONTS.mono,
                fontSize: 30,
                fontWeight: 800,
                color: '#FFFFFF',
                boxShadow: '0 0 42px rgba(99,102,241,0.52)',
                marginBottom: 30,
              }}
            >
              GF
            </div>

            <h1
              style={{
                margin: 0,
                fontSize: 60,
                fontWeight: 800,
                lineHeight: 1.12,
                letterSpacing: '-0.035em',
                background: 'linear-gradient(180deg, #FFFFFF 0%, #CBD5E1 100%)',
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent',
              }}
            >
              GFI Dental OS
            </h1>
            <p style={{ margin: '18px 0 0', fontSize: 28, color: COLORS.textMuted, fontWeight: 500 }}>
              Multi-Tenant Enterprise AI Operating System Architecture
            </p>

            <div
              style={{
                marginTop: 42,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 14,
                padding: '16px 32px',
                borderRadius: 14,
                backgroundColor: 'rgba(9,9,11,0.86)',
                border: `1px solid ${COLORS.borderStrong}`,
              }}
            >
              <svg width={24} height={24} viewBox="0 0 24 24" fill="#FFFFFF">
                <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0 0 22 12.017C22 6.484 17.522 2 12 2z" />
              </svg>
              <span style={{ fontFamily: FONTS.mono, fontSize: 23, fontWeight: 600, color: '#F8FAFC' }}>
                github.com/farooqintelligence/gfi-dental-os
              </span>
            </div>

            <div style={{ marginTop: 44, paddingTop: 24, borderTop: `1px solid ${COLORS.border}`, width: '100%', fontFamily: FONTS.mono, fontSize: 16, color: COLORS.textMuted }}>
              Python • FastAPI • Next.js 16 • PostgreSQL 17 RLS • LangGraph • Docker
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
