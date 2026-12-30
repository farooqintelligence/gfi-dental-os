import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const COMMANDS = [
  {
    prompt: 'pytest -q tests/ --no-header',
    start: 30,
    typeDur: 48,
    outAt: 96,
    lines: [
      { text: '........................................................................ [ 36%]', color: COLORS.textMuted },
      { text: '.ssss..s............................................                     [100%]', color: COLORS.textMuted },
      { text: '191 passed, 5 skipped in 175.01s', color: COLORS.emerald, bold: true },
    ],
  },
  {
    prompt: 'ruff check --select S app/ scripts/ tests/',
    start: 210,
    typeDur: 52,
    outAt: 280,
    lines: [{ text: 'All checks passed!', color: COLORS.emerald, bold: true }],
  },
  {
    prompt: 'bandit -r app/ -ll -q',
    start: 370,
    typeDur: 38,
    outAt: 425,
    lines: [{ text: '0 findings  (exit code 0)', color: COLORS.emerald, bold: true }],
  },
  {
    prompt: 'npm run build --prefix frontend -- --webpack',
    start: 510,
    typeDur: 56,
    outAt: 586,
    lines: [{ text: '✓ Compiled successfully · 8/8 routes generated', color: COLORS.cyan, bold: true }],
  },
];

const CI_GATES = [
  { name: 'Security Scan', detail: 'Ruff --select S • Bandit -ll (0 findings)', passAt: 440, dur: '14s' },
  { name: 'Unit & API Suite', detail: '191 passed, 5 skipped (offline demo)', passAt: 150, dur: '175s' },
  { name: 'Live PostgreSQL 17 RLS Isolation', detail: 'gfi_app_runtime NOBYPASSRLS verified', passAt: 540, dur: '47s' },
  { name: 'Frontend Build', detail: 'ESLint • tsc --noEmit • Next.js 16', passAt: 615, dur: '31s' },
];

export const Chapter7Verification: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1200, 22, 22);
  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });

  const passedCount = CI_GATES.filter((g) => frame >= g.passAt).length;
  const cursorBlink = Math.floor(frame / 14) % 2 === 0;
  const spinnerAngle = (frame * 12) % 360;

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
          <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.emerald, fontWeight: 700, marginBottom: 8 }}>
            SECURITY VERIFICATION, TEST GATES &amp; GITHUB ACTIONS
          </div>
          <h2 style={{ margin: 0, fontSize: 50, fontWeight: 700, letterSpacing: '-0.03em' }}>
            Verified Repository Signals — Zero Invented Metrics
          </h2>
        </div>

        <div
          style={{
            padding: '10px 22px',
            borderRadius: 999,
            border: `1px solid ${passedCount === 4 ? COLORS.emerald : COLORS.borderStrong}`,
            backgroundColor: passedCount === 4 ? COLORS.emeraldSoft : 'rgba(17,24,39,0.75)',
            fontFamily: FONTS.mono,
            fontSize: 16,
            fontWeight: 700,
            color: passedCount === 4 ? COLORS.emerald : COLORS.textMuted,
          }}
        >
          {passedCount === 4 ? '✓ ' : ''}
          {passedCount} / 4 Green CI Gates
        </div>
      </div>

      {/* Split screen */}
      <div style={{ width: 1740, height: 610, display: 'grid', gridTemplateColumns: '1.38fr 1fr', gap: 30 }}>
        {/* Terminal */}
        <div style={{ ...cardStyle, backgroundColor: '#0A0D12', overflow: 'hidden', display: 'flex', flexDirection: 'column', border: `1px solid ${COLORS.borderStrong}` }}>
          <div style={{ height: 48, padding: '0 20px', backgroundColor: '#11151E', borderBottom: `1px solid ${COLORS.border}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', gap: 8 }}>
              <span style={{ width: 11, height: 11, borderRadius: '50%', backgroundColor: '#EF4444', opacity: 0.8 }} />
              <span style={{ width: 11, height: 11, borderRadius: '50%', backgroundColor: '#F59E0B', opacity: 0.8 }} />
              <span style={{ width: 11, height: 11, borderRadius: '50%', backgroundColor: '#10B981', opacity: 0.8 }} />
            </div>
            <span style={{ fontFamily: FONTS.mono, fontSize: 13, color: COLORS.textMuted }}>gfi-dental-os — ci-verification</span>
            <span style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim }}>pwsh / ci</span>
          </div>

          <div style={{ padding: '28px 30px', fontFamily: FONTS.mono, fontSize: 18, lineHeight: 1.65, display: 'flex', flexDirection: 'column', gap: 22 }}>
            {COMMANDS.map((cmd) => {
              if (frame < cmd.start) return null;
              const typed = Math.min(
                cmd.prompt.length,
                Math.floor(interpolate(frame, [cmd.start, cmd.start + cmd.typeDur], [0, cmd.prompt.length], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })),
              );
              const typing = frame < cmd.start + cmd.typeDur + 10;
              return (
                <div key={cmd.prompt}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ color: COLORS.emerald, fontWeight: 700 }}>$</span>
                    <span style={{ color: '#F8FAFC' }}>{cmd.prompt.slice(0, typed)}</span>
                    {typing && cursorBlink && <span style={{ width: 10, height: 21, backgroundColor: COLORS.cyan, display: 'inline-block' }} />}
                  </div>
                  {frame >= cmd.outAt && (
                    <div style={{ marginTop: 6, paddingLeft: 22 }}>
                      {cmd.lines.map((line, i) => (
                        <div key={i} style={{ color: line.color, fontWeight: line.bold ? 700 : 400, fontSize: line.bold ? 19 : 14 }}>
                          {line.text}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* GitHub Actions Card */}
        <div
          style={{
            ...cardStyle,
            padding: '28px 30px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            borderColor: passedCount === 4 ? 'rgba(16,185,129,0.42)' : COLORS.borderStrong,
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 18, borderBottom: `1px solid ${COLORS.border}`, marginBottom: 22 }}>
              <div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim, letterSpacing: '0.14em' }}>GITHUB ACTIONS · CI.YML</div>
                <div style={{ fontSize: 28, fontWeight: 700, marginTop: 4 }}>{passedCount} / 4 Green CI Gates</div>
              </div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.indigo, padding: '6px 12px', borderRadius: 8, backgroundColor: COLORS.indigoSoft }}>
                main
              </span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              {CI_GATES.map((gate) => {
                const passed = frame >= gate.passAt;
                const s = spring({ frame: Math.max(0, frame - gate.passAt), fps, config: { damping: 14, stiffness: 140 } });
                return (
                  <div
                    key={gate.name}
                    style={{
                      padding: '18px 20px',
                      borderRadius: 12,
                      backgroundColor: passed ? 'rgba(16,185,129,0.09)' : '#10141C',
                      border: `1px solid ${passed ? 'rgba(16,185,129,0.45)' : COLORS.border}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                      {passed ? (
                        <div style={{ width: 34, height: 34, borderRadius: '50%', backgroundColor: COLORS.emerald, color: '#09090B', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 18, fontWeight: 900, transform: `scale(${interpolate(s, [0, 1], [0.5, 1])})` }}>
                          ✓
                        </div>
                      ) : (
                        <svg width={34} height={34} viewBox="0 0 24 24" style={{ transform: `rotate(${spinnerAngle}deg)` }}>
                          <circle cx="12" cy="12" r="9" stroke="rgba(255,255,255,0.12)" strokeWidth="2.5" fill="none" />
                          <path d="M12 3a9 9 0 0 1 9 9" stroke={COLORS.amber} strokeWidth="2.5" strokeLinecap="round" fill="none" />
                        </svg>
                      )}
                      <div>
                        <div style={{ fontSize: 19, fontWeight: 700 }}>{gate.name}</div>
                        <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textMuted, marginTop: 3 }}>{gate.detail}</div>
                      </div>
                    </div>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: passed ? COLORS.emerald : COLORS.amber, fontWeight: 600 }}>
                      {passed ? gate.dur : 'running'}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          <div style={{ marginTop: 18, paddingTop: 16, borderTop: `1px solid ${COLORS.border}`, display: 'flex', justifyContent: 'space-between', fontFamily: FONTS.mono, fontSize: 13, color: passedCount === 4 ? COLORS.emerald : COLORS.textMuted }}>
            <span>{passedCount === 4 ? 'All required checks passed' : 'Executing verification pipeline...'}</span>
            <span>pip-audit · advisory</span>
          </div>
        </div>
      </div>
    </div>
  );
};
