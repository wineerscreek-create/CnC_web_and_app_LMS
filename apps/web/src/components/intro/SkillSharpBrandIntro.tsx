'use client';

import * as React from 'react';
import { createPortal } from 'react-dom';
import { ArrowRight } from 'lucide-react';
import { SkillSharpAnimatedLogo } from '@/components/brand/SkillSharpAnimatedLogo';
import { cn } from '@/lib/cn';
import { useOptionalTheme } from '@/lib/theme/ThemeContext';

const STORAGE_KEY = 'skillsharp_intro_viewed';
const EXPLORE_REVEAL_MS = 5500;
const FADE_OUT_DURATION_MS = 500;

interface SkillSharpBrandIntroProps {
  onComplete?: () => void;
  forceShow?: boolean;
}

/**
 * Full-screen opening brand intro centered around the original SkillSharp animation.
 * Automatically scales to the available viewport while reserving bottom space for
 * the "Explore Now" button (revealed after ~5.5s, or immediately under reduced motion).
 */
export function SkillSharpBrandIntro({ onComplete, forceShow }: SkillSharpBrandIntroProps) {
  const themeCtx = useOptionalTheme();
  const isDark = themeCtx?.isDark ?? false;
  const [mounted, setMounted] = React.useState(false);
  const [isVisible, setIsVisible] = React.useState(false);
  const [isExiting, setIsExiting] = React.useState(false);
  const [showExplore, setShowExplore] = React.useState(false);
  const [animationKey, setAnimationKey] = React.useState(0);

  const revealTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const exitTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimers = React.useCallback(() => {
    if (revealTimerRef.current) {
      clearTimeout(revealTimerRef.current);
      revealTimerRef.current = null;
    }
    if (exitTimerRef.current) {
      clearTimeout(exitTimerRef.current);
      exitTimerRef.current = null;
    }
  }, []);

  const handleExploreClick = React.useCallback(() => {
    if (isExiting) return;
    clearTimers();
    setIsExiting(true);

    try {
      sessionStorage.setItem(STORAGE_KEY, 'true');
    } catch {
      // sessionStorage unavailable
    }

    exitTimerRef.current = setTimeout(() => {
      setIsVisible(false);
      setIsExiting(false);
      onComplete?.();
    }, FADE_OUT_DURATION_MS);
  }, [clearTimers, isExiting, onComplete]);

  const startAnimation = React.useCallback(() => {
    clearTimers();
    setIsExiting(false);
    setShowExplore(false);

    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (prefersReducedMotion) {
      setShowExplore(true);
      return;
    }

    revealTimerRef.current = setTimeout(() => {
      setShowExplore(true);
    }, EXPLORE_REVEAL_MS);
  }, [clearTimers]);

  React.useEffect(() => {
    setMounted(true);

    let hasIntroParam = false;
    let alreadyViewed = false;
    try {
      const urlParams = new URLSearchParams(window.location.search);
      hasIntroParam = urlParams.get('intro') === 'true';
      alreadyViewed = sessionStorage.getItem(STORAGE_KEY) === 'true';
    } catch {
      // sessionStorage unavailable
    }

    if (forceShow || hasIntroParam || !alreadyViewed) {
      setIsVisible(true);
      startAnimation();
    }

    const handleReplayEvent = () => {
      setIsVisible(true);
      setAnimationKey((prev) => prev + 1);
      startAnimation();
    };

    window.addEventListener('skillsharp:replay-intro', handleReplayEvent);
    return () => {
      window.removeEventListener('skillsharp:replay-intro', handleReplayEvent);
      clearTimers();
    };
  }, [forceShow, startAnimation, clearTimers]);

  React.useEffect(() => {
    if (!isVisible) return;
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = originalOverflow;
    };
  }, [isVisible]);

  if (!mounted || !isVisible) return null;

  const content = (
    <aside
      role="region"
      aria-label="SkillSharp Brand Introduction"
      className={cn(
        'fixed inset-0 z-[9999] grid grid-rows-[1fr_auto] w-screen h-screen supports-[height:100dvh]:h-[100dvh] overflow-hidden select-none transition-opacity duration-500 ease-out',
        'px-4 sm:px-8 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1.5rem,env(safe-area-inset-bottom))]',
        isDark ? 'bg-[#070D19]' : 'bg-[#F8FAFC]',
        isExiting ? 'opacity-0 pointer-events-none' : 'opacity-100'
      )}
    >
      {/* Clean Reference Ambient Radial Lighting */}
      <div
        className="absolute inset-0 pointer-events-none transition-opacity duration-500"
        style={{
          backgroundImage: isDark
            ? 'radial-gradient(circle at 50% 45%, rgba(30, 58, 138, 0.24) 0%, rgba(7, 13, 25, 0) 65%)'
            : 'radial-gradient(circle at 50% 45%, rgba(255, 168, 0, 0.08) 0%, rgba(6, 53, 115, 0.05) 45%, transparent 72%)',
        }}
      />

      {/* Primary Full-Viewport SkillSharp Logo Animation */}
      <div className="relative z-10 flex items-center justify-center min-h-0 w-full">
        <SkillSharpAnimatedLogo size="intro" animationKey={animationKey} />
      </div>

      {/* Reserved Bottom Area for "Explore Now" */}
      <div className="relative z-10 flex items-center justify-center min-h-[56px] sm:min-h-[68px] pt-4">
        <div
          className={cn(
            'transition-all duration-500 ease-out',
            showExplore
              ? 'opacity-100 translate-y-0'
              : 'opacity-0 translate-y-3 pointer-events-none'
          )}
        >
          {showExplore && (
            <button
              type="button"
              onClick={handleExploreClick}
              aria-label="Explore Now — Enter SkillSharp Website"
              className={cn(
                'group inline-flex items-center gap-2.5 rounded-full px-8 py-3 sm:px-10 sm:py-3.5 text-sm sm:text-base font-bold transition-all duration-300 hover:scale-[1.03] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 cursor-pointer shadow-lg',
                isDark
                  ? 'bg-amber-400 text-slate-950 hover:bg-amber-300 shadow-amber-400/20 focus-visible:ring-amber-300 focus-visible:ring-offset-[#070D19]'
                  : 'bg-[#063573] text-white hover:bg-[#0A499D] shadow-[#063573]/25 focus-visible:ring-[#063573] focus-visible:ring-offset-[#F8FAFC]'
              )}
            >
              <span>Explore Now</span>
              <ArrowRight className="size-4 sm:size-5 transition-transform duration-300 group-hover:translate-x-1" />
            </button>
          )}
        </div>
      </div>
    </aside>
  );

  return createPortal(content, document.body);
}

/**
 * Programmatic helper to trigger intro replay from anywhere in the app
 */
export function replaySkillSharpIntro(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // sessionStorage unavailable
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('skillsharp:replay-intro'));
  }
}
