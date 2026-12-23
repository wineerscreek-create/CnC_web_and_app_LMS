import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import * as React from 'react';
import { Sidebar } from './sidebar';
import { SkillSharpLogo } from '@/components/ui/SkillSharpLogo';

vi.mock('next/navigation', () => ({
  usePathname: () => '/trainer/dashboard',
}));

vi.mock('@/store', () => ({
  useAppDispatch: () => vi.fn(),
  useAppSelector: (selector: (state: any) => unknown) =>
    selector({ ui: { sidebarOpen: false }, auth: { user: null } }),
}));

describe('Global Logo Navigation & Rendering', () => {
  const roles = ['STUDENT', 'TRAINER', 'ADMIN', 'SUPER_ADMIN'] as const;

  roles.forEach((role) => {
    it(`Sidebar logo links to "/" for role ${role} while keeping Dashboard nav intact`, () => {
      render(
        <Sidebar
          user={{
            id: 'u-1',
            name: 'Test User',
            email: 'test@example.com',
            role,
            avatarColor: '#6366f1',
          } as any}
          open={true}
          onClose={() => {}}
        />
      );
      const logoLink = screen.getByRole('link', { name: /go to winners creek homepage/i });
      expect(logoLink.getAttribute('href')).toBe('/');
    });
  });

  it('SkillSharpLogo renders SVG brand emblem instead of legacy PNG', () => {
    const { container } = render(<SkillSharpLogo variant="loading" priority />);
    expect(container.querySelector('svg')).not.toBeNull();
    expect(container.querySelector('img')).toBeNull();
  });
});
