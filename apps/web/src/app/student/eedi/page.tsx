'use client';

import {
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Download,
  FileSpreadsheet,
  History,
  Info,
  Lightbulb,
  MessageSquare,
  ShieldCheck,
} from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { PageHeader } from '@/components/shared/page-header';
import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';
import { formatDate, num } from '@/lib/format';

const PILLAR_COLORS: Record<string, string> = {
  behaviour: '#4f46e5',
  career_readiness: '#0891b2',
  communication: '#059669',
  confidence: '#d97706',
  interview: '#7c3aed',
  leadership: '#2563eb',
  problem_solving: '#db2777',
  technical: '#0d9488',
};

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

export default function StudentEediPage() {
  const query = useApi<any>('/student/eedi', undefined, {
    select: (raw) => raw.data ?? raw,
  });
  const [activePillar, setActivePillar] = React.useState<string>('behaviour');

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Employability Intelligence"
        title="Competency Index (EEDI)"
        description="Your verified employability readiness across 8 pillars and 102 registered parameters."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() =>
                api
                  .download('/student/eedi/export/excel', 'my_eedi_report.xlsx')
                  .catch((e) => toast.error(e?.message ?? 'Excel export failed'))
              }
            >
              <FileSpreadsheet className="mr-1.5 size-4" />
              Download Excel
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() =>
                api
                  .download('/student/eedi/export/pdf', 'my_eedi_report.pdf')
                  .catch((e) => toast.error(e?.message ?? 'PDF export failed'))
              }
            >
              <Download className="mr-1.5 size-4" />
              Download PDF
            </Button>
          </div>
        }
      />

      <AsyncSection query={query} skeleton="table">
        {(data) => {
          const student = data.student ?? {};
          const overall = data.overall ?? {};
          const excelBaseline = data.excelBaseline ?? null;
          const pillars = data.pillars ?? [];
          const history = data.history ?? [];
          const paramChanges = data.parameterChanges ?? [];
          const recommendations = data.recommendations ?? [];
          const chartData = pillars.map((p: any) => ({
            pillar: p.pillar,
            label: p.label,
            score: p.score ?? 0,
            hasData: p.score !== null && p.score !== undefined,
          }));

          return (
            <div className="space-y-6">
              {/* Overall Performance KPIs */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Overall EEDI Score</CardTitle>
                      <CardSubtitle>{student.batchName} · Sem {student.semester}</CardSubtitle>
                    </div>
                    <ShieldCheck className="size-4 text-primary" />
                  </CardHeader>
                  <CardBody>
                    <div className="flex items-baseline gap-2">
                      <span className="tnum text-3xl font-bold">
                        {overall.score !== null && overall.score !== undefined
                          ? num(overall.score, 1)
                          : '—'}
                      </span>
                      <span className="text-xs text-ink-3">/ 100</span>
                    </div>
                    <p className="mt-1 text-xs font-medium text-ink-2">
                      Category: <strong>{overall.category || 'No data'}</strong>
                    </p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Previous Comparison</CardTitle>
                      <CardSubtitle>Latest vs prior submitted</CardSubtitle>
                    </div>
                    <BarChart3 className="size-4 text-primary" />
                  </CardHeader>
                  <CardBody>
                    <div className="flex items-center gap-2">
                      <span className="tnum text-2xl font-bold">
                        {overall.delta !== null && overall.delta !== undefined
                          ? `${overall.delta >= 0 ? '+' : ''}${overall.delta}`
                          : '—'}
                      </span>
                      {overall.delta !== null && overall.delta !== undefined && (
                        overall.delta >= 0 ? (
                          <ArrowUpRight className="size-4 text-emerald-600" />
                        ) : (
                          <ArrowDownRight className="size-4 text-rose-500" />
                        )
                      )}
                    </div>
                    <p className="mt-1 text-xs text-ink-3">
                      {overall.lastEvaluatedAt
                        ? `Last evaluated ${formatDate(overall.lastEvaluatedAt)}`
                        : 'Awaiting first submitted evaluation'}
                    </p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Evaluation Coverage</CardTitle>
                      <CardSubtitle>Parameters with evidence</CardSubtitle>
                    </div>
                    <Badge tone="info">{overall.coveragePct ?? 0}%</Badge>
                  </CardHeader>
                  <CardBody className="text-xs text-ink-2 space-y-1">
                    <p>
                      Evaluated: <strong className="tnum">{overall.evaluatedCount ?? 0} / {overall.totalParameters ?? 102}</strong>
                    </p>
                    <p className="text-ink-3">
                      Auto {overall.automaticCount ?? 0} · Manual {overall.manualCount ?? 0} · Excel {overall.excelImportCount ?? 0}
                    </p>
                  </CardBody>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Missing Evidence</CardTitle>
                      <CardSubtitle>Not counted as zero</CardSubtitle>
                    </div>
                    <Info className="size-4 text-ink-3" />
                  </CardHeader>
                  <CardBody className="text-xs text-ink-2 space-y-1">
                    <p className="tnum text-2xl font-bold">{overall.missingEvidenceCount ?? 0}</p>
                    <p className="text-ink-3">
                      Parameters without verified activity or trainer evaluation yet.
                    </p>
                  </CardBody>
                </Card>
              </div>

              {/* 8-Pillar Visualization */}
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>Eight EEDI Pillars</CardTitle>
                    <CardSubtitle>
                      Consistent pillar scores from verified activity and submitted trainer evaluations
                    </CardSubtitle>
                  </div>
                </CardHeader>
                <CardBody className="grid gap-6 lg:grid-cols-2">
                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} layout="vertical" margin={{ left: 16, right: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                        <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                        <YAxis type="category" dataKey="label" width={130} tick={{ fontSize: 11 }} />
                        <Tooltip
                          formatter={(val: any, _name: any, props: any) =>
                            props?.payload?.hasData ? [`${num(val, 1)}%`, 'Score'] : ['No evidence', 'Score']
                          }
                        />
                        <Bar dataKey="score" radius={[0, 4, 4, 0]}>
                          {chartData.map((entry: any) => (
                            <Cell
                              key={entry.pillar}
                              fill={entry.hasData ? PILLAR_COLORS[entry.pillar] || '#4f46e5' : '#94a3b8'}
                              fillOpacity={entry.hasData ? 0.9 : 0.25}
                            />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {pillars.map((p: any) => (
                      <div key={p.pillar} className="rounded-lg border border-line-soft p-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold flex items-center gap-1.5">
                            <span
                              className="inline-block size-2.5 rounded-full"
                              style={{ backgroundColor: PILLAR_COLORS[p.pillar] || '#4f46e5' }}
                            />
                            {p.label}
                          </span>
                          <span className="tnum font-bold">
                            {p.score !== null && p.score !== undefined ? `${num(p.score, 1)}%` : 'No data'}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-ink-3">
                          {p.evaluatedCount}/{p.totalParameters} parameters ({p.coveragePct}% coverage)
                        </p>
                      </div>
                    ))}
                  </div>
                </CardBody>
              </Card>

              {excelBaseline && (
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle className="flex items-center gap-2">
                        <FileSpreadsheet className="size-4 text-primary" />
                        Semester {excelBaseline.semester ?? student.semester ?? 3} Excel Assessment Record ({excelBaseline.source_sheet || 'Sheet'})
                      </CardTitle>
                      <CardSubtitle>
                        Official imported classroom &amp; soft-skills marks preserved from institutional assessment sheet
                      </CardSubtitle>
                    </div>
                  </CardHeader>
                  <CardBody className="space-y-3 text-sm">
                    <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
                      <div>Attendance: <strong>{excelBaseline.attendance_raw ?? '—'}</strong> ({excelBaseline.attendance_out_of_10 ?? '—'}/10)</div>
                      <div>Mid-Sem (15): <strong>{excelBaseline.mid_sem_out_of_15 ?? '—'}</strong></div>
                      <div>Mid-Sem (10): <strong>{excelBaseline.mid_sem_out_of_10 ?? '—'}</strong></div>
                      <div>Written (100): <strong>{excelBaseline.written_assessment_100 ?? '—'}</strong></div>
                      <div>Presentation Total: <strong>{excelBaseline.presentation_total ?? '—'}/14</strong></div>
                      <div>Team Work / Innovation: <strong>{excelBaseline.team_work ?? '—'} / {excelBaseline.innovation ?? '—'}</strong></div>
                      <div>Problem Solving / Grooming: <strong>{excelBaseline.problem_solving ?? '—'} / {excelBaseline.grooming ?? '—'}</strong></div>
                      <div>CV / Notebook: <strong>{excelBaseline.cv_status ?? '—'}</strong> / <strong>{excelBaseline.soft_skill_notebook ?? '—'}</strong></div>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-3 text-xs text-ink-2">
                      <div>Self Awareness: <strong>{excelBaseline.self_awareness ?? '—'}</strong></div>
                      <div>Confidence: <strong>{excelBaseline.confidence_level ?? '—'}</strong></div>
                      <div>Interpersonal: <strong>{excelBaseline.interpersonal_level ?? '—'}</strong></div>
                    </div>
                    {excelBaseline.trainer_feedback && (
                      <p className="rounded-lg border border-line-soft bg-muted/40 p-3 text-xs text-ink-2">
                        <strong>Trainer Remarks:</strong> {excelBaseline.trainer_feedback}
                      </p>
                    )}
                  </CardBody>
                </Card>
              )}

              <Tabs defaultValue="parameters" className="space-y-4">
                <TabsList>
                  <TabsTrigger value="parameters">Parameter Details</TabsTrigger>
                  <TabsTrigger value="recommendations">Feedback & Recommendations</TabsTrigger>
                  <TabsTrigger value="history">Evaluation History</TabsTrigger>
                </TabsList>

                <TabsContent value="parameters">
                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Parameter-Level Performance</CardTitle>
                        <CardSubtitle>
                          Select a pillar to inspect your registered parameters, scores, and evidence source
                        </CardSubtitle>
                      </div>
                    </CardHeader>
                    <CardBody className="space-y-4">
                      <div className="flex flex-wrap gap-2">
                        {pillars.map((p: any) => (
                          <Button
                            key={p.pillar}
                            size="sm"
                            variant={activePillar === p.pillar ? 'primary' : 'secondary'}
                            onClick={() => setActivePillar(p.pillar)}
                          >
                            {p.label}
                          </Button>
                        ))}
                      </div>

                      {pillars
                        .filter((p: any) => p.pillar === activePillar)
                        .map((pil: any) => (
                          <div key={pil.pillar} className="divide-y divide-line-soft border-t border-line-soft">
                            {(pil.parameters ?? []).map((param: any) => (
                              <div key={param.code} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                                <div className="space-y-1">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="font-mono text-xs font-semibold text-primary">{param.code}</span>
                                    <span className="text-sm font-semibold">{param.label}</span>
                                    <Badge tone={sourceBadgeTone(param.scoreSource)}>{param.scoreSource}</Badge>
                                  </div>
                                  {param.description && (
                                    <p className="text-xs text-ink-3">{param.description}</p>
                                  )}
                                  {param.evaluatedAt && (
                                    <p className="text-[11px] text-ink-3">
                                      Evaluated: {formatDate(param.evaluatedAt, true)}
                                    </p>
                                  )}
                                </div>
                                <div className="tnum text-sm font-semibold shrink-0">
                                  {param.evidenceAvailable
                                    ? `${param.score} / ${param.maxScore}`
                                    : 'No evidence yet'}
                                </div>
                              </div>
                            ))}
                          </div>
                        ))}
                    </CardBody>
                  </Card>
                </TabsContent>

                <TabsContent value="recommendations" className="grid gap-4 lg:grid-cols-2">
                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Trainer Feedback</CardTitle>
                        <CardSubtitle>Direct qualitative remarks from your latest submitted evaluation</CardSubtitle>
                      </div>
                      <MessageSquare className="size-4 text-primary" />
                    </CardHeader>
                    <CardBody>
                      {data.trainerFeedback ? (
                        <p className="text-sm text-ink-2 whitespace-pre-line">{data.trainerFeedback}</p>
                      ) : (
                        <p className="text-sm text-ink-3">
                          No submitted trainer feedback recorded yet.
                        </p>
                      )}
                    </CardBody>
                  </Card>

                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>System Improvement Suggestions</CardTitle>
                        <CardSubtitle>Generated strictly from verified low-scoring parameters</CardSubtitle>
                      </div>
                      <Lightbulb className="size-4 text-amber-500" />
                    </CardHeader>
                    <CardBody>
                      {recommendations.length === 0 ? (
                        <p className="text-sm text-ink-3">
                          No below-threshold parameters with evidence found yet.
                        </p>
                      ) : (
                        <ul className="divide-y divide-line-soft text-xs">
                          {recommendations.map((rec: any) => (
                            <li key={rec.parameterCode} className="py-2.5 space-y-1">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold">
                                  {rec.parameterCode} · {rec.label}
                                </span>
                                <Badge tone={sourceBadgeTone(rec.scoreSource)}>
                                  {rec.currentScore}/{rec.maxScore}
                                </Badge>
                              </div>
                              <p className="text-ink-2">{rec.suggestion}</p>
                            </li>
                          ))}
                        </ul>
                      )}
                    </CardBody>
                  </Card>
                </TabsContent>

                <TabsContent value="history" className="grid gap-4 lg:grid-cols-2">
                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Submitted Evaluation Versions</CardTitle>
                        <CardSubtitle>Immutable historical evaluations</CardSubtitle>
                      </div>
                      <History className="size-4 text-ink-3" />
                    </CardHeader>
                    <CardBody>
                      {history.length === 0 ? (
                        <p className="text-sm text-ink-3">No submitted evaluations yet.</p>
                      ) : (
                        <ul className="divide-y divide-line-soft text-xs">
                          {history.map((h: any) => (
                            <li key={h.versionNumber} className="py-3 space-y-1">
                              <div className="flex items-center justify-between">
                                <span className="font-semibold">
                                  Version {h.versionNumber} ({h.evaluationState})
                                </span>
                                <span className="tnum font-bold">
                                  {h.eediScore !== null ? `${num(h.eediScore, 1)}/100 (${h.category})` : '—'}
                                  {h.deltaFromPrevious !== null && (
                                    <span className={h.deltaFromPrevious >= 0 ? 'ml-1.5 text-emerald-600' : 'ml-1.5 text-rose-500'}>
                                      ({h.deltaFromPrevious >= 0 ? '+' : ''}{h.deltaFromPrevious})
                                    </span>
                                  )}
                                </span>
                              </div>
                              {h.submittedAt && (
                                <p className="text-ink-3">Submitted: {formatDate(h.submittedAt, true)}</p>
                              )}
                              {h.trainerFeedback && <p className="text-ink-2">{h.trainerFeedback}</p>}
                            </li>
                          ))}
                        </ul>
                      )}
                    </CardBody>
                  </Card>

                  <Card>
                    <CardHeader>
                      <div>
                        <CardTitle>Parameter Progression</CardTitle>
                        <CardSubtitle>Improvements and declines vs your prior submitted evaluation</CardSubtitle>
                      </div>
                    </CardHeader>
                    <CardBody>
                      {paramChanges.length === 0 ? (
                        <p className="text-sm text-ink-3">
                          Parameter changes will appear once two submitted evaluations exist.
                        </p>
                      ) : (
                        <ul className="divide-y divide-line-soft text-xs">
                          {paramChanges.map((c: any) => (
                            <li key={c.parameterCode} className="flex items-center justify-between py-2">
                              <span>
                                <strong className="font-mono">{c.parameterCode}</strong> · {c.label}
                              </span>
                              <span className="tnum">
                                {c.previousScore} → <strong>{c.currentScore}</strong>{' '}
                                <span className={c.delta >= 0 ? 'text-emerald-600 font-semibold' : 'text-rose-500 font-semibold'}>
                                  ({c.delta >= 0 ? `+${c.delta}` : c.delta})
                                </span>
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </CardBody>
                  </Card>
                </TabsContent>
              </Tabs>
            </div>
          );
        }}
      </AsyncSection>
    </div>
  );
}
