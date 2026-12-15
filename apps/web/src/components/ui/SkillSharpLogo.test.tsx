import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import * as React from 'react';
import {
  SkillSharpLogo,
  CNCLogo,
  WinnersCreekLogo,
  LogoVariant,
} from './SkillSharpLogo';

describe('SkillSharpLogo Component', () => {
  const variants: LogoVariant[] = [
    'full',
    'compact',
    'header',
    'navbar',
    'sidebar',
    'mobile',
    'footer',
    'auth',
    'invoice',
    'dashboard',
    'loading',
    'intro',
  ];

  variants.forEach((variant) => {
    it(`renders new SkillSharp SVG logo for variant: ${variant}`, () => {
      const { container } = render(<SkillSharpLogo variant={variant} />);
      const logo = screen.getByRole('img', { name: /Skill Sharp/i });
      expect(logo).toBeDefined();
      expect(container.querySelector('svg')).not.toBeNull();
      expect(container.querySelector('img')).toBeNull();
    });
  });

  it('CNCLogo and WinnersCreekLogo aliases resolve to SkillSharpLogo', () => {
    const { container: cncContainer } = render(<CNCLogo variant="header" />);
    expect(cncContainer.querySelector('svg')).not.toBeNull();

    const { container: wcContainer } = render(<WinnersCreekLogo variant="footer" />);
    expect(wcContainer.querySelector('svg')).not.toBeNull();
  });

  it('supports custom className', () => {
    const { container } = render(
      <SkillSharpLogo variant="auth" className="custom-test-logo" />
    );
    expect(container.querySelector('.custom-test-logo')).not.toBeNull();
  });
});
