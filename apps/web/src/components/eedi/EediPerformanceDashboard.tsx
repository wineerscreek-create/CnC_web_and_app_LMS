'use client';

import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Download,
  Eye,
  FileSpreadsheet,
  GraduationCap,
  Search,
  ShieldCheck,
  TrendingUp,
  Users,
} from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/shared/page-header';
import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { formatDate, num } from '@/lib/format';

function stateTone(state: string): 'success' | 'amber' | 'danger' | 'neutral' {
  switch (state) {
    case 'LOCKED':
    case 'SUBMITTED':
      return 'success';
    case 'DRAFT':
      return 'amber';
    case 'REVISION_REQUESTED':
      return 'danger';
    default:
      return 'neutral';
  }
}

export function EediPerformanceDashboard({ mode }: { mode: 'super-admin' | 'admin' }) {
  const isSuper = mode === 'super-admin';
  const basePath = isSuper ? '/super-admin/eedi' : '/admin/eedi';

  const [institutionId, setInstitutionId] = React.useState('all');
  const [batchId, setBatchId] = React.useState('all');
  const [semester, setSemester] = React.useState('all');
  const [evalStatus, setEvalStatus] = React.useState('ALL');
  const [search, setSearch] = React.useState('');
  const [debouncedSearch, setDebouncedSearch] = React.useState('');
  const [dateFrom, setDateFrom] = React.useState('');
  const [dateTo, setDateTo] = React.useState('');
  const [page, setPage] = React.useState(1);

  const [detailStudentId, setDetailStudentId] = React.useState<string | null>(null);
  const [detailData, setDetailData] = React.useState<any>(null);
  const [detailLoading, setDetailLoading] = React.useState(false);

  React.useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(t);
  }, [search]);

  const collegesQuery = useApi<any[]>(
    isSuper ? '/super-admin/colleges' : null,
    undefined,
    { select: (res) => res.data ?? res }
  );
  const colleges = Array.isArray(collegesQuery.data) ? collegesQuery.data : [];

  const overview = useApi<any>(
    `${basePath}/overview`,
    {
      institutionId: isSuper && institutionId !== 'all' ? institutionId : undefined,
      batchId: batchId !== 'all' ? batchId : undefined,
      semester: semester !== 'all' ? Number(semester) : undefined,
      evaluationStatus: evalStatus !== 'ALL' ? evalStatus : undefined,
      search: debouncedSearch || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      page,
      pageSize: 20,
    },
    { select: (raw) => raw.data ?? raw }
  );

  const openStudentDetail = async (studentId: string) => {
    setDetailStudentId(studentId);
    setDetailLoading(true);
    setDetailData(null);
    try {
      const res = await api.get<{ data: any }>(`${basePath}/students/${studentId}`);
      setDetailData(res.data ?? res);
    } catch (err: any) {
      toast.error(err?.message ?? 'Failed to load student EEDI details');
      setDetailStudentId(null);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={isSuper ? 'Super Admin Intelligence' : 'Institution Intelligence'}
        title={isSuper ? 'Platform EEDI Performance Dashboard' : 'Institution EEDI Performance Dashboard'}
        description="Aggregated 8-pillar employability analytics, evaluation completion, coverage, and read-only student performance."
        actions={
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              const qs = new URLSearchParams();
              if (isSuper && institutionId !== 'all') qs.set('institutionId', institutionId);
              if (batchId !== 'all') qs.set('batchId', batchId);
              if (semester !== 'all') qs.set('semester', semester);
              if (evalStatus !== 'ALL') qs.set('evaluationStatus', evalStatus);
              if (debouncedSearch) qs.set('search', debouncedSearch);
              const suffix = qs.toString() ? `?${qs.toString()}` : '';
              api
                .download(`${basePath}/export/excel${suffix}`, 'eedi_performance_report.xlsx')
                .catch((e) => toast.error(e?.message ?? 'Excel export failed'));
            }}
          >
            <FileSpreadsheet className="mr-1.5 size-4" />
            Export Excel
          </Button>
        }
      />

      {/* Filters */}
      <Card>
        <CardBody className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
            <Input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search student name, email, or roll number…"
              className="pl-9"
            />
          </div>
          {isSuper && (
            <Select
              value={institutionId}
              onValueChange={(v) => {
                setInstitutionId(v);
                setBatchId('all');
                setPage(1);
              }}
            >
              <SelectTrigger className="w-[210px]">
                <SelectValue placeholder="All institutions" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All institutions</SelectItem>
                {colleges.map((c: any) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          <Select
            value={semester}
            onValueChange={(v) => {
              setSemester(v);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-[140px]">
              <SelectValue placeholder="All semesters" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All semesters</SelectItem>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((s) => (
                <SelectItem key={s} value={String(s)}>
                  Semester {s}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={evalStatus}
            onValueChange={(v) => {
              setEvalStatus(v);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-[170px]">
              <SelectValue placeholder="All statuses" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All statuses</SelectItem>
              <SelectItem value="LOCKED">Evaluated (Locked)</SelectItem>
              <SelectItem value="DRAFT">Draft</SelectItem>
              <SelectItem value="REVISION_REQUESTED">Revision Requested</SelectItem>
              <SelectItem value="PENDING">Pending</SelectItem>
            </SelectContent>
          </Select>
          <Input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="w-[150px]"
            aria-label="Date from"
          />
          <Input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="w-[150px]"
            aria-label="Date to"
          />
        </CardBody>
      </Card>

      <AsyncSection query={overview} skeleton="table">
        {(data) => {
          const sum = data.summary ?? {};
          const src = data.scoreSourceDistribution ?? {};
          const pillars = data.pillarDistribution ?? [];
          const batches = data.batchComparison ?? [];
          const semesters = data.semesterComparison ?? [];
          const trainers = data.trainerCompletion ?? [];
          const trends = data.historicalTrends ?? [];
          const syncStatus = data.syncStatus;
          const students = data.students ?? [];
          const pagination = data.pagination ?? { page: 1, totalPages: 1, total: 0 };

          return (
            <div className="space-y-6">
              {/* Top KPI Cards */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Total & Evaluated</CardTitle>
                      <CardSubtitle>Scoped students</CardSubtitle>
                    </div>
                    <Users className="size-4 text-primary" />
                  </CardHeader>
                  <CardBody>
                    <p className="tnum text-2xl font-bold">
                      {sum.evaluatedStudents ?? 0} / {sum.totalStudents ?? 0}
                    </p>
                    <p className="mt-1 text-xs text-ink-3">
                      Pending: {sum.pendingEvaluations ?? 0} · Draft: {sum.draftEvaluations ?? 0} ·
                      Rev: {sum.revisionRequestedEvaluations ?? 0}
                    </p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Overall EEDI</CardTitle>
                      <CardSubtitle>Populated evaluations only</CardSubtitle>
                    </div>
                    <ShieldCheck className="size-4 text-primary" />
                  </CardHeader>
                  <CardBody>
                    <p className="tnum text-2xl font-bold">
                      {sum.averageEedi !== null && sum.averageEedi !== undefined
                        ? num(sum.averageEedi, 1)
                        : '—'}
                      <span className="ml-1 text-xs font-normal text-ink-3">/ 100</span>
                    </p>
                    <p className="mt-1 text-xs text-ink-3">Category: {sum.category || 'No data'}</p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Evaluation Coverage</CardTitle>
                      <CardSubtitle>Parameters with evidence</CardSubtitle>
                    </div>
                    <BarChart3 className="size-4 text-primary" />
                  </CardHeader>
                  <CardBody>
                    <p className="tnum text-2xl font-bold">{sum.averageCoveragePct ?? 0}%</p>
                    <p className="mt-1 text-xs text-ink-3">
                      Auto: {src.automatic ?? 0} · Manual: {src.manual ?? 0} · Excel: {src.excelImport ?? 0}
                    </p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>{isSuper ? 'Sync Health' : 'Active Batches'}</CardTitle>
                      <CardSubtitle>{isSuper ? 'Event synchronization' : 'Scoped batches'}</CardSubtitle>
                    </div>
                    {isSuper && syncStatus?.failedCount > 0 ? (
                      <AlertTriangle className="size-4 text-rose-500" />
                    ) : (
                      <CheckCircle2 className="size-4 text-emerald-500" />
                    )}
                  </CardHeader>
                  <CardBody>
                    {isSuper && syncStatus ? (
                      <>
                        <p className="tnum text-2xl font-bold">
                          {syncStatus.succeededCount} OK / {syncStatus.failedCount} Failed
                        </p>
                        <p className="mt-1 text-xs text-ink-3">Idempotent ledger sync events</p>
                      </>
                    ) : (
                      <>
                        <p className="tnum text-2xl font-bold">{batches.length}</p>
                        <p className="mt-1 text-xs text-ink-3">{trainers.length} trainers monitored</p>
                      </>
                    )}
                  </CardBody>
                </Card>
              </div>

              {/* 8-Pillar Distribution */}
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>Eight-Pillar Performance Distribution</CardTitle>
                    <CardSubtitle>Missing evidence is reported as &quot;No data&quot;, never 0</CardSubtitle>
                  </div>
                </CardHeader>
                <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {pillars.map((p: any) => (
                    <div key={p.pillar} className="rounded-lg border border-line-soft p-3">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold">{p.label}</span>
                        <span className="tnum font-bold">
                          {p.averageScore !== null ? `${num(p.averageScore, 1)}%` : 'No data'}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-ink-3">{p.evaluatedCount} evaluations</p>
                    </div>
                  ))}
                </CardBody>
              </Card>

              {/* Batch & Semester Comparison */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Batch-Wise Comparison</CardTitle>
                      <CardSubtitle>Click a batch to filter the student table</CardSubtitle>
                    </div>
                  </CardHeader>
                  <CardBody className="p-0">
                    {batches.length === 0 ? (
                      <p className="p-6 text-center text-xs text-ink-3">No batches match current filters.</p>
                    ) : (
                      <div className="max-h-72 overflow-y-auto divide-y divide-line-soft text-xs">
                        {batches.map((b: any) => (
                          <div key={b.id} className="flex items-center justify-between px-4 py-2.5">
                            <div>
                              <p className="font-semibold">{b.name}</p>
                              <p className="text-ink-3">
                                Sem {b.semester} · {b.evaluatedCount}/{b.totalStudents} evaluated · {b.averageCoveragePct}% cov
                              </p>
                            </div>
                            <div className="flex items-center gap-2">
                              <span className="tnum font-bold">{b.averageEedi ?? '—'}</span>
                              <Button
                                size="sm"
                                variant={batchId === b.id ? 'primary' : 'secondary'}
                                onClick={() => {
                                  setBatchId(batchId === b.id ? 'all' : b.id);
                                  setPage(1);
                                }}
                              >
                                {batchId === b.id ? 'Clear' : 'Filter'}
                              </Button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Semester Comparison & Historical Trends</CardTitle>
                      <CardSubtitle>Aggregated by semester and month</CardSubtitle>
                    </div>
                    <TrendingUp className="size-4 text-ink-3" />
                  </CardHeader>
                  <CardBody className="space-y-4 text-xs">
                    <div className="divide-y divide-line-soft">
                      {semesters.map((s: any) => (
                        <div key={s.semester} className="flex items-center justify-between py-2">
                          <span>Semester {s.semester} ({s.evaluatedCount}/{s.totalStudents})</span>
                          <span className="tnum font-bold">
                            {s.averageEedi ?? '—'} · {s.averageCoveragePct}% cov
                          </span>
                        </div>
                      ))}
                    </div>
                    {trends.length > 0 && (
                      <div className="border-t border-line-soft pt-3">
                        <p className="mb-2 font-semibold text-ink-2">Monthly EEDI Trend</p>
                        <div className="grid grid-cols-3 gap-2">
                          {trends.slice(-6).map((t: any) => (
                            <div key={t.period} className="rounded border border-line-soft p-2">
                              <p className="text-[11px] text-ink-3">{t.period}</p>
                              <p className="tnum font-bold">{t.averageEedi ?? '—'}</p>
                              <p className="text-[10px] text-ink-3">{t.evaluationsCount} evals</p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </CardBody>
                </Card>
              </div>

              {/* Trainer Completion & Sync Failures */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Trainer-Wise Evaluation Completion</CardTitle>
                      <CardSubtitle>Completed, draft & revision-requested counts</CardSubtitle>
                    </div>
                    <GraduationCap className="size-4 text-ink-3" />
                  </CardHeader>
                  <CardBody className="p-0">
                    {trainers.length === 0 ? (
                      <p className="p-6 text-center text-xs text-ink-3">No trainers in scope.</p>
                    ) : (
                      <div className="max-h-64 overflow-y-auto divide-y divide-line-soft text-xs">
                        {trainers.map((t: any) => (
                          <div key={t.trainerId} className="flex items-center justify-between px-4 py-2.5">
                            <div>
                              <p className="font-semibold">{t.trainerName}</p>
                              <p className="text-ink-3">{t.assignedBatches} batches</p>
                            </div>
                            <div className="tnum text-right">
                              <span className="font-semibold text-emerald-600">{t.completedEvaluations} locked</span>
                              {' · '}
                              <span className="text-amber-600">{t.draftEvaluations} draft</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardBody>
                </Card>

                {isSuper && syncStatus && (
                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Recent Score Synchronization Failures</CardTitle>
                        <CardSubtitle>Super Admin visibility into failed idempotent sync events</CardSubtitle>
                      </div>
                    </CardHeader>
                    <CardBody className="p-0">
                      {syncStatus.recentFailures.length === 0 ? (
                        <p className="p-6 text-center text-xs text-emerald-600">
                          Zero failed synchronization events.
                        </p>
                      ) : (
                        <div className="max-h-64 overflow-y-auto divide-y divide-line-soft text-xs">
                          {syncStatus.recentFailures.map((f: any) => (
                            <div key={f.id} className="px-4 py-2.5 space-y-0.5">
                              <div className="flex justify-between font-semibold">
                                <span>{f.sourceModule} · {f.studentName || f.studentId}</span>
                                <span>Attempts: {f.attemptCount}</span>
                              </div>
                              <p className="text-rose-500">{f.lastError}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </CardBody>
                  </Card>
                )}
              </div>

              {/* Paginated Student Performance Table */}
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>Student-Level Performance ({pagination.total})</CardTitle>
                    <CardSubtitle>Read-only view · Select a student for full 8-pillar & version history</CardSubtitle>
                  </div>
                </CardHeader>
                <CardBody className="p-0">
                  {students.length === 0 ? (
                    <p className="py-10 text-center text-sm text-ink-3">
                      No students match the current filters.
                    </p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-sm">
                        <thead className="border-b border-line-soft text-xs uppercase text-ink-3">
                          <tr>
                            <th className="px-4 py-3">Student</th>
                            <th className="px-4 py-3">Batch / Sem</th>
                            <th className="px-4 py-3">Status</th>
                            <th className="px-4 py-3 text-right">EEDI Score</th>
                            <th className="px-4 py-3 text-right">Coverage</th>
                            <th className="px-4 py-3 text-right">Details</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line-soft">
                          {students.map((s: any) => (
                            <tr key={s.id}>
                              <td className="px-4 py-3">
                                <p className="font-semibold">{s.name}</p>
                                <p className="text-xs text-ink-3">{s.rollNumber || 'No roll'} · {s.email}</p>
                              </td>
                              <td className="px-4 py-3 text-xs text-ink-2">
                                {s.batchName} · Sem {s.semester}
                              </td>
                              <td className="px-4 py-3">
                                <Badge tone={stateTone(s.evaluationState)}>
                                  {s.versionNumber ? `v${s.versionNumber} · ` : ''}{s.evaluationState}
                                </Badge>
                              </td>
                              <td className="px-4 py-3 text-right tnum font-semibold">
                                {s.eediScore !== null ? `${num(s.eediScore, 1)} (${s.category})` : '—'}
                              </td>
                              <td className="px-4 py-3 text-right text-xs tnum">{s.coveragePct}%</td>
                              <td className="px-4 py-3 text-right">
                                <Button size="sm" variant="secondary" onClick={() => openStudentDetail(s.id)}>
                                  <Eye className="mr-1 size-3.5" />
                                  Inspect
                                </Button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {pagination.totalPages > 1 && (
                    <div className="flex items-center justify-between border-t border-line-soft px-4 py-3 text-xs text-ink-3">
                      <span>Page {pagination.page} of {pagination.totalPages}</span>
                      <div className="flex gap-2">
                        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                          Previous
                        </Button>
                        <Button size="sm" variant="secondary" disabled={page >= pagination.totalPages} onClick={() => setPage((p) => p + 1)}>
                          Next
                        </Button>
                      </div>
                    </div>
                  )}
                </CardBody>
              </Card>
            </div>
          );
        }}
      </AsyncSection>

      {/* Read-Only Student Detail Modal */}
      <Dialog open={Boolean(detailStudentId)} onOpenChange={(o) => !o && setDetailStudentId(null)}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle className="flex flex-wrap items-center justify-between gap-2 pr-6">
              <span>
                {detailData?.student ? `${detailData.student.name} (${detailData.student.rollNumber || '—'})` : 'Student EEDI Analysis'}
              </span>
              {detailStudentId && (
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      api
                        .download(`${basePath}/students/${detailStudentId}/export/excel`, `eedi_${detailStudentId}.xlsx`)
                        .catch((e) => toast.error(e?.message ?? 'Excel export failed'))
                    }
                  >
                    <FileSpreadsheet className="mr-1 size-3.5" />
                    Excel
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() =>
                      api
                        .download(`${basePath}/students/${detailStudentId}/export/pdf`, `eedi_${detailStudentId}.pdf`)
                        .catch((e) => toast.error(e?.message ?? 'PDF export failed'))
                    }
                  >
                    <Download className="mr-1 size-3.5" />
                    PDF
                  </Button>
                </div>
              )}
            </DialogTitle>
          </DialogHeader>
          <DialogBody className="max-h-[75vh] overflow-y-auto space-y-4 text-xs">
            {detailLoading || !detailData ? (
              <p className="py-8 text-center text-ink-3">Loading student EEDI analysis…</p>
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="rounded-lg border border-line-soft p-3">
                    <p className="text-ink-3">Overall EEDI</p>
                    <p className="tnum text-xl font-bold">
                      {detailData.overallScore !== null ? num(detailData.overallScore, 1) : '—'} / 100
                    </p>
                    <p>{detailData.overallCategory}</p>
                  </div>
                  <div className="rounded-lg border border-line-soft p-3">
                    <p className="text-ink-3">Evidence Coverage</p>
                    <p className="tnum text-xl font-bold">{detailData.coverage.coveragePct}%</p>
                    <p>
                      Auto {detailData.coverage.automaticCount} · Manual {detailData.coverage.manualCount} ·
                      Missing {detailData.coverage.missingEvidenceCount}
                    </p>
                  </div>
                  <div className="rounded-lg border border-line-soft p-3">
                    <p className="text-ink-3">Batch & Semester</p>
                    <p className="font-semibold">{detailData.student.batchName}</p>
                    <p>Semester {detailData.student.semester}</p>
                  </div>
                </div>

                {detailData.trainerFeedback && (
                  <div className="rounded-lg border border-line-soft p-3">
                    <p className="font-semibold">Latest Trainer Feedback</p>
                    <p className="mt-1 text-ink-2">{detailData.trainerFeedback}</p>
                  </div>
                )}

                <div className="grid gap-2 sm:grid-cols-2">
                  {(detailData.pillars ?? []).map((pil: any) => (
                    <div key={pil.pillar} className="rounded-lg border border-line-soft p-3">
                      <div className="flex justify-between font-semibold">
                        <span>{pil.label}</span>
                        <span className="tnum">{pil.score !== null ? `${num(pil.score, 1)}%` : 'No data'}</span>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="space-y-1.5">
                  <p className="font-semibold">Historical Evaluation Versions</p>
                  {(detailData.versions ?? []).length === 0 ? (
                    <p className="text-ink-3">No evaluations recorded yet.</p>
                  ) : (
                    (detailData.versions ?? []).map((v: any) => (
                      <div key={v.id} className="flex items-center justify-between rounded border border-line-soft px-3 py-2">
                        <span>
                          v{v.versionNumber} · {v.evaluationState} · {v.trainerName || 'Trainer'}
                        </span>
                        <span className="tnum font-semibold">
                          {v.eediScore !== null ? `${num(v.eediScore, 1)} (${v.category})` : 'Draft'}
                          {v.submittedAt ? ` · ${formatDate(v.submittedAt)}` : ''}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </DialogBody>
        </DialogContent>
      </Dialog>
    </div>
  );
}
