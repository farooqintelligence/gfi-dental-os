import React from 'react';
import { COLORS, FONTS } from './theme';

export const GfiDentalOsPoster: React.FC = () => {
  return (
    <div
      style={{
        position: 'relative',
        width: '100%',
        height: '100%',
        overflow: 'hidden',
        backgroundColor: COLORS.bg,
        fontFamily: FONTS.sans,
        color: COLORS.text,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Subtle architectural grid overlay */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage:
            'linear-gradient(to right, rgba(255,255,255,0.04) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.04) 1px, transparent 100px), linear-gradient(to bottom, rgba(255,255,255,0.04) 1px, transparent 1px)',
          backgroundSize: '72px 72px',
          maskImage: 'radial-gradient(ellipse 88% 80% at 50% 50%, #000 35%, transparent 100%)',
        }}
      />

      {/* Cinematic glow orbs */}
      <div
        style={{
          position: 'absolute',
          width: 960,
          height: 960,
          borderRadius: '50%',
          top: -340,
          left: -180,
          background:
            'radial-gradient(circle, rgba(99,102,241,0.30) 0%, rgba(6,182,212,0.10) 45%, transparent 72%)',
          filter: 'blur(40px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          width: 920,
          height: 920,
          borderRadius: '50%',
          bottom: -360,
          right: -160,
          background:
            'radial-gradient(circle, rgba(16,185,129,0.24) 0%, rgba(6,182,212,0.10) 45%, transparent 72%)',
          filter: 'blur(40px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          width: 680,
          height: 680,
          borderRadius: '50%',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          background:
            'radial-gradient(circle, rgba(99,102,241,0.22) 0%, rgba(6,182,212,0.09) 40%, transparent 70%)',
          filter: 'blur(30px)',
        }}
      />

      {/* Subtle architectural ghost wireframe behind hero */}
      <svg
        width={1920}
        height={1080}
        style={{ position: 'absolute', inset: 0, opacity: 0.24, pointerEvents: 'none' }}
      >
        <line x1="120" y1="540" x2="1800" y2="540" stroke="rgba(255,255,255,0.14)" strokeWidth="1" strokeDasharray="8 10" />
        <circle cx="960" cy="540" r="300" stroke="rgba(99,102,241,0.35)" strokeWidth="1" fill="none" />
        <circle cx="960" cy="540" r="460" stroke="rgba(6,182,212,0.22)" strokeWidth="1" strokeDasharray="6 10" fill="none" />
        <rect x="110" y="340" width="210" height="84" rx="14" stroke="rgba(255,255,255,0.18)" fill="rgba(17,24,39,0.35)" />
        <rect x="110" y="656" width="210" height="84" rx="14" stroke="rgba(6,182,212,0.25)" fill="rgba(17,24,39,0.35)" />
        <rect x="1600" y="340" width="210" height="84" rx="14" stroke="rgba(245,158,11,0.25)" fill="rgba(17,24,39,0.35)" />
        <rect x="1600" y="656" width="210" height="84" rx="14" stroke="rgba(16,185,129,0.28)" fill="rgba(17,24,39,0.35)" />
      </svg>

      {/* Outer subtle glass border frame */}
      <div
        style={{
          position: 'absolute',
          inset: 34,
          borderRadius: 28,
          border: '1px solid rgba(255,255,255,0.09)',
          pointerEvents: 'none',
        }}
      />

      {/* Top corner metadata */}
      <div
        style={{
          position: 'absolute',
          top: 64,
          left: 84,
          right: 84,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div
            style={{
              width: 38,
              height: 38,
              borderRadius: 10,
              background: 'linear-gradient(135deg, #6366F1 0%, #06B6D4 100%)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontFamily: FONTS.mono,
              fontWeight: 800,
              fontSize: 15,
              color: '#FFFFFF',
              boxShadow: '0 0 26px rgba(99,102,241,0.55)',
            }}
          >
            GF
          </div>
          <span
            style={{
              fontFamily: FONTS.mono,
              fontSize: 15,
              letterSpacing: '0.18em',
              color: '#E2E8F0',
              fontWeight: 700,
            }}
          >
            GFI DENTAL OS · KEYNOTE
          </span>
        </div>

        <div
          style={{
            padding: '8px 18px',
            borderRadius: 999,
            border: `1px solid ${COLORS.borderStrong}`,
            backgroundColor: 'rgba(17,24,39,0.68)',
            fontFamily: FONTS.mono,
            fontSize: 14,
            color: COLORS.textMuted,
            letterSpacing: '0.08em',
          }}
        >
          1920 × 1080 · 30 FPS · 8 CHAPTERS
        </div>
      </div>

      {/* Main Centered Hero */}
      <div
        style={{
          position: 'relative',
          zIndex: 10,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          padding: '0 120px',
        }}
      >
        {/* Top eyebrow */}
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 12,
            padding: '10px 24px',
            borderRadius: 999,
            border: '1px solid rgba(99,102,241,0.5)',
            backgroundColor: 'rgba(99,102,241,0.14)',
            boxShadow: '0 0 36px rgba(99,102,241,0.22)',
            marginBottom: 30,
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
          <span
            style={{
              fontFamily: FONTS.mono,
              fontSize: 15,
              fontWeight: 700,
              letterSpacing: '0.18em',
              color: '#C7D2FE',
            }}
          >
            ENTERPRISE MULTI-TENANT AI OPERATING SYSTEM
          </span>
        </div>

        {/* Title */}
        <h1
          style={{
            margin: 0,
            fontSize: 132,
            lineHeight: 1.0,
            fontWeight: 800,
            letterSpacing: '-0.045em',
            background: 'linear-gradient(180deg, #FFFFFF 0%, #CBD5E1 100%)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
            textShadow: '0 18px 60px rgba(99,102,241,0.22)',
          }}
        >
          GFI Dental OS
        </h1>

        {/* Subtitle */}
        <p
          style={{
            margin: '24px 0 0',
            fontSize: 34,
            fontWeight: 500,
            letterSpacing: '-0.015em',
            color: '#CBD5E1',
          }}
        >
          5-Minute Full Architecture, Agentic Workflows &amp; Vision Keynote
        </p>

        {/* Badges line */}
        <div
          style={{
            marginTop: 32,
            display: 'inline-flex',
            alignItems: 'center',
            padding: '12px 28px',
            borderRadius: 14,
            backgroundColor: 'rgba(17,24,39,0.78)',
            border: `1px solid ${COLORS.borderStrong}`,
            boxShadow: '0 14px 40px rgba(0,0,0,0.45)',
            fontFamily: FONTS.mono,
            fontSize: 20,
            fontWeight: 600,
            color: '#E2E8F0',
            letterSpacing: '0.02em',
          }}
        >
          <span style={{ color: COLORS.emerald }}>191 Tests</span>
          <span style={{ margin: '0 16px', color: COLORS.textDim }}>•</span>
          <span style={{ color: COLORS.cyan }}>PG17 RLS</span>
          <span style={{ margin: '0 16px', color: COLORS.textDim }}>•</span>
          <span style={{ color: '#A5B4FC' }}>LangGraph</span>
          <span style={{ margin: '0 16px', color: COLORS.textDim }}>•</span>
          <span style={{ color: COLORS.amber }}>Outbox DLQ</span>
        </div>

        {/* Centered Glowing Play Button */}
        <div
          style={{
            marginTop: 52,
            position: 'relative',
            width: 142,
            height: 142,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <div
            style={{
              position: 'absolute',
              inset: -20,
              borderRadius: '50%',
              background:
                'radial-gradient(circle, rgba(99,102,241,0.45) 0%, rgba(6,182,212,0.22) 45%, transparent 72%)',
              filter: 'blur(14px)',
            }}
          />
          <div
            style={{
              position: 'absolute',
              inset: -8,
              borderRadius: '50%',
              border: '1px solid rgba(255,255,255,0.2)',
            }}
          />
          <div
            style={{
              position: 'relative',
              width: 126,
              height: 126,
              borderRadius: '50%',
              background: 'linear-gradient(135deg, rgba(99,102,241,0.95) 0%, rgba(6,182,212,0.92) 100%)',
              border: '2px solid rgba(255,255,255,0.65)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              boxShadow:
                '0 20px 60px rgba(99,102,241,0.55), 0 0 42px rgba(6,182,212,0.45), inset 0 2px 6px rgba(255,255,255,0.4)',
            }}
          >
            <svg width={52} height={52} viewBox="0 0 24 24" style={{ marginLeft: 7 }}>
              <path d="M5 3.5 L20.5 12 L5 20.5 Z" fill="#FFFFFF" />
            </svg>
          </div>
        </div>

        {/* Watch pill */}
        <div
          style={{
            marginTop: 34,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 12,
            padding: '15px 34px',
            borderRadius: 999,
            backgroundColor: '#FFFFFF',
            color: '#09090B',
            fontFamily: FONTS.mono,
            fontSize: 18,
            fontWeight: 800,
            letterSpacing: '0.12em',
            boxShadow: '0 16px 44px rgba(255,255,255,0.22), 0 0 32px rgba(99,102,241,0.35)',
          }}
        >
          <span>▶</span>
          <span>WATCH FULL 5:15 HD DEMO</span>
        </div>
      </div>

      {/* Bottom footer bar */}
      <div
        style={{
          position: 'absolute',
          bottom: 62,
          left: 84,
          right: 84,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          fontFamily: FONTS.mono,
          fontSize: 15,
          color: COLORS.textMuted,
        }}
      >
        <span>github.com/farooqintelligence/gfi-dental-os</span>
        <span>FastAPI · Next.js 16 · PostgreSQL 17 · LangGraph · Docker</span>
      </div>
    </div>
  );
};
