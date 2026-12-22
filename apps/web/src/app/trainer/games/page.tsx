'use client';

import {
  ChevronLeft,
  ChevronRight,
  Download,
  Gamepad2,
  Plus,
  RotateCcw,
  Search,
  Settings2,
  SlidersHorizontal,
} from 'lucide-react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import * as React from 'react';
import { toast } from 'sonner';

import { AssignGamePanel } from '@/components/games/AssignGamePanel';
import { PageHeader } from '@/components/shared/page-header';
import { ProgressBar } from '@/components/shared/progress-bits';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';

const STATUS_TONE: Record<string, 'success' | 'amber' | 'neutral' | 'danger'> = {
  ACTIVE: 'success',
  SCHEDULED: 'amber',
  ENDED: 'neutral',
  ARCHIVED: 'neutral',
};

function TrainerGamesTwoTabContent() {
  const router = useRouter();
  const sp = useSearchParams();

  const initialTab: 'assign' | 'manage' =
    sp.get('tab') === 'assign'
      ? 'assign'
      : 'manage';

  const [activeTab, setActiveTab] = React.useState<'assign' | 'manage'>(initialTab);
  const [showAdvanced, setShowAdvanced] = React.useState(false);

  // URL-synced combined filter state (preserved across tab switches and assignment navigation)
  const [search, setSearch] = React.useState(sp.get('search') || '');
  const [gameName, setGameName] = React.useState(sp.get('gameName') || '');
  const [batchName, setBatchName] = React.useState(sp.get('batchName') || '');
  const [status, setStatus] = React.useState(sp.get('status') || 'all');
  const [participation, setParticipation] = React.useState(sp.get('participation') || 'all');
  const [startFrom, setStartFrom] = React.useState(sp.get('startFrom') || '');
  const [startTo, setStartTo] = React.useState(sp.get('startTo') || '');
  const [endFrom, setEndFrom] = React.useState(sp.get('endFrom') || '');
  const [endTo, setEndTo] = React.useState(sp.get('endTo') || '');
  const [createdFrom, setCreatedFrom] = React.useState(sp.get('createdFrom') || '');
  const [createdTo, setCreatedTo] = React.useState(sp.get('createdTo') || '');
  const [sortBy, setSortBy] = React.useState(sp.get('sortBy') || 'created_at');
  const [sortDir, setSortDir] = React.useState<'asc' | 'desc'>(
    sp.get('sortDir') === 'asc' ? 'asc' : 'desc'
  );
  const [page, setPage] = React.useState(Math.max(1, Number(sp.get('page') || 1)));
  const pageSize = 20;

  React.useEffect(() => {
    const q = new URLSearchParams();
    if (activeTab === 'assign') q.set('tab', 'assign');
    if (search.trim()) q.set('search', search.trim());
    if (gameName.trim()) q.set('gameName', gameName.trim());
    if (batchName.trim()) q.set('batchName', batchName.trim());
    if (status !== 'all') q.set('status', status);
    if (participation !== 'all') q.set('participation', participation);
    if (startFrom) q.set('startFrom', startFrom);
    if (startTo) q.set('startTo', startTo);
    if (endFrom) q.set('endFrom', endFrom);
    if (endTo) q.set('endTo', endTo);
    if (createdFrom) q.set('createdFrom', createdFrom);
    if (createdTo) q.set('createdTo', createdTo);
    if (sortBy !== 'created_at') q.set('sortBy', sortBy);
    if (sortDir !== 'desc') q.set('sortDir', sortDir);
    if (page > 1) q.set('page', String(page));
    const qs = q.toString();
    router.replace(qs ? `/trainer/games?${qs}` : '/trainer/games', { scroll: false });
  }, [activeTab, search, gameName, batchName, status, participation, startFrom, startTo, endFrom, endTo, createdFrom, createdTo, sortBy, sortDir, page, router]);

  const queryStr = React.useMemo(() => {
    const q = new URLSearchParams();
    q.set('page', String(page));
    q.set('pageSize', String(pageSize));
    q.set('sortBy', sortBy);
    q.set('sortDir', sortDir);
    if (search.trim()) q.set('search', search.trim());
    if (gameName.trim()) q.set('gameName', gameName.trim());
    if (batchName.trim()) q.set('batchName', batchName.trim());
    if (status !== 'all') q.set('status', status);
    if (participation !== 'all') q.set('participation', participation);
    if (startFrom) q.set('startFrom', startFrom);
    if (startTo) q.set('startTo', startTo);
    if (endFrom) q.set('endFrom', endFrom);
    if (endTo) q.set('endTo', endTo);
    if (createdFrom) q.set('createdFrom', createdFrom);
    if (createdTo) q.set('createdTo', createdTo);
    return q.toString();
  }, [search, gameName, batchName, status, participation, startFrom, startTo, endFrom, endTo, createdFrom, createdTo, sortBy, sortDir, page]);

  const assignmentsQuery = useApi<any>(`/trainer/games/assignments?${queryStr}`);
  const rawAssign = assignmentsQuery.data?.data ?? assignmentsQuery.data;
  const assignments: any[] = Array.isArray(rawAssign?.items) ? rawAssign.items : [];
  const totalAssignments = Number(rawAssign?.total || 0);
  const totalPages = Math.max(1, Math.ceil(totalAssignments / pageSize));

  const resetFilters = () => {
    setSearch('');
    setGameName('');
    setBatchName('');
    setStatus('all');
    setParticipation('all');
    setStartFrom('');
    setStartTo('');
    setEndFrom('');
    setEndTo('');
    setCreatedFrom('');
    setCreatedTo('');
    setSortBy('created_at');
    setSortDir('desc');
    setPage(1);
  };

  const handleQuickExport = async (asgn: any) => {
    try {
      await api.download(
        `/trainer/games/assignments/${asgn.id}/export.xlsx`,
        `${(asgn.gameTitle || 'game').replace(/\s+/g, '_')}_${(asgn.batchName || 'batch').replace(/\s+/g, '_')}.xlsx`
      );
      toast.success('Excel report downloaded.');
    } catch (err: any) {
      toast.error(err?.message || 'Export failed.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Skill Simulations"
        description="Assign game challenges to batches and manage every assignment independently."
      />

      {/* EXACTLY TWO TABS */}
      <div className="flex items-center gap-1 border-b border-border overflow-x-auto pb-px">
        <button
          type="button"
          onClick={() => setActiveTab('assign')}
          className={cn(
            'inline-flex items-center gap-1.5 px-4 py-2.5 text-sm font-semibold border-b-2 transition-colors whitespace-nowrap shrink-0',
            activeTab === 'assign'
              ? 'border-primary text-primary'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          )}
        >
          <Plus className="size-4" /> Assign Game
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('manage')}
          className={cn(
            'inline-flex items-center gap-1.5 px-4 py-2.5 text-sm font-semibold border-b-2 transition-colors whitespace-nowrap shrink-0',
            activeTab === 'manage'
              ? 'border-primary text-primary'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          )}
        >
          <Settings2 className="size-4" /> Game Management ({totalAssignments})
        </button>
      </div>

      {/* TAB 1: ASSIGN GAME (kept mounted so tab switches never reset form state) */}
      <div className={activeTab === 'assign' ? 'block' : 'hidden'}>
        <AssignGamePanel
          onAssigned={() => assignmentsQuery.refetch()}
          onGoToManagement={() => setActiveTab('manage')}
        />
      </div>

      {/* TAB 2: GAME MANAGEMENT (kept mounted so tab switches never reset filters/pagination) */}
      <div className={activeTab === 'manage' ? 'block' : 'hidden'}>
        <Card>
          <CardHeader className="p-4 border-b border-border space-y-3">
            <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
              <div className="relative w-full lg:max-w-xs">
                <Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
                <input
                  value={search}
                  onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                  placeholder="Search game or batch name..."
                  className="w-full rounded-lg border border-input bg-card pl-9 pr-3 py-1.5 text-xs"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={status}
                  onChange={(e) => { setStatus(e.target.value); setPage(1); }}
                  className="rounded-lg border border-input bg-card px-2.5 py-1.5 text-xs"
                >
                  <option value="all">All Statuses</option>
                  <option value="ACTIVE">Active</option>
                  <option value="SCHEDULED">Scheduled</option>
                  <option value="ENDED">Ended</option>
                  <option value="ARCHIVED">Archived</option>
                </select>
                <select
                  value={participation}
                  onChange={(e) => { setParticipation(e.target.value); setPage(1); }}
                  className="rounded-lg border border-input bg-card px-2.5 py-1.5 text-xs"
                >
                  <option value="all">All Participation</option>
                  <option value="not_started">Not Started (0)</option>
                  <option value="in_progress">In Progress (Partial)</option>
                  <option value="completed">Completed (100%)</option>
                </select>
                <select
                  value={`${sortBy}:${sortDir}`}
                  onChange={(e) => {
                    const [sb, sd] = e.target.value.split(':');
                    setSortBy(sb);
                    setSortDir((sd as 'asc' | 'desc') || 'desc');
                    setPage(1);
                  }}
                  className="rounded-lg border border-input bg-card px-2.5 py-1.5 text-xs"
                >
                  <option value="created_at:desc">Newest First</option>
                  <option value="created_at:asc">Oldest First</option>
                  <option value="game_title:asc">Game (A–Z)</option>
                  <option value="batch_name:asc">Batch (A–Z)</option>
                  <option value="start_date:asc">Start Date</option>
                  <option value="deadline:asc">End Date</option>
                  <option value="participation_rate:desc">Participation (High–Low)</option>
                </select>
                <Button variant="secondary" size="sm" className="text-xs h-8 gap-1" onClick={() => setShowAdvanced(!showAdvanced)}>
                  <SlidersHorizontal className="size-3.5" /> Filters
                </Button>
                <Button variant="ghost" size="sm" className="text-xs h-8 gap-1" onClick={resetFilters}>
                  <RotateCcw className="size-3.5" /> Reset
                </Button>
              </div>
            </div>

            {showAdvanced && (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 pt-3 border-t border-border text-xs">
                <input
                  value={gameName}
                  onChange={(e) => { setGameName(e.target.value); setPage(1); }}
                  placeholder="Filter by game name..."
                  className="rounded-lg border border-input bg-card px-2.5 py-1.5"
                />
                <input
                  value={batchName}
                  onChange={(e) => { setBatchName(e.target.value); setPage(1); }}
                  placeholder="Filter by batch name..."
                  className="rounded-lg border border-input bg-card px-2.5 py-1.5"
                />
                <div className="flex items-center gap-1">
                  <input type="date" value={startFrom} onChange={(e) => { setStartFrom(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" title="Start Date From" />
                  <input type="date" value={startTo} onChange={(e) => { setStartTo(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" title="Start Date To" />
                </div>
                <div className="flex items-center gap-1">
                  <input type="date" value={endFrom} onChange={(e) => { setEndFrom(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" title="End Date From" />
                  <input type="date" value={endTo} onChange={(e) => { setEndTo(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" title="End Date To" />
                </div>
                <div className="flex items-center gap-1 sm:col-span-2 lg:col-span-2">
                  <span className="text-muted-foreground whitespace-nowrap">Created:</span>
                  <input type="date" value={createdFrom} onChange={(e) => { setCreatedFrom(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" />
                  <span className="text-muted-foreground">to</span>
                  <input type="date" value={createdTo} onChange={(e) => { setCreatedTo(e.target.value); setPage(1); }} className="w-full rounded-lg border border-input bg-card px-2 py-1.5" />
                </div>
              </div>
            )}
          </CardHeader>

          <CardBody className="p-0 overflow-x-auto">
            {assignments.length === 0 ? (
              <div className="p-10 text-center space-y-3">
                <Gamepad2 className="size-8 mx-auto text-muted-foreground/60" />
                <p className="text-sm font-medium text-heading">No matching game assignments</p>
                <p className="text-xs text-muted-foreground">
                  Try resetting filters or switch to the Assign Game tab to create an assignment.
                </p>
                <div className="flex justify-center gap-2">
                  <Button variant="secondary" size="sm" onClick={resetFilters}>Reset Filters</Button>
                  <Button size="sm" onClick={() => setActiveTab('assign')}>
                    <Plus className="mr-1.5 size-3.5" /> Assign Game
                  </Button>
                </div>
              </div>
            ) : (
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 text-muted-foreground border-b border-border">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Game</th>
                    <th className="px-4 py-3 font-semibold">Batch</th>
                    <th className="px-4 py-3 font-semibold">Set</th>
                    <th className="px-4 py-3 font-semibold">Timeline</th>
                    <th className="px-4 py-3 font-semibold">Participation</th>
                    <th className="px-4 py-3 font-semibold">Feedback</th>
                    <th className="px-4 py-3 font-semibold">Status</th>
                    <th className="px-4 py-3 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {assignments.map((a) => (
                    <tr key={a.id} className="hover:bg-muted/20">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-heading">{a.gameTitle}</p>
                        <p className="text-2xs text-muted-foreground">{a.gameCategory}</p>
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-foreground">{a.batchName}</p>
                        {a.batchCode && <p className="text-2xs font-mono text-muted-foreground">{a.batchCode}</p>}
                      </td>
                      <td className="px-4 py-3 font-mono text-muted-foreground">
                        {a.questionSetVersion ? `v${a.questionSetVersion}` : '—'}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">
                        {a.startDate ? a.startDate.slice(0, 10) : 'open'} → {a.deadline ? a.deadline.slice(0, 10) : 'open'}
                      </td>
                      <td className="px-4 py-3 min-w-[140px]">
                        <div className="flex justify-between text-2xs mb-1">
                          <span>{a.playedStudents} / {a.totalStudents}</span>
                          <span>{a.participationRate}%</span>
                        </div>
                        <ProgressBar value={a.participationRate} className="h-1.5 bg-muted" showValue={false} />
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">{a.feedbackCount ?? 0}</td>
                      <td className="px-4 py-3">
                        <Badge tone={STATUS_TONE[a.status] || 'neutral'}>{a.status}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link href={`/trainer/games/assignments/${a.id}`}>
                            <Button size="sm" variant="secondary" className="text-2xs h-7 px-2.5">
                              Manage
                            </Button>
                          </Link>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-2xs h-7 px-2"
                            title="Export Excel"
                            onClick={() => void handleQuickExport(a)}
                          >
                            <Download className="size-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardBody>

          {totalAssignments > 0 && (
            <div className="flex items-center justify-between px-4 py-3 border-t border-border text-xs text-muted-foreground">
              <span>
                Page {page} of {totalPages} ({totalAssignments} total assignments)
              </span>
              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                  <ChevronLeft className="size-3.5" /> Prev
                </Button>
                <Button size="sm" variant="secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
                  Next <ChevronRight className="size-3.5" />
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

export default function TrainerGamesPage() {
  return (
    <React.Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading Games...</div>}>
      <TrainerGamesTwoTabContent />
    </React.Suspense>
  );
}
