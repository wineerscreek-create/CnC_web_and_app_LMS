'use client';

import { ChevronDown, ChevronLeft, ChevronRight, Lock, X } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import * as React from 'react';

import { Avatar } from '@/components/ui/misc';
import { CNCLogo } from '@/components/ui/CNCLogo';
import { cn } from '@/lib/cn';
import { NAVIGATION, PORTAL_SUBTITLE, type NavGroup, type NavItem } from '@/lib/nav';
import { ROLE_LABEL, type Role } from '@/lib/roleRoutes';
import type { SessionUser } from '@/store/authSlice';

function isItemActive(pathname: string, item: NavItem, home?: string): boolean {
  if (!item.href || item.href === '#') return false;
  if (home && item.href === home) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function isGroupActive(pathname: string, group: NavGroup, home?: string): boolean {
  return group.items.some((item) => isItemActive(pathname, item, home));
}

export function Sidebar({
  user,
  open,
  onClose,
  side = 'left',
}: {
  user: SessionUser;
  open: boolean;
  onClose: () => void;
  side?: 'left' | 'right';
}) {
  const isRight = side === 'right';
  const pathname = usePathname();
  const role = user.role as Role;
  const groups = React.useMemo(() => NAVIGATION[role] ?? [], [role]);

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

  // Track which main tabs are expanded. Always auto-expand the group containing the active route.
  const [openGroups, setOpenGroups] = React.useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    groups.forEach((g) => {
      if (isGroupActive(pathname, g, user.home)) {
        initial[g.label] = true;
      }
    });
    return initial;
  });

  // Keep active group expanded when navigating via deep link or back/forward
  React.useEffect(() => {
    const activeGroup = groups.find((g) => isGroupActive(pathname, g, user.home));
    if (activeGroup) {
      setOpenGroups((prev) => (prev[activeGroup.label] ? prev : { ...prev, [activeGroup.label]: true }));
    }
  }, [pathname, groups, user.home]);

  const toggleGroup = (label: string) => {
    setOpenGroups((prev) => ({ ...prev, [label]: !prev[label] }));
  };

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('cnc_sidebar_collapsed', String(next));
      } catch {}
      return next;
    });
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
          'fixed inset-y-0 z-40 flex shrink-0 flex-col py-5 transition-all duration-300 ease-out lg:static lg:h-full lg:z-auto',
          collapsed ? 'w-[252px] lg:w-[76px] px-2' : 'w-[252px] px-3.5',
          isRight ? 'right-0 border-l' : 'left-0 border-r',
          open ? 'translate-x-0' : isRight ? 'translate-x-full lg:translate-x-0' : '-translate-x-full lg:translate-x-0',
          'bg-card text-foreground border-border shadow-xs',
        )}
      >
        {/* Brand header */}
        <div className="flex flex-col gap-2.5 px-2 pb-4 border-b border-border">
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
                className="hidden lg:flex size-7 items-center justify-center rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              >
                {collapsed ? <ChevronRight className="size-4" /> : <ChevronLeft className="size-4" />}
              </button>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close navigation"
                className="rounded-lg p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted lg:hidden"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
          </div>

          {!collapsed && (
            <div className="flex flex-col animate-in fade-in duration-200">
              <span className="inline-flex w-fit items-center rounded-md bg-muted px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-foreground border border-border">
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

        {/* Collapsible main tabs (6 / 6 / 5 / 5 / 6) */}
        <div className="flex-1 overflow-y-auto pr-1 py-4 scroll-thin space-y-1.5">
          {groups.map((group) => {
            const groupActive = isGroupActive(pathname, group, user.home);
            const isSingle = group.items.length === 1;
            const firstItem = group.items[0];
            const GroupIcon = group.icon ?? firstItem?.icon;
            const isExpanded = Boolean(openGroups[group.label]) || groupActive;

            // Single-item main tab: direct link (zero extra click friction)
            if (isSingle && firstItem) {
              const Icon = GroupIcon || firstItem.icon;
              const active = isItemActive(pathname, firstItem, user.home);
              return (
                <div key={group.label} data-testid={`nav-group-${group.label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}>
                  <Link
                    href={firstItem.href}
                    onClick={onClose}
                    title={collapsed ? group.label : undefined}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'group relative flex items-center gap-2.5 rounded-xl text-sm font-semibold transition-colors duration-150',
                      collapsed ? 'px-2 py-2.5 justify-center' : 'px-3 py-2.5',
                      active
                        ? 'bg-primary/10 text-primary'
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
                    {!collapsed && <span className="truncate">{group.label}</span>}
                    {active && (
                      <span
                        className={cn(
                          'absolute top-1/2 -translate-y-1/2 h-5 w-1 bg-primary',
                          isRight ? 'right-0 rounded-l-full' : 'left-0 rounded-r-full',
                        )}
                        aria-hidden="true"
                      />
                    )}
                  </Link>
                </div>
              );
            }

            // Multi-item main tab: expandable/collapsible accordion group
            return (
              <div
                key={group.label}
                data-testid={`nav-group-${group.label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                className="space-y-1"
              >
                {collapsed ? (
                  <Link
                    href={firstItem?.href || '#'}
                    onClick={onClose}
                    title={group.label}
                    aria-current={groupActive ? 'page' : undefined}
                    className={cn(
                      'group relative flex items-center justify-center rounded-xl px-2 py-2.5 text-sm font-semibold transition-colors',
                      groupActive
                        ? 'bg-primary/10 text-primary'
                        : 'text-foreground/85 hover:bg-muted/70 hover:text-foreground',
                    )}
                  >
                    {GroupIcon && <GroupIcon className="size-4 shrink-0" aria-hidden />}
                    {groupActive && (
                      <span
                        className={cn(
                          'absolute top-1/2 -translate-y-1/2 h-5 w-1 bg-primary',
                          isRight ? 'right-0 rounded-l-full' : 'left-0 rounded-r-full',
                        )}
                        aria-hidden="true"
                      />
                    )}
                  </Link>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => toggleGroup(group.label)}
                      aria-expanded={isExpanded}
                      className={cn(
                        'group relative flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors duration-150 text-left',
                        groupActive
                          ? 'bg-primary/8 text-primary'
                          : 'text-foreground/85 hover:bg-muted/70 hover:text-foreground',
                      )}
                    >
                      {GroupIcon && (
                        <GroupIcon
                          className={cn(
                            'size-4 shrink-0 transition-colors',
                            groupActive ? 'text-primary' : 'text-muted-foreground group-hover:text-foreground',
                          )}
                          aria-hidden
                        />
                      )}
                      <span className="min-w-0 flex-1 truncate">{group.label}</span>
                      <ChevronDown
                        className={cn(
                          'size-3.5 shrink-0 text-muted-foreground transition-transform duration-200',
                          isExpanded && 'rotate-180',
                        )}
                        aria-hidden
                      />
                    </button>

                    {isExpanded && (
                      <ul className="ml-4 border-l border-border/80 pl-2.5 space-y-0.5">
                        {group.items.map((item) => {
                          const active = isItemActive(pathname, item, user.home);
                          const Icon = item.icon;
                          return (
                            <li key={`${group.label}-${item.href}`}>
                              {item.locked ? (
                                <div className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium opacity-50 cursor-not-allowed text-muted-foreground">
                                  <Icon className="size-3.5 shrink-0" aria-hidden />
                                  <span className="truncate">{item.label}</span>
                                  <Lock className="ml-auto size-3" aria-hidden />
                                </div>
                              ) : (
                                <Link
                                  href={item.href}
                                  onClick={onClose}
                                  aria-current={active ? 'page' : undefined}
                                  className={cn(
                                    'flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150',
                                    active
                                      ? 'bg-primary/10 text-primary font-semibold'
                                      : 'text-muted-foreground hover:bg-muted/70 hover:text-foreground',
                                  )}
                                >
                                  <Icon
                                    className={cn(
                                      'size-3.5 shrink-0',
                                      active ? 'text-primary' : 'text-muted-foreground',
                                    )}
                                    aria-hidden
                                  />
                                  <span className="truncate">{item.label}</span>
                                </Link>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </>
                )}
              </div>
            );
          })}
        </div>

        {/* User bar at bottom */}
        <div className="border-t border-border pt-3 mt-auto">
          <div
            className={cn(
              'flex items-center gap-2.5 rounded-xl border border-border bg-card p-2.5 transition-all duration-200 hover:border-accent/40',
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
        </div>
      </aside>
    </>
  );
}

export { Sidebar as PortalSidebar };
