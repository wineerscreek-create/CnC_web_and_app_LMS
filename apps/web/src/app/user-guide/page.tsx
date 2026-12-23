'use client';

import * as React from 'react';
import Link from 'next/link';
import {
  Bookmark,
  BookmarkCheck,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Home,
  List,
  ShieldCheck,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useAppSelector } from '@/store';
import type { Role } from '@/lib/roleRoutes';

interface BookChapter {
  id: string;
  number: number;
  title: string;
  summary: string;
  paragraphs: string[];
  steps?: string[];
  tip?: string;
}

const LEARNER_CHAPTERS: BookChapter[] = [
  {
    id: 'welcome',
    number: 1,
    title: 'Welcome to SkillSharp',
    summary: 'A friendly introduction to your learning companion.',
    paragraphs: [
      'Welcome! SkillSharp (Winners Creek LMS) helps you build practical communication, teamwork, interview, and workplace skills step by step.',
      'You do not need any technical background to use this guide. Turn the pages just like a book whenever you want help finding a feature.',
    ],
    tip: 'Use the Table of Contents button at any time to jump straight to a chapter.',
  },
  {
    id: 'create-account',
    number: 2,
    title: 'How to Create Your Account',
    summary: 'Getting started as a new learner in a few easy minutes.',
    paragraphs: ['If your college has not already created your account, you can sign up directly from the home page.'],
    steps: [
      'Select the "Get Started" button at the top of the home page.',
      'Enter your full name, email address, and choose a strong password.',
      'Confirm your email message if prompted, then sign in.',
    ],
  },
  {
    id: 'login',
    number: 3,
    title: 'How to Log In',
    summary: 'Returning to your personal workspace safely.',
    paragraphs: ['Whenever you return, click "Sign In" and enter the email address and password connected to your account.'],
    steps: [
      'Click "Sign In" on the home page.',
      'Type your email and password.',
      'If you forget your password, click "Forgot Password" to receive a reset email.',
    ],
  },
  {
    id: 'home-screen',
    number: 4,
    title: 'Understanding Your Home Screen',
    summary: 'Finding your way around the six simple sections on the left.',
    paragraphs: [
      'After signing in, you will see a clean menu grouped into six sections: Overview, Curriculum, Labs & Simulations, Evaluation, Career & Comms, and Account & Billing.',
      'On a phone or tablet, tap the menu button in the top-left corner to open or close the list.',
    ],
  },
  {
    id: 'courses',
    number: 5,
    title: 'Finding and Joining Courses',
    summary: 'Discovering courses that match your goals.',
    paragraphs: [
      'You can explore recommended courses right on the public home page without logging in.',
      'Once signed in, open Curriculum → Enrolled Courses to see all courses assigned to or joined by you.',
    ],
  },
  {
    id: 'lessons',
    number: 6,
    title: 'Watching Lessons',
    summary: 'Learning comfortably at your own pace.',
    paragraphs: [
      'Open any enrolled course to view its modules and lessons in order. Completed lessons are marked so you can always pick up right where you left off.',
    ],
  },
  {
    id: 'live-classes',
    number: 7,
    title: 'Attending Live Classes',
    summary: 'Joining real-time sessions with your faculty.',
    paragraphs: [
      'Open Curriculum → Live Sessions to see upcoming classes, dates, and join buttons. Join a few minutes early to check your audio.',
    ],
  },
  {
    id: 'ebooks',
    number: 8,
    title: 'Reading eBooks',
    summary: 'Opening guides and reference books anytime.',
    paragraphs: [
      'Visit Curriculum → Resource Library to browse digital books and reading guides shared for your learning.',
    ],
  },
  {
    id: 'games',
    number: 9,
    title: 'Practicing and Playing Learning Games',
    summary: 'Building confidence through interactive skill simulations.',
    paragraphs: [
      'Open Labs & Simulations → Skill Simulations to play games assigned to your batch. Upcoming games show their start date, active games can be launched right away, and ended games keep your past scores.',
      'You will also see your own private Batch Rank, College Rank, and Global Rank—other learners’ personal details are never shown.',
    ],
  },
  {
    id: 'assessments',
    number: 10,
    title: 'Taking Assessments',
    summary: 'How quizzes and evaluations work.',
    paragraphs: [
      'Open Evaluation → Assessments to check active and upcoming tests. Read the timer and rules before you begin, and submit your answers when ready.',
    ],
  },
  {
    id: 'results',
    number: 11,
    title: 'Understanding Your Results and Progress',
    summary: 'Tracking your growth across 8 Pillars and 102 Parameters.',
    paragraphs: [
      'Your Competency Index (EEDI) shows your readiness across 8 pillars and 102 measurable parameters. Missing evidence is never counted as zero—it simply shows what has not been reviewed yet.',
    ],
  },
  {
    id: 'achievements',
    number: 12,
    title: 'Viewing Achievements',
    summary: 'Celebrating badges and completed milestones.',
    paragraphs: ['Open Evaluation → Credentials to view earned badges, milestones, and completed certificates.'],
  },
  {
    id: 'career-tools',
    number: 13,
    title: 'Using Career Tools',
    summary: 'Free resume check and course finder on the public home page.',
    paragraphs: [
      'The free ATS Resume Analyzer and Course Recommendation tool are available right on the public home page. Visitors without an account can run up to 3 free resume checks every 24 hours; resumes are never permanently saved.',
    ],
  },
  {
    id: 'profile',
    number: 14,
    title: 'Managing Your Profile',
    summary: 'Updating your photo, password, and preferences.',
    paragraphs: ['Use the menu at the top-right corner of the screen to change your photo, adjust your theme, open Account Settings, or sign out safely.'],
  },
  {
    id: 'payments',
    number: 15,
    title: 'Understanding Payments and Fee Receipts',
    summary: 'Checking invoices and downloading receipts.',
    paragraphs: ['Open Account & Billing → Billing & Invoices to review verified payments, pending balances, and downloadable fee slips.'],
  },
  {
    id: 'support',
    number: 16,
    title: 'Getting Help and Support',
    summary: 'How to reach our team whenever you are stuck.',
    paragraphs: ['Use the Help Center or Contact page from the bottom of any screen to ask questions, report an issue, or request assistance.'],
  },
  {
    id: 'faq',
    number: 17,
    title: 'Frequently Asked Questions',
    summary: 'Quick answers to common everyday questions.',
    paragraphs: [
      'Why is a game locked? Upcoming games open on their start date, and ended games close after their deadline.',
      'Are my free resume uploads saved? No. Anonymous uploads are checked in memory and deleted right after your results appear.',
    ],
  },
];

const STAFF_CHAPTERS: Partial<Record<Role, BookChapter[]>> = {
  TRAINER: [
    {
      id: 'staff-trainer',
      number: 18,
      title: 'Faculty Companion',
      summary: 'Simple guide for managing cohorts, classes, and skill simulations.',
      paragraphs: [
        'Use Cohorts to view assigned learners and take attendance, Evaluation to manage assessments and assign simulations with custom CSV question templates, and Analytics to export progress reports.',
      ],
    },
  ],
  HOD: [
    {
      id: 'staff-hod',
      number: 18,
      title: 'Department Head (SPOC) Companion',
      summary: 'Overseeing learners, faculty, attendance, and reports in your department.',
      paragraphs: [
        'Your workspace only displays records for your own department. Use Directory, Attendance, Performance, and Governance to review progress and download department summaries.',
      ],
    },
  ],
  ADMIN: [
    {
      id: 'staff-admin',
      number: 18,
      title: 'Institution Admin Companion',
      summary: 'Managing departments, cohorts, users, billing, and reports.',
      paragraphs: [
        'Use Organization to set up departments and import CSV rosters, Identity & Access to assign roles, Analytics for EEDI and simulation insights, and Operations for billing and audit records.',
      ],
    },
  ],
  SUPER_ADMIN: [
    {
      id: 'staff-super-admin',
      number: 18,
      title: 'Platform Admin Companion',
      summary: 'Managing tenants, catalog, quality, and platform operations.',
      paragraphs: [
        'Use Tenants for academic and corporate organizations, Catalog for courses/eBooks/simulations, Quality for EEDI benchmarks and testimonials, and Finance & Ops for revenue, services, and recruitment.',
      ],
    },
  ],
};

function getChaptersForRole(role?: Role | null): BookChapter[] {
  if (!role || role === 'STUDENT') return LEARNER_CHAPTERS;
  const extra = STAFF_CHAPTERS[role] || [];
  return [...LEARNER_CHAPTERS, ...extra];
}

export default function BookStyleUserGuidePage() {
  const user = useAppSelector((state) => state.auth.user);
  const role = (user?.role as Role | undefined) ?? 'STUDENT';
  const chapters = React.useMemo(() => getChaptersForRole(role), [role]);

  // Page index: 0 = Cover Page, 1 = Table of Contents, 2..N+1 = Chapters
  const totalPages = chapters.length + 2;
  const [pageIdx, setPageIdx] = React.useState(0);
  const [bookmarks, setBookmarks] = React.useState<string[]>([]);
  const [showToc, setShowToc] = React.useState(false);

  // Restore saved page from URL ?chapter= or localStorage on mount
  React.useEffect(() => {
    try {
      const savedBm = localStorage.getItem('skillsharp_guide_bookmarks');
      if (savedBm) setBookmarks(JSON.parse(savedBm));

      const params = new URLSearchParams(window.location.search);
      const chParam = params.get('chapter');
      if (chParam) {
        const idx = chapters.findIndex((c) => c.id === chParam);
        if (idx >= 0) {
          setPageIdx(idx + 2);
          return;
        }
      }
      const savedPage = Number(localStorage.getItem(`skillsharp_guide_page_${role}`));
      if (!Number.isNaN(savedPage) && savedPage >= 0 && savedPage < totalPages) {
        setPageIdx(savedPage);
      }
    } catch {
      // ignore storage errors
    }
  }, [chapters, role, totalPages]);

  const goToPage = (nextIdx: number) => {
    const clamped = Math.max(0, Math.min(totalPages - 1, nextIdx));
    setPageIdx(clamped);
    setShowToc(false);
    try {
      localStorage.setItem(`skillsharp_guide_page_${role}`, String(clamped));
      const url = new URL(window.location.href);
      if (clamped >= 2) {
        url.searchParams.set('chapter', chapters[clamped - 2].id);
      } else {
        url.searchParams.delete('chapter');
      }
      window.history.replaceState({}, '', url.toString());
    } catch {
      // ignore
    }
  };

  const currentChapter = pageIdx >= 2 ? chapters[pageIdx - 2] : null;
  const isBookmarked = currentChapter ? bookmarks.includes(currentChapter.id) : false;

  const toggleBookmark = () => {
    if (!currentChapter) return;
    const next = isBookmarked
      ? bookmarks.filter((id) => id !== currentChapter.id)
      : [...bookmarks, currentChapter.id];
    setBookmarks(next);
    try {
      localStorage.setItem('skillsharp_guide_bookmarks', JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const progressPct = Math.round(((pageIdx + 1) / totalPages) * 100);

  return (
    <div className="min-h-screen bg-[#faf7f2] dark:bg-background text-foreground px-4 py-6 sm:px-6 sm:py-10">
      <div className="mx-auto max-w-3xl space-y-5">
        {/* Top bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Button asChild variant="secondary" size="sm" className="rounded-xl">
              <Link href="/">
                <Home className="size-3.5 mr-1" /> Home
              </Link>
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setShowToc((prev) => !prev)}
              className="rounded-xl"
            >
              <List className="size-3.5 mr-1" /> Contents
            </Button>
          </div>

          <div className="flex items-center gap-3 text-xs font-semibold text-muted-foreground">
            <span data-testid="guide-page-indicator">
              Page {pageIdx + 1} of {totalPages}
            </span>
            {currentChapter && (
              <button
                type="button"
                onClick={toggleBookmark}
                aria-label={isBookmarked ? 'Remove bookmark' : 'Bookmark this chapter'}
                className="inline-flex items-center gap-1 rounded-lg border border-border bg-card px-2.5 py-1 text-foreground hover:bg-muted transition-colors"
              >
                {isBookmarked ? (
                  <BookmarkCheck className="size-3.5 text-primary" />
                ) : (
                  <Bookmark className="size-3.5" />
                )}
                <span>{isBookmarked ? 'Saved' : 'Bookmark'}</span>
              </button>
            )}
          </div>
        </div>

        {/* Reading Progress */}
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-border/60">
          <div
            className="h-full bg-primary transition-all duration-300"
            style={{ width: `${progressPct}%` }}
            aria-label={`Reading progress: ${progressPct}%`}
          />
        </div>

        {/* Optional floating Contents drawer */}
        {showToc && (
          <div className="rounded-3xl border border-border bg-card p-5 shadow-lg space-y-3">
            <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
              Table of Contents
            </p>
            <div className="grid gap-1.5 sm:grid-cols-2">
              {chapters.map((ch, idx) => (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => goToPage(idx + 2)}
                  className={`flex items-center justify-between rounded-xl px-3 py-2 text-left text-xs font-medium transition-colors ${
                    pageIdx === idx + 2
                      ? 'bg-primary/10 text-primary font-bold'
                      : 'hover:bg-muted text-foreground'
                  }`}
                >
                  <span className="truncate">
                    {ch.number}. {ch.title}
                  </span>
                  {bookmarks.includes(ch.id) && (
                    <BookmarkCheck className="size-3.5 text-primary shrink-0 ml-1" />
                  )}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Book Page Surface */}
        <article className="min-h-[440px] rounded-3xl border border-border bg-card p-7 sm:p-12 shadow-card transition-all duration-300 flex flex-col justify-between">
          {pageIdx === 0 && (
            <div className="flex flex-1 flex-col items-center justify-center text-center space-y-5 py-8">
              <div className="size-16 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
                <BookOpen className="size-8" />
              </div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
                Digital Handbook
              </p>
              <h1 className="font-serif text-3xl sm:text-5xl font-bold text-heading leading-tight">
                Your Friendly Guide to SkillSharp
              </h1>
              <p className="max-w-md text-sm sm:text-base text-muted-foreground leading-relaxed">
                A simple, step-by-step book written in everyday English for learners and educators. Turn the page to begin.
              </p>
              <Button
                type="button"
                variant="primary"
                size="lg"
                onClick={() => goToPage(1)}
                className="rounded-2xl font-bold mt-2"
              >
                Open Table of Contents
                <ChevronRight className="size-4 ml-1" />
              </Button>
            </div>
          )}

          {pageIdx === 1 && (
            <div className="space-y-6">
              <div>
                <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
                  Table of Contents
                </p>
                <h1 className="mt-1 font-serif text-2xl sm:text-3xl font-bold text-heading">
                  Chapters
                </h1>
              </div>
              <ol className="space-y-2">
                {chapters.map((ch, idx) => (
                  <li key={ch.id}>
                    <button
                      type="button"
                      onClick={() => goToPage(idx + 2)}
                      className="flex w-full items-baseline justify-between gap-4 border-b border-dashed border-border pb-2 text-left text-sm hover:text-primary transition-colors"
                    >
                      <span className="font-medium">
                        Chapter {ch.number}: {ch.title}
                      </span>
                      <span className="text-xs font-mono text-muted-foreground shrink-0">
                        p. {idx + 3}
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {currentChapter && (
            <div className="space-y-6">
              <div>
                <p className="text-xs font-bold uppercase tracking-widest text-primary">
                  Chapter {currentChapter.number}
                </p>
                <h1 className="mt-1 font-serif text-2xl sm:text-3xl font-bold text-heading">
                  {currentChapter.title}
                </h1>
                <p className="mt-1.5 text-sm italic text-muted-foreground">
                  {currentChapter.summary}
                </p>
              </div>

              <div className="space-y-4 text-base leading-relaxed text-foreground/90 font-serif">
                {currentChapter.paragraphs.map((p, i) => (
                  <p key={i}>{p}</p>
                ))}
              </div>

              {currentChapter.steps && currentChapter.steps.length > 0 && (
                <ol className="space-y-2 rounded-2xl bg-muted/40 border border-border p-5 text-sm text-foreground list-decimal pl-9">
                  {currentChapter.steps.map((s, i) => (
                    <li key={i} className="leading-relaxed">
                      {s}
                    </li>
                  ))}
                </ol>
              )}

              {currentChapter.tip && (
                <div className="rounded-2xl border border-accent/30 bg-accent/10 p-4 text-xs text-foreground">
                  <strong>Helpful Tip:</strong> {currentChapter.tip}
                </div>
              )}
            </div>
          )}

          {/* Page Turn Footer */}
          <div className="mt-10 flex items-center justify-between border-t border-border pt-5">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={pageIdx === 0}
              onClick={() => goToPage(pageIdx - 1)}
              className="rounded-xl"
            >
              <ChevronLeft className="size-4 mr-1" /> Previous Page
            </Button>

            <span className="text-xs text-muted-foreground flex items-center gap-1">
              <ShieldCheck className="size-3.5 text-primary" />
              <Link href="/privacy-policy" className="hover:underline">
                Privacy Policy
              </Link>
            </span>

            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={pageIdx === totalPages - 1}
              onClick={() => goToPage(pageIdx + 1)}
              className="rounded-xl"
            >
              Next Page <ChevronRight className="size-4 ml-1" />
            </Button>
          </div>
        </article>
      </div>
    </div>
  );
}
