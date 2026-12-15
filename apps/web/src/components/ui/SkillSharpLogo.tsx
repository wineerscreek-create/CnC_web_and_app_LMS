'use client';

import * as React from 'react';
import { SkillSharpAnimatedLogo } from '@/components/brand/SkillSharpAnimatedLogo';
import { cn } from '@/lib/cn';

export type LogoVariant =
  | 'full'
  | 'compact'
  | 'header'
  | 'navbar'
  | 'sidebar'
  | 'mobile'
  | 'footer'
  | 'auth'
  | 'invoice'
  | 'dashboard'
  | 'loading'
  | 'intro';

export interface SkillSharpLogoProps {
  variant?: LogoVariant;
  className?: string;
  imgClassName?: string;
  priority?: boolean;
  alt?: string;
}

const variantConfig: Record<
  LogoVariant,
  { wrapper: string; size: 'intro' | 'hero' | 'navbar'; animated: boolean; emblemOnly?: boolean; theme?: 'light' | 'dark' }
> = {
  intro: {
    wrapper: 'max-w-[340px] sm:max-w-[440px]',
    size: 'intro',
    animated: true,
  },
  loading: {
    wrapper: 'max-w-[260px]',
    size: 'hero',
    animated: true,
  },
  header: {
    wrapper: 'h-12 sm:h-14 flex items-center',
    size: 'navbar',
    animated: true,
  },
  navbar: {
    wrapper: 'h-12 sm:h-14 flex items-center',
    size: 'navbar',
    animated: true,
  },
  sidebar: {
    wrapper: 'h-11 sm:h-12 flex items-center',
    size: 'navbar',
    animated: false,
  },
  compact: {
    wrapper: 'h-10 w-12 sm:h-11 sm:w-14 flex items-center justify-center shrink-0',
    size: 'navbar',
    animated: false,
    emblemOnly: true,
  },
  mobile: {
    wrapper: 'h-10 sm:h-11 flex items-center shrink-0',
    size: 'navbar',
    animated: false,
  },
  auth: {
    wrapper: 'flex items-center justify-center py-1',
    size: 'hero',
    animated: true,
  },
  footer: {
    wrapper: 'h-12 sm:h-14 flex items-center',
    size: 'navbar',
    animated: false,
    theme: 'dark',
  },
  invoice: {
    wrapper: 'h-10 flex items-center',
    size: 'navbar',
    animated: false,
  },
  dashboard: {
    wrapper: 'h-12 sm:h-14 flex items-center',
    size: 'navbar',
    animated: false,
  },
  full: {
    wrapper: 'h-12 sm:h-14 md:h-16 flex items-center',
    size: 'navbar',
    animated: true,
  },
};

export function SkillSharpLogo({
  variant = 'full',
  className,
  imgClassName,
}: SkillSharpLogoProps) {
  const cfg = variantConfig[variant] || variantConfig.full;

  return (
    <div className={cn('relative inline-flex items-center select-none', cfg.wrapper, className)}>
      <SkillSharpAnimatedLogo
        size={cfg.size}
        animated={cfg.animated}
        emblemOnly={cfg.emblemOnly}
        theme={cfg.theme}
        className={imgClassName}
      />
    </div>
  );
}

// Re-export under legacy names so existing imports continue working without breaking anything
export type CNCLogoProps = SkillSharpLogoProps;
export type WinnersCreekLogoProps = SkillSharpLogoProps;
export const CNCLogo = SkillSharpLogo;
export const WinnersCreekLogo = SkillSharpLogo;
