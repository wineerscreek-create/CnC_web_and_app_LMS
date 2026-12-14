'use client';

import { BarChart3, CalendarClock, ClipboardList, Eye, Users } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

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
import { useApi } from '@/hooks/useApi';
import { ApiError, api } from '@/lib/api';
import { formatDate, num } from '@/lib/format';

export interface ConductedQuizItem {
  id: string;
  title: string;
  quizCode?: string | null;
  kind?: string;
  durationMinutes?: number | null;
  maxScore?: number | null;
  questions?: number;
  opensAt?: string | null;
  closesAt?: string | null;
  status?: string;
  lifecycleStatus?: string;
  publicationStatus?: string;
  creatorName?: string;
  institutionName?: string;
  totalAttempts: number;
  submittedAttempts: number;
  reportCount: number;
  approvedReportCount?: number;
  assignedBatches?: { batchId: string; batchName: string; batchCode?: string }[];
}

interface ConductedQuizzesPanelProps {
  listEndpoint: string;
  resultsEndpointBase: string;
  title?: string;
  subtitle?: string;
  showInstitution?: boolean;
  preloadedQuizzes?: ConductedQuizItem[] | null;
}

const LIFECYCLE_TONE: Record<string, 'success' | 'info' | 'purple' | 'danger' | 'neutral'> = {
  LIVE: 'success',
  SCHEDULED: 'info',
  COMPLETED: 'purple',
  EXPIRED: 'danger',
  CANCELLED: 'danger',
};

export function ConductedQuizzesPanel({
  listEndpoint,
  resultsEndpointBase,
  title = 'Conducted Quizzes & Assessment Results',
  subtitle = 'Historical and active quizzes within your authorized scope, including attempts and generated reports.',
  showInstitution = false,
  preloadedQuizzes,
}: ConductedQuizzesPanelProps) {
  const shouldFetch = preloadedQuizzes === undefined;
  const query = useApi<ConductedQuizItem[]>(shouldFetch ? listEndpoint : null);

  const quizzes: ConductedQuizItem[] = React.useMemo(() => {
    if (!shouldFetch) return preloadedQuizzes ?? [];
    const raw: any = query.data;
    if (Array.isArray(raw)) return raw;
    if (Array.isArray(raw?.items)) return raw.items;
    return [];
  }, [shouldFetch, preloadedQuizzes, query.data]);

  const [selectedQuiz, setSelectedQuiz] = React.useState<ConductedQuizItem | null>(null);
  const [resultsOpen, setResultsOpen] = React.useState(false);
  const [loadingResults, setLoadingResults] = React.useState(false);
  const [resultsData, setResultsData] = React.useState<any>(null);

  async function openResults(quiz: ConductedQuizItem) {
    setSelectedQuiz(quiz);
    setResultsOpen(true);
    setLoadingResults(true);
    setResultsData(null);
    try {
      const res = await api.get<any>(`${resultsEndpointBase}/${quiz.id}/results`);
      setResultsData(res?.data ?? res);
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to load quiz results.');
    } finally {
      setLoadingResults(false);
    }
  }

  return (
    <>
      <Card className="mt-5 border-border bg-card shadow-card">
        <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <ClipboardList className="size-4 text-primary" aria-hidden />
              <CardTitle>{title}</CardTitle>
              <Badge tone="neutral" className="font-mono text-xs">
                {quizzes.length}
              </Badge>
            </div>
            <CardSubtitle>{subtitle}</CardSubtitle>
          </div>
          {shouldFetch && (
            <Button variant="secondary" size="sm" onClick={query.refetch}>
              Refresh
            </Button>
          )}
        </CardHeader>

        <CardBody className="pt-0">
          {shouldFetch && query.loading ? (
            <p className="py-8 text-center text-xs text-muted-foreground">Loading conducted quizzes…</p>
          ) : shouldFetch && query.error ? (
            <p className="py-8 text-center text-xs text-rose-500">{query.error.message}</p>
          ) : quizzes.length === 0 ? (
            <p className="py-8 text-center text-xs text-muted-foreground">
              No conducted quizzes found in this scope.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="py-2.5 pr-3 font-semibold">Quiz</th>
                    {showInstitution && <th className="py-2.5 px-3 font-semibold">Institution</th>}
                    <th className="py-2.5 px-3 font-semibold">Status</th>
                    <th className="py-2.5 px-3 font-semibold">Batches</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Attempts</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Submitted</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Reports</th>
                    <th className="py-2.5 pl-3 font-semibold text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {quizzes.map((quiz) => {
                    const lc = (quiz.lifecycleStatus || 'LIVE').toUpperCase();
                    const batches = quiz.assignedBatches ?? [];
                    return (
                      <tr key={quiz.id} className="hover:bg-muted/30 transition-colors">
                        <td className="py-3 pr-3">
                          <div className="font-semibold text-heading">{quiz.title}</div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                            {quiz.quizCode && <span className="font-mono">{quiz.quizCode}</span>}
                            <span>{quiz.questions ?? 0} Qs</span>
                            <span>Max {quiz.maxScore ?? 100}</span>
                            {quiz.closesAt && (
                              <span className="inline-flex items-center gap-1">
                                <CalendarClock className="size-3" />
                                Closed {formatDate(quiz.closesAt)}
                              </span>
                            )}
                          </div>
                        </td>
                        {showInstitution && (
                          <td className="py-3 px-3 text-muted-foreground">
                            {quiz.institutionName || 'Global'}
                          </td>
                        )}
                        <td className="py-3 px-3">
                          <Badge tone={LIFECYCLE_TONE[lc] ?? 'neutral'} className="text-[10px] font-bold">
                            {lc}
                          </Badge>
                        </td>
                        <td className="py-3 px-3">
                          {batches.length > 0 ? (
                            <span className="inline-flex items-center gap-1 text-muted-foreground">
                              <Users className="size-3" />
                              {batches.length === 1
                                ? batches[0].batchName
                                : `${batches.length} batches`}
                            </span>
                          ) : (
                            <span className="text-muted-foreground">Global / All</span>
                          )}
                        </td>
                        <td className="py-3 px-3 text-right font-mono font-semibold text-heading">
                          {num(quiz.totalAttempts)}
                        </td>
                        <td className="py-3 px-3 text-right font-mono font-semibold text-emerald-600 dark:text-emerald-400">
                          {num(quiz.submittedAttempts)}
                        </td>
                        <td className="py-3 px-3 text-right font-mono text-muted-foreground">
                          {num(quiz.reportCount)}
                        </td>
                        <td className="py-3 pl-3 text-right">
                          <Button
                            variant="secondary"
                            size="sm"
                            className="h-7 px-2.5 text-xs gap-1"
                            onClick={() => void openResults(quiz)}
                          >
                            <Eye className="size-3" />
                            Results
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>

      <Dialog open={resultsOpen} onOpenChange={setResultsOpen}>
        <DialogContent className="bg-card border-border shadow-card rounded-2xl sm:max-w-3xl max-h-[85vh] flex flex-col">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-base font-bold text-heading">
              <BarChart3 className="size-4 text-primary" />
              {selectedQuiz?.title || 'Quiz Results'}
            </DialogTitle>
          </DialogHeader>
          <DialogBody className="overflow-y-auto">
            {loadingResults ? (
              <p className="py-8 text-center text-xs text-muted-foreground">Loading participant results…</p>
            ) : !resultsData?.results || resultsData.results.length === 0 ? (
              <p className="py-8 text-center text-xs text-muted-foreground">
                No participant attempts recorded in this scope.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="py-2 pr-2">#</th>
                      <th className="py-2 px-2">Participant</th>
                      <th className="py-2 px-2">Batch</th>
                      <th className="py-2 px-2 text-right">Score</th>
                      <th className="py-2 px-2 text-right">%</th>
                      <th className="py-2 pl-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {resultsData.results.map((r: any) => (
                      <tr key={r.attemptId}>
                        <td className="py-2 pr-2 font-mono text-muted-foreground">{r.rank}</td>
                        <td className="py-2 px-2">
                          <div className="font-semibold text-heading">{r.name}</div>
                          <div className="text-[11px] text-muted-foreground">{r.rollNumber}</div>
                        </td>
                        <td className="py-2 px-2 text-muted-foreground">{r.batchName}</td>
                        <td className="py-2 px-2 text-right font-mono font-semibold">
                          {r.score}/{r.maxScore}
                        </td>
                        <td className="py-2 px-2 text-right font-mono">{num(r.percentage, 1)}%</td>
                        <td className="py-2 pl-2">
                          <Badge tone={r.passed ? 'success' : 'neutral'} className="text-[10px]">
                            {r.candidateStatus || r.status}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DialogBody>
          <DialogFooter>
            <Button variant="secondary" size="sm" onClick={() => setResultsOpen(false)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
