'use client';

import { ChevronLeft, ChevronRight, Lock, LogOut, X } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import * as React from 'react';

import { Avatar } from '@/components/ui/misc';
import { CNCLogo } from '@/components/ui/CNCLogo';
import { cn } from '@/lib/cn';
import { NAVIGATION, PORTAL_SUBTITLE, type NavItem } from '@/lib/nav';
import { ROLE_LABEL, type Role } from '@/lib/roleRoutes';
import { useAppDispatch } from '@/store';
import { signOut, type SessionUser } from '@/store/authSlice';

function isItemActive(pathname: string, item: NavItem, home?: string): boolean {
  if (!item.href || item.href === '#') return false;
  if (home && item.href === home) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

export function Sidebar({
  user,
  open,
  onClose,
}: {
  user: SessionUser;
  open: boolean;
  onClose: () => void;
  /** @deprecated All portals now consistently render navigation on the left side. */
  side?: 'left' | 'right';
}) {
  const pathname = usePathname();
  const dispatch = useAppDispatch();
  const role = user.role as Role;

  // Flatten all authorized destinations into direct, single-level clickable links.
  const items = React.useMemo(
    () => (NAVIGATION[role] ?? []).flatMap((group) => group.items),
    [role],
  );

  const [collapsed, setCollapsed] = React.useState<boolean>(() => {
    if (typeof window !== 'undefined') {
      try {
        return localStorage.getItem('cnc_sidebar_collapsed') === 'true';
      } catch {
        return false;
      }
    }
    return false;
  });

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('cnc_sidebar_collapsed', String(next));
      } catch {}
      return next;
    });
  };

  const handleLogout = () => {
    onClose();
    void dispatch(signOut());
  };

  return (
    <>
      {/* Mobile drawer backdrop */}
      <div
        onClick={onClose}
        aria-hidden
        className={cn(
          'fixed inset-0 z-30 bg-foreground/40 lg:hidden backdrop-blur-xs transition-opacity',
          open ? 'block opacity-100' : 'hidden opacity-0',
        )}
      />
      <aside
        role="navigation"
        aria-label="Portal navigation"
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex shrink-0 flex-col border-r border-border bg-card py-5 text-foreground shadow-xs transition-all duration-300 ease-out lg:static lg:z-auto lg:h-full',
          collapsed ? 'w-[260px] lg:w-[76px] px-2' : 'w-[260px] px-3.5',
          open ? 'translate-x-0' : '-translate-x-full lg:translate-x-0',
        )}
      >
        {/* Top-left brand header & portal/role label */}
        <div className="flex flex-col gap-2.5 border-b border-border px-2 pb-4">
          <div className="flex items-center justify-between">
            <Link
              href="/"
              className="flex items-center overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              aria-label="Go to Winners Creek homepage"
            >
              {collapsed ? (
                <CNCLogo variant="compact" priority />
              ) : (
                <CNCLogo variant="sidebar" priority />
              )}
            </Link>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={toggleCollapsed}
                aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                className="hidden size-7 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground lg:flex"
              >
                {collapsed ? <ChevronRight className="size-4" /> : <ChevronLeft className="size-4" />}
              </button>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close navigation"
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
          </div>

          {!collapsed && (
            <div className="flex flex-col">
              <span className="inline-flex w-fit items-center rounded-md border border-border bg-muted px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-foreground">
                {PORTAL_SUBTITLE[role] || 'Portal'}
              </span>
              {role === 'HOD' && user.departmentName && (
                <span className="mt-1 text-[11px] text-muted-foreground">
                  Data isolation active: {user.departmentName}
                </span>
              )}
            </div>
          )}
        </div>

        {/* Flat, single-level navigation links (no expandable groups or submenus) */}
        <ul className="flex-1 space-y-1 overflow-y-auto py-4 pr-1 scroll-thin">
          {items.map((item) => {
            const Icon = item.icon;
            const active = isItemActive(pathname, item, user.home);

            if (item.locked) {
              return (
                <li key={item.href}>
                  <div
                    title={collapsed ? item.label : item.lockReason}
                    className={cn(
                      'flex cursor-not-allowed items-center gap-2.5 rounded-xl text-sm font-medium text-muted-foreground opacity-55',
                      collapsed ? 'justify-center px-2 py-2.5' : 'px-3 py-2.5',
                    )}
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    {!collapsed && (
                      <>
                        <span className="min-w-0 flex-1 truncate">{item.label}</span>
                        <Lock className="size-3 shrink-0" aria-hidden />
                      </>
                    )}
                  </div>
                </li>
              );
            }

            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onClose}
                  title={collapsed ? item.label : undefined}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'group relative flex items-center gap-2.5 rounded-xl text-sm font-medium transition-colors duration-150',
                    collapsed ? 'justify-center px-2 py-2.5' : 'px-3 py-2.5',
                    active
                      ? 'bg-primary/10 font-semibold text-primary'
                      : 'text-foreground/85 hover:bg-muted/70 hover:text-foreground',
                  )}
                >
                  <Icon
                    className={cn(
                      'size-4 shrink-0 transition-colors',
                      active ? 'text-primary' : 'text-muted-foreground group-hover:text-foreground',
                    )}
                    aria-hidden
                  />
                  {!collapsed && <span className="min-w-0 flex-1 truncate">{item.label}</span>}
                  {active && (
                    <span
                      className="absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-primary"
                      aria-hidden="true"
                    />
                  )}
                </Link>
              </li>
            );
          })}
        </ul>

        {/* User profile & logout at bottom */}
        <div className="mt-auto space-y-2 border-t border-border pt-3">
          <div
            className={cn(
              'flex items-center gap-2.5 rounded-xl border border-border bg-card p-2.5',
              collapsed && 'justify-center p-2',
            )}
          >
            <Avatar name={user.name} color={user.avatarColor} src={user.avatarUrl} size={collapsed ? 28 : 32} />
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <span className="block truncate text-xs font-bold text-foreground">
                  {user.name}
                </span>
                <span className="block truncate text-[10px] font-medium text-muted-foreground">
                  {ROLE_LABEL[role] ?? role}
                </span>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title={collapsed ? 'Log out' : undefined}
            className={cn(
              'flex w-full items-center gap-2.5 rounded-xl border border-border bg-card px-3 py-2 text-xs font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground',
              collapsed && 'justify-center px-2',
            )}
          >
            <LogOut className="size-3.5 shrink-0" aria-hidden />
            {!collapsed && <span>Log out</span>}
          </button>
        </div>
      </aside>
    </>
  );
}
