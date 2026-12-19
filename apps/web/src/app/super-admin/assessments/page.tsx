'use client';

import { ExcelAssessmentsPanel } from '@/components/assessment/ExcelAssessmentsPanel';
import { ConductedQuizzesPanel } from '@/components/quiz/ConductedQuizzesPanel';
import { PageHeader } from '@/components/shared/page-header';

export default function SuperAdminAssessmentsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Conducted Quizzes & Assessments"
        description="Platform-wide conducted quizzes, attempts, and assessment report coverage across institutions."
      />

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
