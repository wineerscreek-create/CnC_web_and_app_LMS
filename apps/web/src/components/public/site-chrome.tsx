'use client';

import { ArrowRight, ChevronDown, Menu, X } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { CNCLogo } from '@/components/ui/CNCLogo';
import { ThemeToggle } from '@/components/ui/ThemeToggle';
import { getRoleHome } from '@/lib/roleRoutes';
import { cn } from '@/lib/cn';
import { useAppSelector } from '@/store';

const PRIMARY_LINKS = [
  { label: 'Curriculum', href: '/courses' },
  { label: 'Platform Suite', href: '/services' },
  { label: 'Resource Library', href: '/ebooks' },
  { label: 'Faculty', href: '/trainers' },
];

const ABOUT_DROPDOWN_LINKS = [
  { label: 'About', href: '/about' },
  { label: 'Careers', href: '/about/careers' },
  { label: 'Case Studies', href: '/testimonials' },
  { label: 'Notices', href: '/announcements' },
];

const SECONDARY_LINKS = [
  { label: 'Help Center', href: '/faq' },
  { label: 'Contact', href: '/contact' },
];

export function SiteHeader() {
  const pathname = usePathname();
  const [open, setOpen] = React.useState(false);
  const [aboutOpen, setAboutOpen] = React.useState(false);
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
        setAboutOpen(false);
      }
    };
    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setAboutOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, []);

  const aboutActive = ABOUT_DROPDOWN_LINKS.some((item) => pathname.startsWith(item.href));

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

        {/* Desktop Navigation */}
        <nav aria-label="Main Navigation" className="hidden items-center gap-1 lg:flex">
          {PRIMARY_LINKS.map((link) => {
            const active = pathname.startsWith(link.href);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'relative rounded-xl px-3 py-1.5 text-xs font-semibold tracking-wide transition-all duration-200 select-none',
                  active
                    ? 'bg-accent text-accent-foreground shadow-xs border border-accent/40 font-bold'
                    : 'text-foreground/80 hover:bg-muted hover:text-foreground',
                )}
              >
                {link.label}
              </Link>
            );
          })}

          {/* About Dropdown */}
          <div ref={dropdownRef} className="relative">
            <button
              type="button"
              aria-expanded={aboutOpen}
              aria-haspopup="menu"
              onClick={() => setAboutOpen((prev) => !prev)}
              className={cn(
                'inline-flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold tracking-wide transition-all duration-200 select-none',
                aboutActive
                  ? 'bg-accent text-accent-foreground shadow-xs border border-accent/40 font-bold'
                  : 'text-foreground/80 hover:bg-muted hover:text-foreground',
              )}
            >
              <span>About</span>
              <ChevronDown
                className={cn('size-3.5 transition-transform', aboutOpen && 'rotate-180')}
                aria-hidden
              />
            </button>

            {aboutOpen && (
              <div
                role="menu"
                className="absolute left-0 top-full mt-2 w-48 rounded-2xl border border-border bg-card p-1.5 shadow-xl backdrop-blur-xl z-50"
              >
                {ABOUT_DROPDOWN_LINKS.map((item) => {
                  const active = pathname === item.href || (item.href !== '/about' && pathname.startsWith(item.href));
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      role="menuitem"
                      onClick={() => setAboutOpen(false)}
                      className={cn(
                        'block rounded-xl px-3 py-2 text-xs font-semibold transition-colors',
                        active
                          ? 'bg-accent text-accent-foreground font-bold'
                          : 'text-foreground/85 hover:bg-muted hover:text-foreground',
                      )}
                    >
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            )}
          </div>

          <span className="mx-1 h-4 w-px bg-border" aria-hidden />

          {SECONDARY_LINKS.map((link) => {
            const active = pathname.startsWith(link.href);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'relative rounded-xl px-3 py-1.5 text-xs font-semibold tracking-wide transition-all duration-200 select-none',
                  active
                    ? 'bg-accent text-accent-foreground shadow-xs border border-accent/40 font-bold'
                    : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                )}
              >
                {link.label}
              </Link>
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

      {/* Mobile Glass Navigation Drawer (mirrors desktop IA) */}
      {open && (
        <div className="fixed inset-x-0 top-[65px] z-50 p-4 lg:hidden">
          <nav
            aria-label="Mobile Navigation"
            className="mx-auto max-w-md max-h-[80vh] overflow-y-auto rounded-3xl border border-border bg-card/95 p-5 shadow-2xl backdrop-blur-2xl animate-enter space-y-3"
          >
            <div className="space-y-1">
              <p className="px-3 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                Explore
              </p>
              {PRIMARY_LINKS.map((link) => {
                const active = pathname.startsWith(link.href);
                return (
                  <Link
                    key={link.href}
                    href={link.href}
                    onClick={() => setOpen(false)}
                    className={cn(
                      'block rounded-2xl px-4 py-2 text-sm font-semibold transition-colors',
                      active
                        ? 'bg-accent text-accent-foreground font-bold'
                        : 'text-foreground hover:bg-muted',
                    )}
                  >
                    {link.label}
                  </Link>
                );
              })}
            </div>

            <div className="space-y-1 pt-2 border-t border-border">
              <p className="px-3 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                About
              </p>
              {ABOUT_DROPDOWN_LINKS.map((link) => {
                const active = pathname === link.href || (link.href !== '/about' && pathname.startsWith(link.href));
                return (
                  <Link
                    key={link.href}
                    href={link.href}
                    onClick={() => setOpen(false)}
                    className={cn(
                      'block rounded-2xl px-4 py-2 text-sm font-semibold transition-colors',
                      active
                        ? 'bg-accent text-accent-foreground font-bold'
                        : 'text-foreground hover:bg-muted',
                    )}
                  >
                    {link.label}
                  </Link>
                );
              })}
            </div>

            <div className="space-y-1 pt-2 border-t border-border">
              <p className="px-3 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                Support
              </p>
              {SECONDARY_LINKS.map((link) => {
                const active = pathname.startsWith(link.href);
                return (
                  <Link
                    key={link.href}
                    href={link.href}
                    onClick={() => setOpen(false)}
                    className={cn(
                      'block rounded-2xl px-4 py-2 text-sm font-semibold transition-colors',
                      active
                        ? 'bg-accent text-accent-foreground font-bold'
                        : 'text-foreground hover:bg-muted',
                    )}
                  >
                    {link.label}
                  </Link>
                );
              })}
            </div>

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
