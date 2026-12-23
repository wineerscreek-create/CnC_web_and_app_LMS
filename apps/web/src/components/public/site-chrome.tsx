'use client';

import { ArrowRight, ChevronDown, Menu, X } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { CNCLogo } from '@/components/ui/CNCLogo';
import { ThemeToggle } from '@/components/ui/ThemeToggle';
import { PUBLIC_NAV_ITEMS } from '@/lib/nav';
import { getRoleHome } from '@/lib/roleRoutes';
import { cn } from '@/lib/cn';
import { useAppSelector } from '@/store';

export function SiteHeader() {
  const pathname = usePathname();
  const [open, setOpen] = React.useState(false);
  const [openDropdown, setOpenDropdown] = React.useState<string | null>(null);
  const [scrolled, setScrolled] = React.useState(false);
  const dropdownRef = React.useRef<HTMLDivElement | null>(null);
  const { status, user } = useAppSelector((state) => state.auth);

  React.useEffect(() => {
    const handleScroll = () => setScrolled(window.scrollY > 24);
    window.addEventListener('scroll', handleScroll, { passive: true });
    handleScroll();
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  React.useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        setOpenDropdown(null);
      }
    };
    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setOpenDropdown(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, []);

  return (
    <header
      className={cn(
        'sticky top-0 z-40 transition-all duration-300',
        scrolled
          ? 'py-2 px-4 sm:px-6'
          : 'py-3 sm:py-4 px-6 border-b border-border/60 bg-card/80 backdrop-blur-md',
      )}
    >
      <div
        className={cn(
          'mx-auto flex items-center justify-between transition-all duration-300',
          scrolled
            ? 'max-w-[1240px] rounded-2xl border border-border/80 bg-card/92 px-5 py-2.5 shadow-card-hover backdrop-blur-xl'
            : 'max-w-[1240px]',
        )}
      >
        <Link href="/" aria-label="Go to Winners Creek homepage" className="shrink-0">
          <CNCLogo variant="header" priority />
        </Link>

        {/* Desktop Navigation — exactly 5 main items */}
        <nav aria-label="Main Navigation" className="hidden items-center gap-1 lg:flex" ref={dropdownRef}>
          {PUBLIC_NAV_ITEMS.map((item) => {
            if (!item.children) {
              const active = Boolean(item.href && pathname.startsWith(item.href));
              return (
                <Link
                  key={item.label}
                  href={item.href || '/'}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'relative rounded-xl px-3.5 py-1.5 text-xs font-semibold tracking-wide transition-all duration-200 select-none',
                    active
                      ? 'bg-accent text-accent-foreground shadow-xs border border-accent/40 font-bold'
                      : 'text-foreground/80 hover:bg-muted hover:text-foreground',
                  )}
                >
                  {item.label}
                </Link>
              );
            }

            const groupActive = item.children.some((c) => pathname.startsWith(c.href));
            const isOpen = openDropdown === item.label;
            return (
              <div key={item.label} className="relative">
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-haspopup="menu"
                  onClick={() => setOpenDropdown((prev) => (prev === item.label ? null : item.label))}
                  className={cn(
                    'inline-flex items-center gap-1 rounded-xl px-3.5 py-1.5 text-xs font-semibold tracking-wide transition-all duration-200 select-none',
                    groupActive
                      ? 'bg-accent text-accent-foreground shadow-xs border border-accent/40 font-bold'
                      : 'text-foreground/80 hover:bg-muted hover:text-foreground',
                  )}
                >
                  <span>{item.label}</span>
                  <ChevronDown
                    className={cn('size-3.5 transition-transform', isOpen && 'rotate-180')}
                    aria-hidden
                  />
                </button>

                {isOpen && (
                  <div
                    role="menu"
                    className="absolute left-0 top-full mt-2 w-48 rounded-2xl border border-border bg-card p-1.5 shadow-xl backdrop-blur-xl z-50"
                  >
                    {item.children.map((child) => {
                      const active = pathname === child.href || (child.href !== '/about' && pathname.startsWith(child.href));
                      return (
                        <Link
                          key={child.href}
                          href={child.href}
                          role="menuitem"
                          onClick={() => setOpenDropdown(null)}
                          className={cn(
                            'block rounded-xl px-3 py-2 text-xs font-semibold transition-colors',
                            active
                              ? 'bg-accent text-accent-foreground font-bold'
                              : 'text-foreground/85 hover:bg-muted hover:text-foreground',
                          )}
                        >
                          {child.label}
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </nav>

        {/* Right CTA Actions */}
        <div className="flex items-center gap-2.5 sm:gap-3">
          <ThemeToggle />

          {status === 'authenticated' && user ? (
            <Button
              asChild
              variant="primary"
              size="sm"
              className="rounded-xl shadow-xs font-bold text-xs"
            >
              <Link href={getRoleHome(user)}>
                Go to Portal
                <ArrowRight className="size-3.5 ml-1" />
              </Link>
            </Button>
          ) : (
            <>
              <Button
                asChild
                variant="ghost"
                size="sm"
                className="hidden sm:inline-flex text-xs font-semibold text-foreground hover:bg-muted rounded-xl"
              >
                <Link href="/login">Sign In</Link>
              </Button>
              <Button
                asChild
                variant="primary"
                size="sm"
                className="rounded-xl shadow-xs text-xs font-bold"
              >
                <Link href="/signup">Get Started</Link>
              </Button>
            </>
          )}

          {/* Mobile Menu Button */}
          <button
            type="button"
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
            className="flex size-9 items-center justify-center rounded-xl border border-border bg-card text-foreground transition-all hover:bg-muted active:scale-95 lg:hidden"
          >
            {open ? <X className="size-4" aria-hidden /> : <Menu className="size-4" aria-hidden />}
          </button>
        </div>
      </div>

      {/* Mobile Glass Navigation Drawer — mirrors the 5 main items */}
      {open && (
        <div className="fixed inset-x-0 top-[65px] z-50 p-4 lg:hidden">
          <nav
            aria-label="Mobile Navigation"
            className="mx-auto max-w-md max-h-[80vh] overflow-y-auto rounded-3xl border border-border bg-card/95 p-5 shadow-2xl backdrop-blur-2xl animate-enter space-y-2"
          >
            {PUBLIC_NAV_ITEMS.map((item) => {
              if (!item.children) {
                const active = Boolean(item.href && pathname.startsWith(item.href));
                return (
                  <Link
                    key={item.label}
                    href={item.href || '/'}
                    onClick={() => setOpen(false)}
                    className={cn(
                      'block rounded-2xl px-4 py-2 text-sm font-semibold transition-colors',
                      active
                        ? 'bg-accent text-accent-foreground font-bold'
                        : 'text-foreground hover:bg-muted',
                    )}
                  >
                    {item.label}
                  </Link>
                );
              }
              return (
                <div key={item.label} className="space-y-1 pt-2 border-t border-border">
                  <p className="px-4 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                    {item.label}
                  </p>
                  {item.children.map((child) => {
                    const active = pathname === child.href || (child.href !== '/about' && pathname.startsWith(child.href));
                    return (
                      <Link
                        key={child.href}
                        href={child.href}
                        onClick={() => setOpen(false)}
                        className={cn(
                          'block rounded-2xl px-4 py-2 text-sm font-semibold transition-colors',
                          active
                            ? 'bg-accent text-accent-foreground font-bold'
                            : 'text-foreground hover:bg-muted',
                        )}
                      >
                        {child.label}
                      </Link>
                    );
                  })}
                </div>
              );
            })}

            <div className="pt-3 border-t border-border flex flex-col gap-2">
              {status === 'authenticated' && user ? (
                <Link
                  href={getRoleHome(user)}
                  onClick={() => setOpen(false)}
                  className="block rounded-xl px-4 py-2.5 text-center text-sm font-bold bg-primary text-primary-foreground hover:bg-primary/90 shadow-sm"
                >
                  Go to Portal
                </Link>
              ) : (
                <>
                  <Link
                    href="/login"
                    onClick={() => setOpen(false)}
                    className="block rounded-xl px-4 py-2.5 text-center text-sm font-semibold border border-border text-foreground bg-card hover:bg-muted"
                  >
                    Sign In
                  </Link>
                  <Link
                    href="/signup"
                    onClick={() => setOpen(false)}
                    className="block rounded-xl px-4 py-2.5 text-center text-sm font-bold bg-primary text-primary-foreground hover:bg-primary/90 shadow-sm"
                  >
                    Get Started
                  </Link>
                </>
              )}
            </div>
          </nav>
        </div>
      )}
    </header>
  );
}

export { SiteHeader as PublicNavigation };
export { SiteFooter } from './SiteFooter';
import { SiteFooter } from './SiteFooter';
import { PublicSiteBackground } from '@/components/3d';

export function PublicPage({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative min-h-screen bg-background text-foreground flex flex-col selection:bg-accent/20 selection:text-foreground overflow-x-hidden">
      <PublicSiteBackground />
      <a href="#main" className="skip-link sr-only focus:not-sr-only focus:p-4 focus:bg-card focus:fixed focus:z-50">
        Skip to main content
      </a>
      <SiteHeader />
      <main id="main" className="relative z-10 flex-1">{children}</main>
      <SiteFooter />
    </div>
  );
}
