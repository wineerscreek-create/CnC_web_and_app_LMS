'use client';

import {
  Award,
  Building2,
  CalendarClock,
  ChevronRight,
  Clock,
  Dices,
  Flame,
  Gamepad2,
  Globe,
  Headphones,
  Inbox,
  KeyRound,
  Lock,
  Mic,
  Search,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Trophy,
  Users,
} from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';

import { PageHeader } from '@/components/shared/page-header';
import { ProgressBar } from '@/components/shared/progress-bits';
import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardSubtitle, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { cn } from '@/lib/cn';
import { formatDate, num } from '@/lib/format';
import { iconFor } from '@/lib/icons';

const GAME_META: Record<
  string,
  {
    icon: any;
    tagline: string;
    mechanicLabel: string;
  }
> = {
  'read-escape': {
    icon: KeyRound,
    tagline: 'Cryptic Chamber Vault',
    mechanicLabel: 'Lockout Puzzles & Reading Evidences',
  },
  'reading-detective': {
    icon: Search,
    tagline: 'Forensic Investigation Dossier',
    mechanicLabel: 'Clue Deduction & Timeline Analysis',
  },
  'snake-ladder': {
    icon: Dices,
    tagline: 'Dynamic Board Expedition',
    mechanicLabel: 'Dice Velocity, Ladder Ascents & Trap Evasions',
  },
  'email-escape': {
    icon: ShieldCheck,
    tagline: 'Cyber Terminal Defense',
    mechanicLabel: 'Phishing Threat Vector Analysis & Etiquette',
  },
  'inbox-rescue': {
    icon: Inbox,
    tagline: 'Critical Ticket Triage Command',
    mechanicLabel: 'SLA Escalation & Customer Sentiment Defense',
  },
  'listening-quest': {
    icon: Headphones,
    tagline: 'Acoustic Audio Intelligence',
    mechanicLabel: 'Voice Synthesis & Subtle Nuance Extraction',
  },
  'pubspeak-arena': {
    icon: Mic,
    tagline: 'Grand Auditorium Stage',
    mechanicLabel: 'Rhetoric Impact, Stage Presence & Audience Influence',
  },
};

interface RankingSlot {
  rank: number | null;
  xp: number | null;
  bestScore: number | null;
  available: boolean;
}

function getStatusPresentation(status: string): {
  label: string;
  tone: 'success' | 'amber' | 'neutral';
} {
  switch (String(status || '').toUpperCase()) {
    case 'ACTIVE':
      return { label: 'Active', tone: 'success' };
    case 'SCHEDULED':
      return { label: 'Upcoming', tone: 'amber' };
    case 'ARCHIVED':
      return { label: 'Archived', tone: 'neutral' };
    case 'ENDED':
    default:
      return { label: 'Ended', tone: 'neutral' };
  }
}

export default function GamesPage() {
  const [category, setCategory] = React.useState('all');
  const query = useApi<any>('/student/games');

  return (
    <div className="space-y-6">
      <AsyncSection query={query} skeleton="cards">
        {(raw) => {
          const data = {
            games: raw?.games || [],
            categories: raw?.categories || [],
            totalPlayed: raw?.totalPlayed || 0,
            xp: raw?.xp || { total: 0, level: 1, levelFloor: 0, levelCeiling: 500 },
            streak: raw?.streak || { days: 0 },
            weeklyQuest: raw?.weeklyQuest || {
              earned: 0,
              target: 500,
              percent: 0,
              endsAt: new Date().toISOString(),
            },
            badges: raw?.badges || [],
            rankings: raw?.rankings || {
              metricLabel: 'Assigned Game XP',
              batch: { rank: null, xp: null, bestScore: null, available: false },
              college: { rank: null, xp: null, bestScore: null, available: false },
              global: { rank: null, xp: null, bestScore: null, available: false },
            },
            ...raw,
          };

          const allAssigned: any[] = Array.isArray(data.games) ? data.games : [];
          const visible = allAssigned.filter(
            (game: any) => category === 'all' || game.category === category,
          );

          const rankingCards: Array<{
            key: string;
            label: string;
            subtitle: string;
            icon: React.ComponentType<{ className?: string }>;
            slot: RankingSlot;
          }> = [
            {
              key: 'batch',
              label: 'Batch Rank',
              subtitle: 'Within your enrolled batch',
              icon: Users,
              slot: data.rankings?.batch || { rank: null, xp: null, bestScore: null, available: false },
            },
            {
              key: 'college',
              label: 'College Rank',
              subtitle: 'Within your college',
              icon: Building2,
              slot: data.rankings?.college || { rank: null, xp: null, bestScore: null, available: false },
            },
            {
              key: 'global',
              label: 'Global Rank',
              subtitle: 'Across the platform',
              icon: Globe,
              slot: data.rankings?.global || { rank: null, xp: null, bestScore: null, available: false },
            },
          ];

          return (
            <>
              <PageHeader
                title="Interactive Skill Games"
                description="Games assigned to your batch, linked to verified EEDI competencies."
                actions={
                  <div className="flex items-center gap-2">
                    <div className="flex items-center gap-1.5 rounded-2xl bg-secondary text-secondary-foreground border border-border px-3 py-1.5 shadow-soft">
                      <Flame className="size-4 fill-accent text-accent" aria-hidden />
                      <span className="text-xs font-bold font-mono text-secondary-foreground">
                        {data.streak?.days ?? 0}-Day Streak
                      </span>
                    </div>
                    <div className="rounded-2xl bg-foreground px-3 py-1.5 text-xs font-bold text-card shadow-soft">
                      Level {data.xp?.level ?? 1}
                    </div>
                  </div>
                }
              />

              {/* Status & Quest Overview Cards */}
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                <Card className="border-border bg-card shadow-card">
                  <CardBody className="p-5">
                    <div className="flex items-center justify-between">
                      <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                        Experience Progression
                      </p>
                      <Sparkles className="size-4 text-accent" />
                    </div>
                    <p className="tnum mt-2 text-2xl font-bold font-mono text-heading">
                      {num(data.xp?.total ?? 0)}{' '}
                      <span className="text-xs font-semibold text-gold-text">XP</span>
                    </p>
                    <ProgressBar
                      className="mt-3"
                      showValue={false}
                      value={Math.min(
                        100,
                        Math.max(
                          0,
                          (((data.xp?.total ?? 0) - (data.xp?.levelFloor ?? 0)) /
                            Math.max(
                              1,
                              (data.xp?.levelCeiling ?? 500) - (data.xp?.levelFloor ?? 0),
                            )) *
                            100,
                        ),
                      )}
                    />
                    <p className="mt-2 text-xs text-muted-foreground flex items-center justify-between">
                      <span>Next rank: Level {(data.xp?.level ?? 1) + 1}</span>
                      <span className="font-semibold text-foreground">
                        {num((data.xp?.levelCeiling ?? 500) - (data.xp?.total ?? 0))} XP needed
                      </span>
                    </p>
                  </CardBody>
                </Card>

                <Card className="border-border bg-card shadow-card">
                  <CardBody className="p-5">
                    <div className="flex items-center justify-between">
                      <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                        Weekly Quest Target
                      </p>
                      <TrendingUp className="size-4 text-primary" />
                    </div>
                    <p className="tnum mt-2 text-2xl font-bold font-mono text-heading">
                      {num(data.weeklyQuest?.earned ?? 0)}
                      <span className="text-sm font-medium text-muted-foreground ml-1">
                        / {num(data.weeklyQuest?.target ?? 500)} XP
                      </span>
                    </p>
                    <ProgressBar
                      className="mt-3"
                      showValue={false}
                      value={Math.min(100, Math.max(0, data.weeklyQuest?.percent ?? 0))}
                    />
                    <p className="mt-2 text-xs text-muted-foreground">
                      Cycle resets on {formatDate(data.weeklyQuest?.endsAt)}
                    </p>
                  </CardBody>
                </Card>

                <Card className="border-border bg-card shadow-card sm:col-span-2 xl:col-span-1">
                  <CardBody className="p-5">
                    <div className="flex items-center justify-between pb-2 border-b border-border">
                      <div>
                        <CardTitle className="text-base font-bold font-heading text-heading">
                          Mastery Badges
                        </CardTitle>
                        <CardSubtitle className="text-xs text-muted-foreground">
                          {(data.badges || []).filter((badge: any) => badge.earned).length} earned milestone badges
                        </CardSubtitle>
                      </div>
                      <Button asChild variant="ghost" size="sm" className="text-xs">
                        <Link href="/student/achievements">View All</Link>
                      </Button>
                    </div>
                    <div className="mt-3">
                      <ul className="flex flex-wrap gap-2">
                        {(data.badges || []).slice(0, 6).map((badge: any) => {
                          const Icon = iconFor(badge.icon, Award);
                          return (
                            <li key={badge.code}>
                              <span
                                title={`${badge.title} — ${badge.earned ? 'earned' : `${badge.progressPercent}%`}`}
                                className={cn(
                                  'flex size-8 items-center justify-center rounded-xl transition-transform hover:scale-105 border',
                                  badge.earned
                                    ? 'bg-accent text-accent-foreground border-accent'
                                    : 'bg-muted text-muted-foreground border-border',
                                )}
                              >
                                <Icon className="size-4" aria-hidden />
                              </span>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  </CardBody>
                </Card>
              </div>

              {/* My Rankings — Privacy-safe personal ranks only */}
              <section aria-labelledby="my-rankings-heading" className="space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Trophy className="size-4 text-accent" aria-hidden />
                    <h2
                      id="my-rankings-heading"
                      className="text-base font-bold font-heading text-heading"
                    >
                      My Rankings
                    </h2>
                  </div>
                  <span className="text-xs text-muted-foreground">
                    Based on {data.rankings?.metricLabel || 'Assigned Game XP'}
                  </span>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  {rankingCards.map(({ key, label, subtitle, icon: Icon, slot }) => {
                    const hasRank = slot?.available && slot.rank != null;
                    return (
                      <Card
                        key={key}
                        className="border-border bg-card shadow-card"
                        data-testid={`ranking-card-${key}`}
                      >
                        <CardBody className="p-5">
                          <div className="flex items-center justify-between">
                            <div>
                              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                                {label}
                              </p>
                              <p className="text-[11px] text-muted-foreground mt-0.5">{subtitle}</p>
                            </div>
                            <div className="size-9 rounded-xl bg-muted border border-border flex items-center justify-center text-accent">
                              <Icon className="size-4" aria-hidden />
                            </div>
                          </div>
                          <div className="mt-4">
                            {hasRank ? (
                              <>
                                <p className="tnum text-3xl font-bold font-mono text-heading">
                                  #{num(slot.rank as number)}
                                </p>
                                {slot.xp != null && (
                                  <p className="mt-1 text-xs text-muted-foreground">
                                    Your XP: <span className="font-semibold text-foreground">{num(slot.xp)} XP</span>
                                  </p>
                                )}
                              </>
                            ) : (
                              <p className="text-sm font-semibold text-muted-foreground">
                                Not ranked yet
                              </p>
                            )}
                          </div>
                        </CardBody>
                      </Card>
                    );
                  })}
                </div>
              </section>

              {/* Assigned Games Section */}
              <section aria-labelledby="assigned-games-heading" className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <Gamepad2 className="size-4 text-primary" aria-hidden />
                    <h2
                      id="assigned-games-heading"
                      className="text-base font-bold font-heading text-heading"
                    >
                      Assigned Games
                    </h2>
                    <Badge tone="neutral" className="text-[11px]">
                      {allAssigned.length}
                    </Badge>
                  </div>

                  {data.categories?.length > 0 && (
                    <div
                      className="flex flex-wrap gap-2"
                      role="group"
                      aria-label="Filter games by category"
                    >
                      {['all', ...(data.categories || [])].map((item: string) => (
                        <button
                          key={item}
                          type="button"
                          onClick={() => setCategory(item)}
                          aria-pressed={category === item}
                          className={cn(
                            'rounded-xl px-3.5 py-1.5 text-xs font-semibold tracking-wide transition-all border',
                            category === item
                              ? 'border-accent bg-accent text-accent-foreground shadow-xs'
                              : 'border-border bg-card text-muted-foreground hover:bg-muted hover:text-foreground',
                          )}
                        >
                          {item === 'all' ? 'All Assigned' : item}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {allAssigned.length === 0 ? (
                  <Card className="border-border bg-card shadow-card">
                    <CardBody className="flex flex-col items-center justify-center py-12 px-6 text-center">
                      <div className="size-12 rounded-2xl bg-muted border border-border flex items-center justify-center text-muted-foreground mb-3">
                        <Gamepad2 className="size-6" aria-hidden />
                      </div>
                      <h3 className="text-base font-bold font-heading text-heading">
                        No games have been assigned to your batch yet.
                      </h3>
                      <p className="mt-1 max-w-md text-xs text-muted-foreground">
                        Once your trainer assigns a skill game to your batch, it will appear here with its schedule and attempt rules.
                      </p>
                    </CardBody>
                  </Card>
                ) : visible.length === 0 ? (
                  <Card className="border-border bg-card shadow-card">
                    <CardBody className="py-10 px-6 text-center">
                      <p className="text-sm font-semibold text-muted-foreground">
                        No assigned games match the selected category.
                      </p>
                    </CardBody>
                  </Card>
                ) : (
                  <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                    {visible.map((game: any) => {
                      const meta = GAME_META[game.code] || GAME_META[game.id] || {
                        icon: Gamepad2,
                        tagline: 'Interactive Skill Arena',
                        mechanicLabel: 'Real-time Scenario Progression',
                      };
                      const GameIcon = meta.icon;
                      const asgnStatus = String(
                        game.assignmentStatus || game.assignment?.status || 'ACTIVE',
                      ).toUpperCase();
                      const statusInfo = getStatusPresentation(asgnStatus);
                      const canPlay = Boolean(game.canPlay);
                      const hasInProgress = Boolean(game.hasInProgress);
                      const startDate = game.assignment?.startDate;
                      const deadline = game.assignment?.deadline;
                      const maxAttempts = game.assignment?.maxAttempts ?? 3;
                      const cardKey = game.assignmentId || game.id;
                      const playHref = game.assignmentId
                        ? `/student/games/${game.code || game.id}/play?assignmentId=${encodeURIComponent(game.assignmentId)}`
                        : `/student/games/${game.code || game.id}/play`;

                      return (
                        <Card
                          key={cardKey}
                          className="group flex flex-col overflow-hidden border-border bg-card shadow-card transition-all duration-300 hover:-translate-y-0.5"
                        >
                          {/* Game Header Banner */}
                          <div className="relative h-28 w-full bg-foreground p-4 flex flex-col justify-between">
                            <div className="flex items-center justify-between gap-2">
                              <Badge tone={statusInfo.tone} className="text-[11px] font-semibold">
                                {statusInfo.label}
                              </Badge>

                              <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-secondary text-secondary-foreground border border-border">
                                {game.category || 'Skill Game'}
                              </span>
                            </div>

                            <div className="flex items-center gap-3">
                              <div className="size-9 rounded-xl flex items-center justify-center bg-accent text-accent-foreground shadow-xs">
                                <GameIcon className="size-5" />
                              </div>
                              <div className="min-w-0">
                                <p className="text-xs font-bold uppercase tracking-wider text-accent truncate">
                                  {meta.tagline}
                                </p>
                                <p className="text-[11px] text-card/70 line-clamp-1">
                                  {meta.mechanicLabel}
                                </p>
                              </div>
                            </div>
                          </div>

                          {/* Card Body */}
                          <div className="flex flex-1 flex-col p-5 space-y-4">
                            <div>
                              <h3 className="text-base font-bold font-heading text-heading">
                                {game.title}
                              </h3>
                              <div className="mt-1.5 space-y-1">
                                {startDate && (
                                  <p className="text-xs font-medium text-muted-foreground flex items-center gap-1.5">
                                    <CalendarClock className="size-3.5 text-primary shrink-0" />
                                    Starts: {formatDate(startDate)}
                                  </p>
                                )}
                                {deadline && (
                                  <p className="text-xs font-medium text-muted-foreground flex items-center gap-1.5">
                                    <Clock className="size-3.5 text-gold-text shrink-0" />
                                    Ends: {formatDate(deadline)}
                                  </p>
                                )}
                              </div>
                              <p className="mt-2 text-xs leading-relaxed text-muted-foreground line-clamp-2">
                                {game.description}
                              </p>
                            </div>

                            {/* Skill Tags */}
                            {(game.skills || []).length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {(game.skills || []).map((skill: string) => (
                                  <span
                                    key={skill}
                                    className="px-2 py-0.5 rounded text-[10px] font-semibold bg-muted text-foreground border border-border"
                                  >
                                    {skill}
                                  </span>
                                ))}
                              </div>
                            )}

                            {/* Performance Stats (assignment-scoped) */}
                            <dl className="grid grid-cols-3 gap-2 text-center pt-1">
                              <div className="rounded-xl bg-muted/40 border border-border p-2">
                                <dd className="text-sm font-bold font-mono text-heading">
                                  {game.bestScore != null ? num(game.bestScore) : '—'}
                                </dd>
                                <dt className="text-[10px] uppercase font-semibold text-muted-foreground mt-0.5">
                                  Best Score
                                </dt>
                              </div>
                              <div className="rounded-xl bg-muted/40 border border-border p-2">
                                <dd className="text-sm font-bold font-mono text-heading">
                                  {num(game.attempts ?? 0)}/{num(maxAttempts)}
                                </dd>
                                <dt className="text-[10px] uppercase font-semibold text-muted-foreground mt-0.5">
                                  Attempts
                                </dt>
                              </div>
                              <div className="rounded-xl bg-muted/40 border border-border p-2">
                                <dd className="text-sm font-bold font-mono text-heading">
                                  +{game.xpReward ?? 100}
                                </dd>
                                <dt className="text-[10px] uppercase font-semibold text-muted-foreground mt-0.5">
                                  Reward XP
                                </dt>
                              </div>
                            </dl>

                            {/* Launch / Status CTA */}
                            <div className="mt-auto pt-3">
                              {canPlay ? (
                                <Button
                                  asChild
                                  variant="primary"
                                  className="w-full flex items-center justify-center gap-1.5"
                                >
                                  <Link href={playHref}>
                                    <span>{hasInProgress ? 'Resume Attempt' : 'Launch Game'}</span>
                                    <span className="text-xs font-normal opacity-70">
                                      · {game.durationMinutes || 10}m
                                    </span>
                                    <ChevronRight className="size-4 ml-0.5" />
                                  </Link>
                                </Button>
                              ) : asgnStatus === 'SCHEDULED' ? (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  disabled
                                  className="w-full flex items-center justify-center gap-1.5"
                                >
                                  <Lock className="size-3.5" aria-hidden />
                                  <span>
                                    {startDate ? `Upcoming · ${formatDate(startDate)}` : 'Upcoming'}
                                  </span>
                                </Button>
                              ) : asgnStatus === 'ENDED' || asgnStatus === 'ARCHIVED' ? (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  disabled
                                  className="w-full flex items-center justify-center gap-1.5"
                                >
                                  <Lock className="size-3.5" aria-hidden />
                                  <span>
                                    {asgnStatus === 'ARCHIVED' ? 'Archived' : 'Assignment Ended'}
                                  </span>
                                </Button>
                              ) : (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  disabled
                                  className="w-full flex items-center justify-center gap-1.5"
                                >
                                  <span>Max Attempts Reached</span>
                                </Button>
                              )}
                            </div>
                          </div>
                        </Card>
                      );
                    })}
                  </div>
                )}
              </section>
            </>
          );
        }}
      </AsyncSection>
    </div>
  );
}
