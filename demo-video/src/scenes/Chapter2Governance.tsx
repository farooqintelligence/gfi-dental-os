import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const ROLES = [
  { role: 'SUPER_ADMIN', scope: 'Platform license review & fleet audit', color: COLORS.indigo },
  { role: 'TENANT_ADMIN', scope: 'Multi-clinic DSO contracts & SLA posture', color: COLORS.cyan },
  { role: 'CLINIC_ADMIN', scope: 'Approvals, policies, outbox & DLQ replay', color: COLORS.emerald },
  { role: 'DENTIST', scope: 'Clinical odontogram, drafts & treatments', color: '#E2E8F0' },
  { role: 'STAFF', scope: 'Appointments, intake & clinic scheduling', color: COLORS.amber },
  { role: 'READ_ONLY_DEMO', scope: 'Synthetic demo mode (blocked in prod)', color: COLORS.rose },
];

const TENANT_METRICS = [
  { clinic: 'Clinic #101 · Austin Flagship', status: 'VERIFIED', active: '142 published', dlq: '0', color: COLORS.emerald },
  { clinic: 'Clinic #102 · Dallas North', status: 'VERIFIED', active: '98 published', dlq: '0', color: COLORS.emerald },
  { clinic: 'Clinic #103 · Houston Heights', status: 'PENDING REVIEW', active: 'Gated', dlq: '—', color: COLORS.amber },
];

export const Chapter2Governance: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1200, 22, 22);
  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });

  const flowProgress = ((frame * 0.015) % 1 + 1) % 1;
  const activeRoleIndex = Math.floor(frame / 170) % ROLES.length;

  return (
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '74px 72px 88px',
        opacity: envelope,
      }}
    >
      {/* Header */}
      <div
        style={{
          width: 1740,
          marginBottom: 32,
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          opacity: headerSpring,
          transform: `translateY(${interpolate(headerSpring, [0, 1], [18, 0])}px)`,
        }}
      >
        <div>
          <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.cyan, fontWeight: 700, marginBottom: 8 }}>
            DSO COMMAND CENTER &amp; MULTI-TENANT GOVERNANCE
          </div>
          <h2 style={{ margin: 0, fontSize: 50, fontWeight: 700, letterSpacing: '-0.03em' }}>
            Same-Origin BFF Security &amp; Clinic-Scoped RBAC
          </h2>
        </div>
        <div
          style={{
            padding: '9px 18px',
            borderRadius: 10,
            border: `1px solid ${COLORS.borderStrong}`,
            backgroundColor: 'rgba(17,24,39,0.72)',
            fontFamily: FONTS.mono,
            fontSize: 13,
            color: COLORS.textMuted,
          }}
        >
          frontend/app/api/backend/[...path]/route.ts
        </div>
      </div>

      {/* Main 2-column layout */}
      <div style={{ width: 1740, display: 'grid', gridTemplateColumns: '1.15fr 1fr', gap: 28 }}>
        {/* Left: BFF Auth Flow + Tenant Command Center Card */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
          {/* BFF request diagram */}
          <div style={{ ...cardStyle, padding: '26px 28px' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.cyan, letterSpacing: '0.14em', fontWeight: 700 }}>
                SAME-ORIGIN BFF BOUNDARY (NO JWT IN LOCALSTORAGE)
              </span>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.emerald }}>● ACTIVE</span>
            </div>

            <div style={{ position: 'relative', display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 22 }}>
              {[
                { label: 'Browser Client', sub: 'gfi_csrf double-submit', accent: '#E2E8F0' },
                { label: 'Next.js BFF Route', sub: 'HttpOnly gfi_session + Origin', accent: COLORS.cyan },
                { label: 'FastAPI deps.py', sub: 'DB principal + jti check', accent: COLORS.indigo },
              ].map((node, idx) => {
                const s = spring({ frame: Math.max(0, frame - (20 + idx * 18)), fps, config: { damping: 16, stiffness: 120 } });
                return (
                  <div
                    key={node.label}
                    style={{
                      padding: '20px 18px',
                      borderRadius: 12,
                      backgroundColor: '#0A0E16',
                      border: `1px solid ${node.accent}66`,
                      opacity: s,
                      transform: `translateY(${interpolate(s, [0, 1], [16, 0])}px)`,
                    }}
                  >
                    <div style={{ fontSize: 18, fontWeight: 700, color: COLORS.text }}>{node.label}</div>
                    <div style={{ marginTop: 6, fontFamily: FONTS.mono, fontSize: 12, color: node.accent }}>{node.sub}</div>
                  </div>
                );
              })}
            </div>

            {/* Animated token bar */}
            <div style={{ marginTop: 18, height: 6, borderRadius: 999, backgroundColor: 'rgba(255,255,255,0.06)', position: 'relative', overflow: 'hidden' }}>
              <div
                style={{
                  position: 'absolute',
                  top: 0,
                  left: `${(flowProgress * 82).toFixed(1)}%`,
                  width: '18%',
                  height: '100%',
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${COLORS.cyan}, ${COLORS.indigo}, ${COLORS.emerald})`,
                  boxShadow: `0 0 16px ${COLORS.cyan}`,
                }}
              />
            </div>

            <div style={{ marginTop: 16, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              {['HttpOnly SameSite=Lax', 'CSRF Rotation', 'Refresh Family Replay Detection', '6 MB Proxy Cap'].map((tag) => (
                <span
                  key={tag}
                  style={{
                    fontFamily: FONTS.mono,
                    fontSize: 12,
                    color: COLORS.textMuted,
                    padding: '6px 12px',
                    borderRadius: 8,
                    backgroundColor: 'rgba(255,255,255,0.04)',
                    border: `1px solid ${COLORS.border}`,
                  }}
                >
                  {tag}
                </span>
              ))}
            </div>
          </div>

          {/* Multi-tenant preview */}
          <div style={{ ...cardStyle, padding: '26px 28px' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 18 }}>
              <span style={{ fontSize: 20, fontWeight: 700 }}>DSO Clinic Directory (Synthetic Preview)</span>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.amber }}>SIMULATED DATA</span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {TENANT_METRICS.map((t, idx) => {
                const s = spring({ frame: Math.max(0, frame - (120 + idx * 20)), fps, config: { damping: 18, stiffness: 110 } });
                return (
                  <div
                    key={t.clinic}
                    style={{
                      padding: '16px 18px',
                      borderRadius: 12,
                      backgroundColor: '#0A0E16',
                      border: `1px solid ${COLORS.border}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      opacity: s,
                      transform: `translateX(${interpolate(s, [0, 1], [-18, 0])}px)`,
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 17, fontWeight: 600, color: COLORS.text }}>{t.clinic}</div>
                      <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim, marginTop: 3 }}>
                        Outbox: {t.active} · DLQ: {t.dlq}
                      </div>
                    </div>
                    <span
                      style={{
                        fontFamily: FONTS.mono,
                        fontSize: 12,
                        fontWeight: 700,
                        color: t.color,
                        padding: '5px 12px',
                        borderRadius: 999,
                        backgroundColor: `${t.color}1F`,
                        border: `1px solid ${t.color}55`,
                      }}
                    >
                      {t.status}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right: RBAC Matrix */}
        <div style={{ ...cardStyle, padding: '26px 28px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
              <div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.indigo, letterSpacing: '0.14em', fontWeight: 700 }}>
                  SERVER-ENFORCED RBAC
                </div>
                <div style={{ fontSize: 24, fontWeight: 700, marginTop: 4 }}>6 Role Authorization Tiers</div>
              </div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim }}>app/api/v1/deps.py</span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {ROLES.map((item, idx) => {
                const isActive = idx === activeRoleIndex;
                const s = spring({ frame: Math.max(0, frame - (40 + idx * 14)), fps, config: { damping: 18, stiffness: 110 } });
                return (
                  <div
                    key={item.role}
                    style={{
                      padding: '15px 18px',
                      borderRadius: 12,
                      backgroundColor: isActive ? `${item.color}18` : '#0A0E16',
                      border: `1px solid ${isActive ? item.color : COLORS.border}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      opacity: s,
                      transform: `translateX(${interpolate(s, [0, 1], [16, 0])}px)`,
                    }}
                  >
                    <div>
                      <div style={{ fontFamily: FONTS.mono, fontSize: 15, fontWeight: 700, color: item.color }}>
                        {item.role}
                      </div>
                      <div style={{ fontSize: 14, color: COLORS.textMuted, marginTop: 3 }}>{item.scope}</div>
                    </div>
                    {isActive && (
                      <span style={{ fontFamily: FONTS.mono, fontSize: 11, fontWeight: 700, color: item.color }}>
                        ● SCOPED
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div
            style={{
              marginTop: 18,
              padding: '14px 16px',
              borderRadius: 10,
              backgroundColor: 'rgba(16,185,129,0.08)',
              border: '1px solid rgba(16,185,129,0.32)',
              fontFamily: FONTS.mono,
              fontSize: 12,
              color: COLORS.emerald,
            }}
          >
            Untrusted client clinic_id bodies are never trusted as authorization gates.
          </div>
        </div>
      </div>
    </div>
  );
};
