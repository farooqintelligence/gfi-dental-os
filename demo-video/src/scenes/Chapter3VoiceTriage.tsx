import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { COLORS, FONTS, cardStyle, sceneEnvelope } from '../theme';

const TRANSCRIPT = [
  { speaker: 'CALLER', text: '“I broke my lower right molar and it hurts when I drink cold water.”', at: 45, color: '#E2E8F0' },
  { speaker: 'TRIAGE AGENT', text: 'Classifying urgency → ACUTE_PAIN • Checking same-day emergency slot...', at: 180, color: COLORS.cyan },
  { speaker: 'CALLER', text: '“Yes, I can come in around 11 AM today at the Austin branch.”', at: 360, color: '#E2E8F0' },
  { speaker: 'POLICY GATE', text: 'Draft appointment triage queued for front-desk confirmation (no auto-booking).', at: 540, color: COLORS.emerald },
];

const PIPELINE_STEPS = [
  { name: 'Inbound Webhook', detail: 'telephony_mesh.py', at: 90, color: '#E2E8F0' },
  { name: 'Egress Policy Gate', detail: 'ALLOW_EXTERNAL_AI_DATA_EGRESS=false', at: 210, color: COLORS.amber },
  { name: 'Structured Intent', detail: 'Pydantic JSON schema validation', at: 350, color: COLORS.indigo },
  { name: 'Triage Priority', detail: 'URGENT · Endodontic Consult', at: 490, color: COLORS.rose },
  { name: 'Clinic Call Log', detail: 'PHI-safe TelephonyCall row', at: 640, color: COLORS.emerald },
];

export const Chapter3VoiceTriage: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const envelope = sceneEnvelope(frame, 1200, 22, 22);
  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });

  const bars = Array.from({ length: 28 }, (_, i) => i);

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
          <div style={{ fontFamily: FONTS.mono, fontSize: 13, letterSpacing: '0.18em', color: COLORS.indigo, fontWeight: 700, marginBottom: 8 }}>
            AI VOICE RECEPTION &amp; APPOINTMENT TRIAGE
          </div>
          <h2 style={{ margin: 0, fontSize: 50, fontWeight: 700, letterSpacing: '-0.03em' }}>
            Structured Inbound Triage Behind Explicit Egress Controls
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
          SIMULATED CONVERSATION · SYNTHETIC DATA
        </div>
      </div>

      {/* 2-Column Stage */}
      <div style={{ width: 1740, display: 'grid', gridTemplateColumns: '1.1fr 1fr', gap: 28 }}>
        {/* Left: Waveform + Transcript */}
        <div style={{ ...cardStyle, padding: '28px 30px', display: 'flex', flexDirection: 'column', gap: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div>
              <div style={{ fontSize: 21, fontWeight: 700 }}>Inbound Call Simulation</div>
              <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: COLORS.textDim, marginTop: 4 }}>
                POST /api/v1/telephony/calls · demo_mode_enabled=true
              </div>
            </div>
            <span
              style={{
                fontFamily: FONTS.mono,
                fontSize: 12,
                padding: '6px 12px',
                borderRadius: 999,
                backgroundColor: COLORS.indigoSoft,
                color: '#A5B4FC',
                fontWeight: 700,
              }}
            >
              ● SYNTHETIC AUDIO
            </span>
          </div>

          {/* Animated SVG waveform */}
          <div
            style={{
              height: 112,
              borderRadius: 14,
              backgroundColor: '#090D14',
              border: `1px solid ${COLORS.border}`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 10,
              padding: '0 26px',
            }}
          >
            {bars.map((idx) => {
              const wave = Math.abs(Math.sin(frame / 9 + idx * 0.45)) * 0.72 + Math.abs(Math.cos(frame / 15 + idx * 0.2)) * 0.28;
              const h = 14 + wave * 70;
              return (
                <div
                  key={idx}
                  style={{
                    width: 10,
                    height: h,
                    borderRadius: 999,
                    background:
                      idx % 3 === 0
                        ? `linear-gradient(180deg, ${COLORS.cyan}, ${COLORS.indigo})`
                        : `linear-gradient(180deg, #A5B4FC, ${COLORS.indigo})`,
                    opacity: 0.55 + wave * 0.45,
                  }}
                />
              );
            })}
          </div>

          {/* Transcript bubbles */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {TRANSCRIPT.map((line, idx) => {
              const s = spring({ frame: Math.max(0, frame - line.at), fps, config: { damping: 18, stiffness: 115 } });
              if (frame < line.at) return null;
              return (
                <div
                  key={idx}
                  style={{
                    padding: '15px 18px',
                    borderRadius: 12,
                    backgroundColor: '#0A0E16',
                    border: `1px solid ${line.color}44`,
                    borderLeft: `3px solid ${line.color}`,
                    opacity: s,
                    transform: `translateY(${interpolate(s, [0, 1], [14, 0])}px)`,
                  }}
                >
                  <div style={{ fontFamily: FONTS.mono, fontSize: 11, fontWeight: 700, letterSpacing: '0.14em', color: line.color, marginBottom: 5 }}>
                    {line.speaker}
                  </div>
                  <div style={{ fontSize: 16, color: '#E2E8F0', lineHeight: 1.45 }}>{line.text}</div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Structured Agent Workflow + JSON Output */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
          <div style={{ ...cardStyle, padding: '24px 28px' }}>
            <div style={{ fontFamily: FONTS.mono, fontSize: 12, letterSpacing: '0.14em', color: COLORS.cyan, fontWeight: 700, marginBottom: 16 }}>
              AGENT TRIAGE PIPELINE
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
              {PIPELINE_STEPS.map((step) => {
                const done = frame >= step.at;
                return (
                  <div
                    key={step.name}
                    style={{
                      padding: '13px 16px',
                      borderRadius: 10,
                      backgroundColor: done ? `${step.color}14` : '#0A0E16',
                      border: `1px solid ${done ? `${step.color}66` : COLORS.border}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 16, fontWeight: 700, color: done ? COLORS.text : COLORS.textDim }}>
                        {step.name}
                      </div>
                      <div style={{ fontFamily: FONTS.mono, fontSize: 12, color: done ? step.color : COLORS.textDim, marginTop: 2 }}>
                        {step.detail}
                      </div>
                    </div>
                    <span style={{ fontFamily: FONTS.mono, fontSize: 14, fontWeight: 800, color: done ? step.color : COLORS.textDim }}>
                      {done ? '✓' : '…'}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          <div
            style={{
              ...cardStyle,
              padding: '22px 26px',
              backgroundColor: '#0A0D12',
              fontFamily: FONTS.mono,
              fontSize: 14,
              lineHeight: 1.65,
            }}
          >
            <div style={{ fontSize: 11, color: COLORS.textDim, letterSpacing: '0.14em', marginBottom: 10 }}>
              STRUCTURED OUTPUT (DRAFT ONLY)
            </div>
            <div style={{ color: '#94A3B8' }}>{'{'}</div>
            <div style={{ paddingLeft: 18 }}>
              <span style={{ color: COLORS.cyan }}>"intent"</span>: <span style={{ color: COLORS.emerald }}>"emergency_triage"</span>,
            </div>
            <div style={{ paddingLeft: 18 }}>
              <span style={{ color: COLORS.cyan }}>"priority"</span>: <span style={{ color: COLORS.rose }}>"HIGH"</span>,
            </div>
            <div style={{ paddingLeft: 18 }}>
              <span style={{ color: COLORS.cyan }}>"external_ai_egress"</span>: <span style={{ color: COLORS.amber }}>false</span>,
            </div>
            <div style={{ paddingLeft: 18 }}>
              <span style={{ color: COLORS.cyan }}>"requires_human_confirm"</span>: <span style={{ color: COLORS.emerald }}>true</span>
            </div>
            <div style={{ color: '#94A3B8' }}>{'}'}</div>
          </div>
        </div>
      </div>
    </div>
  );
};
