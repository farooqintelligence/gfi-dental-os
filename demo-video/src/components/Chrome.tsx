import React from 'react';
import { interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { CHAPTERS, COLORS, FONTS, TOTAL_FRAMES } from '../theme';

function formatTimecode(frame: number, fps: number): string {
  const totalSeconds = Math.min(315, Math.floor(frame / fps));
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export const Chrome: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const activeChapter =
    CHAPTERS.find((c) => frame >= c.start && frame < c.start + c.duration) ??
    CHAPTERS[CHAPTERS.length - 1];

  const localChapterFrame = frame - activeChapter.start;
  const captionOpacity = interpolate(
    localChapterFrame,
    [0, 22, Math.max(24, activeChapter.duration - 22), activeChapter.duration],
    [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // Smooth drifting ambient orbs
  const orb1X = Math.sin(frame / 260) * 110;
  const orb1Y = Math.cos(frame / 310) * 60;
  const orb2X = Math.cos(frame / 290) * 120;
  const orb2Y = Math.sin(frame / 230) * 70;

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
      }}
    >
      {/* Subtle architectural grid overlay */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage:
            'linear-gradient(to right, rgba(255,255,255,0.032) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.032) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          maskImage: 'radial-gradient(ellipse 92% 82% at 50% 45%, #000 35%, transparent 100%)',
        }}
      />

      {/* Ambient glow orbs */}
      <div
        style={{
          position: 'absolute',
          width: 860,
          height: 860,
          borderRadius: '50%',
          top: -320 + orb1Y,
          left: -200 + orb1X,
          background:
            'radial-gradient(circle, rgba(99,102,241,0.18) 0%, rgba(6,182,212,0.07) 45%, transparent 72%)',
          filter: 'blur(34px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          width: 800,
          height: 800,
          borderRadius: '50%',
          bottom: -340 + orb2Y,
          right: -180 + orb2X,
          background:
            'radial-gradient(circle, rgba(16,185,129,0.15) 0%, rgba(6,182,212,0.07) 48%, transparent 72%)',
          filter: 'blur(34px)',
        }}
      />

      {/* Persistent Top Chrome */}
      <div
        style={{
          position: 'absolute',
          top: 28,
          left: 54,
          right: 54,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          zIndex: 40,
        }}
      >
        {/* Left: Enterprise brand pill + chapter badge */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 10,
              padding: '6px 14px 6px 8px',
              borderRadius: 999,
              border: `1px solid ${COLORS.borderStrong}`,
              backgroundColor: 'rgba(17,24,39,0.75)',
            }}
          >
            <div
              style={{
                width: 26,
                height: 26,
                borderRadius: 7,
                background: 'linear-gradient(135deg, #6366F1 0%, #06B6D4 100%)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: FONTS.mono,
                fontWeight: 800,
                fontSize: 11,
                color: '#FFFFFF',
                boxShadow: '0 0 18px rgba(99,102,241,0.45)',
              }}
            >
              GF
            </div>
            <span
              style={{
                fontFamily: FONTS.mono,
                fontSize: 12,
                letterSpacing: '0.14em',
                color: '#E2E8F0',
                fontWeight: 700,
              }}
            >
              GFI DENTAL OS
            </span>
          </div>

          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              padding: '7px 14px',
              borderRadius: 999,
              border: `1px solid ${COLORS.border}`,
              backgroundColor: 'rgba(9,9,11,0.72)',
              fontFamily: FONTS.mono,
              fontSize: 12,
              letterSpacing: '0.12em',
              color: activeChapter.accent,
              fontWeight: 600,
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: '50%',
                backgroundColor: activeChapter.accent,
                boxShadow: `0 0 10px ${activeChapter.accent}`,
              }}
            />
            {activeChapter.index} / 08 · {activeChapter.label}
          </div>
        </div>

        {/* Right: Honesty/scope badge + live timecode */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              padding: '7px 14px',
              borderRadius: 999,
              border: `1px solid ${activeChapter.scopeColor}55`,
              backgroundColor: `${activeChapter.scopeColor}1A`,
              fontFamily: FONTS.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.12em',
              color: activeChapter.scopeColor,
            }}
          >
            {activeChapter.scopeBadge}
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 9,
              padding: '7px 14px',
              borderRadius: 999,
              border: `1px solid ${COLORS.borderStrong}`,
              backgroundColor: 'rgba(17,24,39,0.75)',
              fontFamily: FONTS.mono,
              fontSize: 12,
              color: '#E2E8F0',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: '50%',
                backgroundColor: COLORS.emerald,
                boxShadow: `0 0 10px ${COLORS.emerald}`,
              }}
            />
            {formatTimecode(frame, fps)} / 05:15
          </div>
        </div>
      </div>

      {/* Main Stage */}
      <div style={{ position: 'absolute', inset: 0, zIndex: 10 }}>{children}</div>

      {/* Bottom-third narrative caption */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 26,
          display: 'flex',
          justifyContent: 'center',
          zIndex: 40,
          opacity: captionOpacity,
          pointerEvents: 'none',
        }}
      >
        <div
          style={{
            maxWidth: 1420,
            padding: '11px 24px',
            borderRadius: 999,
            backgroundColor: 'rgba(9,9,11,0.86)',
            border: `1px solid ${COLORS.borderStrong}`,
            backdropFilter: 'blur(12px)',
            boxShadow: '0 14px 36px rgba(0,0,0,0.52)',
            display: 'flex',
            alignItems: 'center',
            gap: 13,
          }}
        >
          <span
            style={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              backgroundColor: activeChapter.accent,
              boxShadow: `0 0 12px ${activeChapter.accent}`,
              flexShrink: 0,
            }}
          />
          <span
            style={{
              fontSize: 18,
              fontWeight: 500,
              letterSpacing: '-0.01em',
              color: '#E2E8F0',
              whiteSpace: 'nowrap',
            }}
          >
            {activeChapter.caption}
          </span>
        </div>
      </div>

      {/* Segmented 8-chapter progress bar */}
      <div
        style={{
          position: 'absolute',
          left: 16,
          right: 16,
          bottom: 6,
          height: 5,
          display: 'flex',
          gap: 6,
          zIndex: 50,
        }}
      >
        {CHAPTERS.map((chapter) => {
          const segProgress = Math.max(
            0,
            Math.min(1, (frame - chapter.start) / chapter.duration),
          );
          const isActive = frame >= chapter.start && frame < chapter.start + chapter.duration;
          const isDone = frame >= chapter.start + chapter.duration;

          return (
            <div
              key={chapter.index}
              style={{
                flex: chapter.duration / TOTAL_FRAMES,
                height: '100%',
                borderRadius: 999,
                backgroundColor: 'rgba(255,255,255,0.09)',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width: `${(segProgress * 100).toFixed(2)}%`,
                  height: '100%',
                  borderRadius: 999,
                  background: isDone
                    ? chapter.accent
                    : isActive
                      ? `linear-gradient(90deg, ${chapter.accent} 0%, #FFFFFF 100%)`
                      : 'transparent',
                  boxShadow: isActive ? `0 0 12px ${chapter.accent}` : 'none',
                }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
};
