import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const UPPER_TEETH = Array.from({ length: 16 }, (_, i) => i + 1);
const LOWER_TEETH = Array.from({ length: 16 }, (_, i) => 32 - i);

const TOOTH_STATUS: Record<number, { color: string; label: string }> = {
  3: { color: COLORS.cyan, label: 'Existing Crown' },
  14: { color: COLORS.amber, label: 'Watch / Caries' },
  19: { color: COLORS.rose, label: 'Root Canal Triage' },
  30: { color: COLORS.emerald, label: 'Verified Restoration' },
};

export const Chapter4ClinicalAI: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1200, 22, 22);
  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });

  const scanY = interpolate((frame % 180) / 180, [0, 1], [16, 260]);
  const highlightTooth = frame < 350 ? 19 : frame < 700 ? 14 : 30;
  const activeFinding = TOOTH_STATUS[highlightTooth];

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
          marginBottom: 30,
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          opacity: headerSpring,
          transform: `translateY(${interpolate(headerSpring, [0, 1], [18, 0])}px)`,
        }}
      >
        <div>
          <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.cyan, fontWeight: 700, marginBottom: 8 }}>
            ODONTOGRAM &amp; AI X-RAY CLINICAL INTELLIGENCE
          </div>
          <h2 style={{ margin: 0, fontSize: 50, fontWeight: 700, letterSpacing: '-0.03em' }}>
            Interactive 32-Tooth Charting &amp; Diagnostic Preview
          </h2>
        </div>

        <div
          style={{
            padding: '10px 18px',
            borderRadius: 10,
            border: '1px solid rgba(245,158,11,0.55)',
            backgroundColor: COLORS.amberSoft,
            fontFamily: FONTS.mono,
            fontSize: 12,
            fontWeight: 700,
            color: COLORS.amber,
          }}
        >
          PROTOTYPE UI SIMULATION · NOT FOR CLINICAL DIAGNOSIS
        </div>
      </div>

      {/* Main 2-column showcase */}
      <div style={{ width: 1740, display: 'grid', gridTemplateColumns: '1.22fr 1fr', gap: 28 }}>
        {/* Left: 32-Tooth Odontogram */}
        <div style={{ ...cardStyle, padding: '28px 30px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 24 }}>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700 }}>32-Tooth State Odontogram</div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim, marginTop: 4 }}>
                  frontend/components/Odontogram.tsx → POST /api/v1/treatments/
                </div>
              </div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.emerald }}>● IMPLEMENTED UI</span>
            </div>

            {/* Upper arch */}
            <div style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim, marginBottom: 10, letterSpacing: '0.14em' }}>
              MAXILLARY ARCH (1–16)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(16, 1fr)', gap: 6, marginBottom: 26 }}>
              {UPPER_TEETH.map((tooth) => {
                const status = TOOTH_STATUS[tooth];
                const isSelected = tooth === highlightTooth;
                return (
                  <div
                    key={tooth}
                    style={{
                      height: 86,
                      borderRadius: 10,
                      backgroundColor: status ? `${status.color}24` : '#0B1018',
                      border: `1.5px solid ${isSelected ? '#FFFFFF' : status ? status.color : COLORS.border}`,
                      boxShadow: isSelected ? `0 0 22px ${status?.color ?? COLORS.cyan}` : 'none',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 2px',
                    }}
                  >
                    <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: status ? status.color : COLORS.textDim, fontWeight: 700 }}>
                      {tooth}
                    </span>
                    <div
                      style={{
                        width: 24,
                        height: 36,
                        borderRadius: '8px 8px 12px 12px',
                        backgroundColor: status ? `${status.color}55` : 'rgba(255,255,255,0.1)',
                        border: `1px solid ${status ? status.color : 'rgba(255,255,255,0.2)'}`,
                      }}
                    />
                  </div>
                );
              })}
            </div>

            {/* Lower arch */}
            <div style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim, marginBottom: 10, letterSpacing: '0.14em' }}>
              MANDIBULAR ARCH (32–17)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(16, 1fr)', gap: 6 }}>
              {LOWER_TEETH.map((tooth) => {
                const status = TOOTH_STATUS[tooth];
                const isSelected = tooth === highlightTooth;
                return (
                  <div
                    key={tooth}
                    style={{
                      height: 86,
                      borderRadius: 10,
                      backgroundColor: status ? `${status.color}24` : '#0B1018',
                      border: `1.5px solid ${isSelected ? '#FFFFFF' : status ? status.color : COLORS.border}`,
                      boxShadow: isSelected ? `0 0 22px ${status?.color ?? COLORS.cyan}` : 'none',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 2px',
                    }}
                  >
                    <div
                      style={{
                        width: 24,
                        height: 36,
                        borderRadius: '12px 12px 8px 8px',
                        backgroundColor: status ? `${status.color}55` : 'rgba(255,255,255,0.1)',
                        border: `1px solid ${status ? status.color : 'rgba(255,255,255,0.2)'}`,
                      }}
                    />
                    <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: status ? status.color : COLORS.textDim, fontWeight: 700 }}>
                      {tooth}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Active tooth bar */}
          <div
            style={{
              marginTop: 26,
              padding: '18px 22px',
              borderRadius: 12,
              backgroundColor: '#0A0E16',
              border: `1px solid ${activeFinding.color}66`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: activeFinding.color, fontWeight: 700 }}>
                SELECTED TOOTH #{highlightTooth}
              </div>
              <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>{activeFinding.label}</div>
            </div>
            <div style={{ fontFamily: FONTS.mono, fontSize: 13, color: COLORS.textMuted }}>
              Mapped to clinic-scoped TreatmentPlan
            </div>
          </div>
        </div>

        {/* Right: Simulated Radiograph Scanner */}
        <div style={{ ...cardStyle, padding: '26px 28px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
              <div style={{ fontSize: 21, fontWeight: 700 }}>Radiograph Overlay (Simulated)</div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.amber, padding: '4px 10px', borderRadius: 6, backgroundColor: COLORS.amberSoft }}>
                ADVISORY MOCK
              </span>
            </div>

            {/* Synthetic X-ray SVG viewport */}
            <div
              style={{
                position: 'relative',
                height: 290,
                borderRadius: 14,
                backgroundColor: '#05080D',
                border: `1px solid ${COLORS.borderStrong}`,
                overflow: 'hidden',
              }}
            >
              <svg width="100%" height="290" viewBox="0 0 640 290">
                <defs>
                  <linearGradient id="xrayTooth" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="rgba(226,232,240,0.45)" />
                    <stop offset="100%" stopColor="rgba(148,163,184,0.12)" />
                  </linearGradient>
                </defs>
                {/* Background bitewing silhouettes */}
                {[90, 200, 310, 420, 530].map((cx, i) => (
                  <g key={cx}>
                    <rect x={cx - 38} y={62} width={76} height={88} rx={24} fill="url(#xrayTooth)" stroke="rgba(255,255,255,0.16)" />
                    <rect x={cx - 34} y={160} width={68} height={82} rx={20} fill="url(#xrayTooth)" stroke="rgba(255,255,255,0.14)" />
                    {i === 2 && (
                      <>
                        <rect x={cx - 46} y={54} width={92} height={106} rx={12} fill="none" stroke={COLORS.amber} strokeWidth="2.5" strokeDasharray="6 4" />
                        <text x={cx - 42} y={44} fill={COLORS.amber} fontSize="13" fontFamily="monospace">
                          ROI #19 (SYNTHETIC)
                        </text>
                      </>
                    )}
                  </g>
                ))}
              </svg>

              {/* Moving scan line */}
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  right: 0,
                  top: scanY,
                  height: 3,
                  background: `linear-gradient(90deg, transparent, ${COLORS.cyan}, transparent)`,
                  boxShadow: `0 0 18px ${COLORS.cyan}`,
                }}
              />
            </div>

            <div style={{ marginTop: 18, display: 'flex', flexDirection: 'column', gap: 10 }}>
              {[
                { label: 'Live backend endpoint', val: 'clinical/audit-tooth (egress gated)', color: COLORS.emerald },
                { label: 'X-ray upload in dashboard', val: 'Not connected in prototype UI', color: COLORS.amber },
                { label: 'Safety posture', val: 'No real PHI • Human dentist review required', color: COLORS.rose },
              ].map((row) => (
                <div
                  key={row.label}
                  style={{
                    padding: '12px 15px',
                    borderRadius: 10,
                    backgroundColor: '#0A0E16',
                    border: `1px solid ${COLORS.border}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    fontSize: 13,
                  }}
                >
                  <span style={{ color: COLORS.textMuted }}>{row.label}</span>
                  <span style={{ fontFamily: FONTS.mono, color: row.color, fontWeight: 600 }}>{row.val}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
