'use client';

import { BookOpen, CheckCircle2, Clock, Headphones, Send, ShieldCheck } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';

interface ComprehensionQuestion {
  id: string;
  prompt: string;
  options: string[];
  parameterCode?: string;
  maxMarks?: number;
}

interface ComprehensionAssessment {
  id: string;
  ebookId?: string | null;
  batchId?: string | null;
  title: string;
  assessmentType: 'READING' | 'LISTENING';
  audioUrl?: string | null;
  readingPassage?: string | null;
  targetParameterCode: string;
  passPercentage: number;
  questions: ComprehensionQuestion[];
  studentProgress?: {
    consumedContent: boolean;
    percentage: number | null;
    passed: boolean | null;
    eediSynced: boolean;
    submittedAt: string | null;
  } | null;
}

export function StudentComprehensionPanel() {
  const [filterType, setFilterType] = React.useState<'ALL' | 'READING' | 'LISTENING'>('ALL');
  const [statusFilter, setStatusFilter] = React.useState<'ALL' | 'PENDING' | 'COMPLETED'>('ALL');
  const [answersMap, setAnswersMap] = React.useState<Record<string, Record<string, number>>>({});
  const [busyId, setBusyId] = React.useState<string | null>(null);

  const query = useApi<ComprehensionAssessment[]>(
    '/ebooks/comprehension/assessments',
    filterType !== 'ALL' ? { assessmentType: filterType } : undefined,
  );

  const handleConsume = async (id: string) => {
    try {
      setBusyId(id);
      await api.post(`/ebooks/comprehension/assessments/${id}/consume`);
      toast.success('Content consumption recorded. You can now answer the comprehension questions.');
      query.refetch();
    } catch (err: any) {
      toast.error(err?.message || 'Failed to record content consumption.');
    } finally {
      setBusyId(null);
    }
  };

  const handleSubmit = async (item: ComprehensionAssessment) => {
    const selected = answersMap[item.id] || {};
    if (Object.keys(selected).length < item.questions.length) {
      toast.error('Please answer all comprehension questions before submitting.');
      return;
    }
    try {
      setBusyId(item.id);
      const res = await api.post<any>(`/ebooks/comprehension/assessments/${item.id}/submit`, {
        answers: selected,
      });
      toast.success(`Submitted! Score: ${res?.percentage ?? 0}% (${res?.passed ? 'Passed' : 'Needs Review'}). Synced to EEDI.`);
      query.refetch();
    } catch (err: any) {
      toast.error(err?.message || 'Failed to submit comprehension assessment.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {(['ALL', 'READING', 'LISTENING'] as const).map((t) => (
            <Button
              key={t}
              size="sm"
              variant={filterType === t ? 'primary' : 'secondary'}
              onClick={() => setFilterType(t)}
            >
              {t === 'ALL' ? 'All Assessments' : t === 'READING' ? 'Reading (PRB01)' : 'Listening (COM06)'}
            </Button>
          ))}
        </div>
        <div className="flex gap-2">
          {(['ALL', 'PENDING', 'COMPLETED'] as const).map((st) => (
            <Button
              key={st}
              size="sm"
              variant={statusFilter === st ? 'secondary' : 'ghost'}
              onClick={() => setStatusFilter(st)}
            >
              {st === 'ALL' ? 'All Statuses' : st === 'PENDING' ? 'Pending' : 'Completed'}
            </Button>
          ))}
        </div>
      </div>

      <AsyncSection query={query} skeleton="cards">
        {(items) => {
          const filtered = items.filter((item) => {
            const done = Boolean(item.studentProgress?.submittedAt);
            if (statusFilter === 'COMPLETED') return done;
            if (statusFilter === 'PENDING') return !done;
            return true;
          });

          if (filtered.length === 0) {
            return (
              <Card>
                <CardBody className="p-8 text-center text-sm text-ink-3">
                  No assigned reading or listening comprehension assessments match this filter.
                </CardBody>
              </Card>
            );
          }

          return (
            <div className="space-y-4">
              {filtered.map((item) => {
                const prog = item.studentProgress;
                const consumed = Boolean(prog?.consumedContent);
                const submitted = Boolean(prog?.submittedAt);
                const selected = answersMap[item.id] || {};

                return (
                  <Card key={item.id}>
                    <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={item.assessmentType === 'LISTENING' ? 'info' : 'amber'}>
                            {item.assessmentType === 'LISTENING' ? (
                              <span className="inline-flex items-center gap-1"><Headphones className="size-3" /> Listening</span>
                            ) : (
                              <span className="inline-flex items-center gap-1"><BookOpen className="size-3" /> Reading</span>
                            )}
                          </Badge>
                          <Badge tone="neutral">EEDI: {item.targetParameterCode}</Badge>
                          <Badge tone={submitted ? (prog?.passed ? 'success' : 'amber') : consumed ? 'info' : 'neutral'}>
                            {submitted ? 'Completed' : consumed ? 'Consumed · Ready to Answer' : 'Pending Consumption'}
                          </Badge>
                          {prog?.eediSynced && (
                            <Badge tone="success">
                              <ShieldCheck className="mr-1 inline size-3" />
                              Synced to EEDI
                            </Badge>
                          )}
                        </div>
                        <CardTitle>{item.title}</CardTitle>
                        <CardSubtitle>
                          Pass Threshold: {item.passPercentage}% · {item.questions.length} question(s) · Consuming content alone does not award EEDI marks.
                        </CardSubtitle>
                      </div>
                      {submitted && prog && (
                        <div className="text-right">
                          <p className="tnum text-xl font-bold text-ink-1">{prog.percentage ?? 0}%</p>
                          <p className="text-2xs text-ink-3">Submitted {formatDate(prog.submittedAt)}</p>
                        </div>
                      )}
                    </CardHeader>

                    <CardBody className="space-y-4">
                      {item.readingPassage && (
                        <div className="rounded-xl border border-line-soft bg-surface-2 p-4 text-sm text-ink-1 whitespace-pre-wrap">
                          {item.readingPassage}
                        </div>
                      )}

                      {item.audioUrl && (
                        <div className="rounded-xl border border-line-soft bg-surface-2 p-4 space-y-2">
                          <p className="text-xs font-semibold text-ink-2">Assigned Audio / Audiobook Track</p>
                          <audio controls className="w-full" src={item.audioUrl}>
                            Your browser does not support audio playback.
                          </audio>
                        </div>
                      )}

                      {!consumed && !submitted && (
                        <div className="flex items-center justify-between rounded-xl border border-amber-500/30 bg-amber-500/5 p-3">
                          <span className="flex items-center gap-2 text-xs text-ink-2">
                            <Clock className="size-4 text-amber-500" />
                            Step 1: Read or listen to the assigned material, then confirm consumption to unlock questions.
                          </span>
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={busyId === item.id}
                            onClick={() => handleConsume(item.id)}
                          >
                            <CheckCircle2 className="size-3.5" />
                            Mark Content Consumed
                          </Button>
                        </div>
                      )}

                      <div className="space-y-3">
                        {item.questions.map((q, qIdx) => (
                          <div key={q.id} className="rounded-xl border border-line-soft p-3.5 space-y-2">
                            <p className="text-sm font-medium text-ink-1">
                              {qIdx + 1}. {q.prompt}
                            </p>
                            <div className="grid gap-2 sm:grid-cols-2">
                              {q.options.map((opt, optIdx) => {
                                const isChosen = selected[q.id] === optIdx;
                                return (
                                  <label
                                    key={optIdx}
                                    className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-xs transition ${
                                      isChosen ? 'border-primary bg-primary/10 text-ink-1 font-medium' : 'border-line-soft text-ink-2'
                                    } ${!consumed || submitted ? 'pointer-events-none opacity-70' : ''}`}
                                  >
                                    <input
                                      type="radio"
                                      name={`${item.id}-${q.id}`}
                                      disabled={!consumed || submitted}
                                      checked={isChosen}
                                      onChange={() =>
                                        setAnswersMap((prev) => ({
                                          ...prev,
                                          [item.id]: { ...(prev[item.id] || {}), [q.id]: optIdx },
                                        }))
                                      }
                                    />
                                    <span>{opt}</span>
                                  </label>
                                );
                              })}
                            </div>
                          </div>
                        ))}
                      </div>

                      {consumed && !submitted && (
                        <div className="flex justify-end">
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={busyId === item.id}
                            onClick={() => handleSubmit(item)}
                          >
                            <Send className="size-3.5" />
                            Submit Comprehension Answers
                          </Button>
                        </div>
                      )}
                    </CardBody>
                  </Card>
                );
              })}
            </div>
          );
        }}
      </AsyncSection>
    </div>
  );
}
