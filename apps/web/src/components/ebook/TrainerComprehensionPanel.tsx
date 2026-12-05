'use client';

import { BookOpen, CheckCircle2, Headphones, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';

interface QuestionDraft {
  id: string;
  prompt: string;
  options: [string, string, string, string];
  correctIndex: number;
  maxMarks: number;
}

export function TrainerComprehensionPanel({ ebooks }: { ebooks: Array<{ id: string; title: string }> }) {
  const workspaceQuery = useApi<any>('/trainer/evaluations/workspace/overview?page=1&pageSize=1');
  const overviewQuery = useApi<any[]>('/ebooks/comprehension/trainer-overview');
  const assessmentsQuery = useApi<any[]>('/ebooks/comprehension/assessments');

  const [title, setTitle] = React.useState('');
  const [assessmentType, setAssessmentType] = React.useState<'READING' | 'LISTENING'>('READING');
  const [batchId, setBatchId] = React.useState('');
  const [ebookId, setEbookId] = React.useState('');
  const [audioUrl, setAudioUrl] = React.useState('');
  const [readingPassage, setReadingPassage] = React.useState('');
  const [passPercentage, setPassPercentage] = React.useState(60);
  const [isPublished, setIsPublished] = React.useState(true);
  const [submitting, setSubmitting] = React.useState(false);

  const [questions, setQuestions] = React.useState<QuestionDraft[]>([
    { id: 'q1', prompt: '', options: ['', '', '', ''], correctIndex: 0, maxMarks: 2 },
  ]);

  const batches: Array<{ id: string; name: string; code: string }> = workspaceQuery.data?.batches ?? [];

  const addQuestion = () => {
    setQuestions((prev) => [
      ...prev,
      { id: `q${prev.length + 1}`, prompt: '', options: ['', '', '', ''], correctIndex: 0, maxMarks: 2 },
    ]);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      toast.error('Assessment title is required.');
      return;
    }
    const cleanQuestions = questions.map((q, idx) => ({
      id: `q${idx + 1}`,
      prompt: q.prompt.trim(),
      options: q.options.map((o) => o.trim()).filter(Boolean),
      correctIndex: q.correctIndex,
      maxMarks: q.maxMarks,
    }));
    if (cleanQuestions.some((q) => !q.prompt || q.options.length < 2)) {
      toast.error('Each question needs a prompt and at least 2 answer options.');
      return;
    }
    try {
      setSubmitting(true);
      await api.post('/ebooks/comprehension/assessments', {
        title: title.trim(),
        assessmentType,
        batchId: batchId || null,
        ebookId: ebookId || null,
        audioUrl: assessmentType === 'LISTENING' ? audioUrl.trim() || null : null,
        readingPassage: assessmentType === 'READING' ? readingPassage.trim() || null : null,
        targetParameterCode: assessmentType === 'LISTENING' ? 'COM06' : 'PRB01',
        passPercentage,
        isPublished,
        questions: cleanQuestions,
      });
      toast.success(`${assessmentType} comprehension assessment created.`);
      setTitle('');
      setReadingPassage('');
      setAudioUrl('');
      setQuestions([{ id: 'q1', prompt: '', options: ['', '', '', ''], correctIndex: 0, maxMarks: 2 }]);
      assessmentsQuery.refetch();
      overviewQuery.refetch();
    } catch (err: any) {
      toast.error(err?.message || 'Failed to create comprehension assessment.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mt-8 space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Reading & Listening Comprehension Assessments (EEDI: PRB01 / COM06)</CardTitle>
          <CardSubtitle>
            Assign reading or audiobook/listening comprehension tasks to your batches. Scores sync automatically and idempotently to EEDI.
          </CardSubtitle>
        </CardHeader>
        <CardBody>
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Assessment Type</label>
                <select
                  value={assessmentType}
                  onChange={(e) => setAssessmentType(e.target.value as 'READING' | 'LISTENING')}
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                >
                  <option value="READING">Reading Comprehension (PRB01)</option>
                  <option value="LISTENING">Listening / Audiobook (COM06)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Title</label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Client Brief Comprehension"
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Assigned Batch</label>
                <select
                  value={batchId}
                  onChange={(e) => setBatchId(e.target.value)}
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                >
                  <option value="">All Assigned / Open</option>
                  {batches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Linked eBook (Optional)</label>
                <select
                  value={ebookId}
                  onChange={(e) => setEbookId(e.target.value)}
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                >
                  <option value="">None</option>
                  {ebooks.map((eb) => (
                    <option key={eb.id} value={eb.id}>
                      {eb.title}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {assessmentType === 'READING' ? (
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Reading Passage / Prompt</label>
                <textarea
                  rows={3}
                  value={readingPassage}
                  onChange={(e) => setReadingPassage(e.target.value)}
                  placeholder="Paste the reading excerpt or study brief..."
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                />
              </div>
            ) : (
              <div>
                <label className="mb-1 block text-xs font-medium text-ink-2">Audiobook / Audio URL</label>
                <input
                  value={audioUrl}
                  onChange={(e) => setAudioUrl(e.target.value)}
                  placeholder="https://..."
                  className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm text-ink-1"
                />
              </div>
            )}

            <div className="flex flex-wrap items-center gap-6">
              <div className="flex items-center gap-2">
                <label className="text-xs font-medium text-ink-2">Pass %</label>
                <input
                  type="number"
                  min={10}
                  max={100}
                  value={passPercentage}
                  onChange={(e) => setPassPercentage(Number(e.target.value || 60))}
                  className="w-20 rounded-lg border border-line-soft bg-surface-1 px-2 py-1 text-sm text-ink-1"
                />
              </div>
              <label className="flex items-center gap-2 text-xs text-ink-2">
                <input
                  type="checkbox"
                  checked={isPublished}
                  onChange={(e) => setIsPublished(e.target.checked)}
                />
                Published & Available to Students
              </label>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-ink-3">Comprehension Questions</span>
                <Button type="button" size="sm" variant="secondary" onClick={addQuestion}>
                  <Plus className="size-3.5" /> Add Question
                </Button>
              </div>
              {questions.map((q, qIdx) => (
                <div key={q.id} className="rounded-xl border border-line-soft p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <input
                      value={q.prompt}
                      onChange={(e) => {
                        const val = e.target.value;
                        setQuestions((prev) => prev.map((item, i) => (i === qIdx ? { ...item, prompt: val } : item)));
                      }}
                      placeholder={`Question ${qIdx + 1} prompt`}
                      className="flex-1 rounded-lg border border-line-soft bg-surface-1 px-3 py-1.5 text-sm text-ink-1"
                    />
                    {questions.length > 1 && (
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => setQuestions((prev) => prev.filter((_, i) => i !== qIdx))}
                      >
                        <Trash2 className="size-3.5 text-rose-500" />
                      </Button>
                    )}
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {q.options.map((opt, oIdx) => (
                      <div key={oIdx} className="flex items-center gap-2">
                        <input
                          type="radio"
                          name={`correct-${q.id}`}
                          checked={q.correctIndex === oIdx}
                          onChange={() =>
                            setQuestions((prev) => prev.map((item, i) => (i === qIdx ? { ...item, correctIndex: oIdx } : item)))
                          }
                          title="Mark as correct option"
                        />
                        <input
                          value={opt}
                          onChange={(e) => {
                            const val = e.target.value;
                            setQuestions((prev) =>
                              prev.map((item, i) => {
                                if (i !== qIdx) return item;
                                const nextOpts = [...item.options] as [string, string, string, string];
                                nextOpts[oIdx] = val;
                                return { ...item, options: nextOpts };
                              }),
                            );
                          }}
                          placeholder={`Option ${oIdx + 1}`}
                          className="flex-1 rounded-lg border border-line-soft bg-surface-1 px-2.5 py-1 text-xs text-ink-1"
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>

            <Button type="submit" variant="primary" size="sm" disabled={submitting}>
              {submitting ? 'Creating...' : 'Create Comprehension Assessment'}
            </Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Student Comprehension Attempts & EEDI Sync Status</CardTitle>
          <CardSubtitle>Tracks assigned-batch student completion, scores, and automatic EEDI ledger synchronization.</CardSubtitle>
        </CardHeader>
        <CardBody>
          <AsyncSection query={overviewQuery} skeleton="table">
            {(rows) =>
              rows.length === 0 ? (
                <p className="text-sm text-ink-3">No student comprehension attempts recorded for your assigned batches yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-line-soft text-ink-3">
                        <th className="py-2 pr-3">Student</th>
                        <th className="py-2 pr-3">Assessment</th>
                        <th className="py-2 pr-3">Type / EEDI</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Score</th>
                        <th className="py-2 pr-3">EEDI Sync</th>
                        <th className="py-2">Submitted</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((r) => (
                        <tr key={r.attemptId} className="border-b border-line-soft/60">
                          <td className="py-2 pr-3 font-medium text-ink-1">
                            {r.studentName} {r.rollNumber ? `(${r.rollNumber})` : ''}
                          </td>
                          <td className="py-2 pr-3 text-ink-2">{r.title}</td>
                          <td className="py-2 pr-3">
                            <Badge tone={r.assessmentType === 'LISTENING' ? 'info' : 'amber'}>
                              {r.assessmentType === 'LISTENING' ? (
                                <span className="inline-flex items-center gap-1"><Headphones className="size-3" /> {r.targetParameterCode}</span>
                              ) : (
                                <span className="inline-flex items-center gap-1"><BookOpen className="size-3" /> {r.targetParameterCode}</span>
                              )}
                            </Badge>
                          </td>
                          <td className="py-2 pr-3">
                            <Badge tone={r.submittedAt ? 'success' : r.consumedContent ? 'info' : 'neutral'}>
                              {r.submittedAt ? 'Submitted' : r.consumedContent ? 'Consumed' : 'Pending'}
                            </Badge>
                          </td>
                          <td className="tnum py-2 pr-3 font-semibold">
                            {r.percentage !== null && r.percentage !== undefined ? `${r.percentage}%` : 'Not Evaluated'}
                          </td>
                          <td className="py-2 pr-3">
                            {r.eediSynced ? (
                              <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                                <ShieldCheck className="size-3.5" /> Synced
                              </span>
                            ) : (
                              <span className="text-ink-3">Pending</span>
                            )}
                          </td>
                          <td className="py-2 text-ink-3">{r.submittedAt ? formatDate(r.submittedAt) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            }
          </AsyncSection>
        </CardBody>
      </Card>
    </div>
  );
}
