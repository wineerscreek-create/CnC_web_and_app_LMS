'use client';

import { Calendar, Clock, History, Pencil, RefreshCw, RotateCcw, Save } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { Field, Input } from '@/components/ui/input';
import { useApi } from '@/hooks/useApi';
import { ApiError, api } from '@/lib/api';
import { formatDate } from '@/lib/format';

export const STATUS_OPTIONS = ['DRAFT', 'UPCOMING', 'ACTIVE', 'EXPIRED', 'COMPLETED'] as const;

const STATUS_TONE: Record<string, 'success' | 'amber' | 'danger' | 'info' | 'neutral'> = {
  ACTIVE: 'success',
  UPCOMING: 'info',
  EXPIRED: 'danger',
  COMPLETED: 'neutral',
  DRAFT: 'amber',
};

export interface SemesterScheduleRecord {
  id: string;
  courseId: string;
  courseTitle?: string;
  semesterNumber: number;
  scopeType: 'COURSE' | 'BATCH' | 'STUDENT';
  batchId?: string | null;
  batchName?: string | null;
  studentUserId?: string | null;
  studentName?: string | null;
  startDate?: string | null;
  endDate?: string | null;
  upgradeEligibilityDate?: string | null;
  status?: string;
  effectiveStatus: string;
  autoProgressionEnabled?: boolean;
  feeRequired?: boolean;
  feeAmount?: number | string | null;
  feeExempt?: boolean;
  reason?: string | null;
}

export interface SemesterProgressionEvent {
  id: string;
  action: string;
  courseId?: string | null;
  courseTitle?: string | null;
  studentName?: string | null;
  actorName?: string | null;
  actorRole?: string | null;
  fromSemester?: number | null;
  toSemester?: number | null;
  reason?: string | null;
  createdAt?: string | null;
}

export interface SemesterScheduleFormProps {
  semesterOptions: number[];
  periodLabel: string;
  scopeType: 'COURSE' | 'BATCH' | 'STUDENT';
  onScopeTypeChange: (val: 'COURSE' | 'BATCH' | 'STUDENT') => void;
  semesterNumber: number;
  onSemesterNumberChange: (val: number) => void;
  batchId: string;
  onBatchIdChange: (val: string) => void;
  studentUserId: string;
  onStudentUserIdChange: (val: string) => void;
  startDate: string;
  onStartDateChange: (val: string) => void;
  endDate: string;
  onEndDateChange: (val: string) => void;
  upgradeDate: string;
  onUpgradeDateChange: (val: string) => void;
  status: string;
  onStatusChange: (val: string) => void;
  feeAmount: string;
  onFeeAmountChange: (val: string) => void;
  feeRequired: boolean;
  onFeeRequiredChange: (val: boolean) => void;
  feeExempt: boolean;
  onFeeExemptChange: (val: boolean) => void;
  autoProgression: boolean;
  onAutoProgressionChange: (val: boolean) => void;
  reason: string;
  onReasonChange: (val: string) => void;
  saving: boolean;
  editingLabel: string | null;
  onCancelEdit: () => void;
  onSubmit: (e: React.FormEvent) => void;
  onRefresh: () => void;
}

export function SemesterScheduleForm({
  semesterOptions,
  periodLabel,
  scopeType,
  onScopeTypeChange,
  semesterNumber,
  onSemesterNumberChange,
  batchId,
  onBatchIdChange,
  studentUserId,
  onStudentUserIdChange,
  startDate,
  onStartDateChange,
  endDate,
  onEndDateChange,
  upgradeDate,
  onUpgradeDateChange,
  status,
  onStatusChange,
  feeAmount,
  onFeeAmountChange,
  feeRequired,
  onFeeRequiredChange,
  feeExempt,
  onFeeExemptChange,
  autoProgression,
  onAutoProgressionChange,
  reason,
  onReasonChange,
  saving,
  editingLabel,
  onCancelEdit,
  onSubmit,
  onRefresh,
}: SemesterScheduleFormProps) {
  const maxPeriod = semesterOptions[semesterOptions.length - 1] ?? 8;

  return (
    <Card className="border-border bg-card">
      <CardHeader className="border-b border-border pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Calendar className="size-4 text-primary" />
              Semester Schedule Management
            </CardTitle>
            <CardSubtitle className="text-xs text-muted-foreground">
              Priority order: Student override &gt; Batch default (single 4-year batch preserved) &gt; Course default. Leave dates blank to keep schedules unactivated.
            </CardSubtitle>
          </div>
          <div className="flex items-center gap-2">
            {editingLabel && (
              <Button type="button" variant="secondary" size="sm" onClick={onCancelEdit} className="text-xs">
                Clear Edit ({editingLabel})
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onRefresh}
              aria-label="Refresh semester schedules"
            >
              <RefreshCw className="size-3.5" />
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardBody className="pt-4">
        <form onSubmit={onSubmit} className="grid gap-4 md:grid-cols-4">
          <Field label={`${periodLabel} (1–${maxPeriod})`} htmlFor="sl-sem" required>
            <select
              id="sl-sem"
              value={semesterNumber}
              onChange={(e) => onSemesterNumberChange(Number(e.target.value))}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
            >
              {semesterOptions.map((n) => (
                <option key={n} value={n}>
                  {periodLabel} {n}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Scope Priority" htmlFor="sl-scope" required>
            <select
              id="sl-scope"
              value={scopeType}
              onChange={(e) => onScopeTypeChange(e.target.value as 'COURSE' | 'BATCH' | 'STUDENT')}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
            >
              <option value="COURSE">Course Default</option>
              <option value="BATCH">Batch default (4-year cohort)</option>
              <option value="STUDENT">Student override (highest priority)</option>
            </select>
          </Field>

          <Field label="Status" htmlFor="sl-status">
            <select
              id="sl-status"
              value={status}
              onChange={(e) => onStatusChange(e.target.value)}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
            >
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Start Date" htmlFor="sl-start">
            <Input
              id="sl-start"
              type="date"
              value={startDate}
              onChange={(e) => onStartDateChange(e.target.value)}
              className="text-xs"
            />
          </Field>

          {scopeType === 'BATCH' && (
            <Field label="Batch ID (UUID)" htmlFor="sl-batch" required>
              <Input
                id="sl-batch"
                value={batchId}
                onChange={(e) => onBatchIdChange(e.target.value)}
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
                onChange={(e) => onStudentUserIdChange(e.target.value)}
                placeholder="Student user UUID"
                className="text-xs font-mono"
              />
            </Field>
          )}

          <Field label="End Date / Deadline" htmlFor="sl-end">
            <Input
              id="sl-end"
              type="date"
              value={endDate}
              onChange={(e) => onEndDateChange(e.target.value)}
              className="text-xs"
            />
          </Field>

          <Field label="Upgrade Eligibility Date" htmlFor="sl-upg">
            <Input
              id="sl-upg"
              type="date"
              value={upgradeDate}
              onChange={(e) => onUpgradeDateChange(e.target.value)}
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
              onChange={(e) => onFeeAmountChange(e.target.value)}
              placeholder="Inherit course default"
              className="text-xs"
            />
          </Field>

          <div className="flex flex-wrap items-center gap-4 md:col-span-2 pt-5 text-xs">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={autoProgression}
                onChange={(e) => onAutoProgressionChange(e.target.checked)}
              />
              Auto progression
            </label>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={feeRequired}
                onChange={(e) => onFeeRequiredChange(e.target.checked)}
              />
              Fee required
            </label>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={feeExempt}
                onChange={(e) => onFeeExemptChange(e.target.checked)}
              />
              Fee exempt
            </label>
          </div>

          <Field label="Audit Reason" htmlFor="sl-reason" className="md:col-span-2">
            <Input
              id="sl-reason"
              value={reason}
              onChange={(e) => onReasonChange(e.target.value)}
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
  );
}

export interface ConfiguredSemesterSchedulesProps {
  schedules: SemesterScheduleRecord[];
  periodLabel: string;
  loading?: boolean;
  onEdit: (schedule: SemesterScheduleRecord) => void;
  onReopen: (schedule: SemesterScheduleRecord) => void;
  onRefresh: () => void;
}

export function ConfiguredSemesterSchedules({
  schedules,
  periodLabel,
  loading,
  onEdit,
  onReopen,
  onRefresh,
}: ConfiguredSemesterSchedulesProps) {
  return (
    <Card className="border-border bg-card">
      <CardHeader className="border-b border-border pb-3">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Clock className="size-4 text-primary" />
            Configured Semester Schedules ({schedules.length})
          </CardTitle>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onRefresh}
            aria-label="Refresh configured semester schedules"
          >
            <RefreshCw className="size-3.5" />
          </Button>
        </div>
      </CardHeader>
      <CardBody className="overflow-x-auto p-0">
        {loading && schedules.length === 0 ? (
          <p className="p-6 text-center text-xs text-muted-foreground">Loading semester schedules…</p>
        ) : schedules.length === 0 ? (
          <p className="p-6 text-center text-xs text-muted-foreground">
            No semester schedules configured for this course yet. Leave dates blank until authorized.
          </p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/50 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">{periodLabel}</th>
                <th className="px-4 py-2.5">Scope</th>
                <th className="px-4 py-2.5">Target</th>
                <th className="px-4 py-2.5">Dates</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Fee</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {schedules.map((s) => (
                <tr key={s.id} className="hover:bg-muted/20">
                  <td className="px-4 py-2.5 font-semibold">
                    {periodLabel} {s.semesterNumber}
                  </td>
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
                    <div className="inline-flex items-center gap-1">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => onEdit(s)}
                        className="h-7 text-xs"
                      >
                        <Pencil className="mr-1 size-3" />
                        Edit
                      </Button>
                      {s.studentUserId && (
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => onReopen(s)}
                          className="h-7 text-xs"
                        >
                          <RotateCcw className="mr-1 size-3" />
                          Reopen
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardBody>
    </Card>
  );
}

export interface SemesterProgressionAuditLogProps {
  events: SemesterProgressionEvent[];
  loading?: boolean;
  onRefresh: () => void;
}

export function SemesterProgressionAuditLog({
  events,
  loading,
  onRefresh,
}: SemesterProgressionAuditLogProps) {
  return (
    <Card className="border-border bg-card">
      <CardHeader className="border-b border-border pb-3">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <History className="size-4 text-primary" />
            Semester Progression Audit Log
          </CardTitle>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onRefresh}
            aria-label="Refresh semester progression audit log"
          >
            <RefreshCw className="size-3.5" />
          </Button>
        </div>
      </CardHeader>
      <CardBody className="p-0 overflow-x-auto">
        {loading && events.length === 0 ? (
          <p className="p-5 text-center text-xs text-muted-foreground">Loading audit log…</p>
        ) : events.length === 0 ? (
          <p className="p-5 text-center text-xs text-muted-foreground">
            No semester progression or override events recorded for this course yet.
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
              {events.map((h) => (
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
  );
}

export interface SemesterLifecyclePanelProps {
  courseId: string;
  totalPeriods?: number;
  periodLabel?: string;
}

export function SemesterLifecyclePanel({
  courseId,
  totalPeriods = 8,
  periodLabel = 'Semester',
}: SemesterLifecyclePanelProps) {
  const maxAllowed = Math.min(8, Math.max(1, Number(totalPeriods) || 8));
  const semesterOptions = React.useMemo(
    () => Array.from({ length: maxAllowed }, (_, idx) => idx + 1),
    [maxAllowed],
  );
  const safeLabel = (periodLabel || 'Semester').trim() || 'Semester';

  const [scopeType, setScopeType] = React.useState<'COURSE' | 'BATCH' | 'STUDENT'>('COURSE');
  const [semesterNumber, setSemesterNumber] = React.useState<number>(() => Math.min(3, maxAllowed));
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
  const saveInFlightRef = React.useRef(false);
  const [editingLabel, setEditingLabel] = React.useState<string | null>(null);

  // Manual reopen state
  const [reopenTarget, setReopenTarget] = React.useState<SemesterScheduleRecord | null>(null);
  const [reopenUntil, setReopenUntil] = React.useState<string>('');
  const [reopenReason, setReopenReason] = React.useState<string>('');
  const [reopening, setReopening] = React.useState<boolean>(false);

  const resetForm = React.useCallback(() => {
    setScopeType('COURSE');
    setSemesterNumber(Math.min(3, maxAllowed));
    setBatchId('');
    setStudentUserId('');
    setStartDate('');
    setEndDate('');
    setUpgradeDate('');
    setStatus('DRAFT');
    setFeeAmount('');
    setFeeRequired(true);
    setFeeExempt(false);
    setAutoProgression(false);
    setReason('');
    setEditingLabel(null);
    setReopenTarget(null);
    setReopenUntil('');
    setReopenReason('');
  }, [maxAllowed]);

  // Reset form/modal state whenever navigating between courses
  React.useEffect(() => {
    resetForm();
  }, [courseId, resetForm]);

  // Clamp selected semester if course totalPeriods decreases
  React.useEffect(() => {
    if (semesterNumber > maxAllowed) {
      setSemesterNumber(maxAllowed);
    }
  }, [maxAllowed, semesterNumber]);

  const schedulesQuery = useApi<SemesterScheduleRecord[]>(
    '/semester-lifecycle/schedules',
    courseId ? { courseId } : undefined,
  );
  // The existing history API has no courseId query parameter. Only rows which carry
  // the exact route course ID are rendered, so navigation can never expose another
  // course's audit events while the API contract remains unchanged.
  const historyQuery = useApi<SemesterProgressionEvent[]>('/semester-lifecycle/history', { limit: 50 });

  const schedules = React.useMemo(() => {
    const raw = Array.isArray(schedulesQuery.data) ? schedulesQuery.data : [];
    return raw.filter((s) => s.courseId === courseId);
  }, [schedulesQuery.data, courseId]);

  const history = React.useMemo(() => {
    const raw = Array.isArray(historyQuery.data) ? historyQuery.data : [];
    return raw.filter((h) => h.courseId === courseId);
  }, [historyQuery.data, courseId]);

  const handleEditRow = (s: SemesterScheduleRecord) => {
    setScopeType(s.scopeType);
    setSemesterNumber(Math.min(Math.max(1, Number(s.semesterNumber) || 1), maxAllowed));
    setBatchId(s.batchId || '');
    setStudentUserId(s.studentUserId || '');
    setStartDate(s.startDate ? String(s.startDate).slice(0, 10) : '');
    setEndDate(s.endDate ? String(s.endDate).slice(0, 10) : '');
    setUpgradeDate(s.upgradeEligibilityDate ? String(s.upgradeEligibilityDate).slice(0, 10) : '');
    setStatus(s.status || s.effectiveStatus || 'DRAFT');
    setFeeAmount(s.feeAmount !== null && s.feeAmount !== undefined ? String(s.feeAmount) : '');
    setFeeRequired(Boolean(s.feeRequired ?? true));
    setFeeExempt(Boolean(s.feeExempt ?? false));
    setAutoProgression(Boolean(s.autoProgressionEnabled ?? false));
    setReason('');
    setEditingLabel(`${safeLabel} ${s.semesterNumber} · ${s.scopeType}`);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!courseId || saving || saveInFlightRef.current) return;
    if (startDate && endDate && endDate < startDate) {
      toast.error('End date cannot be earlier than start date.');
      return;
    }
    if (scopeType === 'BATCH' && !batchId.trim()) {
      toast.error('Provide a Batch ID (UUID) for a batch-level schedule.');
      return;
    }
    if (scopeType === 'STUDENT' && !studentUserId.trim()) {
      toast.error('Provide a Student User ID (UUID) for a student-level override.');
      return;
    }
    saveInFlightRef.current = true;
    setSaving(true);
    try {
      await api.put('/semester-lifecycle/schedules', {
        courseId,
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
        reason: reason.trim() || 'Schedule configured in Super Admin Course Control Center',
      });
      toast.success(`${safeLabel} ${semesterNumber} schedule saved (${scopeType}).`);
      setReason('');
      setEditingLabel(null);
      schedulesQuery.refetch();
      historyQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to save semester schedule.');
    } finally {
      saveInFlightRef.current = false;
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
      {/* Section A: Semester Schedule Management */}
      <SemesterScheduleForm
        semesterOptions={semesterOptions}
        periodLabel={safeLabel}
        scopeType={scopeType}
        onScopeTypeChange={setScopeType}
        semesterNumber={semesterNumber}
        onSemesterNumberChange={setSemesterNumber}
        batchId={batchId}
        onBatchIdChange={setBatchId}
        studentUserId={studentUserId}
        onStudentUserIdChange={setStudentUserId}
        startDate={startDate}
        onStartDateChange={setStartDate}
        endDate={endDate}
        onEndDateChange={setEndDate}
        upgradeDate={upgradeDate}
        onUpgradeDateChange={setUpgradeDate}
        status={status}
        onStatusChange={setStatus}
        feeAmount={feeAmount}
        onFeeAmountChange={setFeeAmount}
        feeRequired={feeRequired}
        onFeeRequiredChange={setFeeRequired}
        feeExempt={feeExempt}
        onFeeExemptChange={setFeeExempt}
        autoProgression={autoProgression}
        onAutoProgressionChange={setAutoProgression}
        reason={reason}
        onReasonChange={setReason}
        saving={saving}
        editingLabel={editingLabel}
        onCancelEdit={resetForm}
        onSubmit={handleSave}
        onRefresh={() => schedulesQuery.refetch()}
      />

      {/* Section B: Configured Semester Schedules */}
      <ConfiguredSemesterSchedules
        schedules={schedules}
        periodLabel={safeLabel}
        loading={schedulesQuery.loading}
        onEdit={handleEditRow}
        onReopen={(s) => setReopenTarget(s)}
        onRefresh={() => schedulesQuery.refetch()}
      />

      {/* Manual Reopen Modal */}
      {reopenTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <Card className="w-full max-w-md border-border bg-card">
            <CardHeader>
              <CardTitle className="text-base">
                Reopen {safeLabel} {reopenTarget.semesterNumber}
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

      {/* Section C: Semester Progression Audit Log */}
      <SemesterProgressionAuditLog
        events={history}
        loading={historyQuery.loading}
        onRefresh={() => historyQuery.refetch()}
      />
    </div>
  );
}
