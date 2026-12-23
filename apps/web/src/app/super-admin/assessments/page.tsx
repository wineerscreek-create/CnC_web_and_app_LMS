'use client';

import { ExcelAssessmentsPanel } from '@/components/assessment/ExcelAssessmentsPanel';
import { ConductedQuizzesPanel } from '@/components/quiz/ConductedQuizzesPanel';
import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';

const FIELD_MAPPINGS = [
  {
    field: 'Attendance (out of 33 / out of 10)',
    module: 'Student Attendance & EEDI (BEH02)',
    precedence: 'Imported Excel baseline surfaced alongside live attendance; live records remain immutable.',
  },
  {
    field: 'Mid-Sem & Written Assessment Marks',
    module: 'Student Assessments & Results Dashboard',
    precedence: 'Merged with online assessment_reports with source = EXCEL_IMPORT; original online attempts preserved.',
  },
  {
    field: 'Presentation Marks (out of 14)',
    module: 'Presentation / Communication Skills & EEDI (COM10)',
    precedence: 'Normalized 0–5 for EEDI COM10 while preserving original Excel score and source sheet.',
  },
  {
    field: 'Team Work, Innovation, Problem Solving, Grooming',
    module: 'Student Skills / Profile & EEDI (LDR01, PRB05, PRB01, BEH04)',
    precedence: 'Mapped from non-null values only; missing cells are never coerced to 0.',
  },
  {
    field: 'CV Status & Soft-Skill Notebook',
    module: 'Career Building Readiness (CAR01) & BEH09',
    precedence: 'Shown in Career Building CV readiness overview and EEDI parameter mapping.',
  },
  {
    field: 'Trainer Feedback & Provenance',
    module: 'Trainer Evaluation Workflow & Audit Source',
    precedence: 'Preserves source_sheet, source_row, semester, and updated_at provenance.',
  },
];

export default function SuperAdminAssessmentsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Assessment Registry"
        description="Centralized registry for online conducted quizzes and imported Excel assessment records mapped across platform modules."
      />

      <Card className="border-border bg-card shadow-xs">
        <CardHeader className="pb-3 border-b border-border flex flex-row items-center justify-between gap-3">
          <div>
            <CardTitle className="text-sm font-semibold">Centralized Imported Field Mapping</CardTitle>
            <CardSubtitle className="text-xs text-muted-foreground">
              Single source of truth (`student_excel_assessments`) consumed by Student, Trainer, Admin, and EEDI modules without duplicating records.
            </CardSubtitle>
          </div>
          <Badge tone="neutral">EXCEL_IMPORT Provenance</Badge>
        </CardHeader>
        <CardBody className="p-0 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[10px] tracking-wider font-semibold">
              <tr>
                <th className="px-4 py-2.5">Imported Field</th>
                <th className="px-4 py-2.5">Target Module</th>
                <th className="px-4 py-2.5">Precedence &amp; Preservation Rule</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {FIELD_MAPPINGS.map((row) => (
                <tr key={row.field} className="hover:bg-muted/20">
                  <td className="px-4 py-2.5 font-medium text-foreground">{row.field}</td>
                  <td className="px-4 py-2.5 text-foreground/85">{row.module}</td>
                  <td className="px-4 py-2.5 text-muted-foreground">{row.precedence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardBody>
      </Card>

      <ConductedQuizzesPanel
        listEndpoint="/super-admin/conducted-quizzes"
        resultsEndpointBase="/super-admin/conducted-quizzes"
        title="All Platform Conducted Quizzes"
        subtitle="Includes institution-scoped and global quizzes with attempt and report counts."
        showInstitution
      />

      <ExcelAssessmentsPanel
        endpoint="/super-admin/excel-assessments"
        title="Imported Excel Assessment Records"
        subtitle="Platform-wide semester Excel assessment records across all institutions and sections."
        showInstitution
      />
    </div>
  );
}
