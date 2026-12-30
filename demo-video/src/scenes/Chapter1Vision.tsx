import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const LEGACY_TOOLS = [
  { name: 'Legacy PMS', issue: 'Siloed patient records', x: 60, y: 30, rot: -4, color: COLORS.rose },
  { name: 'Voicemail / Desk Phone', issue: 'Missed emergency calls', x: 470, y: 12, rot: 3, color: COLORS.amber },
  { name: 'X-Ray Viewer', issue: 'Disconnected charting', x: 860, y: 42, rot: -2, color: COLORS.rose },
  { name: 'Spreadsheets & PDFs', issue: 'Manual claims & follow-ups', x: 180, y: 205, rot: 2.5, color: COLORS.amber },
  { name: 'Separate Billing Portal', issue: 'Unverified ADA/CDT coding', x: 620, y: 196, rot: -3, color: COLORS.rose },
  { name: 'Email & SMS Chains', issue: 'Zero tenant audit trail', x: 980, y: 215, rot: 3.5, color: COLORS.amber },
];

const UNIFIED_PILLARS = [
  { label: 'FastAPI Multi-Tenant Core', sub: 'JWT + DB-backed RBAC', color: COLORS.indigo },
  { label: 'Next.js 16 Same-Origin BFF', sub: 'HttpOnly cookie + CSRF', color: '#E2E8F0' },
  { label: 'PostgreSQL 17 Forced RLS', sub: 'app.current_clinic_id', color: COLORS.cyan },
  { label: 'LangGraph + Gemini Agents', sub: 'Opt-in egress gate', color: COLORS.amber },
  { label: 'Transactional Outbox + DLQ', sub: 'SKIP LOCKED recovery', color: COLORS.emerald },
];

export const Chapter1Vision: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1050, 18, 24);

  // Phase 1 (0..420): Hero title + executive vision
  // Phase 2 (390..740): Fragmented legacy dental systems scatter & show friction
  // Phase 3 (710..1050): Unified GFI Dental OS architecture pillars emerge
  const showPhase1 = frame < 440;
  const phase1Opacity = interpolate(frame, [0, 22, 390, 440], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const phase2Opacity = interpolate(frame, [400, 445, 700, 745], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const phase3Opacity = interpolate(frame, [715, 760, 1030, 1050], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const badgeSpring = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const titleSpring = spring({ frame: Math.max(0, frame - 12), fps, config: { damping: 18, stiffness: 100 } });
  const subSpring = spring({ frame: Math.max(0, frame - 28), fps, config: { damping: 18, stiffness: 100 } });

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', opacity: envelope }}>
      {/* PHASE 1: Executive Hero */}
      {showPhase1 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '0 100px 44px',
            opacity: phase1Opacity,
          }}
        >
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 12,
              padding: '10px 24px',
              borderRadius: 999,
              border: '1px solid rgba(99,102,241,0.48)',
              backgroundColor: 'rgba(99,102,241,0.14)',
              marginBottom: 30,
              opacity: badgeSpring,
              transform: `translateY(${interpolate(badgeSpring, [0, 1], [18, 0])}px)`,
            }}
          >
            <span
              style={{
                width: 9,
                height: 9,
                borderRadius: '50%',
                backgroundColor: COLORS.emerald,
                boxShadow: `0 0 12px ${COLORS.emerald}`,
              }}
            />
            <span style={{ fontFamily: FONTS.mono, fontSize: 15, fontWeight: 700, letterSpacing: '0.18em', color: '#C7D2FE' }}>
              FLAGSHIP ARCHITECTURE KEYNOTE · 05:15
            </span>
          </div>

          <h1
            style={{
              margin: 0,
              fontSize: 128,
              lineHeight: 1.02,
              fontWeight: 800,
              letterSpacing: '-0.045em',
              textAlign: 'center',
              background: 'linear-gradient(180deg, #FFFFFF 0%, #CBD5E1 100%)',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              opacity: titleSpring,
              transform: `translateY(${interpolate(titleSpring, [0, 1], [32, 0])}px)`,
            }}
          >
            GFI Dental OS
          </h1>

          <p
            style={{
              margin: '26px 0 0',
              fontSize: 34,
              color: COLORS.textMuted,
              textAlign: 'center',
              opacity: subSpring,
              transform: `translateY(${interpolate(subSpring, [0, 1], [22, 0])}px)`,
            }}
          >
            Multi-Tenant AI Operating System for Dental Clinics &amp; DSOs
          </p>

          <div style={{ marginTop: 52, display: 'flex', gap: 22 }}>
            {[
              { value: '191', label: 'Passing Automated Tests', color: COLORS.emerald },
              { value: 'PG17 RLS', label: 'Forced Tenant Isolation', color: COLORS.cyan },
              { value: '8', label: 'Keynote Chapters', color: COLORS.indigo },
            ].map((stat, idx) => {
              const s = spring({ frame: Math.max(0, frame - (60 + idx * 14)), fps, config: { damping: 18, stiffness: 110 } });
              return (
                <div
                  key={stat.label}
                  style={{
                    ...cardStyle,
                    padding: '18px 34px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 16,
                    opacity: s,
                    transform: `translateY(${interpolate(s, [0, 1], [20, 0])}px)`,
                  }}
                >
                  <span style={{ fontFamily: FONTS.mono, fontSize: 28, fontWeight: 800, color: stat.color }}>
                    {stat.value}
                  </span>
                  <span style={{ fontSize: 16, color: COLORS.textMuted, fontWeight: 500 }}>{stat.label}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* PHASE 2: Fragmented Legacy Dental Systems */}
      {frame >= 390 && frame < 755 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '72px 80px 92px',
            opacity: phase2Opacity,
          }}
        >
          <div style={{ textAlign: 'center', marginBottom: 42 }}>
            <div style={{ fontFamily: FONTS.mono, fontSize: 14, letterSpacing: '0.18em', color: COLORS.rose, fontWeight: 700, marginBottom: 10 }}>
              THE OPERATIONAL PROBLEM
            </div>
            <h2 style={{ margin: 0, fontSize: 54, fontWeight: 700, letterSpacing: '-0.03em' }}>
              Fragmented Legacy Dental Systems
            </h2>
            <p style={{ margin: '14px 0 0', fontSize: 22, color: COLORS.textMuted }}>
              Multi-location DSOs stitch together disconnected tools with no shared governance or audit spine
            </p>
          </div>

          <div style={{ position: 'relative', width: 1360, height: 370 }}>
            {/* Dashed chaos lines */}
            <svg width={1360} height={370} style={{ position: 'absolute', inset: 0 }}>
              <line x1="220" y1="90" x2="620" y2="260" stroke="rgba(244,63,94,0.35)" strokeWidth="2" strokeDasharray="6 8" />
              <line x1="630" y1="70" x2="340" y2="270" stroke="rgba(245,158,11,0.35)" strokeWidth="2" strokeDasharray="6 8" />
              <line x1="1020" y1="105" x2="770" y2="260" stroke="rgba(244,63,94,0.35)" strokeWidth="2" strokeDasharray="6 8" />
              <line x1="340" y1="265" x2="1120" y2="275" stroke="rgba(245,158,11,0.3)" strokeWidth="2" strokeDasharray="6 8" />
            </svg>

            {LEGACY_TOOLS.map((tool, idx) => {
              const s = spring({
                frame: Math.max(0, frame - (415 + idx * 14)),
                fps,
                config: { damping: 16, stiffness: 110 },
              });
              const drift = Math.sin(frame / 28 + idx) * 6;
              return (
                <div
                  key={tool.name}
                  style={{
                    ...cardStyle,
                    position: 'absolute',
                    left: tool.x,
                    top: tool.y + drift,
                    width: 320,
                    padding: '22px 24px',
                    borderColor: `${tool.color}66`,
                    transform: `rotate(${tool.rot}deg) scale(${interpolate(s, [0, 1], [0.9, 1])})`,
                    opacity: s,
                    boxShadow: `0 18px 46px rgba(0,0,0,0.5), 0 0 24px ${tool.color}22`,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 11, fontWeight: 700, letterSpacing: '0.14em', color: tool.color }}>
                      DISCONNECTED
                    </span>
                    <span style={{ width: 9, height: 9, borderRadius: '50%', backgroundColor: tool.color }} />
                  </div>
                  <div style={{ fontSize: 22, fontWeight: 700, color: COLORS.text }}>{tool.name}</div>
                  <div style={{ marginTop: 6, fontSize: 15, color: COLORS.textMuted }}>{tool.issue}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* PHASE 3: Unified OS Answer */}
      {frame >= 710 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '72px 80px 92px',
            opacity: phase3Opacity,
          }}
        >
          <div style={{ textAlign: 'center', marginBottom: 46 }}>
            <div style={{ fontFamily: FONTS.mono, fontSize: 14, letterSpacing: '0.18em', color: COLORS.emerald, fontWeight: 700, marginBottom: 10 }}>
              THE UNIFIED ARCHITECTURE
            </div>
            <h2 style={{ margin: 0, fontSize: 54, fontWeight: 700, letterSpacing: '-0.03em' }}>
              One Governed AI Operating Spine
            </h2>
            <p style={{ margin: '14px 0 0', fontSize: 22, color: COLORS.textMuted }}>
              Five production-aligned layers built cleanly in this repository
            </p>
          </div>

          <div style={{ width: 1620, display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 22 }}>
            {UNIFIED_PILLARS.map((pillar, idx) => {
              const s = spring({
                frame: Math.max(0, frame - (740 + idx * 18)),
                fps,
                config: { damping: 16, stiffness: 115 },
              });
              return (
                <div
                  key={pillar.label}
                  style={{
                    ...cardStyle,
                    padding: '28px 24px',
                    borderTop: `3px solid ${pillar.color}`,
                    opacity: s,
                    transform: `translateY(${interpolate(s, [0, 1], [32, 0])}px)`,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    minHeight: 230,
                  }}
                >
                  <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 700, color: pillar.color, letterSpacing: '0.14em' }}>
                    LAYER 0{idx + 1}
                  </span>
                  <div style={{ fontSize: 23, fontWeight: 700, lineHeight: 1.25, color: COLORS.text }}>
                    {pillar.label}
                  </div>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 13, color: COLORS.textMuted, paddingTop: 12, borderTop: `1px solid ${COLORS.border}` }}>
                    {pillar.sub}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
