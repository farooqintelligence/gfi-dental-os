import React from 'react';
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const DLQ_EVENTS = [
  {
    eventId: 'ev-9f3a21c8',
    eventType: 'governance.workflow.execute',
    aggregateId: 'wf-run-4102',
    attempts: 3,
    lastError: 'TimeoutError: upstream timeout (30s)',
    createdAt: '2026-12-30 13:12:04',
  },
  {
    eventId: 'ev-7b4d08e2',
    eventType: 'governance.workflow.execute',
    aggregateId: 'wf-run-4105',
    attempts: 3,
    lastError: 'ConnectionError: transient RPC reset',
    createdAt: '2026-12-30 13:14:21',
  },
  {
    eventId: 'ev-2e8c54a9',
    eventType: 'governance.workflow.execute',
    aggregateId: 'wf-run-4109',
    attempts: 3,
    lastError: 'HTTPStatusError: 503 unavailable',
    createdAt: '2026-12-30 13:16:48',
  },
];

const ARCH_STAGES = [
  { step: '01', title: 'Next.js Ops UI', sub: 'OutboxOpsPanel.tsx', color: '#E2E8F0' },
  { step: '02', title: 'FastAPI Governance', sub: 'JWT + CLINIC_ADMIN', color: COLORS.indigo },
  { step: '03', title: 'PostgreSQL 17 RLS', sub: 'gfi_app_runtime NOBYPASSRLS', color: COLORS.cyan },
  { step: '04', title: 'Outbox Worker', sub: 'FOR UPDATE SKIP LOCKED', color: COLORS.amber },
  { step: '05', title: 'DLQ & Audit Trail', sub: 'Single & Bulk Replay', color: COLORS.emerald },
];

export const Chapter6RlsOutbox: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1500, 22, 22);

  // Part A (0..580): RLS + Transactional Outbox Architecture diagram
  // Part B (550..1500): Live Outbox Ops UI DLQ Replay Simulation
  const partAOpacity = interpolate(frame, [0, 24, 535, 585], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const partBOpacity = interpolate(frame, [555, 600, 1480, 1500], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // Relative frame for Part B interactive replay
  const bf = Math.max(0, frame - 560);
  const isClicked = bf >= 260 && bf < 285;
  const isReplaying = bf >= 280 && bf < 390;
  const isReplayed = bf >= 390;
  const isHealthy = bf >= 575;

  const deadLetters = Math.round(
    interpolate(bf, [390, 430], [3, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
  );
  const pendingCount =
    bf < 500
      ? Math.round(interpolate(bf, [390, 430], [0, 3], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }))
      : Math.round(interpolate(bf, [500, 565], [3, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }));
  const processingCount =
    bf < 525
      ? Math.round(interpolate(bf, [485, 515], [0, 3], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }))
      : Math.round(interpolate(bf, [540, 580], [3, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }));
  const publishedCount = Math.round(
    interpolate(bf, [520, 585], [142, 145], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
  );
  const lagSeconds =
    bf < 500
      ? interpolate(bf, [390, 430], [0, 18.4], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : interpolate(bf, [500, 575], [18.4, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const cursorOpacity = interpolate(bf, [110, 138, 395, 430], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const cursorX = interpolate(bf, [120, 250, 330, 420], [520, 1472, 1472, 1390], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.bezier(0.22, 1, 0.36, 1),
  });
  const cursorY = interpolate(bf, [120, 250, 330, 420], [560, 326, 326, 378], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.bezier(0.22, 1, 0.36, 1),
  });
  const rippleProgress = interpolate(bf, [260, 300], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const rowsOpacity = interpolate(bf, [390, 430], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const toastSpring = spring({ frame: Math.max(0, bf - 390), fps, config: { damping: 16, stiffness: 120 } });
  const healthySpring = spring({ frame: Math.max(0, bf - 420), fps, config: { damping: 16, stiffness: 110 } });
  const spinnerAngle = (frame * 14) % 360;

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', opacity: envelope }}>
      {/* PART A: PostgreSQL 17 RLS & Transactional Outbox Architecture */}
      {frame < 590 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '74px 72px 88px',
            opacity: partAOpacity,
          }}
        >
          <div style={{ textAlign: 'center', marginBottom: 48 }}>
            <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.emerald, fontWeight: 700, marginBottom: 10 }}>
              IMPLEMENTED &amp; VERIFIED CORE RELIABILITY
            </div>
            <h2 style={{ margin: 0, fontSize: 54, fontWeight: 700, letterSpacing: '-0.03em' }}>
              PostgreSQL 17 Forced RLS &amp; Transactional Outbox
            </h2>
            <p style={{ margin: '14px 0 0', fontSize: 22, color: COLORS.textMuted }}>
              Crash-resilient async execution with bounded retries and immutable recovery audits
            </p>
          </div>

          {/* 5-Stage Node Flow */}
          <div style={{ position: 'relative', width: 1740, height: 240, marginBottom: 40 }}>
            <svg width={1740} height={240} style={{ position: 'absolute', inset: 0 }}>
              {[0, 1, 2, 3].map((idx) => {
                const nw = 296;
                const gap = (1740 - nw * 5) / 4;
                const x1 = idx * (nw + gap) + nw;
                const x2 = (idx + 1) * (nw + gap);
                const t = ((frame * 0.018 + idx * 0.25) % 1 + 1) % 1;
                return (
                  <g key={idx}>
                    <line x1={x1} y1={120} x2={x2} y2={120} stroke="rgba(255,255,255,0.22)" strokeWidth={2} strokeDasharray="6 6" />
                    <circle cx={x1 + (x2 - x1) * t} cy={120} r={6} fill={ARCH_STAGES[idx + 1].color} />
                  </g>
                );
              })}
            </svg>
            {ARCH_STAGES.map((stage, idx) => {
              const nw = 296;
              const gap = (1740 - nw * 5) / 4;
              const s = spring({ frame: Math.max(0, frame - (16 + idx * 18)), fps, config: { damping: 16, stiffness: 115 } });
              return (
                <div
                  key={stage.step}
                  style={{
                    ...cardStyle,
                    position: 'absolute',
                    left: idx * (nw + gap),
                    top: 26,
                    width: nw,
                    height: 188,
                    padding: '22px',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    borderTop: `3px solid ${stage.color}`,
                    opacity: s,
                    transform: `translateY(${interpolate(s, [0, 1], [24, 0])}px)`,
                  }}
                >
                  <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 700, color: stage.color }}>
                    STAGE {stage.step}
                  </span>
                  <div style={{ fontSize: 21, fontWeight: 700 }}>{stage.title}</div>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textMuted }}>{stage.sub}</div>
                </div>
              );
            })}
          </div>

          {/* SQL / Guarantee cards */}
          <div style={{ width: 1740, display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr', gap: 24 }}>
            <div style={{ ...cardStyle, padding: '24px 26px', backgroundColor: '#0A0D12', fontFamily: FONTS.mono, fontSize: 14, lineHeight: 1.65 }}>
              <div style={{ fontSize: 11, color: COLORS.cyan, letterSpacing: '0.14em', marginBottom: 10 }}>POSTGRESQL 17 RLS POLICY</div>
              <div style={{ color: '#94A3B8' }}>ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY;</div>
              <div style={{ color: COLORS.emerald }}>USING (clinic_id = current_setting('app.current_clinic_id')::int)</div>
            </div>
            <div style={{ ...cardStyle, padding: '24px 26px' }}>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.amber, fontWeight: 700, marginBottom: 8 }}>RETRY &amp; BACKOFF</div>
              <div style={{ fontSize: 20, fontWeight: 700 }}>FOR UPDATE SKIP LOCKED</div>
              <div style={{ fontSize: 14, color: COLORS.textMuted, marginTop: 8 }}>
                Multiple workers poll concurrently without double-claiming rows. Exhausted retries route to DLQ.
              </div>
            </div>
            <div style={{ ...cardStyle, padding: '24px 26px' }}>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.emerald, fontWeight: 700, marginBottom: 8 }}>AUDITED RECOVERY</div>
              <div style={{ fontSize: 20, fontWeight: 700 }}>Single &amp; Bulk DLQ Replay</div>
              <div style={{ fontSize: 14, color: COLORS.textMuted, marginTop: 8 }}>
                Resets linked WorkflowRun from failed → queued and logs governance.outbox.bulk_replayed.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* PART B: Live Outbox & DLQ Ops UI Simulation */}
      {frame >= 555 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '62px 72px 84px',
            opacity: partBOpacity,
          }}
        >
          <div
            style={{
              ...cardStyle,
              position: 'relative',
              width: 1640,
              height: 790,
              overflow: 'hidden',
              borderRadius: 20,
              backgroundColor: '#0A0D12',
              border: `1px solid ${isHealthy ? 'rgba(16,185,129,0.38)' : COLORS.borderStrong}`,
              boxShadow: isHealthy
                ? '0 30px 90px rgba(0,0,0,0.65), 0 0 60px rgba(16,185,129,0.14)'
                : '0 30px 90px rgba(0,0,0,0.65)',
            }}
          >
            {/* Window bar */}
            <div
              style={{
                height: 52,
                padding: '0 22px',
                backgroundColor: '#0F131A',
                borderBottom: `1px solid ${COLORS.border}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
              }}
            >
              <div style={{ display: 'flex', gap: 9 }}>
                <span style={{ width: 12, height: 12, borderRadius: '50%', backgroundColor: '#EF4444', opacity: 0.8 }} />
                <span style={{ width: 12, height: 12, borderRadius: '50%', backgroundColor: '#F59E0B', opacity: 0.8 }} />
                <span style={{ width: 12, height: 12, borderRadius: '50%', backgroundColor: '#10B981', opacity: 0.8 }} />
              </div>
              <div style={{ padding: '6px 22px', borderRadius: 8, backgroundColor: '#09090B', border: `1px solid ${COLORS.border}`, fontFamily: FONTS.mono, fontSize: 13, color: COLORS.textMuted }}>
                app.gfi-dental-os.io/dashboard · Outbox &amp; DLQ Ops (UI Simulation)
              </div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.emerald }}>● Clinic #1 · CLINIC_ADMIN</span>
            </div>

            <div style={{ padding: '26px 34px', display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', paddingBottom: 14, borderBottom: `1px solid ${COLORS.border}` }}>
                <div>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.cyan, letterSpacing: '0.16em', fontWeight: 700 }}>GOVERNANCE OUTBOX OPS</div>
                  <div style={{ fontSize: 28, fontWeight: 700, marginTop: 4 }}>Outbox Queue &amp; Dead-Letter Recovery</div>
                </div>
                <span style={{ padding: '8px 16px', borderRadius: 8, border: `1px solid ${COLORS.borderStrong}`, backgroundColor: COLORS.surfaceAlt, fontSize: 13, fontWeight: 600 }}>
                  ↻ Refresh
                </span>
              </div>

              {/* KPI Strip */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 14 }}>
                {[
                  { label: 'Pending', value: String(pendingCount), color: pendingCount > 0 ? COLORS.amber : COLORS.text },
                  { label: 'Due Now', value: String(pendingCount), color: pendingCount > 0 ? COLORS.amber : COLORS.text },
                  { label: 'Processing', value: String(processingCount), color: processingCount > 0 ? COLORS.cyan : COLORS.textMuted },
                  { label: 'Dead Letters', value: String(deadLetters), color: deadLetters > 0 ? COLORS.rose : COLORS.emerald },
                  { label: 'Published', value: String(publishedCount), color: COLORS.emerald },
                  { label: 'Oldest Pending Lag (s)', value: `${lagSeconds.toFixed(1)}s`, color: lagSeconds > 0 ? COLORS.amber : COLORS.text },
                ].map((kpi) => (
                  <div
                    key={kpi.label}
                    style={{
                      padding: '16px 18px',
                      borderRadius: 12,
                      backgroundColor: '#11151E',
                      border: `1px solid ${COLORS.borderStrong}`,
                    }}
                  >
                    <div style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim, textTransform: 'uppercase' }}>{kpi.label}</div>
                    <div style={{ marginTop: 8, fontFamily: FONTS.mono, fontSize: 34, fontWeight: 700, color: kpi.color, fontVariantNumeric: 'tabular-nums' }}>
                      {kpi.value}
                    </div>
                  </div>
                ))}
              </div>

              {/* Controls bar */}
              <div style={{ padding: '14px 20px', borderRadius: 12, backgroundColor: '#11151E', border: `1px solid ${COLORS.border}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', gap: 16, alignItems: 'center', fontFamily: FONTS.mono, fontSize: 13 }}>
                  <span style={{ color: COLORS.textMuted }}>event_type:</span>
                  <span style={{ padding: '7px 14px', borderRadius: 8, backgroundColor: '#09090B', border: `1px solid ${COLORS.borderStrong}` }}>
                    governance.workflow.execute
                  </span>
                  <span style={{ color: COLORS.textMuted }}>limit:</span>
                  <span style={{ padding: '7px 14px', borderRadius: 8, backgroundColor: '#09090B', border: `1px solid ${COLORS.borderStrong}` }}>
                    50
                  </span>
                </div>

                <div style={{ position: 'relative' }}>
                  {rippleProgress > 0 && rippleProgress < 1 && (
                    <div
                      style={{
                        position: 'absolute',
                        left: '50%',
                        top: '50%',
                        width: 240,
                        height: 60,
                        borderRadius: 12,
                        border: `2px solid ${COLORS.indigo}`,
                        transform: `translate(-50%, -50%) scale(${1 + rippleProgress * 0.35})`,
                        opacity: 1 - rippleProgress,
                      }}
                    />
                  )}
                  <div
                    style={{
                      padding: '12px 24px',
                      borderRadius: 10,
                      backgroundColor: isHealthy ? COLORS.emeraldSoft : isReplaying ? '#4F46E5' : '#FFFFFF',
                      border: isHealthy ? `1px solid ${COLORS.emerald}` : 'none',
                      color: isHealthy ? COLORS.emerald : isReplaying ? '#FFFFFF' : '#09090B',
                      fontSize: 14,
                      fontWeight: 700,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      transform: `scale(${isClicked ? 0.95 : 1})`,
                    }}
                  >
                    {isReplaying ? (
                      <>
                        <svg width={16} height={16} viewBox="0 0 24 24" style={{ transform: `rotate(${spinnerAngle}deg)` }}>
                          <circle cx="12" cy="12" r="9" stroke="rgba(255,255,255,0.3)" strokeWidth="3" fill="none" />
                          <path d="M12 3a9 9 0 0 1 9 9" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" fill="none" />
                        </svg>
                        Replaying...
                      </>
                    ) : isHealthy ? '✓ Queue Recovered' : '↻ Replay All Dead Letters'}
                  </div>
                </div>
              </div>

              {/* DLQ Table vs Healthy Card */}
              <div style={{ position: 'relative', height: 340 }}>
                <div style={{ position: 'absolute', inset: 0, opacity: rowsOpacity, borderRadius: 12, border: `1px solid ${COLORS.border}`, backgroundColor: '#0E1219', overflow: 'hidden' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: '160px 260px 140px 90px 1fr 200px 110px', padding: '13px 20px', backgroundColor: '#09090B', borderBottom: `1px solid ${COLORS.border}`, fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim, textTransform: 'uppercase' }}>
                    <span>Event ID</span><span>Event Type</span><span>Aggregate ID</span><span style={{ textAlign: 'right' }}>Attempts</span><span style={{ paddingLeft: 20 }}>Last Error</span><span>Created At</span><span style={{ textAlign: 'right' }}>Action</span>
                  </div>
                  {DLQ_EVENTS.map((ev, idx) => (
                    <div key={ev.eventId} style={{ display: 'grid', gridTemplateColumns: '160px 260px 140px 90px 1fr 200px 110px', alignItems: 'center', padding: '22px 20px', borderBottom: idx < 2 ? `1px solid ${COLORS.border}` : 'none', fontSize: 14 }}>
                      <span style={{ fontFamily: FONTS.mono, color: '#FFFFFF', fontWeight: 600 }}>{ev.eventId}</span>
                      <span style={{ fontFamily: FONTS.mono, fontSize: 13, color: COLORS.textMuted }}>{ev.eventType}</span>
                      <span style={{ fontFamily: FONTS.mono, color: COLORS.cyan }}>{ev.aggregateId}</span>
                      <span style={{ fontFamily: FONTS.mono, textAlign: 'right', color: COLORS.rose, fontWeight: 700 }}>{ev.attempts}</span>
                      <span style={{ paddingLeft: 20, color: '#FDA4AF', fontSize: 13 }}>{ev.lastError}</span>
                      <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim }}>{ev.createdAt}</span>
                      <span style={{ textAlign: 'right' }}><span style={{ padding: '6px 12px', borderRadius: 6, border: `1px solid ${COLORS.borderStrong}`, backgroundColor: '#09090B', fontSize: 12 }}>Replay</span></span>
                    </div>
                  ))}
                </div>

                {isReplayed && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      borderRadius: 12,
                      border: '1px solid rgba(16,185,129,0.45)',
                      background: 'linear-gradient(180deg, rgba(16,185,129,0.10) 0%, rgba(16,185,129,0.03) 100%)',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 14,
                      opacity: healthySpring,
                      transform: `scale(${interpolate(healthySpring, [0, 1], [0.95, 1])})`,
                    }}
                  >
                    <div style={{ width: 68, height: 68, borderRadius: '50%', backgroundColor: COLORS.emeraldSoft, border: `2px solid ${COLORS.emerald}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 34, color: COLORS.emerald }}>✓</div>
                    <div style={{ fontSize: 32, fontWeight: 700 }}>All queues healthy</div>
                    <div style={{ fontFamily: FONTS.mono, fontSize: 15, color: COLORS.emerald }}>
                      {isHealthy ? '0 dead letters • 3 workflows re-executed & published • Audit log verified' : 'Re-queued 3 dead-letter events • Outbox worker draining...'}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {isReplayed && (
              <div
                style={{
                  position: 'absolute',
                  right: 34,
                  bottom: 26,
                  padding: '15px 22px',
                  borderRadius: 12,
                  backgroundColor: 'rgba(6,78,59,0.92)',
                  border: `1px solid ${COLORS.emerald}`,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  opacity: toastSpring,
                  transform: `translateY(${interpolate(toastSpring, [0, 1], [22, 0])}px)`,
                }}
              >
                <span style={{ fontSize: 20, color: COLORS.emerald }}>✓</span>
                <div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>Replayed 3 dead-letter events • Audit logged</div>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: '#A7F3D0' }}>action: governance.outbox.bulk_replayed</div>
                </div>
              </div>
            )}

            <svg
              width={34}
              height={34}
              viewBox="0 0 24 24"
              style={{
                position: 'absolute',
                left: cursorX,
                top: cursorY,
                opacity: cursorOpacity,
                transform: `scale(${isClicked ? 0.85 : 1})`,
                filter: 'drop-shadow(0 6px 12px rgba(0,0,0,0.75))',
                pointerEvents: 'none',
              }}
            >
              <path d="M4 2 L4 20 L9 15 L12.5 22 L15 20.8 L11.6 13.8 L18.5 13.8 Z" fill="#FFFFFF" stroke="#09090B" strokeWidth="1.4" strokeLinejoin="round" />
            </svg>
          </div>
        </div>
      )}
    </div>
  );
};
