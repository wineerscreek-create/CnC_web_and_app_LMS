import { fireEvent, render, screen, within } from '@testing-library/react';
import * as React from 'react';
import { describe, expect, it, vi } from 'vitest';

import { NAVIGATION, PUBLIC_NAV_ITEMS } from '@/lib/nav';
import { SiteHeader } from '@/components/public/site-chrome';
import { Sidebar } from './sidebar';

vi.mock('@/components/ui/ThemeToggle', () => ({
  ThemeToggle: () => <button type="button">Theme</button>,
}));

let mockPathname = '/student/learning';

vi.mock('next/navigation', () => ({
  usePathname: () => mockPathname,
}));

const dispatch = vi.fn();
vi.mock('@/store', () => ({
  useAppDispatch: () => dispatch,
  useAppSelector: (selector: (state: any) => unknown) =>
    selector({
      ui: { sidebarOpen: false },
      auth: { status: 'unauthenticated', user: null },
    }),
}));

describe('Portal Navigation Architecture (6/6/5/5/6 & Public 5)', () => {
  it('enforces exact main-tab counts for every portal and public navbar', () => {
    expect(NAVIGATION.STUDENT).toHaveLength(6);
    expect(NAVIGATION.TRAINER).toHaveLength(6);
    expect(NAVIGATION.HOD).toHaveLength(5);
    expect(NAVIGATION.ADMIN).toHaveLength(5);
    expect(NAVIGATION.SUPER_ADMIN).toHaveLength(6);
    expect(PUBLIC_NAV_ITEMS).toHaveLength(5);
  });

  it('has zero duplicate navigation hrefs within any portal', () => {
    for (const role of ['STUDENT', 'TRAINER', 'HOD', 'ADMIN', 'SUPER_ADMIN'] as const) {
      const hrefs = NAVIGATION[role].flatMap((g) => g.items.map((i) => i.href));
      const unique = new Set(hrefs);
      expect(unique.size, `Duplicate href found in ${role} navigation`).toBe(hrefs.length);
    }

    const publicHrefs = PUBLIC_NAV_ITEMS.flatMap((i) =>
      i.children ? i.children.map((c) => c.href) : i.href ? [i.href] : [],
    );
    expect(new Set(publicHrefs).size).toBe(publicHrefs.length);
  });

  it('keeps Trainer Profile and Super Admin Profile out of sidebars', () => {
    const trainerHrefs = NAVIGATION.TRAINER.flatMap((g) => g.items.map((i) => i.href));
    expect(trainerHrefs).not.toContain('/trainer/profile');

    const superHrefs = NAVIGATION.SUPER_ADMIN.flatMap((g) => g.items.map((i) => i.href));
    expect(superHrefs).not.toContain('/super-admin/profile');
  });

  it('auto-expands the active group, marks aria-current, and toggles other groups', () => {
    mockPathname = '/student/learning';
    render(
      <Sidebar
        user={{
          id: 'u1',
          name: 'Test Learner',
          role: 'STUDENT',
          roleLabel: 'Learner',
          home: '/student/dashboard',
        } as any}
        open
        onClose={() => {}}
      />,
    );

    const nav = screen.getByRole('navigation', { name: /portal navigation/i });
    const current = within(nav).getByRole('link', { current: 'page' });
    expect(current).toHaveAttribute('href', '/student/learning');

    // Expand Labs & Simulations group
    const labsBtn = within(nav).getByRole('button', { name: /labs & simulations/i });
    expect(labsBtn).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(labsBtn);
    expect(labsBtn).toHaveAttribute('aria-expanded', 'true');
    expect(within(nav).getByRole('link', { name: /ai presentation coach/i })).toHaveAttribute(
      'href',
      '/student/practice/presentation-coach',
    );
  });

  it('renders public navbar with 5 main items and Company dropdown', () => {
    mockPathname = '/';
    render(<SiteHeader />);
    const mainNav = screen.getByRole('navigation', { name: /main navigation/i });
    expect(within(mainNav).getByRole('link', { name: 'Curriculum' })).toHaveAttribute('href', '/courses');
    expect(within(mainNav).getByRole('link', { name: 'Platform Suite' })).toHaveAttribute('href', '/services');
    expect(within(mainNav).getByRole('link', { name: 'Library' })).toHaveAttribute('href', '/ebooks');
    expect(within(mainNav).getByRole('link', { name: 'Faculty' })).toHaveAttribute('href', '/trainers');

    const companyBtn = within(mainNav).getByRole('button', { name: 'Company' });
    expect(companyBtn).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(companyBtn);
    expect(companyBtn).toHaveAttribute('aria-expanded', 'true');
    expect(within(mainNav).getByRole('menuitem', { name: 'About' })).toHaveAttribute('href', '/about');
    expect(within(mainNav).getByRole('menuitem', { name: 'FAQ' })).toHaveAttribute('href', '/faq');
    expect(within(mainNav).getByRole('menuitem', { name: 'Contact' })).toHaveAttribute('href', '/contact');
  });
});
