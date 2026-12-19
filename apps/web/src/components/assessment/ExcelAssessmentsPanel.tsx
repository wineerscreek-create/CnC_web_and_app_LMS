'use client';

import { FileSpreadsheet, Search } from 'lucide-react';
import * as React from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { Table, TableWrap, Td, Th, Tr } from '@/components/ui/table';
import { api } from '@/lib/api';

export interface ExcelAssessmentsPanelProps {
  endpoint: string;
  title?: string;
  subtitle?: string;
  showInstitution?: boolean;
}

function fmtMark(v: number | null | undefined, suffix = ''): string {
  if (v === null || v === undefined) return '—';
  return `${v}${suffix}`;
}

export function ExcelAssessmentsPanel({
  endpoint,
  title = 'Imported Excel Assessment Records',
  subtitle = 'Semester assessment baseline records imported from institutional Excel sheets.',
  showInstitution = false,
}: ExcelAssessmentsPanelProps) {
  const [items, setItems] = React.useState<any[]>([]);
  const [sheets, setSheets] = React.useState<string[]>([]);
  const [summary, setSummary] = React.useState<any>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [search, setSearch] = React.useState('');
  const [sheet, setSheet] = React.useState('ALL');
  const [page, setPage] = React.useState(1);
  const [totalPages, setTotalPages] = React.useState(1);

  const load = React.useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params: Record<string, string | number> = { page, pageSize: 15 };
      if (search.trim()) params.search = search.trim();
      if (sheet && sheet !== 'ALL') params.sheet = sheet;
      const res = await api.get<any>(endpoint, params);
      setItems(Array.isArray(res?.items) ? res.items : []);
      if (Array.isArray(res?.sheets)) setSheets(res.sheets);
      setSummary(res?.summary ?? null);
      setTotalPages(Math.max(1, Number(res?.pagination?.totalPages ?? 1)));
    } catch (e: any) {
      setError(e?.message || 'Failed to load Excel assessment records.');
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [endpoint, page, search, sheet]);

  React.useEffect(() => {
    load();
  }, [load]);

  return (
    <Card className="mt-5">
      <CardHeader>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2">
              <FileSpreadsheet className="size-4 text-primary" />
              {title}
            </CardTitle>
            <CardSubtitle>{subtitle}</CardSubtitle>
          </div>
          {summary && (
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge tone="info">{summary.totalRecords ?? 0} Records</Badge>
              <Badge tone="neutral">{summary.distinctSheets ?? 0} Sections</Badge>
              {summary.averagePresentationTotal !== null && summary.averagePresentationTotal !== undefined && (
                <Badge tone="success">Avg Presentation: {summary.averagePresentationTotal}/14</Badge>
              )}
            </div>
          )}
        </div>
      </CardHeader>
      <CardBody className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setPage(1);
                setSearch(e.target.value);
              }}
              placeholder="Search roll number, student name, or section..."
              className="w-full rounded-lg border border-line bg-surface pl-9 pr-3 py-1.5 text-sm"
            />
          </div>
          <select
            value={sheet}
            onChange={(e) => {
              setPage(1);
              setSheet(e.target.value);
            }}
            className="rounded-lg border border-line bg-surface px-3 py-1.5 text-sm"
          >
            <option value="ALL">All Sections</option>
            {sheets.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>

        {error ? (
          <p className="text-sm text-danger">{error}</p>
        ) : loading ? (
          <p className="text-sm text-ink-3">Loading Excel assessment records…</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-ink-3">No imported Excel assessment records found.</p>
        ) : (
          <>
            <TableWrap>
              <Table>
                <thead>
                  <tr>
                    <Th>Roll No</Th>
                    <Th>Student</Th>
                    {showInstitution && <Th>Institution</Th>}
                    <Th>Section</Th>
                    <Th>Sem</Th>
                    <Th>Attendance (10)</Th>
                    <Th>Mid-Sem (10)</Th>
                    <Th>Written (100)</Th>
                    <Th>Presentation (14)</Th>
                    <Th>CV / Notebook</Th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => (
                    <Tr key={r.id}>
                      <Td className="font-mono text-xs">{r.rollNumber}</Td>
                      <Td>{r.studentName}</Td>
                      {showInstitution && <Td className="text-xs">{r.institutionName || '—'}</Td>}
                      <Td>
                        <Badge tone="neutral">{r.sourceSheet || '—'}</Badge>
                      </Td>
                      <Td>Sem {r.semester}</Td>
                      <Td className="tnum">{fmtMark(r.attendanceOutOf10, '/10')}</Td>
                      <Td className="tnum">{fmtMark(r.midSemOutOf10, '/10')}</Td>
                      <Td className="tnum">{fmtMark(r.writtenAssessment100)}</Td>
                      <Td className="tnum font-semibold">{fmtMark(r.presentationTotal, '/14')}</Td>
                      <Td className="text-xs text-ink-2">
                        {r.cvStatus || '—'} / {r.softSkillNotebook || '—'}
                      </Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            </TableWrap>

            <div className="flex items-center justify-between pt-2 text-xs text-ink-3">
              <span>
                Page {page} of {totalPages}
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
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </CardBody>
    </Card>
  );
}
