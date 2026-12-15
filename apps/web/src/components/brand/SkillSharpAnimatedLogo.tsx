'use client';

import * as React from 'react';
import { cn } from '@/lib/cn';
import { useOptionalTheme } from '@/lib/theme/ThemeContext';

const PILLARS = ['UPSKILL', 'EMPLOYABILITY', 'PRODUCTIVITY'] as const;
const SKILL_LETTERS = ['s', 'k', 'i', 'l', 'l'];
const SHARP_LETTERS = ['s', 'h', 'a', 'r', 'p'];

export interface SkillSharpAnimatedLogoProps {
  /** Override theme; defaults to the active app theme */
  theme?: 'light' | 'dark';
  /** 'intro' (full stage), 'hero' (medium), or 'navbar' (compact header/footer/sidebar) */
  size?: 'intro' | 'hero' | 'navbar';
  /** Disable entrance/loop animations for small static contexts (e.g., invoice/compact) */
  animated?: boolean;
  /** Render emblem icon only (for collapsed sidebar / compact icon slots) */
  emblemOnly?: boolean;
  /** Increment to replay the entrance sequence */
  animationKey?: number;
  className?: string;
}

export function SkillSharpAnimatedLogo({
  theme: themeProp,
  size = 'navbar',
  animated = true,
  emblemOnly = false,
  animationKey = 0,
  className,
}: SkillSharpAnimatedLogoProps) {
  const themeCtx = useOptionalTheme();
  const contextIsDark = themeCtx?.isDark ?? false;
  const [mounted, setMounted] = React.useState(false);
  const [activePillarIndex, setActivePillarIndex] = React.useState(0);
  const [phaseReady, setPhaseReady] = React.useState(!animated);
  const [reducedMotion, setReducedMotion] = React.useState(false);

  React.useEffect(() => {
    setMounted(true);
    if (typeof window !== 'undefined' && window.matchMedia) {
      const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
      setReducedMotion(mq.matches);
      const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
      mq.addEventListener?.('change', onChange);
      return () => mq.removeEventListener?.('change', onChange);
    }
  }, []);

  const isDark = themeProp ? themeProp === 'dark' : mounted ? contextIsDark : false;
  const isIntro = size === 'intro';
  const isHero = size === 'hero';
  const shouldAnimate = animated && !reducedMotion;

  const colors = {
    navyPrimary: isDark ? '#60A5FA' : '#063573',
    goldPrimary: isDark ? '#FBBF24' : '#FFA800',
    goldGlow: isDark ? 'rgba(251, 191, 36, 0.35)' : 'rgba(255, 168, 0, 0.22)',
    navyGlow: isDark ? 'rgba(96, 165, 250, 0.30)' : 'rgba(6, 53, 115, 0.15)',
    taglineText: isDark ? '#E2E8F0' : '#063573',
    pillActive: isDark ? '#FBBF24' : '#FFA800',
    pillInactive: isDark ? 'rgba(148, 163, 184, 0.25)' : 'rgba(6, 53, 115, 0.18)',
  };

  React.useEffect(() => {
    setActivePillarIndex(0);
    if (!shouldAnimate) {
      setPhaseReady(true);
      return;
    }

    setPhaseReady(false);
    const startTimeout = setTimeout(() => {
      setPhaseReady(true);
    }, 2250);

    return () => clearTimeout(startTimeout);
  }, [animationKey, shouldAnimate]);

  React.useEffect(() => {
    if (!phaseReady || !shouldAnimate) return;

    const interval = setInterval(() => {
      setActivePillarIndex((prev) => (prev + 1) % PILLARS.length);
    }, 2200);

    return () => clearInterval(interval);
  }, [phaseReady, shouldAnimate]);

  return (
    <div
      key={animationKey}
      role="img"
      aria-label="Skill Sharp - Upskill, Employability, Productivity"
      className={cn(
        'inline-flex items-center select-none transition-all duration-500 max-w-full',
        !isIntro && (isHero ? 'gap-3.5 sm:gap-5' : 'gap-2.5'),
        className
      )}
      style={
        isIntro
          ? { gap: 'clamp(12px, min(3vw, 3.5dvh), 40px)' }
          : undefined
      }
    >
      {/* PHASE 1: Left Rising Figure & Star Vector Emblem */}
      <div
        className={cn(
          'relative flex-shrink-0',
          shouldAnimate && 'ss-icon-entrance',
          !isIntro && (isHero ? 'w-14 h-14 sm:w-20 sm:h-20' : 'w-9 h-9 sm:w-10 sm:h-10')
        )}
        style={
          isIntro
            ? {
                width: 'clamp(52px, min(15.5vw, 24dvh), 260px)',
                height: 'clamp(52px, min(15.5vw, 24dvh), 260px)',
              }
            : undefined
        }
      >
        <div
          className="absolute inset-1.5 rounded-full blur-lg transition-colors duration-500 pointer-events-none"
          style={{
            background: `radial-gradient(circle, ${colors.goldGlow} 0%, ${colors.navyGlow} 70%, transparent 100%)`,
          }}
        />

        <svg
          viewBox="0 0 160 160"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className={cn(
            'w-full h-full relative z-10 overflow-visible',
            shouldAnimate && 'ss-icon-float'
          )}
          aria-hidden="true"
        >
          <path
            d="M52 44C20 62 6 95 16 116C23 130 42 126 56 114C36 120 24 114 23 100C21 82 34 62 52 44Z"
            fill={colors.goldPrimary}
            className="transition-colors duration-500"
          />
          <path
            d="M24 146C55 144 82 128 96 105C78 122 52 135 24 146Z"
            fill={colors.navyPrimary}
            className="transition-colors duration-500"
          />
          <path
            d="M40 136C64 132 84 118 96 98C78 112 60 125 40 136Z"
            fill={colors.goldPrimary}
            className="transition-colors duration-500"
          />
          <circle
            cx="76"
            cy="34"
            r="13"
            fill={colors.navyPrimary}
            className="transition-colors duration-500"
          />
          <path
            d="M36 86C52 68 70 60 88 53C104 47 118 35 128 21C118 44 103 66 84 82L96 76C83 102 60 122 36 134C54 114 68 94 66 80C64 71 50 75 36 86Z"
            fill={colors.navyPrimary}
            className="transition-colors duration-500"
          />
          <g
            className={shouldAnimate ? 'ss-star-twinkle' : undefined}
            style={{ transformOrigin: '134px 20px' }}
          >
            <path
              d="M134 2L138 16L152 20L138 24L134 38L130 24L116 20L130 16L134 2Z"
              fill={colors.goldPrimary}
              className="transition-colors duration-500"
            />
          </g>
        </svg>
      </div>

      {/* PHASE 2 & 3: Brand Wordmark + Single-Word Rotating Pillar Tagline */}
      {!emblemOnly && (
        <div className="flex flex-col justify-center min-w-0">
          <div
            className={cn(
              'flex items-center font-extrabold tracking-tight leading-none font-heading',
              !isIntro && (isHero ? 'text-3xl sm:text-4xl' : 'text-xl sm:text-2xl')
            )}
            style={
              isIntro
                ? { fontSize: 'clamp(32px, min(8.8vw, 13.5dvh), 144px)' }
                : undefined
            }
          >
            <span
              className="inline-flex transition-colors duration-500"
              style={{ color: colors.navyPrimary }}
            >
              {SKILL_LETTERS.map((char, idx) => (
                <span
                  key={`skill-${idx}`}
                  className={cn('inline-block', shouldAnimate && 'ss-letter-spring')}
                  style={shouldAnimate ? { animationDelay: `${0.85 + idx * 0.09}s` } : undefined}
                >
                  {char}
                </span>
              ))}
            </span>

            <span
              className="inline-flex relative transition-colors duration-500"
              style={{ color: colors.goldPrimary }}
            >
              {SHARP_LETTERS.map((char, idx) => (
                <span
                  key={`sharp-${idx}`}
                  className={cn('inline-block', shouldAnimate && 'ss-letter-spring')}
                  style={shouldAnimate ? { animationDelay: `${1.35 + idx * 0.09}s` } : undefined}
                >
                  {char}
                </span>
              ))}

              {/* Bullseye Target Badge snapping in above 'p' */}
              <div
                className={cn(
                  'absolute pointer-events-none',
                  shouldAnimate && 'ss-target-snap',
                  !isIntro &&
                    (isHero
                      ? '-top-5 sm:-top-6 right-0 w-6 h-6 sm:w-8 sm:h-8'
                      : '-top-3 right-0 w-4 h-4')
                )}
                style={{
                  ...(isIntro
                    ? {
                        width: 'clamp(20px, min(5.8vw, 8.8dvh), 90px)',
                        height: 'clamp(20px, min(5.8vw, 8.8dvh), 90px)',
                        top: 'calc(-0.62 * clamp(20px, min(5.8vw, 8.8dvh), 90px))',
                        right: '0.06em',
                      }
                    : {}),
                  ...(shouldAnimate ? { animationDelay: '1.9s' } : {}),
                }}
              >
                {shouldAnimate && (
                  <span
                    className="absolute inset-0 rounded-full ss-target-ripple"
                    style={{
                      border: `2px solid ${colors.goldPrimary}`,
                      animationDelay: '2.05s',
                    }}
                  />
                )}
                <svg
                  viewBox="0 0 60 60"
                  fill="none"
                  xmlns="http://www.w3.org/2000/svg"
                  className="w-full h-full overflow-visible"
                  aria-hidden="true"
                >
                  <circle
                    cx="28"
                    cy="32"
                    r="22"
                    stroke={colors.navyPrimary}
                    strokeWidth="4.5"
                    className="transition-colors duration-500"
                  />
                  <circle
                    cx="28"
                    cy="32"
                    r="13"
                    stroke={colors.navyPrimary}
                    strokeWidth="4.5"
                    className="transition-colors duration-500"
                  />
                  <circle
                    cx="28"
                    cy="32"
                    r="4.5"
                    fill={colors.navyPrimary}
                    className="transition-colors duration-500"
                  />
                  <g
                    className={shouldAnimate ? 'ss-arrow-strike' : undefined}
                    style={shouldAnimate ? { animationDelay: '1.98s' } : undefined}
                  >
                    <path
                      d="M28 32L52 8"
                      stroke={colors.goldPrimary}
                      strokeWidth="4.2"
                      strokeLinecap="round"
                      className="transition-colors duration-500"
                    />
                    <path
                      d="M46 7H54V15L49 18V12H42L46 7Z"
                      fill={colors.goldPrimary}
                      className="transition-colors duration-500"
                    />
                  </g>
                </svg>
              </div>
            </span>
          </div>

          {/* PHASE 3: Single-Word Tagline Showcase */}
          <div
            className={cn(
              'flex items-center justify-between gap-2',
              !isIntro && (isHero ? 'mt-2 h-5 sm:h-6' : 'mt-0.5 h-3.5')
            )}
            style={
              isIntro
                ? {
                    marginTop: 'clamp(8px, min(1.8vw, 2dvh), 24px)',
                    height: 'clamp(18px, min(3.4vw, 3.6dvh), 36px)',
                  }
                : undefined
            }
          >
            <div
              className={cn(
                'relative flex-1 h-full overflow-hidden flex items-center',
                isIntro ? 'min-w-[140px]' : isHero ? 'min-w-[130px]' : 'min-w-[96px]'
              )}
            >
              {PILLARS.map((word, idx) => {
                const isActive = phaseReady && activePillarIndex === idx;
                return (
                  <span
                    key={word}
                    className={cn(
                      'absolute left-0.5 font-bold uppercase transition-all duration-500 ease-out whitespace-nowrap',
                      !isIntro &&
                        (isHero
                          ? 'text-[10px] sm:text-xs tracking-[0.22em]'
                          : 'text-[8px] sm:text-[9px] tracking-[0.18em]'),
                      isActive
                        ? 'opacity-100 translate-y-0 blur-0'
                        : 'opacity-0 translate-y-3 blur-[3px] pointer-events-none'
                    )}
                    style={{
                      color: colors.taglineText,
                      ...(isIntro
                        ? {
                            fontSize: 'clamp(10px, min(2.1vw, 2.2dvh), 22px)',
                            letterSpacing: '0.26em',
                          }
                        : {}),
                    }}
                  >
                    {word}
                  </span>
                );
              })}
            </div>

            <div
              className={cn(
                'flex items-center gap-1 transition-opacity duration-500 shrink-0',
                phaseReady ? 'opacity-100' : 'opacity-0'
              )}
            >
              {PILLARS.map((word, idx) => {
                const active = activePillarIndex === idx;
                return (
                  <span
                    key={word}
                    className="rounded-full transition-all duration-500"
                    style={{
                      width: active
                        ? isIntro
                          ? '18px'
                          : isHero
                          ? '14px'
                          : '9px'
                        : isIntro || isHero
                        ? '6px'
                        : '3px',
                      height: isIntro ? '5px' : isHero ? '4px' : '2.5px',
                      backgroundColor: active ? colors.pillActive : colors.pillInactive,
                    }}
                  />
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
