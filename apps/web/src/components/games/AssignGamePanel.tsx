'use client';

import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileSpreadsheet,
  Gamepad2,
  Info,
  Layers,
  UploadCloud,
  X,
} from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api } from '@/lib/api';

interface GameItem {
  id?: string;
  code: string;
  title: string;
  description: string;
  category: string;
  skillsTrained: string[];
  active: boolean;
}

interface BatchItem {
  id: string;
  name: string;
  code: string;
}

interface QuestionSetItem {
  id: string;
  version: number;
  title: string;
  isActive: boolean;
  totalQuestions: number;
}

function overlaps(
  aStart: string | null | undefined,
  aEnd: string | null | undefined,
  bStart: string | null | undefined,
  bEnd: string | null | undefined
): boolean {
  const s1 = aStart ? new Date(aStart).getTime() : -Infinity;
  const e1 = aEnd ? new Date(aEnd).getTime() : Infinity;
  const s2 = bStart ? new Date(bStart).getTime() : -Infinity;
  const e2 = bEnd ? new Date(bEnd).getTime() : Infinity;
  return s1 < e2 && s2 < e1;
}

interface AssignGamePanelProps {
  onAssigned?: () => void;
  onGoToManagement?: () => void;
}

export function AssignGamePanel({ onAssigned, onGoToManagement }: AssignGamePanelProps) {
  const [selectedGameCode, setSelectedGameCode] = React.useState('');
  const [targetBatchId, setTargetBatchId] = React.useState('');
  const [startDate, setStartDate] = React.useState('');
  const [dueDate, setDueDate] = React.useState('');
  const [maxAttempts, setMaxAttempts] = React.useState(3);
  const [passScore, setPassScore] = React.useState('');
  const [notes, setNotes] = React.useState('');

  const [questionSets, setQuestionSets] = React.useState<QuestionSetItem[]>([]);
  const [selectedQuestionSetId, setSelectedQuestionSetId] = React.useState('');
  const [loadingQuestionSets, setLoadingQuestionSets] = React.useState(false);

  const [showCsvUpload, setShowCsvUpload] = React.useState(false);
  const [showCsvFormat, setShowCsvFormat] = React.useState(false);
  const [csvSchema, setCsvSchema] = React.useState<any | null>(null);
  const [loadingCsvSchema, setLoadingCsvSchema] = React.useState(false);
  const [downloadingTemplate, setDownloadingTemplate] = React.useState(false);
  const [csvFile, setCsvFile] = React.useState<File | null>(null);
  const [csvTitle, setCsvTitle] = React.useState('');
  const [validatingCsv, setValidatingCsv] = React.useState(false);
  const [uploadingCsv, setUploadingCsv] = React.useState(false);
  const [csvReport, setCsvReport] = React.useState<any | null>(null);
  const [csvError, setCsvError] = React.useState<string | null>(null);

  const [assigning, setAssigning] = React.useState(false);
  const [assignError, setAssignError] = React.useState<string | null>(null);
  const [createdAssignment, setCreatedAssignment] = React.useState<any | null>(null);

  const gamesQuery = useApi<any>('/trainer/games');
  const batchesQuery = useApi<any>('/trainer/batches');

  const games: GameItem[] = React.useMemo(() => {
    const raw = gamesQuery.data?.games ?? gamesQuery.data?.data ?? gamesQuery.data ?? [];
    return Array.isArray(raw) ? raw : [];
  }, [gamesQuery.data]);

  const batches: BatchItem[] = React.useMemo(() => {
    const raw = batchesQuery.data?.items ?? batchesQuery.data?.data ?? batchesQuery.data ?? [];
    return Array.isArray(raw) ? raw : [];
  }, [batchesQuery.data]);

  const selectedGameObj = React.useMemo(
    () => games.find((g) => g.code === selectedGameCode) || null,
    [games, selectedGameCode]
  );

  const existingAssignmentsQuery = useApi<any>(
    selectedGameObj?.id && targetBatchId
      ? `/trainer/games/assignments?gameId=${selectedGameObj.id}&batchId=${targetBatchId}&pageSize=50`
      : null
  );

  const existingAssignments: any[] = React.useMemo(() => {
    const d = existingAssignmentsQuery.data;
    if (Array.isArray(d?.data?.items)) return d.data.items;
    if (Array.isArray(d?.items)) return d.items;
    return [];
  }, [existingAssignmentsQuery.data]);

  const loadQuestionSets = React.useCallback(async (gameCode: string) => {
    if (!gameCode) return;
    setLoadingQuestionSets(true);
    try {
      const res = await api.get<any>(`/trainer/games/${gameCode}/question-sets`);
      const sets: QuestionSetItem[] = Array.isArray(res?.data) ? res.data : [];
      setQuestionSets(sets);
      if (sets.length > 0) {
        const active = sets.find((s) => s.isActive) || sets[0];
        setSelectedQuestionSetId(active.id);
      } else {
        setSelectedQuestionSetId('');
      }
    } catch {
      setQuestionSets([]);
      setSelectedQuestionSetId('');
    } finally {
      setLoadingQuestionSets(false);
    }
  }, []);

  React.useEffect(() => {
    if (!selectedGameCode && games.length > 0) {
      setSelectedGameCode(games[0].code);
      void loadQuestionSets(games[0].code);
    }
  }, [games, selectedGameCode, loadQuestionSets]);

  React.useEffect(() => {
    if (!targetBatchId && batches.length > 0) {
      setTargetBatchId(batches[0].id);
    }
  }, [batches, targetBatchId]);

  const requestedStartIso = startDate ? `${startDate}T00:00:00Z` : null;
  const requestedEndIso = dueDate ? `${dueDate}T23:59:59Z` : null;
  const dateOrderInvalid = Boolean(startDate && dueDate && dueDate < startDate);

  const conflictingAssignment = React.useMemo(() => {
    if (!selectedGameObj || !targetBatchId || dateOrderInvalid) return null;
    return (
      existingAssignments.find(
        (a) =>
          (a.status === 'ACTIVE' || a.status === 'SCHEDULED') &&
          overlaps(a.startDate, a.deadline, requestedStartIso, requestedEndIso)
      ) || null
    );
  }, [existingAssignments, selectedGameObj, targetBatchId, requestedStartIso, requestedEndIso, dateOrderInvalid]);

  const loadCsvSchema = React.useCallback(async (gameCode: string) => {
    if (!gameCode) return;
    setLoadingCsvSchema(true);
    try {
      const res = await api.get<any>(`/trainer/games/${gameCode}/csv-schema`);
      setCsvSchema(res?.data ?? res ?? null);
    } catch {
      setCsvSchema(null);
    } finally {
      setLoadingCsvSchema(false);
    }
  }, []);

  React.useEffect(() => {
    if (showCsvUpload && selectedGameCode) {
      void loadCsvSchema(selectedGameCode);
    }
  }, [showCsvUpload, selectedGameCode, loadCsvSchema]);

  const handleDownloadTemplate = async () => {
    if (!selectedGameCode) return;
    setDownloadingTemplate(true);
    try {
      await api.download(
        `/trainer/games/${selectedGameCode}/csv-template`,
        `${selectedGameCode}_question_template.csv`
      );
      toast.success('CSV template downloaded.');
    } catch (err: any) {
      toast.error(err?.message || 'Failed to download CSV template.');
    } finally {
      setDownloadingTemplate(false);
    }
  };

  const handleValidateCsv = async (file: File) => {
    setCsvFile(file);
    setValidatingCsv(true);
    setCsvError(null);
    setCsvReport(null);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await api.upload<any>('/trainer/games/validate-csv', formData);
      const report = res?.data ?? res;
      setCsvReport(report);
      if (!report.is_valid) {
        setCsvError(`CSV contains ${report.invalid_count} invalid row(s). Review errors before importing.`);
      } else {
        toast.success(`CSV valid! ${report.valid_count} questions ready.`);
      }
    } catch (err: any) {
      setCsvError(err?.data?.message || err?.message || 'CSV validation failed.');
    } finally {
      setValidatingCsv(false);
    }
  };

  const handleUploadAndCreateSet = async () => {
    if (!csvFile || !selectedGameCode || !csvReport?.is_valid) return;
    setUploadingCsv(true);
    setCsvError(null);
    try {
      const formData = new FormData();
      formData.append('file', csvFile);
      formData.append(
        'title',
        csvTitle.trim() || `${selectedGameCode.toUpperCase()} Set v${questionSets.length + 1}`
      );
      formData.append('activate', 'true');
      await api.upload<any>(`/trainer/games/${selectedGameCode}/questions/csv`, formData);
      toast.success('Question set created and activated.');
      setShowCsvUpload(false);
      setCsvFile(null);
      setCsvReport(null);
      setCsvTitle('');
      await loadQuestionSets(selectedGameCode);
    } catch (err: any) {
      setCsvError(err?.data?.message || err?.message || 'Failed to upload question set.');
    } finally {
      setUploadingCsv(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAssignError(null);
    if (!selectedGameCode || !targetBatchId || !selectedQuestionSetId) {
      setAssignError('Please select a game, batch, and valid question set.');
      return;
    }
    if (dateOrderInvalid) {
      setAssignError('End date cannot be earlier than start date.');
      return;
    }
    if (conflictingAssignment) {
      setAssignError(
        `Timeline overlaps with existing ${conflictingAssignment.status} assignment (${
          conflictingAssignment.startDate ? conflictingAssignment.startDate.slice(0, 10) : 'open start'
        } → ${conflictingAssignment.deadline ? conflictingAssignment.deadline.slice(0, 10) : 'open end'}).`
      );
      return;
    }
    setAssigning(true);
    try {
      const res = await api.post<any>('/trainer/games/assign', {
        game_id: selectedGameCode,
        gameCode: selectedGameCode,
        batch_id: targetBatchId,
        batchId: targetBatchId,
        question_set_id: selectedQuestionSetId,
        questionSetId: selectedQuestionSetId,
        startDate: requestedStartIso || undefined,
        dueDate: requestedEndIso || undefined,
        max_attempts: maxAttempts,
        passScore: passScore.trim() !== '' ? Number(passScore) : undefined,
        notes: notes.trim() || undefined,
      });
      setCreatedAssignment(res?.data ?? res);
      toast.success('Game assigned successfully!');
      existingAssignmentsQuery.refetch();
      onAssigned?.();
    } catch (err: any) {
      const msg = err?.data?.message || err?.message || 'Failed to assign game.';
      setAssignError(msg);
      toast.error(msg);
    } finally {
      setAssigning(false);
    }
  };

  if (createdAssignment) {
    return (
      <Card className="max-w-3xl border-emerald-500/40 bg-emerald-500/5">
        <CardBody className="p-8 text-center space-y-4">
          <CheckCircle2 className="size-12 text-emerald-500 mx-auto" />
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-heading">Game Assigned Successfully</h2>
            <p className="text-xs text-muted-foreground">
              Batch: <strong>{createdAssignment.batchName}</strong> · Status:{' '}
              <strong className="font-mono">{createdAssignment.status}</strong>
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            {onGoToManagement && (
              <Button variant="primary" size="sm" onClick={onGoToManagement}>
                View in Game Management
              </Button>
            )}
            {createdAssignment.id && (
              <Link href={`/trainer/games/assignments/${createdAssignment.id}`}>
                <Button variant="secondary" size="sm">Manage This Assignment</Button>
              </Link>
            )}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setCreatedAssignment(null);
                setStartDate('');
                setDueDate('');
                setNotes('');
              }}
            >
              Assign Another
            </Button>
          </div>
        </CardBody>
      </Card>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5 max-w-4xl">
      {assignError && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3.5 text-xs text-destructive flex items-start gap-2">
          <AlertTriangle className="size-4 shrink-0 mt-0.5" />
          <span>{assignError}</span>
        </div>
      )}

      <Card>
        <CardHeader className="p-5 border-b border-border">
          <h3 className="font-bold text-sm text-heading flex items-center gap-2">
            <Gamepad2 className="size-4 text-primary" /> 1. Game &amp; Batch
          </h3>
        </CardHeader>
        <CardBody className="p-5 grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold">Game Challenge *</label>
            <select
              value={selectedGameCode}
              onChange={(e) => {
                setSelectedGameCode(e.target.value);
                setShowCsvUpload(false);
                setCsvFile(null);
                setCsvReport(null);
                void loadQuestionSets(e.target.value);
              }}
              className="w-full px-3 py-2 text-sm rounded-lg border border-input bg-card"
            >
              {games.map((g) => (
                <option key={g.code} value={g.code}>
                  {g.title} ({g.category})
                </option>
              ))}
            </select>
            {selectedGameObj && (
              <p className="text-2xs text-muted-foreground line-clamp-2">{selectedGameObj.description}</p>
            )}
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-semibold">Target Batch *</label>
            <select
              value={targetBatchId}
              onChange={(e) => setTargetBatchId(e.target.value)}
              className="w-full px-3 py-2 text-sm rounded-lg border border-input bg-card"
            >
              {batches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
            {existingAssignments.filter((a) => a.status === 'ACTIVE' || a.status === 'SCHEDULED').length > 0 && (
              <div className="rounded-md border border-border bg-muted/40 p-2 text-2xs space-y-1">
                <span className="font-semibold text-foreground">Existing active/scheduled windows:</span>
                {existingAssignments
                  .filter((a) => a.status === 'ACTIVE' || a.status === 'SCHEDULED')
                  .map((a) => (
                    <div key={a.id} className="flex items-center justify-between text-muted-foreground">
                      <span>
                        {a.startDate ? a.startDate.slice(0, 10) : 'open'} → {a.deadline ? a.deadline.slice(0, 10) : 'open'}
                      </span>
                      <Badge tone={a.status === 'ACTIVE' ? 'success' : 'amber'}>{a.status}</Badge>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader className="p-5 border-b border-border flex flex-row items-center justify-between">
          <h3 className="font-bold text-sm text-heading flex items-center gap-2">
            <Layers className="size-4 text-primary" /> 2. Question Set &amp; CSV
          </h3>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="text-xs h-7 gap-1"
            onClick={() => {
              setShowCsvUpload(!showCsvUpload);
              setCsvFile(null);
              setCsvReport(null);
              setCsvError(null);
            }}
          >
            {showCsvUpload ? <><X className="size-3" /> Select Existing</> : <><UploadCloud className="size-3" /> Upload New CSV</>}
          </Button>
        </CardHeader>
        <CardBody className="p-5 space-y-3">
          {!showCsvUpload ? (
            loadingQuestionSets ? (
              <p className="text-xs text-muted-foreground">Loading question sets...</p>
            ) : questionSets.length === 0 ? (
              <div className="text-xs text-muted-foreground space-y-2">
                <p>No question set exists yet for this game.</p>
                <Button type="button" size="sm" onClick={() => setShowCsvUpload(true)}>
                  <UploadCloud className="size-3.5 mr-1.5" /> Upload CSV
                </Button>
              </div>
            ) : (
              <>
                <select
                  value={selectedQuestionSetId}
                  onChange={(e) => setSelectedQuestionSetId(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-input bg-card"
                >
                  {questionSets.map((qs) => (
                    <option key={qs.id} value={qs.id}>
                      {qs.title} (v{qs.version} · {qs.totalQuestions} Qs){qs.isActive ? ' [ACTIVE]' : ''}
                    </option>
                  ))}
                </select>
                <p className="text-2xs text-muted-foreground flex items-center gap-1">
                  <Info className="size-3" /> Each assignment pins its own question set version without modifying past attempts.
                </p>
              </>
            )
          ) : (
            <div className="space-y-2.5">
              <input
                value={csvTitle}
                onChange={(e) => setCsvTitle(e.target.value)}
                placeholder="Question Set title (optional)"
                className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card"
              />

              {/* Template Download & View Format */}
              <div className="rounded-lg border border-border bg-muted/30 p-3 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    className="text-xs h-8 gap-1.5"
                    disabled={downloadingTemplate || !selectedGameCode}
                    onClick={() => void handleDownloadTemplate()}
                  >
                    <Download className="size-3.5" />
                    {downloadingTemplate ? 'Downloading...' : 'Download CSV Template'}
                  </Button>
                  <button
                    type="button"
                    onClick={() => setShowCsvFormat((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                  >
                    View CSV Format
                    {showCsvFormat ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
                  </button>
                </div>

                {showCsvFormat && (
                  <div className="pt-2 border-t border-border space-y-3 text-xs">
                    {loadingCsvSchema ? (
                      <p className="text-muted-foreground">Loading format for {selectedGameCode}...</p>
                    ) : !csvSchema ? (
                      <p className="text-muted-foreground">Unable to load schema details.</p>
                    ) : (
                      <>
                        <div className="space-y-1.5">
                          <p className="font-semibold text-heading">Required Columns</p>
                          <div className="flex flex-wrap gap-1.5">
                            {(csvSchema.requiredColumns || []).map((c: any) => (
                              <span key={c.name} title={c.description} className="rounded border border-primary/30 bg-primary/10 px-2 py-0.5 font-mono text-2xs text-primary">
                                {c.name} *
                              </span>
                            ))}
                          </div>
                        </div>

                        <div className="space-y-1.5">
                          <p className="font-semibold text-heading">Optional Columns</p>
                          <div className="flex flex-wrap gap-1.5">
                            {(csvSchema.optionalColumns || []).map((c: any) => (
                              <span key={c.name} title={c.description} className="rounded border border-border bg-card px-2 py-0.5 font-mono text-2xs text-muted-foreground">
                                {c.name}
                              </span>
                            ))}
                          </div>
                        </div>

                        <div className="grid gap-2 sm:grid-cols-2 text-2xs text-muted-foreground">
                          <div><strong className="text-foreground">Answer:</strong> {(csvSchema.validAnswers || []).join(', ')}</div>
                          <div><strong className="text-foreground">Difficulty:</strong> {(csvSchema.validDifficulties || []).join(', ')}</div>
                          <div><strong className="text-foreground">Weight:</strong> {csvSchema.weightFormat}</div>
                          <div><strong className="text-foreground">EEDI Codes:</strong> {(csvSchema.validEediParameters || []).join(', ')}</div>
                        </div>

                        {Array.isArray(csvSchema.sampleRows) && csvSchema.sampleRows.length > 0 && (
                          <div className="overflow-x-auto rounded-lg border border-border bg-card">
                            <table className="w-full text-2xs text-left">
                              <thead className="bg-muted/60 text-muted-foreground">
                                <tr>
                                  {(csvSchema.headers || []).slice(0, 6).map((h: string) => (
                                    <th key={h} className="px-2 py-1.5 font-mono font-semibold whitespace-nowrap">{h}</th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-border">
                                {csvSchema.sampleRows.map((sr: any, idx: number) => (
                                  <tr key={idx}>
                                    {(csvSchema.headers || []).slice(0, 6).map((h: string) => (
                                      <td key={h} className="px-2 py-1.5 max-w-[160px] truncate">{sr[h]}</td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>

              <label className="block border-2 border-dashed border-border rounded-xl p-5 text-center cursor-pointer hover:border-primary/50">
                <FileSpreadsheet className="size-6 mx-auto text-primary mb-1" />
                <span className="text-xs font-medium">{csvFile ? csvFile.name : 'Select CSV file'}</span>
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
              {validatingCsv && <p className="text-xs text-primary text-center">Validating CSV...</p>}
              {csvError && (
                <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-2.5 text-xs text-destructive flex items-center justify-between gap-2">
                  <span>{csvError}</span>
                  <Button type="button" size="sm" variant="ghost" className="text-2xs h-6 px-2 shrink-0" onClick={() => void handleDownloadTemplate()}>
                    Template
                  </Button>
                </div>
              )}
              {csvReport && (
                <div className="space-y-2 text-xs">
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded bg-muted p-2">Total: <strong>{csvReport.total_rows}</strong></div>
                    <div className="rounded bg-emerald-500/10 p-2 text-emerald-700 dark:text-emerald-300">Valid: <strong>{csvReport.valid_count}</strong></div>
                    <div className="rounded bg-destructive/10 p-2 text-destructive">Rejected: <strong>{csvReport.invalid_count}</strong></div>
                  </div>
                  {Array.isArray(csvReport.errors) && csvReport.errors.length > 0 && (
                    <div className="max-h-32 overflow-y-auto rounded-lg border border-destructive/30 bg-destructive/10 p-2 space-y-1 text-2xs text-destructive">
                      {csvReport.errors.map((err: any, idx: number) => (
                        <p key={idx}>Row {err.row} [{err.column}]: {err.message}</p>
                      ))}
                    </div>
                  )}
                </div>
              )}
              {csvReport?.is_valid && (
                <Button type="button" size="sm" onClick={handleUploadAndCreateSet} disabled={uploadingCsv}>
                  {uploadingCsv ? 'Creating...' : `Create & Activate (${csvReport.valid_count} Questions)`}
                </Button>
              )}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader className="p-5 border-b border-border">
          <h3 className="font-bold text-sm text-heading flex items-center gap-2">
            <Calendar className="size-4 text-primary" /> 3. Timeline &amp; Rules
          </h3>
        </CardHeader>
        <CardBody className="p-5 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold">Start Date (Optional — blank = starts now)</label>
              <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold">End Date / Deadline (Optional — blank = open-ended)</label>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold">Maximum Attempts</label>
              <input type="number" min={1} max={20} value={maxAttempts} onChange={(e) => setMaxAttempts(Math.max(1, parseInt(e.target.value) || 1))} className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold">Pass Score % (Optional)</label>
              <input type="number" min={0} max={100} step="0.5" value={passScore} onChange={(e) => setPassScore(e.target.value)} placeholder="Leave blank for no threshold" className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card" />
            </div>
          </div>

          {(dateOrderInvalid || conflictingAssignment) && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs flex items-start gap-2">
              <AlertTriangle className="size-4 shrink-0 text-amber-600 mt-0.5" />
              <span>
                {dateOrderInvalid
                  ? 'End date cannot be earlier than start date.'
                  : `Overlap detected with ${conflictingAssignment.status} assignment (${
                      conflictingAssignment.startDate ? conflictingAssignment.startDate.slice(0, 10) : 'open start'
                    } → ${conflictingAssignment.deadline ? conflictingAssignment.deadline.slice(0, 10) : 'open end'}). Choose a non-overlapping window.`}
              </span>
            </div>
          )}

          <div className="space-y-1">
            <label className="text-xs font-semibold">Instructions / Notes (Optional)</label>
            <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Visible to students in this batch..." className="w-full px-3 py-2 text-xs rounded-lg border border-input bg-card" />
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={assigning || !targetBatchId || !selectedGameCode || !selectedQuestionSetId || dateOrderInvalid || Boolean(conflictingAssignment)}
            >
              {assigning ? 'Assigning…' : 'Assign Game'}
            </Button>
          </div>
        </CardBody>
      </Card>
    </form>
  );
}
