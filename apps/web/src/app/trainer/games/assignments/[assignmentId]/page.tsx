'use client';

import * as React from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Gamepad2,
  History,
  Layers,
  MessageSquare,
  RotateCcw,
  Search,
  Settings,
  Star,
  StopCircle,
  Target,
  Trophy,
  UploadCloud,
  Users,
} from 'lucide-react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/shared/page-header';
import { ProgressBar } from '@/components/shared/progress-bits';
import { StatCard } from '@/components/shared/stat-card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';
import { num, pct } from '@/lib/format';

type SubTab = 'overview' | 'participants' | 'feedback' | 'questions' | 'settings';

const STATUS_TONE: Record<string, 'success' | 'amber' | 'neutral' | 'danger'> = {
  ACTIVE: 'success',
  SCHEDULED: 'amber',
  ENDED: 'neutral',
  ARCHIVED: 'neutral',
};

const PLAY_BADGE: Record<string, { label: string; tone: 'success' | 'amber' | 'neutral' | 'danger' }> = {
  PLAYED: { label: 'Played', tone: 'success' },
  NOT_PLAYED: { label: 'Not Played', tone: 'neutral' },
  IN_PROGRESS: { label: 'In Progress', tone: 'amber' },
  ABANDONED: { label: 'Abandoned', tone: 'danger' },
};

export default function GameAssignmentDashboardPage() {
  const params = useParams<{ assignmentId: string }>();
  const assignmentId = params?.assignmentId || '';

  const [tab, setTab] = React.useState<SubTab>('overview');
  const [search, setSearch] = React.useState('');
  const [filter, setFilter] = React.useState('all');
  const [sortBy, setSortBy] = React.useState('name');
  const [sortDir, setSortDir] = React.useState<'asc' | 'desc'>('asc');
  const [latestPerStudent, setLatestPerStudent] = React.useState(true);
  const [ratingFilter, setRatingFilter] = React.useState<string>('');
  const [exporting, setExporting] = React.useState(false);

  // End Assignment modal
  const [endOpen, setEndOpen] = React.useState(false);
  const [ending, setEnding] = React.useState(false);

  // Attempts drill-down modal
  const [attemptsOpen, setAttemptsOpen] = React.useState(false);
  const [selectedStudent, setSelectedStudent] = React.useState<any | null>(null);
  const [studentAttempts, setStudentAttempts] = React.useState<any[]>([]);
  const [loadingAttempts, setLoadingAttempts] = React.useState(false);

  // Edit settings state
  const [startDate, setStartDate] = React.useState('');
  const [deadline, setDeadline] = React.useState('');
  const [maxAttempts, setMaxAttempts] = React.useState(3);
  const [passScore, setPassScore] = React.useState('');
  const [notes, setNotes] = React.useState('');
  const [savingSettings, setSavingSettings] = React.useState(false);

  // CSV upload / version switching
  const [questionSets, setQuestionSets] = React.useState<any[]>([]);
  const [csvFile, setCsvFile] = React.useState<File | null>(null);
  const [csvTitle, setCsvTitle] = React.useState('');
  const [csvReport, setCsvReport] = React.useState<any | null>(null);
  const [validatingCsv, setValidatingCsv] = React.useState(false);
  const [uploadingCsv, setUploadingCsv] = React.useState(false);

  const detailQuery = useApi<any>(`/trainer/games/assignments/${assignmentId}`);
  const participantsQuery = useApi<any>(
    `/trainer/games/assignments/${assignmentId}/participants?filter=${filter}&sortBy=${sortBy}&sortDir=${sortDir}&pageSize=200${
      search.trim() ? `&search=${encodeURIComponent(search.trim())}` : ''
    }`
  );
  const feedbackQuery = useApi<any>(
    `/trainer/games/assignments/${assignmentId}/feedback?latestPerStudent=${latestPerStudent}${
      ratingFilter ? `&rating=${ratingFilter}` : ''
    }`
  );

  const detail = detailQuery.data?.data ?? detailQuery.data;
  const asgn = detail?.assignment;
  const stats = detail?.stats || {};
  const difficultyBreakdown: Record<string, number> = detail?.difficultyBreakdown || {};
  const weakSkills: any[] = Array.isArray(detail?.weakSkills) ? detail.weakSkills : [];

  const participantsData = participantsQuery.data?.data ?? participantsQuery.data;
  const participants: any[] = Array.isArray(participantsData?.items) ? participantsData.items : [];

  const feedbackData = feedbackQuery.data?.data ?? feedbackQuery.data;
  const fbSummary = feedbackData?.summary || {};
  const fbItems: any[] = Array.isArray(feedbackData?.items) ? feedbackData.items : [];

  React.useEffect(() => {
    if (!asgn) return;
    setStartDate(asgn.startDate ? asgn.startDate.slice(0, 10) : '');
    setDeadline(asgn.deadline ? asgn.deadline.slice(0, 10) : '');
    setMaxAttempts(asgn.maxAttempts || 3);
    setPassScore(asgn.passScore !== null && asgn.passScore !== undefined ? String(asgn.passScore) : '');
    setNotes(asgn.notes || '');
    if (asgn.gameCode || asgn.gameId) {
      api
        .get<any>(`/trainer/games/${asgn.gameCode || asgn.gameId}/question-sets`)
        .then((res) => setQuestionSets(Array.isArray(res?.data) ? res.data : []))
        .catch(() => setQuestionSets([]));
    }
  }, [asgn?.id, asgn?.startDate, asgn?.deadline, asgn?.maxAttempts, asgn?.passScore, asgn?.notes, asgn?.gameCode, asgn?.gameId]);

  const handleExport = async () => {
    setExporting(true);
    try {
      await api.download(
        `/trainer/games/assignments/${assignmentId}/export.xlsx`,
        `${(asgn?.gameTitle || 'game').replace(/\s+/g, '_')}_participants.xlsx`
      );
      toast.success('Excel report downloaded.');
    } catch (err: any) {
      toast.error(err?.message || 'Export failed.');
    } finally {
      setExporting(false);
    }
  };

  const handleEndAssignment = async () => {
    setEnding(true);
    try {
      await api.post(`/trainer/games/assignments/${assignmentId}/end`, {});
      toast.success('Assignment ended. Historical attempts and EEDI scores remain preserved.');
      setEndOpen(false);
      detailQuery.refetch();
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'Failed to end assignment.');
    } finally {
      setEnding(false);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSettings(true);
    try {
      await api.patch(`/trainer/games/assignments/${assignmentId}`, {
        startDate: startDate ? `${startDate}T00:00:00Z` : null,
        deadline: deadline ? `${deadline}T23:59:59Z` : null,
        maxAttempts,
        passScore: passScore.trim() !== '' ? Number(passScore) : null,
        notes: notes.trim() || null,
      });
      toast.success('Assignment settings updated.');
      detailQuery.refetch();
      participantsQuery.refetch();
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'Failed to update settings.');
    } finally {
      setSavingSettings(false);
    }
  };

  const handleSwitchVersion = async (qsId: string, version: number) => {
    try {
      await api.patch(`/trainer/games/assignments/${assignmentId}`, { questionSetId: qsId });
      toast.success(`Future attempts will now use Question Set v${version}. Past attempts remain unchanged.`);
      detailQuery.refetch();
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'Could not switch version.');
    }
  };

  const handleValidateCsv = async (file: File) => {
    setCsvFile(file);
    setValidatingCsv(true);
    setCsvReport(null);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await api.upload<any>('/trainer/games/validate-csv', form);
      setCsvReport(res?.data ?? res);
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'CSV validation failed.');
    } finally {
      setValidatingCsv(false);
    }
  };

  const handleCreateAndAssignCsv = async () => {
    if (!csvFile || !csvReport?.is_valid || !asgn) return;
    setUploadingCsv(true);
    try {
      const form = new FormData();
      form.append('file', csvFile);
      form.append('title', csvTitle.trim() || `${asgn.gameTitle} CSV v${questionSets.length + 1}`);
      form.append('activate', 'false');
      const res = await api.upload<any>(`/trainer/games/${asgn.gameCode || asgn.gameId}/questions/csv`, form);
      const newQsId = res?.data?.questionSetId;
      if (newQsId) {
        await api.patch(`/trainer/games/assignments/${assignmentId}`, { questionSetId: newQsId });
      }
      toast.success('New CSV version created and applied to future attempts.');
      setCsvFile(null);
      setCsvReport(null);
      setCsvTitle('');
      detailQuery.refetch();
      const qRes = await api.get<any>(`/trainer/games/${asgn.gameCode || asgn.gameId}/question-sets`);
      setQuestionSets(Array.isArray(qRes?.data) ? qRes.data : []);
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'Failed to upload CSV.');
    } finally {
      setUploadingCsv(false);
    }
  };

  const openStudentAttempts = async (student: any) => {
    setSelectedStudent(student);
    setAttemptsOpen(true);
    setLoadingAttempts(true);
    try {
      const res = await api.get<any>(
        `/trainer/games/assignments/${assignmentId}/students/${student.studentId}/attempts`
      );
      setStudentAttempts(Array.isArray(res?.data) ? res.data : []);
    } catch {
      setStudentAttempts([]);
    } finally {
      setLoadingAttempts(false);
    }
  };

  if (detailQuery.loading && !asgn) {
    return <div className="p-8 text-sm text-muted-foreground">Loading game management dashboard...</div>;
  }

  if (!asgn) {
    return (
      <div className="p-8 space-y-4">
        <p className="text-sm text-destructive">Assignment not found or you do not have access.</p>
        <Link href="/trainer/games">
          <Button variant="secondary" size="sm">
            <ArrowLeft className="mr-1.5 size-4" /> Back to Games
          </Button>
        </Link>
      </div>
    );
  }

  const tabs: Array<{ key: SubTab; label: string; icon: React.ReactNode }> = [
    { key: 'overview', label: 'Overview', icon: <Target className="size-3.5" /> },
    { key: 'participants', label: `Participants (${stats.totalStudents ?? 0})`, icon: <Users className="size-3.5" /> },
    { key: 'feedback', label: `Feedback (${stats.feedbackCount ?? 0})`, icon: <MessageSquare className="size-3.5" /> },
    { key: 'questions', label: 'Question Set & CSV', icon: <Layers className="size-3.5" /> },
    { key: 'settings', label: 'Activity & Settings', icon: <Settings className="size-3.5" /> },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Link href="/trainer/games" className="inline-flex items-center gap-1 hover:text-primary">
          <ArrowLeft className="size-3.5" /> Games &amp; Skill Challenges
        </Link>
        <span>/</span>
        <span className="text-foreground font-medium">{asgn.gameTitle}</span>
      </div>

      <PageHeader
        title={asgn.gameTitle}
        description={`${asgn.batchName}${asgn.batchCode ? ` (${asgn.batchCode})` : ''} · ${asgn.gameCategory} · Question Set v${asgn.questionSetVersion ?? '—'}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={STATUS_TONE[asgn.status] || 'neutral'}>{asgn.status}</Badge>
            <Button variant="secondary" size="sm" onClick={handleExport} disabled={exporting}>
              <Download className="mr-1.5 size-3.5" />
              {exporting ? 'Exporting...' : 'Export Excel'}
            </Button>
            {asgn.status === 'ACTIVE' || asgn.status === 'SCHEDULED' ? (
              <Button variant="danger" size="sm" onClick={() => setEndOpen(true)}>
                <StopCircle className="mr-1.5 size-3.5" /> End Assignment
              </Button>
            ) : null}
          </div>
        }
      />

      {/* Sub-Tabs */}
      <div className="flex items-center gap-1 border-b border-border overflow-x-auto pb-px">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              'inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-semibold border-b-2 whitespace-nowrap transition-colors',
              tab === t.key
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            )}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
      </div>

      {/* OVERVIEW TAB */}
      {tab === 'overview' && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Assigned Students" value={num(stats.totalStudents || 0)} icon={<Users className="size-4" />} />
            <StatCard
              label="Played"
              value={`${num(stats.playedStudents || 0)} (${pct(stats.participationRate || 0)})`}
              icon={<CheckCircle2 className="size-4" />}
            />
            <StatCard label="Not Played" value={num(stats.notPlayedStudents || 0)} icon={<Gamepad2 className="size-4" />} />
            <StatCard label="Total Attempts" value={num(stats.totalAttempts || 0)} icon={<History className="size-4" />} />
            <StatCard
              label="Pass Count & Ratio"
              value={
                stats.passScoreConfigured
                  ? `${stats.passCount ?? 0} (${stats.passRatio !== null ? pct(stats.passRatio) : '—'})`
                  : 'No Threshold'
              }
              icon={<Trophy className="size-4" />}
            />
            <StatCard
              label="Fail Count & Ratio"
              value={
                stats.passScoreConfigured
                  ? `${stats.failCount ?? 0} (${stats.failRatio !== null ? pct(stats.failRatio) : '—'})`
                  : 'No Threshold'
              }
              icon={<AlertTriangle className="size-4" />}
            />
            <StatCard
              label="Avg Best Accuracy"
              value={stats.avgBestAccuracy !== null && stats.avgBestAccuracy !== undefined ? pct(stats.avgBestAccuracy) : '—'}
              icon={<Target className="size-4" />}
            />
            <StatCard
              label="Avg EEDI Score"
              value={stats.avgEedi !== null && stats.avgEedi !== undefined ? String(stats.avgEedi) : '—'}
              icon={<Star className="size-4" />}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader className="p-5 border-b border-border">
                <h3 className="font-bold text-sm text-heading">Weakest Skills in This Assignment</h3>
                <p className="text-xs text-muted-foreground">Based on true answer accuracy %</p>
              </CardHeader>
              <CardBody className="p-5 space-y-3">
                {weakSkills.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No answered questions yet for this assignment.</p>
                ) : (
                  weakSkills.map((ws) => (
                    <div key={ws.skillCode} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="font-medium text-foreground">{ws.skill} ({ws.skillCode})</span>
                        <span className="text-muted-foreground">
                          <strong className={ws.accuracyPct < 50 ? 'text-destructive' : 'text-foreground'}>{ws.accuracyPct}%</strong> · n={ws.answerCount}
                        </span>
                      </div>
                      <ProgressBar value={ws.accuracyPct} className="h-2 bg-muted" showValue={false} />
                    </div>
                  ))
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader className="p-5 border-b border-border">
                <h3 className="font-bold text-sm text-heading">Assignment Window &amp; Difficulty</h3>
              </CardHeader>
              <CardBody className="p-5 space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-border p-3">
                    <span className="text-muted-foreground block">Start Date</span>
                    <strong className="text-foreground">{asgn.startDate ? asgn.startDate.slice(0, 10) : 'Immediate'}</strong>
                  </div>
                  <div className="rounded-lg border border-border p-3">
                    <span className="text-muted-foreground block">End Date / Deadline</span>
                    <strong className="text-foreground">{asgn.deadline ? asgn.deadline.slice(0, 10) : 'No Deadline'}</strong>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 pt-2">
                  {Object.entries(difficultyBreakdown).length === 0 ? (
                    <span className="text-muted-foreground">No difficulty data yet.</span>
                  ) : (
                    Object.entries(difficultyBreakdown).map(([diff, cnt]) => (
                      <Badge key={diff} tone="neutral">
                        {diff}: {cnt}
                      </Badge>
                    ))
                  )}
                </div>
                {asgn.notes && (
                  <p className="rounded-lg bg-muted/40 p-3 text-muted-foreground">{asgn.notes}</p>
                )}
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {/* PARTICIPANTS TAB */}
      {tab === 'participants' && (
        <Card>
          <CardHeader className="p-5 border-b border-border flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative w-full lg:max-w-xs">
              <Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, roll no, or email..."
                className="w-full rounded-lg border border-input bg-card pl-9 pr-3 py-1.5 text-xs"
              />
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                ['all', 'All'],
                ['played', 'Played'],
                ['not_played', 'Not Played'],
                ['passed', 'Passed'],
                ['failed', 'Failed'],
                ['multiple_attempts', 'Multiple Attempts'],
              ].map(([key, label]) => (
                <button
                  key={key}
                  onClick={() => setFilter(key)}
                  className={cn(
                    'rounded-full border px-3 py-1 text-2xs font-semibold transition-colors',
                    filter === key
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border bg-card text-muted-foreground hover:text-foreground'
                  )}
                >
                  {label}
                </button>
              ))}
              <select
                value={`${sortBy}:${sortDir}`}
                onChange={(e) => {
                  const [sb, sd] = e.target.value.split(':');
                  setSortBy(sb);
                  setSortDir((sd as 'asc' | 'desc') || 'asc');
                }}
                className="ml-2 rounded-lg border border-input bg-card px-2 py-1 text-2xs"
              >
                <option value="name:asc">Name (A–Z)</option>
                <option value="best_accuracy:desc">Best Accuracy (High–Low)</option>
                <option value="attempts:desc">Attempts (High–Low)</option>
                <option value="last_played:desc">Latest Played</option>
                <option value="eedi:desc">EEDI Score</option>
              </select>
            </div>
          </CardHeader>
          <CardBody className="p-0 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-muted/50 text-muted-foreground border-b border-border">
                <tr>
                  <th className="px-4 py-3 font-semibold">Student</th>
                  <th className="px-4 py-3 font-semibold">Roll / ID</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Attempts</th>
                  <th className="px-4 py-3 font-semibold">Latest Date</th>
                  <th className="px-4 py-3 font-semibold">Best Score / Acc.</th>
                  <th className="px-4 py-3 font-semibold">Latest</th>
                  <th className="px-4 py-3 font-semibold">Pass / Fail</th>
                  <th className="px-4 py-3 font-semibold">EEDI</th>
                  <th className="px-4 py-3 font-semibold text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {participants.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="px-4 py-8 text-center text-muted-foreground">
                      No participants match this filter.
                    </td>
                  </tr>
                ) : (
                  participants.map((p) => {
                    const badge = PLAY_BADGE[p.playStatus] || { label: p.playStatus, tone: 'neutral' };
                    return (
                      <tr key={p.studentId} className="hover:bg-muted/20">
                        <td className="px-4 py-3 font-semibold text-foreground">{p.studentName}</td>
                        <td className="px-4 py-3 font-mono text-muted-foreground">{p.rollNumber || '—'}</td>
                        <td className="px-4 py-3">
                          <Badge tone={badge.tone}>{badge.label}</Badge>
                        </td>
                        <td className="px-4 py-3">{p.totalAttempts} / {asgn.maxAttempts}</td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {p.lastPlayedAt ? p.lastPlayedAt.slice(0, 10) : '—'}
                        </td>
                        <td className="px-4 py-3">
                          {p.bestScore !== null ? `${p.bestScore} pts` : '—'}
                          {p.bestAccuracy !== null ? ` (${p.bestAccuracy}%)` : ''}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {p.latestScore !== null ? `${p.latestScore} pts` : '—'}
                        </td>
                        <td className="px-4 py-3">
                          {p.passFail ? (
                            <Badge tone={p.passFail === 'PASSED' ? 'success' : 'danger'}>{p.passFail}</Badge>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          {p.eediScore !== null ? p.eediScore : '—'}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-2xs"
                            disabled={p.totalAttempts === 0}
                            onClick={() => openStudentAttempts(p)}
                          >
                            View Attempts
                          </Button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </CardBody>
        </Card>
      )}

      {/* FEEDBACK TAB */}
      {tab === 'feedback' && (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="Responses" value={num(fbSummary.count || 0)} icon={<MessageSquare className="size-4" />} />
            <StatCard
              label="Avg Overall Rating"
              value={fbSummary.avgOverallRating !== null && fbSummary.avgOverallRating !== undefined ? `${fbSummary.avgOverallRating} / 5` : '—'}
              icon={<Star className="size-4" />}
            />
            <StatCard
              label="Avg Question Quality"
              value={fbSummary.avgQualityRating !== null && fbSummary.avgQualityRating !== undefined ? `${fbSummary.avgQualityRating} / 5` : '—'}
              icon={<CheckCircle2 className="size-4" />}
            />
          </div>
          <Card>
            <CardHeader className="p-4 border-b border-border flex flex-wrap items-center justify-between gap-2">
              <label className="inline-flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={latestPerStudent}
                  onChange={(e) => setLatestPerStudent(e.target.checked)}
                />
                Show latest feedback per student
              </label>
              <select
                value={ratingFilter}
                onChange={(e) => setRatingFilter(e.target.value)}
                className="rounded-lg border border-input bg-card px-2 py-1 text-xs"
              >
                <option value="">All Ratings</option>
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={String(n)}>{n} Stars</option>
                ))}
              </select>
            </CardHeader>
            <CardBody className="p-5 divide-y divide-border">
              {fbItems.length === 0 ? (
                <p className="text-center py-6 text-xs text-muted-foreground">No optional feedback submitted yet.</p>
              ) : (
                fbItems.map((item) => (
                  <div key={item.id} className="py-3 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-foreground">
                        {item.studentName} {item.rollNumber ? `(${item.rollNumber})` : ''}
                      </span>
                      <span className="text-muted-foreground">{item.createdAt.slice(0, 10)}</span>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Badge tone="amber">Overall: {item.overallRating}/5</Badge>
                      <Badge tone="neutral">Quality: {item.questionQualityRating}/5</Badge>
                      <Badge tone="neutral">{item.difficulty}</Badge>
                      <Badge tone="neutral">Time: {item.timeManagement}</Badge>
                    </div>
                    {item.writtenFeedback && <p className="text-muted-foreground">{item.writtenFeedback}</p>}
                  </div>
                ))
              )}
            </CardBody>
          </Card>
        </div>
      )}

      {/* QUESTION SET & CSV TAB */}
      {tab === 'questions' && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader className="p-5 border-b border-border">
              <h3 className="font-bold text-sm text-heading">Question Set Versions &amp; Rollback</h3>
              <p className="text-xs text-muted-foreground">
                Switching versions only affects <strong>future attempts</strong>. Past attempts stay pinned to their original version.
              </p>
            </CardHeader>
            <CardBody className="p-5 space-y-2.5">
              {questionSets.length === 0 ? (
                <p className="text-xs text-muted-foreground">No question sets found.</p>
              ) : (
                questionSets.map((qs) => {
                  const isCurrent = qs.id === asgn.questionSetId;
                  return (
                    <div
                      key={qs.id}
                      className={cn(
                        'flex items-center justify-between rounded-lg border p-3 text-xs',
                        isCurrent ? 'border-primary bg-primary/5' : 'border-border'
                      )}
                    >
                      <div>
                        <p className="font-semibold text-foreground">
                          v{qs.version} — {qs.title}
                        </p>
                        <p className="text-muted-foreground">{qs.totalQuestions} questions</p>
                      </div>
                      {isCurrent ? (
                        <Badge tone="success">Assigned</Badge>
                      ) : (
                        <Button variant="secondary" size="sm" onClick={() => handleSwitchVersion(qs.id, qs.version)}>
                          <RotateCcw className="mr-1 size-3" /> Use for Future
                        </Button>
                      )}
                    </div>
                  );
                })
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader className="p-5 border-b border-border">
              <h3 className="font-bold text-sm text-heading">Upload Replacement CSV (Creates New Version)</h3>
              <p className="text-xs text-muted-foreground">Never overwrites historical questions or student attempts.</p>
            </CardHeader>
            <CardBody className="p-5 space-y-3">
              <input
                value={csvTitle}
                onChange={(e) => setCsvTitle(e.target.value)}
                placeholder="New Question Set title (optional)"
                className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs"
              />
              <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-border p-6 cursor-pointer hover:border-primary/50 text-center gap-2">
                <FileSpreadsheet className="size-7 text-primary" />
                <span className="text-xs font-medium">{csvFile ? csvFile.name : 'Choose CSV file to validate'}</span>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleValidateCsv(f);
                  }}
                />
              </label>
              {validatingCsv && <p className="text-xs text-primary">Validating CSV on server...</p>}
              {csvReport && (
                <div className="space-y-2 text-xs">
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded bg-muted p-2">Total: <strong>{csvReport.total_rows}</strong></div>
                    <div className="rounded bg-emerald-500/10 p-2 text-emerald-700 dark:text-emerald-300">Valid: <strong>{csvReport.valid_count}</strong></div>
                    <div className="rounded bg-destructive/10 p-2 text-destructive">Invalid: <strong>{csvReport.invalid_count}</strong></div>
                  </div>
                  {csvReport.is_valid && (
                    <Button className="w-full" size="sm" onClick={handleCreateAndAssignCsv} disabled={uploadingCsv}>
                      <UploadCloud className="mr-1.5 size-3.5" />
                      {uploadingCsv ? 'Uploading...' : `Save New Version & Apply (${csvReport.valid_count} Questions)`}
                    </Button>
                  )}
                </div>
              )}
            </CardBody>
          </Card>
        </div>
      )}

      {/* SETTINGS TAB */}
      {tab === 'settings' && (
        <Card className="max-w-2xl">
          <CardHeader className="p-5 border-b border-border">
            <h3 className="font-bold text-sm text-heading">Edit Assignment Settings</h3>
            <p className="text-xs text-muted-foreground">
              Changes never delete historical attempts or overwrite EEDI records.
            </p>
          </CardHeader>
          <CardBody className="p-5">
            <form onSubmit={handleSaveSettings} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-semibold">Start Date (Optional)</label>
                  <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs" />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold">End Date / Deadline (Optional)</label>
                  <input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs" />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold">Max Attempts</label>
                  <input type="number" min={1} max={20} value={maxAttempts} onChange={(e) => setMaxAttempts(Math.max(1, Number(e.target.value) || 1))} className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs" />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold">Pass Score % (Optional — blank = no threshold)</label>
                  <input type="number" min={0} max={100} step="0.5" value={passScore} onChange={(e) => setPassScore(e.target.value)} placeholder="e.g. 60" className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs" />
                </div>
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold">Trainer Instructions / Notes</label>
                <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs" />
              </div>
              <Button type="submit" size="sm" disabled={savingSettings}>
                {savingSettings ? 'Saving...' : 'Save Changes'}
              </Button>
            </form>
          </CardBody>
        </Card>
      )}

      {/* End Assignment Confirmation Dialog */}
      <Dialog open={endOpen} onOpenChange={setEndOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>End Game Assignment?</DialogTitle>
            <DialogDescription>
              Students will no longer be able to start new attempts. Historical attempts, XP, and EEDI scores remain 100% preserved.
            </DialogDescription>
          </DialogHeader>
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-foreground">
            Currently active in-progress sessions: <strong>{stats.inProgressSessions || 0}</strong>.
            These sessions can still finalize their already-answered questions.
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setEndOpen(false)}>Cancel</Button>
            <Button variant="danger" size="sm" onClick={handleEndAssignment} disabled={ending}>
              {ending ? 'Ending...' : 'Confirm End Assignment'}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Student Attempts Drawer/Dialog */}
      <Dialog open={attemptsOpen} onOpenChange={setAttemptsOpen}>
        <DialogContent className="max-w-lg max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Attempt History — {selectedStudent?.studentName}</DialogTitle>
            <DialogDescription>
              {selectedStudent?.rollNumber ? `Roll No: ${selectedStudent.rollNumber} · ` : ''}{asgn.gameTitle}
            </DialogDescription>
          </DialogHeader>
          {loadingAttempts ? (
            <p className="text-xs text-muted-foreground py-4">Loading attempts...</p>
          ) : studentAttempts.length === 0 ? (
            <p className="text-xs text-muted-foreground py-4">No attempts recorded for this assignment.</p>
          ) : (
            <div className="space-y-2.5">
              {studentAttempts.map((a) => (
                <div key={a.id} className="rounded-lg border border-border p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <Badge tone={a.status === 'COMPLETED' ? 'success' : 'neutral'}>{a.status}</Badge>
                    <span className="text-muted-foreground">{a.startedAt ? a.startedAt.slice(0, 16).replace('T', ' ') : ''}</span>
                  </div>
                  <p>
                    Score: <strong>{a.rawScore} pts</strong> · Accuracy: <strong>{a.accuracyPct !== null ? `${a.accuracyPct}%` : '—'}</strong> · Set: <strong>v{a.questionSetVersion ?? '?'}</strong>
                  </p>
                  <p className="text-muted-foreground">
                    Difficulty: {a.highestDifficulty} · XP: {a.xpEarned} · EEDI: {a.finalEedi !== null ? a.finalEedi : '—'}
                  </p>
                </div>
              ))}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
