'use client';

import { Calendar, CheckCircle2, Clock, History, RefreshCw, RotateCcw, Save } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { Field, Input } from '@/components/ui/input';
import { useApi } from '@/hooks/useApi';
import { ApiError, api } from '@/lib/api';
import { formatDate } from '@/lib/format';

interface CourseOption {
  id: string;
  title: string;
}

const STATUS_OPTIONS = ['DRAFT', 'UPCOMING', 'ACTIVE', 'EXPIRED', 'COMPLETED'] as const;

const STATUS_TONE: Record<string, 'success' | 'amber' | 'danger' | 'info' | 'neutral'> = {
  ACTIVE: 'success',
  UPCOMING: 'info',
  EXPIRED: 'danger',
  COMPLETED: 'neutral',
  DRAFT: 'amber',
};

export function SemesterLifecyclePanel({ courses }: { courses: CourseOption[] }) {
  const [selectedCourseId, setSelectedCourseId] = React.useState<string>('');
  const [scopeType, setScopeType] = React.useState<'COURSE' | 'BATCH' | 'STUDENT'>('COURSE');
  const [semesterNumber, setSemesterNumber] = React.useState<number>(3);
  const [batchId, setBatchId] = React.useState<string>('');
  const [studentUserId, setStudentUserId] = React.useState<string>('');
  const [startDate, setStartDate] = React.useState<string>('');
  const [endDate, setEndDate] = React.useState<string>('');
  const [upgradeDate, setUpgradeDate] = React.useState<string>('');
  const [status, setStatus] = React.useState<string>('DRAFT');
  const [feeAmount, setFeeAmount] = React.useState<string>('');
  const [feeRequired, setFeeRequired] = React.useState<boolean>(true);
  const [feeExempt, setFeeExempt] = React.useState<boolean>(false);
  const [autoProgression, setAutoProgression] = React.useState<boolean>(false);
  const [reason, setReason] = React.useState<string>('');
  const [saving, setSaving] = React.useState<boolean>(false);

  // Manual reopen state
  const [reopenTarget, setReopenTarget] = React.useState<any | null>(null);
  const [reopenUntil, setReopenUntil] = React.useState<string>('');
  const [reopenReason, setReopenReason] = React.useState<string>('');
  const [reopening, setReopening] = React.useState<boolean>(false);

  React.useEffect(() => {
    if (!selectedCourseId && courses.length > 0) {
      setSelectedCourseId(courses[0].id);
    }
  }, [courses, selectedCourseId]);

  const schedulesQuery = useApi<any[]>(
    '/semester-lifecycle/schedules',
    selectedCourseId ? { courseId: selectedCourseId } : undefined,
  );
  const historyQuery = useApi<any[]>('/semester-lifecycle/history', { limit: 25 });

  const schedules = Array.isArray(schedulesQuery.data) ? schedulesQuery.data : [];
  const history = Array.isArray(historyQuery.data) ? historyQuery.data : [];

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCourseId) {
      toast.error('Select a course first.');
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      toast.error('End date cannot be earlier than start date.');
      return;
    }
    setSaving(true);
    try {
      await api.put('/semester-lifecycle/schedules', {
        courseId: selectedCourseId,
        semesterNumber,
        scopeType,
        batchId: scopeType === 'BATCH' ? batchId.trim() : null,
        studentUserId: scopeType === 'STUDENT' ? studentUserId.trim() : null,
        startDate: startDate || null,
        endDate: endDate || null,
        upgradeEligibilityDate: upgradeDate || null,
        status,
        autoProgressionEnabled: autoProgression,
        feeRequired,
        feeAmount: feeAmount !== '' ? Number(feeAmount) : null,
        feeExempt,
        reason: reason.trim() || 'Schedule configured in Super Admin Course Catalog',
      });
      toast.success(`Semester ${semesterNumber} schedule saved (${scopeType}).`);
      setReason('');
      schedulesQuery.refetch();
      historyQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to save semester schedule.');
    } finally {
      setSaving(false);
    }
  };

  const handleReopen = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reopenTarget || !reopenUntil || reopenReason.trim().length < 5) {
      toast.error('Provide reopen deadline and a reason (at least 5 characters).');
      return;
    }
    setReopening(true);
    try {
      await api.post('/semester-lifecycle/reopen', {
        courseId: reopenTarget.courseId,
        studentUserId: reopenTarget.studentUserId,
        semesterNumber: reopenTarget.semesterNumber,
        reopenedUntil: new Date(reopenUntil).toISOString(),
        reason: reopenReason.trim(),
      });
      toast.success('Semester access reopened and audit logged.');
      setReopenTarget(null);
      setReopenUntil('');
      setReopenReason('');
      schedulesQuery.refetch();
      historyQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to reopen semester.');
    } finally {
      setReopening(false);
    }
  };

  return (
    <div className="space-y-6">
      <Card className="border-border bg-card">
        <CardHeader className="border-b border-border pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <Calendar className="size-4 text-primary" />
                Semester Schedule Management
              </CardTitle>
              <CardSubtitle className="text-xs text-muted-foreground">
                Priority order: Student override &gt; Batch default (single 4-year batch preserved) &gt; Course default. Leave dates blank to keep Semester 3 unactivated.
              </CardSubtitle>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                schedulesQuery.refetch();
                historyQuery.refetch();
              }}
            >
              <RefreshCw className="size-3.5" />
            </Button>
          </div>
        </CardHeader>
        <CardBody className="pt-4">
          <form onSubmit={handleSave} className="grid gap-4 md:grid-cols-4">
            <Field label="Course" htmlFor="sl-course" required>
              <select
                id="sl-course"
                value={selectedCourseId}
                onChange={(e) => setSelectedCourseId(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Semester (1–8)" htmlFor="sl-sem" required>
              <select
                id="sl-sem"
                value={semesterNumber}
                onChange={(e) => setSemesterNumber(Number(e.target.value))}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              >
                {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                  <option key={n} value={n}>
                    Semester {n}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Scope Priority" htmlFor="sl-scope" required>
              <select
                id="sl-scope"
                value={scopeType}
                onChange={(e) => setScopeType(e.target.value as 'COURSE' | 'BATCH' | 'STUDENT')}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              >
                <option value="COURSE">Course Default</option>
                <option value="BATCH">Batch Default (4-year cohort)</option>
                <option value="STUDENT">Student Override (highest priority)</option>
              </select>
            </Field>

            <Field label="Status" htmlFor="sl-status">
              <select
                id="sl-status"
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              >
                {STATUS_OPTIONS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>

            {scopeType === 'BATCH' && (
              <Field label="Batch ID (UUID)" htmlFor="sl-batch" required>
                <Input
                  id="sl-batch"
                  value={batchId}
                  onChange={(e) => setBatchId(e.target.value)}
                  placeholder="Existing 4-year batch UUID"
                  className="text-xs font-mono"
                />
              </Field>
            )}

            {scopeType === 'STUDENT' && (
              <Field label="Student User ID (UUID)" htmlFor="sl-student" required>
                <Input
                  id="sl-student"
                  value={studentUserId}
                  onChange={(e) => setStudentUserId(e.target.value)}
                  placeholder="Student user UUID"
                  className="text-xs font-mono"
                />
              </Field>
            )}

            <Field label="Start Date" htmlFor="sl-start">
              <Input
                id="sl-start"
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="text-xs"
              />
            </Field>

            <Field label="End Date / Deadline" htmlFor="sl-end">
              <Input
                id="sl-end"
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="text-xs"
              />
            </Field>

            <Field label="Upgrade Eligibility Date" htmlFor="sl-upg">
              <Input
                id="sl-upg"
                type="date"
                value={upgradeDate}
                onChange={(e) => setUpgradeDate(e.target.value)}
                className="text-xs"
              />
            </Field>

            <Field label="Semester Fee (INR)" htmlFor="sl-fee">
              <Input
                id="sl-fee"
                type="number"
                min={0}
                step="0.01"
                value={feeAmount}
                onChange={(e) => setFeeAmount(e.target.value)}
                placeholder="Inherit course default"
                className="text-xs"
              />
            </Field>

            <div className="flex flex-wrap items-center gap-4 md:col-span-2 pt-5 text-xs">
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={autoProgression}
                  onChange={(e) => setAutoProgression(e.target.checked)}
                />
                Auto progression
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={feeRequired}
                  onChange={(e) => setFeeRequired(e.target.checked)}
                />
                Fee required
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={feeExempt}
                  onChange={(e) => setFeeExempt(e.target.checked)}
                />
                Fee exempt
              </label>
            </div>

            <Field label="Audit Reason" htmlFor="sl-reason" className="md:col-span-2">
              <Input
                id="sl-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Reason for schedule change or override"
                className="text-xs"
              />
            </Field>

            <div className="flex items-end">
              <Button type="submit" variant="primary" size="sm" disabled={saving} className="w-full">
                <Save className="mr-1.5 size-3.5" />
                {saving ? 'Saving…' : 'Save Schedule'}
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>

      {/* Configured Schedules */}
      <Card className="border-border bg-card">
        <CardHeader className="border-b border-border pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Clock className="size-4 text-primary" />
            Configured Semester Schedules ({schedules.length})
          </CardTitle>
        </CardHeader>
        <CardBody className="overflow-x-auto p-0">
          {schedules.length === 0 ? (
            <p className="p-6 text-center text-xs text-muted-foreground">
              No semester schedules configured for this course yet. Leave dates blank until authorized.
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5">Semester</th>
                  <th className="px-4 py-2.5">Scope</th>
                  <th className="px-4 py-2.5">Target</th>
                  <th className="px-4 py-2.5">Dates</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Fee</th>
                  <th className="px-4 py-2.5 text-right">Override</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {schedules.map((s) => (
                  <tr key={s.id} className="hover:bg-muted/20">
                    <td className="px-4 py-2.5 font-semibold">Semester {s.semesterNumber}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone="neutral">{s.scopeType}</Badge>
                    </td>
                    <td className="px-4 py-2.5 text-muted-foreground">
                      {s.studentName || s.batchName || s.courseTitle || 'All enrolled'}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                      {s.startDate || '—'} → {s.endDate || '—'}
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone={STATUS_TONE[s.effectiveStatus] ?? 'neutral'}>{s.effectiveStatus}</Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      {s.feeExempt ? 'Exempt' : s.feeRequired ? `₹${s.feeAmount ?? 0}` : 'Free'}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {s.studentUserId && (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setReopenTarget(s)}
                          className="h-7 text-xs"
                        >
                          <RotateCcw className="mr-1 size-3" />
                          Reopen
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardBody>
      </Card>

      {/* Manual Reopen Modal */}
      {reopenTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <Card className="w-full max-w-md border-border bg-card">
            <CardHeader>
              <CardTitle className="text-base">
                Reopen Semester {reopenTarget.semesterNumber}
              </CardTitle>
              <CardSubtitle className="text-xs text-muted-foreground">
                Student: {reopenTarget.studentName || reopenTarget.studentUserId}
              </CardSubtitle>
            </CardHeader>
            <CardBody>
              <form onSubmit={handleReopen} className="space-y-3">
                <Field label="Reopen Until" htmlFor="reopen-until" required>
                  <Input
                    id="reopen-until"
                    type="datetime-local"
                    required
                    value={reopenUntil}
                    onChange={(e) => setReopenUntil(e.target.value)}
                  />
                </Field>
                <Field label="Audit Reason (min 5 chars)" htmlFor="reopen-reason" required>
                  <Input
                    id="reopen-reason"
                    required
                    value={reopenReason}
                    onChange={(e) => setReopenReason(e.target.value)}
                    placeholder="e.g., Approved medical extension"
                  />
                </Field>
                <div className="flex justify-end gap-2 pt-2">
                  <Button type="button" variant="secondary" size="sm" onClick={() => setReopenTarget(null)}>
                    Cancel
                  </Button>
                  <Button type="submit" variant="primary" size="sm" disabled={reopening}>
                    {reopening ? 'Reopening…' : 'Confirm Reopen'}
                  </Button>
                </div>
              </form>
            </CardBody>
          </Card>
        </div>
      )}

      {/* Progression Audit History */}
      <Card className="border-border bg-card">
        <CardHeader className="border-b border-border pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <History className="size-4 text-primary" />
            Semester Progression Audit Log
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 overflow-x-auto">
          {history.length === 0 ? (
            <p className="p-5 text-center text-xs text-muted-foreground">
              No semester progression or override events recorded yet.
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-2">Action</th>
                  <th className="px-4 py-2">Sem</th>
                  <th className="px-4 py-2">Student</th>
                  <th className="px-4 py-2">Actor</th>
                  <th className="px-4 py-2">Reason</th>
                  <th className="px-4 py-2">When</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {history.map((h) => (
                  <tr key={h.id}>
                    <td className="px-4 py-2 font-mono text-[11px] font-semibold">{h.action}</td>
                    <td className="px-4 py-2">
                      {h.fromSemester ?? '—'} → {h.toSemester ?? '—'}
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{h.studentName || '—'}</td>
                    <td className="px-4 py-2 text-muted-foreground">
                      {h.actorName || 'System'} ({h.actorRole || '—'})
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{h.reason || '—'}</td>
                    <td className="px-4 py-2 text-muted-foreground">
                      {h.createdAt ? formatDate(h.createdAt, true) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
