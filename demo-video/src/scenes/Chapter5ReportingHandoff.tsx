import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const ECAH_AGENTS = [
  { key: 'E', name: 'Emergency Triage', desc: 'Flags acute pain & priority slots', color: COLORS.rose, at: 50 },
  { key: 'C', name: 'Consult Summary', desc: 'Structures patient & treatment context', color: COLORS.cyan, at: 130 },
  { key: 'A', name: 'Compliance Audit', desc: 'Cross-checks medical history & CDT notes', color: COLORS.amber, at: 210 },
  { key: 'H', name: 'Patient Handover', desc: 'Drafts front-desk & clinician handoff', color: COLORS.emerald, at: 290 },
];

const RAG_NODES = ['router', 'retrieve', 'grade', 'generate', 'persist_outbox'];

export const Chapter5ReportingHandoff: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1200, 22, 22);
  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });

  const activeRagIdx = Math.min(RAG_NODES.length - 1, Math.floor(Math.max(0, frame - 180) / 140));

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
          <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.amber, fontWeight: 700, marginBottom: 8 }}>
            AUTOMATED CLINICAL REPORTING &amp; PATIENT HANDOFF
          </div>
          <h2 style={{ margin: 0, fontSize: 50, fontWeight: 700, letterSpacing: '-0.03em' }}>
            ECAH Multi-Agent Sweep &amp; LangGraph Corrective-RAG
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
          DRAFT / ADVISORY ONLY · NO LIVE PAYER SUBMISSION
        </div>
      </div>

      {/* Main Layout */}
      <div style={{ width: 1740, display: 'grid', gridTemplateColumns: '1fr 1.15fr', gap: 28 }}>
        {/* Left: 4-Agent ECAH Sweep */}
        <div style={{ ...cardStyle, padding: '26px 28px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
            <div>
              <div style={{ fontSize: 22, fontWeight: 700 }}>ECAH Parallel Sweep</div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim, marginTop: 3 }}>
                app/services/ecah_service.py · ModelGateway
              </div>
            </div>
            <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.emerald }}>● SWEEP</span>
          </div>

          {ECAH_AGENTS.map((agent) => {
            const s = spring({ frame: Math.max(0, frame - agent.at), fps, config: { damping: 16, stiffness: 115 } });
            const ready = frame >= agent.at + 40;
            return (
              <div
                key={agent.key}
                style={{
                  padding: '16px 18px',
                  borderRadius: 12,
                  backgroundColor: '#0A0E16',
                  border: `1px solid ${ready ? `${agent.color}66` : COLORS.border}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  opacity: s,
                  transform: `translateX(${interpolate(s, [0, 1], [-18, 0])}px)`,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <div
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: 10,
                      backgroundColor: `${agent.color}22`,
                      border: `1px solid ${agent.color}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontFamily: FONTS.mono,
                      fontSize: 18,
                      fontWeight: 800,
                      color: agent.color,
                    }}
                  >
                    {agent.key}
                  </div>
                  <div>
                    <div style={{ fontSize: 18, fontWeight: 700, color: COLORS.text }}>{agent.name}</div>
                    <div style={{ fontSize: 13, color: COLORS.textMuted, marginTop: 2 }}>{agent.desc}</div>
                  </div>
                </div>
                <span style={{ fontFamily: FONTS.mono, fontSize: 12, fontWeight: 700, color: ready ? agent.color : COLORS.textDim }}>
                  {ready ? 'DRAFT READY' : 'RUNNING'}
                </span>
              </div>
            );
          })}
        </div>

        {/* Right: LangGraph Corrective-RAG + Claims Pre-Audit Handoff */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
          <div style={{ ...cardStyle, padding: '26px 28px' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 18 }}>
              <div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.indigo, letterSpacing: '0.14em', fontWeight: 700 }}>
                  LANGGRAPH STATEGRAPH (app/agents/graph.py)
                </div>
                <div style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>Corrective-RAG Handoff Pipeline</div>
              </div>
              <span style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.cyan }}>max_rewrite=1</span>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
              {RAG_NODES.map((node, idx) => {
                const isActive = idx === activeRagIdx;
                const isDone = idx < activeRagIdx;
                const color = isDone ? COLORS.emerald : isActive ? COLORS.cyan : COLORS.textDim;
                return (
                  <React.Fragment key={node}>
                    <div
                      style={{
                        flex: 1,
                        padding: '16px 10px',
                        borderRadius: 10,
                        backgroundColor: isActive ? COLORS.cyanSoft : isDone ? COLORS.emeraldSoft : '#0A0E16',
                        border: `1.5px solid ${isActive || isDone ? color : COLORS.border}`,
                        textAlign: 'center',
                        fontFamily: FONTS.mono,
                        fontSize: 13,
                        fontWeight: 700,
                        color: isActive || isDone ? COLORS.text : COLORS.textDim,
                      }}
                    >
                      {node}
                    </div>
                    {idx < RAG_NODES.length - 1 && (
                      <span style={{ color: isDone ? COLORS.emerald : COLORS.textDim, fontWeight: 700 }}>→</span>
                    )}
                  </React.Fragment>
                );
              })}
            </div>

            <div style={{ marginTop: 16, fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textMuted }}>
              Offline 30-query lexical RAG benchmark: <span style={{ color: COLORS.emerald }}>Hit@1 = 1.0 • Hit@3 = 1.0 • 0/4 cross-clinic leaks</span>
            </div>
          </div>

          {/* Claims Pre-Audit Advisory Card */}
          <div style={{ ...cardStyle, padding: '26px 28px', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div>
                <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.amber, letterSpacing: '0.14em', fontWeight: 700 }}>
                  DRAFT CLAIMS PRE-AUDIT (SYNTHETIC)
                </div>
                <div style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>CDT Validation &amp; Handoff Packet</div>
              </div>
              <span
                style={{
                  fontFamily: FONTS.mono,
                  fontSize: 12,
                  color: COLORS.amber,
                  padding: '5px 12px',
                  borderRadius: 999,
                  backgroundColor: COLORS.amberSoft,
                  border: '1px solid rgba(245,158,11,0.45)',
                }}
              >
                PENDING HUMAN REVIEW
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14, marginTop: 16 }}>
              {[
                { label: 'CDT Codes', val: 'D0120, D1110', color: '#E2E8F0' },
                { label: 'Est. Tariff', val: '$185 (Estimate)', color: COLORS.cyan },
                { label: 'Outbox Event', val: 'rag-<trace_id>', color: COLORS.emerald },
              ].map((m) => (
                <div
                  key={m.label}
                  style={{
                    padding: '14px 16px',
                    borderRadius: 10,
                    backgroundColor: '#0A0E16',
                    border: `1px solid ${COLORS.border}`,
                  }}
                >
                  <div style={{ fontFamily: FONTS.mono, fontSize: 11, color: COLORS.textDim, textTransform: 'uppercase' }}>
                    {m.label}
                  </div>
                  <div style={{ fontFamily: FONTS.mono, fontSize: 16, fontWeight: 700, color: m.color, marginTop: 6 }}>
                    {m.val}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
