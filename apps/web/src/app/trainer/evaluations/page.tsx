'use client';

import {
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Download,
  FileSpreadsheet,
  History,
  Lock,
  Plus,
  RotateCcw,
  Save,
  Search,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/shared/page-header';
import { AsyncSection, ErrorState } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Field, Input, Textarea } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { formatDate, num } from '@/lib/format';

/** Overriding an AI score requires a reason — the original stays on the record. */
function OverrideDialog({
  score,
  open,
  onOpenChange,
  onDone,
}: {
  score: any;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDone: () => void;
}) {
  const [values, setValues] = React.useState<Record<string, string>>({});
  const [reason, setReason] = React.useState('');
  const [pending, setPending] = React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    const initial: Record<string, string> = {};
    for (const dimension of score.dimensions ?? []) {
      initial[dimension.code] = String(Math.round(dimension.score));
    }
    setValues(initial);
    setReason('');
  }, [open, score]);

  async function submit() {
    setPending(true);
    try {
      await api.post(`/trainer/ai-scores/${score.id}/override`, {
        reason: reason.trim(),
        dimensions: (score.dimensions ?? []).map((dimension: any) => ({
          code: dimension.code,
          score: Number(values[dimension.code] ?? dimension.score),
          weight: dimension.weight ?? 1,
        })),
      });
      toast.success('Override recorded — the original AI score remains on file');
      onDone();
    } catch (error: any) {
      toast.error(error?.message ?? 'Could not save override');
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Override AI practice score</DialogTitle>
        </DialogHeader>
        <DialogBody>
          <p className="mb-4 text-sm text-ink-2">
            Adjusting {score.studentName}&apos;s {score.practiceModeTitle} score. The original AI
            value stays visible for model comparison.
          </p>
          <div className="space-y-3">
            {(score.dimensions ?? []).map((dimension: any) => (
              <div key={dimension.code} className="flex items-center gap-3">
                <label
                  htmlFor={`dim-${dimension.code}`}
                  className="min-w-0 flex-1 text-base font-semibold"
                >
                  {dimension.label}
                  <span className="ml-2 text-xs font-normal text-ink-3">
                    AI said {Math.round(dimension.score)}
                  </span>
                </label>
                <Input
                  id={`dim-${dimension.code}`}
                  type="number"
                  min={0}
                  max={100}
                  value={values[dimension.code] ?? ''}
                  onChange={(event) =>
                    setValues((current) => ({
                      ...current,
                      [dimension.code]: event.target.value,
                    }))
                  }
                  className="tnum w-[84px] shrink-0 text-center"
                />
              </div>
            ))}
          </div>
          <Field
            label="Why are you changing it?"
            htmlFor="override-reason"
            className="mt-4"
            required
            hint="Stored with the override and visible in the audit trail."
          >
            <Textarea
              id="override-reason"
              rows={3}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Field>
        </DialogBody>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={pending}
            disabled={reason.trim().length < 5}
            onClick={submit}
          >
            Save override
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function sourceBadgeTone(source: string): 'info' | 'success' | 'amber' | 'neutral' {
  switch (source) {
    case 'AUTOMATIC':
      return 'info';
    case 'MANUAL':
      return 'success';
    case 'EXCEL_IMPORT':
      return 'amber';
    default:
      return 'neutral';
  }
}

function stateBadgeTone(state: string): 'success' | 'amber' | 'danger' | 'neutral' {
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

function StudentEvaluationWorkspace({
  studentId,
  onBack,
  onMutated,
}: {
  studentId: string;
  onBack: () => void;
  onMutated: () => void;
}) {
  const [workspace, setWorkspace] = React.useState<any>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [activePillar, setActivePillar] = React.useState<string>('');
  const [manualEdits, setManualEdits] = React.useState<Record<string, string>>({});
  const [trainerNotes, setTrainerNotes] = React.useState('');
  const [changeReason, setChangeReason] = React.useState('');
  const [busyAction, setBusyAction] = React.useState<string | null>(null);
  const [revisionOpen, setRevisionOpen] = React.useState(false);
  const [revisionReason, setRevisionReason] = React.useState('');

  const loadWorkspace = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<{ data: any }>(`/trainer/evaluations/workspace/student/${studentId}`);
      const data = res.data ?? res;
      setWorkspace(data);
      const initialEdits: Record<string, string> = {};
      for (const pil of data.pillars ?? []) {
        for (const p of pil.parameters ?? []) {
          if (p.isEditable && p.score !== null && p.score !== undefined) {
            initialEdits[p.code] = String(p.score);
          }
        }
      }
      setManualEdits(initialEdits);
      setTrainerNotes(data.activeEvaluation?.trainerNotes ?? '');
      if (data.pillars?.length && !activePillar) {
        setActivePillar(data.pillars[0].pillar);
      }
    } catch (err: any) {
      setError(err?.message ?? 'Failed to load student evaluation workspace');
    } finally {
      setLoading(false);
    }
  }, [studentId, activePillar]);

  React.useEffect(() => {
    loadWorkspace();
  }, [studentId]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSaveDraft = async () => {
    const paramPayload: Record<string, number> = {};
    for (const pil of workspace?.pillars ?? []) {
      for (const p of pil.parameters ?? []) {
        if (!p.isEditable) continue;
        const raw = manualEdits[p.code];
        if (raw !== undefined && raw !== '') {
          const val = Number(raw);
          if (Number.isNaN(val) || val < 0 || val > p.maxScore) {
            toast.error(`${p.code} (${p.label}) must be between 0 and ${p.maxScore}`);
            return;
          }
          paramPayload[p.code] = val;
        }
      }
    }
    setBusyAction('draft');
    try {
      await api.post(`/trainer/evaluations/workspace/student/${studentId}/draft`, {
        parameterScores: paramPayload,
        trainerNotes: trainerNotes.trim() || undefined,
        reason: changeReason.trim() || 'trainer_manual_entry',
      });
      toast.success('Draft saved with manual audit trail');
      setChangeReason('');
      await loadWorkspace();
      onMutated();
    } catch (err: any) {
      toast.error(err?.message ?? 'Failed to save draft');
    } finally {
      setBusyAction(null);
    }
  };

  const handleSubmitAndLock = async () => {
    if (!workspace?.activeEvaluation?.id) {
      toast.error('Save a draft first before submitting.');
      return;
    }
    setBusyAction('submit');
    try {
      await api.post(`/trainer/evaluations/workspace/${workspace.activeEvaluation.id}/submit`, {});
      toast.success('Evaluation submitted and locked');
      await loadWorkspace();
      onMutated();
    } catch (err: any) {
      toast.error(err?.message ?? 'Failed to submit evaluation');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRequestRevision = async () => {
    if (!workspace?.activeEvaluation?.id || revisionReason.trim().length < 5) return;
    setBusyAction('revision');
    try {
      await api.post(
        `/trainer/evaluations/workspace/${workspace.activeEvaluation.id}/request-revision`,
        { reason: revisionReason.trim() }
      );
      toast.success('Revision draft created — original locked version preserved');
      setRevisionOpen(false);
      setRevisionReason('');
      await loadWorkspace();
      onMutated();
    } catch (err: any) {
      toast.error(err?.message ?? 'Failed to request revision');
    } finally {
      setBusyAction(null);
    }
  };

  const handleReusePrevious = async (evalId: string) => {
    setBusyAction('reuse');
    try {
      await api.post(`/trainer/evaluations/workspace/${evalId}/reuse`, {});
      toast.success('New independent draft initialized from previous evaluation');
      await loadWorkspace();
      onMutated();
    } catch (err: any) {
      toast.error(err?.message ?? 'Failed to reuse evaluation');
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardBody className="py-12 text-center text-sm text-ink-3">
          Loading student EEDI workspace…
        </CardBody>
      </Card>
    );
  }
  if (error || !workspace) {
    return (
      <ErrorState
        error={{ message: error || 'Unable to load student workspace' } as any}
        onRetry={loadWorkspace}
      />
    );
  }

  const { student, excelBaseline, activeEvaluation, overallScore, overallCategory, coverage, pillars, versions, auditLogs } =
    workspace;
  const isLocked = Boolean(activeEvaluation?.isLocked);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="secondary" size="sm" onClick={onBack}>
          <ArrowLeft className="mr-1.5 size-4" />
          Back to Batch List
        </Button>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              api
                .download(
                  `/trainer/evaluations/workspace/student/${studentId}/export/pdf`,
                  `eedi_${studentId}.pdf`
                )
                .catch((e) => toast.error(e?.message ?? 'PDF export failed'))
            }
          >
            <Download className="mr-1.5 size-4" />
            PDF
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              api
                .download(
                  `/trainer/evaluations/workspace/student/${studentId}/export/excel`,
                  `eedi_${studentId}.xlsx`
                )
                .catch((e) => toast.error(e?.message ?? 'Excel export failed'))
            }
          >
            <FileSpreadsheet className="mr-1.5 size-4" />
            Excel
          </Button>
          {!isLocked && (
            <Button
              variant="secondary"
              size="sm"
              loading={busyAction === 'draft'}
              onClick={handleSaveDraft}
            >
              <Save className="mr-1.5 size-4" />
              Save Draft
            </Button>
          )}
          {activeEvaluation && !isLocked && (
            <Button
              variant="primary"
              size="sm"
              loading={busyAction === 'submit'}
              onClick={handleSubmitAndLock}
            >
              <Lock className="mr-1.5 size-4" />
              Submit & Lock
            </Button>
          )}
          {activeEvaluation && isLocked && (
            <>
              <Button
                variant="secondary"
                size="sm"
                loading={busyAction === 'reuse'}
                onClick={() => handleReusePrevious(activeEvaluation.id)}
              >
                <Copy className="mr-1.5 size-4" />
                Reuse as New Draft
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => setRevisionOpen(true)}
              >
                <RotateCcw className="mr-1.5 size-4" />
                Request Revision
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Student Profile & EEDI Coverage Summary */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>{student.name}</CardTitle>
              <CardSubtitle>
                {student.rollNumber || 'No Roll No.'} · {student.batchName || student.batchCode}
              </CardSubtitle>
            </div>
            <Badge tone={student.accountAccessStatus === 'FROZEN' ? 'danger' : 'success'}>
              {student.accountAccessStatus}
            </Badge>
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm text-ink-2">
            <p>Email: {student.email}</p>
            <p>Semester: {student.semester} · Hosteler: {student.isHosteler ? 'Yes' : 'No'}</p>
            <p>Fee Status: {student.paymentStatus === 'VERIFIED' ? 'PAID' : 'UNPAID'}</p>
            {activeEvaluation && (
              <div className="pt-2 flex flex-wrap items-center gap-2">
                <Badge tone={stateBadgeTone(activeEvaluation.evaluationState)}>
                  v{activeEvaluation.versionNumber} · {activeEvaluation.evaluationState}
                </Badge>
                {activeEvaluation.reusedFromEvaluationId && (
                  <Badge tone="neutral">Reused Draft</Badge>
                )}
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Overall EEDI Score</CardTitle>
              <CardSubtitle>Calculated from populated parameters only</CardSubtitle>
            </div>
            <ShieldCheck className="size-4 text-primary" />
          </CardHeader>
          <CardBody>
            <div className="flex items-baseline gap-2">
              <span className="tnum text-3xl font-bold">
                {overallScore !== null && overallScore !== undefined ? num(overallScore, 1) : '—'}
              </span>
              <span className="text-xs text-ink-3">/ 100</span>
            </div>
            <p className="mt-2 text-sm font-medium text-ink-2">
              Category: <span className="font-semibold">{overallCategory}</span>
            </p>
            {activeEvaluation?.submittedAt && (
              <p className="mt-1 text-xs text-ink-3">
                Submitted: {formatDate(activeEvaluation.submittedAt, true)}
              </p>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>EEDI Coverage</CardTitle>
              <CardSubtitle>Separate from score · missing evidence is never 0</CardSubtitle>
            </div>
            <Badge tone="info">{coverage.coveragePct}%</Badge>
          </CardHeader>
          <CardBody className="grid grid-cols-2 gap-2 text-xs text-ink-2">
            <div>Evaluated: <strong className="tnum">{coverage.evaluatedCount} / {coverage.totalParameters}</strong></div>
            <div>Automatic: <strong className="tnum">{coverage.automaticCount}</strong></div>
            <div>Manual: <strong className="tnum">{coverage.manualCount}</strong></div>
            <div>Excel Baseline: <strong className="tnum">{coverage.excelImportCount}</strong></div>
            <div className="col-span-2 text-ink-3">
              Missing Evidence: <strong className="tnum">{coverage.missingEvidenceCount}</strong> ·
              Unsupported: {coverage.unsupportedModules?.join(', ')}
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Original Excel Baseline (if imported) */}
      {excelBaseline && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Original Excel Assessment Baseline ({excelBaseline.source_sheet})</CardTitle>
              <CardSubtitle>Preserved verbatim from Phase 2 master sheet</CardSubtitle>
            </div>
            <Badge tone="amber">EXCEL_IMPORT</Badge>
          </CardHeader>
          <CardBody className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5 text-xs">
            <div>Attendance: <strong>{excelBaseline.attendance_raw ?? '—'}</strong> ({excelBaseline.attendance_out_of_10 ?? '—'}/10)</div>
            <div>Mid-Sem (10): <strong>{excelBaseline.mid_sem_out_of_10 ?? '—'}</strong></div>
            <div>Written (100): <strong>{excelBaseline.written_assessment_100 ?? '—'}</strong></div>
            <div>Presentation: <strong>{excelBaseline.presentation_total ?? '—'}/14</strong></div>
            <div>CV: <strong>{excelBaseline.cv_status ?? '—'}</strong></div>
            <div>Notebook: <strong>{excelBaseline.soft_skill_notebook ?? '—'}</strong></div>
            <div>Self Awareness: <strong>{excelBaseline.self_awareness ?? '—'}</strong></div>
            <div>Confidence: <strong>{excelBaseline.confidence_level ?? '—'}</strong></div>
            <div>Interpersonal: <strong>{excelBaseline.interpersonal_level ?? '—'}</strong></div>
            <div className="sm:col-span-3 lg:col-span-5 text-ink-3">
              Excel Trainer Feedback: {excelBaseline.trainer_feedback || '—'}
            </div>
          </CardBody>
        </Card>
      )}

      {/* 8 EEDI Pillars & 102 Registered Parameters */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>8 EEDI Pillars & Registered Parameters ({coverage.totalParameters})</CardTitle>
            <CardSubtitle>
              AUTOMATIC scores are read-only; trainers edit permitted MANUAL parameters only.
            </CardSubtitle>
          </div>
        </CardHeader>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {(pillars ?? []).map((pil: any) => (
              <Button
                key={pil.pillar}
                size="sm"
                variant={activePillar === pil.pillar ? 'primary' : 'secondary'}
                onClick={() => setActivePillar(pil.pillar)}
              >
                {pil.label}
                <span className="ml-1.5 tnum text-xs opacity-80">
                  {pil.score !== null && pil.score !== undefined ? `${num(pil.score, 0)}%` : 'No data'}
                </span>
              </Button>
            ))}
          </div>

          {(pillars ?? [])
            .filter((pil: any) => pil.pillar === activePillar)
            .map((pil: any) => (
              <div key={pil.pillar} className="divide-y divide-line-soft border-t border-line-soft pt-2">
                {(pil.parameters ?? []).map((p: any) => (
                  <div key={p.code} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-primary">{p.code}</span>
                        <span className="text-sm font-semibold">{p.label}</span>
                        <Badge tone={sourceBadgeTone(p.scoreSource)}>{p.scoreSource}</Badge>
                        <span className="text-xs text-ink-3">Weight {p.weight} · Max {p.maxScore}</span>
                      </div>
                      {p.description && <p className="text-xs text-ink-3">{p.description}</p>}
                      <div className="flex flex-wrap gap-3 text-[11px] text-ink-3">
                        {p.sourceModule && <span>Source: {p.sourceModule} ({p.sourceRecordId})</span>}
                        {p.evaluatorName && <span>Evaluator: {p.evaluatorName}</span>}
                        {p.updatedAt && <span>Updated: {formatDate(p.updatedAt, true)}</span>}
                        {p.automaticEvidence && p.scoreSource !== 'AUTOMATIC' && (
                          <span>Auto Evidence: {p.automaticEvidence.score}/{p.maxScore} ({p.automaticEvidence.sourceModule})</span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {p.isEditable ? (
                        <Input
                          type="number"
                          step="0.1"
                          min={0}
                          max={p.maxScore}
                          placeholder="—"
                          value={manualEdits[p.code] ?? ''}
                          onChange={(e) =>
                            setManualEdits((prev) => ({ ...prev, [p.code]: e.target.value }))
                          }
                          className="tnum w-24 text-center"
                        />
                      ) : (
                        <span className="tnum w-24 text-center text-sm font-semibold text-ink-2">
                          {p.score !== null && p.score !== undefined ? `${p.score} / ${p.maxScore}` : 'No evidence'}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ))}

          {!isLocked && (
            <div className="grid gap-4 border-t border-line-soft pt-4 sm:grid-cols-2">
              <Field label="Manual Score Change Reason" htmlFor="eval-reason">
                <Input
                  id="eval-reason"
                  placeholder="e.g., Observed in Week 10 presentation"
                  value={changeReason}
                  onChange={(e) => setChangeReason(e.target.value)}
                />
              </Field>
              <Field label="Trainer Remarks" htmlFor="eval-notes">
                <Textarea
                  id="eval-notes"
                  rows={2}
                  value={trainerNotes}
                  onChange={(e) => setTrainerNotes(e.target.value)}
                />
              </Field>
            </div>
          )}
        </CardBody>
      </Card>

      {/* Evaluation Version History & Audit Trail */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Immutable Evaluation Versions</CardTitle>
              <CardSubtitle>Historical snapshots cannot be overwritten</CardSubtitle>
            </div>
            <History className="size-4 text-ink-3" />
          </CardHeader>
          <CardBody>
            {versions.length === 0 ? (
              <p className="text-sm text-ink-3">No evaluation versions created yet.</p>
            ) : (
              <ul className="divide-y divide-line-soft">
                {versions.map((v: any) => (
                  <li key={v.id} className="py-3 space-y-1 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold">Version {v.versionNumber}</span>
                        <Badge tone={stateBadgeTone(v.evaluationState)}>{v.evaluationState}</Badge>
                        {v.deltaFromPrevious !== null && (
                          <span className={v.deltaFromPrevious >= 0 ? 'text-emerald-600 font-semibold' : 'text-rose-500 font-semibold'}>
                            {v.deltaFromPrevious >= 0 ? `+${v.deltaFromPrevious}` : v.deltaFromPrevious}
                          </span>
                        )}
                      </div>
                      <span className="tnum font-bold">
                        {v.eediScore !== null ? `${num(v.eediScore, 1)}/100 (${v.category})` : 'Draft'}
                      </span>
                    </div>
                    <p className="text-ink-3">
                      {v.trainerName || 'Trainer'} · {v.submittedAt ? formatDate(v.submittedAt, true) : formatDate(v.createdAt, true)}
                    </p>
                    {v.trainerNotes && <p className="text-ink-2">{v.trainerNotes}</p>}
                    {v.revisionReason && <p className="text-amber-600">Revision: {v.revisionReason}</p>}
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Manual Score Audit Trail</CardTitle>
              <CardSubtitle>Every manual change with evaluator, old/new value & reason</CardSubtitle>
            </div>
          </CardHeader>
          <CardBody>
            {auditLogs.length === 0 ? (
              <p className="text-sm text-ink-3">No manual score changes logged yet.</p>
            ) : (
              <ul className="divide-y divide-line-soft">
                {auditLogs.map((a: any) => (
                  <li key={a.id} className="py-2.5 text-xs space-y-0.5">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold">{a.parameterCode}</span>
                      <span className="tnum">
                        {a.oldScore ?? '—'} → <strong>{a.newScore}</strong>
                      </span>
                    </div>
                    <p className="text-ink-3">
                      {a.performedByName || 'Trainer'} · {a.reason || '—'} · {formatDate(a.createdAt, true)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>

      <Dialog open={revisionOpen} onOpenChange={setRevisionOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Request Evaluation Revision</DialogTitle>
          </DialogHeader>
          <DialogBody>
            <p className="mb-3 text-sm text-ink-2">
              The locked evaluation remains immutable. This creates a new editable draft version.
            </p>
            <Field label="Revision reason" htmlFor="rev-reason" required>
              <Textarea
                id="rev-reason"
                rows={3}
                value={revisionReason}
                onChange={(e) => setRevisionReason(e.target.value)}
                placeholder="Explain why a revised version is needed…"
              />
            </Field>
          </DialogBody>
          <DialogFooter>
            <Button variant="secondary" onClick={() => setRevisionOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={busyAction === 'revision'}
              disabled={revisionReason.trim().length < 5}
              onClick={handleRequestRevision}
            >
              Create Revised Draft
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export default function TrainerEvaluationsPage() {
  const [batchId, setBatchId] = React.useState('all');
  const [evalStatus, setEvalStatus] = React.useState('ALL');
  const [search, setSearch] = React.useState('');
  const [debouncedSearch, setDebouncedSearch] = React.useState('');
  const [page, setPage] = React.useState(1);
  const [selectedStudentId, setSelectedStudentId] = React.useState<string | null>(null);
  const [overriding, setOverriding] = React.useState<any>(null);

  React.useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(t);
  }, [search]);

  const overview = useApi<any>(
    '/trainer/evaluations/workspace/overview',
    {
      batchId: batchId !== 'all' ? batchId : undefined,
      evaluationStatus: evalStatus !== 'ALL' ? evalStatus : undefined,
      search: debouncedSearch || undefined,
      page,
      pageSize: 20,
    },
    { select: (raw) => raw.data ?? raw }
  );

  const aiScores = useApi<any>(
    '/trainer/ai-scores',
    { pageSize: 20, reviewState: 'all' },
    {
      select: (raw) => ({
        items: raw.items ?? raw.data ?? [],
        pagination: raw.pagination ?? { page: 1, pageSize: 20, total: 0, pages: 1 },
      }),
    }
  );

  if (selectedStudentId) {
    return (
      <>
        <PageHeader
          eyebrow="EEDI Evaluation Workspace"
          title="Individual Student Evaluation"
          description="8 Pillars · 102 Registered Parameters · Immutable Versioning"
        />
        <StudentEvaluationWorkspace
          studentId={selectedStudentId}
          onBack={() => setSelectedStudentId(null)}
          onMutated={() => overview.refetch()}
        />
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="Evaluations"
        title="Trainer EEDI Evaluation Workspace"
        description="Batch-scoped student evaluations across 8 employability pillars and 102 registered parameters."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                const qs = new URLSearchParams();
                if (batchId !== 'all') qs.set('batchId', batchId);
                if (evalStatus !== 'ALL') qs.set('evaluationStatus', evalStatus);
                if (debouncedSearch) qs.set('search', debouncedSearch);
                const suffix = qs.toString() ? `?${qs.toString()}` : '';
                api
                  .download(
                    `/trainer/evaluations/workspace/export/batch-excel${suffix}`,
                    'trainer_eedi_batch_report.xlsx'
                  )
                  .catch((e) => toast.error(e?.message ?? 'Batch Excel export failed'));
              }}
            >
              <FileSpreadsheet className="mr-1.5 size-4" />
              Export Batch Excel
            </Button>
            <Button asChild variant="primary" size="sm">
              <Link href="/trainer/evaluations/new">
                <Plus className="size-4" />
                New evaluation
              </Link>
            </Button>
          </div>
        }
      />

      <Tabs defaultValue="workspace" className="mt-2">
        <TabsList>
          <TabsTrigger value="workspace">Batch Evaluations</TabsTrigger>
          <TabsTrigger value="ai">AI practice scores</TabsTrigger>
        </TabsList>

        <TabsContent value="workspace" className="space-y-6">
          <AsyncSection query={overview} skeleton="table">
            {(data) => {
              const batches = data.batches ?? [];
              const students = data.students ?? [];
              const pagination = data.pagination ?? { page: 1, totalPages: 1, total: 0 };

              return (
                <>
                  {/* Batch Summary Cards */}
                  {batches.length > 0 && (
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                      {batches.map((b: any) => (
                        <Card
                          key={b.id}
                          className={batchId === b.id ? 'ring-2 ring-primary' : ''}
                        >
                          <CardHeader>
                            <div>
                              <CardTitle>{b.name}</CardTitle>
                              <CardSubtitle>{b.code} · Sem {b.semester}</CardSubtitle>
                            </div>
                            <Badge tone="info">{b.totalStudents} students</Badge>
                          </CardHeader>
                          <CardBody className="space-y-2 text-xs text-ink-2">
                            <div className="flex justify-between">
                              <span>Evaluated: <strong>{b.evaluatedCount}</strong></span>
                              <span>Draft: <strong>{b.draftCount}</strong></span>
                              <span>Pending: <strong>{b.pendingCount}</strong></span>
                            </div>
                            <div className="flex justify-between border-t border-line-soft pt-2">
                              <span>Avg EEDI: <strong className="tnum">{b.averageEedi ?? '—'}</strong></span>
                              <span>Coverage: <strong className="tnum">{b.averageCoveragePct}%</strong></span>
                            </div>
                            <Button
                              size="sm"
                              variant={batchId === b.id ? 'primary' : 'secondary'}
                              className="w-full"
                              onClick={() => {
                                setBatchId(batchId === b.id ? 'all' : b.id);
                                setPage(1);
                              }}
                            >
                              {batchId === b.id ? 'Showing this batch' : 'Filter to batch'}
                            </Button>
                          </CardBody>
                        </Card>
                      ))}
                    </div>
                  )}

                  {/* Search & Filter Bar */}
                  <Card>
                    <CardBody className="flex flex-wrap items-center gap-3">
                      <div className="relative min-w-[220px] flex-1">
                        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
                        <Input
                          value={search}
                          onChange={(e) => {
                            setSearch(e.target.value);
                            setPage(1);
                          }}
                          placeholder="Search by student name, email, or roll number…"
                          className="pl-9"
                        />
                      </div>
                      <Select
                        value={batchId}
                        onValueChange={(v) => {
                          setBatchId(v);
                          setPage(1);
                        }}
                      >
                        <SelectTrigger className="w-[200px]">
                          <SelectValue placeholder="All assigned batches" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All assigned batches</SelectItem>
                          {batches.map((b: any) => (
                            <SelectItem key={b.id} value={b.id}>
                              {b.name}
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
                        <SelectTrigger className="w-[180px]">
                          <SelectValue placeholder="All statuses" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="ALL">All statuses</SelectItem>
                          <SelectItem value="LOCKED">Locked / Submitted</SelectItem>
                          <SelectItem value="DRAFT">Draft</SelectItem>
                          <SelectItem value="REVISION_REQUESTED">Revision Requested</SelectItem>
                          <SelectItem value="PENDING">Pending</SelectItem>
                        </SelectContent>
                      </Select>
                    </CardBody>
                  </Card>

                  {/* Student Evaluation Table */}
                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Assigned Students ({pagination.total})</CardTitle>
                        <CardSubtitle>
                          Select a student to open their individual 8-pillar EEDI evaluation workspace
                        </CardSubtitle>
                      </div>
                    </CardHeader>
                    <CardBody className="p-0">
                      {students.length === 0 ? (
                        <div className="py-12 text-center">
                          <ClipboardCheck className="mx-auto size-8 text-ink-3" />
                          <p className="mt-3 text-base font-semibold">No assigned students found</p>
                          <p className="mt-1 text-sm text-ink-3">
                            Adjust your search/filters or verify batch assignments.
                          </p>
                        </div>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-sm">
                            <thead className="border-b border-line-soft text-xs uppercase text-ink-3">
                              <tr>
                                <th className="px-4 py-3">Student</th>
                                <th className="px-4 py-3">Batch</th>
                                <th className="px-4 py-3">State</th>
                                <th className="px-4 py-3 text-right">EEDI Score</th>
                                <th className="px-4 py-3 text-right">Coverage</th>
                                <th className="px-4 py-3 text-right">Action</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-line-soft">
                              {students.map((s: any) => (
                                <tr key={s.id}>
                                  <td className="px-4 py-3">
                                    <p className="font-semibold">{s.name}</p>
                                    <p className="text-xs text-ink-3">
                                      {s.rollNumber || 'No roll'} · {s.email}
                                    </p>
                                  </td>
                                  <td className="px-4 py-3 text-xs text-ink-2">
                                    {s.batchName || s.batchCode || '—'}
                                  </td>
                                  <td className="px-4 py-3">
                                    <Badge tone={stateBadgeTone(s.evaluationState)}>
                                      {s.versionNumber ? `v${s.versionNumber} · ` : ''}
                                      {s.evaluationState}
                                    </Badge>
                                  </td>
                                  <td className="px-4 py-3 text-right tnum font-semibold">
                                    {s.eediScore !== null && s.eediScore !== undefined
                                      ? `${num(s.eediScore, 1)} (${s.category})`
                                      : '—'}
                                  </td>
                                  <td className="px-4 py-3 text-right text-xs tnum text-ink-2">
                                    {s.coveragePct}% ({s.evaluatedCount}/102)
                                  </td>
                                  <td className="px-4 py-3 text-right">
                                    <Button
                                      size="sm"
                                      variant="primary"
                                      onClick={() => setSelectedStudentId(s.id)}
                                    >
                                      {s.evaluationState === 'PENDING' ? 'Evaluate Now' : 'Open Workspace'}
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
                          <span>
                            Page {pagination.page} of {pagination.totalPages}
                          </span>
                          <div className="flex gap-2">
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={page <= 1}
                              onClick={() => setPage((p) => Math.max(1, p - 1))}
                            >
                              Previous
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={page >= pagination.totalPages}
                              onClick={() => setPage((p) => p + 1)}
                            >
                              Next
                            </Button>
                          </div>
                        </div>
                      )}
                    </CardBody>
                  </Card>
                </>
              );
            }}
          </AsyncSection>
        </TabsContent>

        <TabsContent value="ai">
          <AsyncSection query={aiScores} skeleton="table">
            {(data) => (
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>AI practice scores</CardTitle>
                    <CardSubtitle>
                      Scored from the participant&apos;s own transcript — every dimension quotes its
                      evidence
                    </CardSubtitle>
                  </div>
                  <Sparkles className="size-4 text-primary" aria-hidden />
                </CardHeader>
                <CardBody>
                  {data.items.length === 0 ? (
                    <p className="py-6 text-center text-base text-ink-2">
                      No scored practice sessions for your batches yet.
                    </p>
                  ) : (
                    <ul className="divide-y divide-line-soft">
                      {data.items.map((row: any) => (
                        <li key={row.id} className="flex flex-wrap items-center gap-3 py-3.5">
                          <div className="min-w-[180px] flex-1">
                            <p className="text-base font-semibold">{row.studentName}</p>
                            <p className="mt-0.5 text-xs text-ink-3">
                              {row.practiceModeTitle} · {formatDate(row.createdAt, true)}
                            </p>
                          </div>
                          {row.grounded ? (
                            <Badge tone="success">Evidence-backed</Badge>
                          ) : (
                            <Badge tone="amber">Unverified</Badge>
                          )}
                          {row.trainerOverride?.dimensions && <Badge tone="purple">Overridden</Badge>}
                          <span className="tnum text-base font-bold">
                            {num(row.overall, 1)}
                            <span className="text-xs font-normal text-ink-3">/100</span>
                          </span>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setOverriding(row)}
                          >
                            Override
                          </Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardBody>
              </Card>
            )}
          </AsyncSection>
        </TabsContent>
      </Tabs>

      {overriding && (
        <OverrideDialog
          score={overriding}
          open={Boolean(overriding)}
          onOpenChange={(open) => !open && setOverriding(null)}
          onDone={() => {
            setOverriding(null);
            aiScores.refetch();
          }}
        />
      )}
    </>
  );
}
