import { fireEvent, render, screen } from '@testing-library/react';
import * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SemesterLifecyclePanel } from './SemesterLifecyclePanel';

const mockUseApi = vi.fn();

vi.mock('@/hooks/useApi', () => ({
  useApi: (...args: unknown[]) => mockUseApi(...args),
}));

vi.mock('sonner', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}));

function queryResult(data: unknown) {
  return {
    data,
    error: null,
    loading: false,
    initialLoading: false,
    isFromCache: false,
    lastSyncedAt: null,
    isOffline: false,
    refetch: vi.fn(),
  };
}

describe('SemesterLifecyclePanel', () => {
  beforeEach(() => {
    mockUseApi.mockReset();
    mockUseApi.mockImplementation((path: string) => {
      if (path === '/semester-lifecycle/schedules') {
        return queryResult([
          {
            id: 'schedule-current',
            courseId: 'course-current',
            semesterNumber: 2,
            scopeType: 'COURSE',
            startDate: '2026-01-10',
            endDate: '2026-06-10',
            status: 'ACTIVE',
            effectiveStatus: 'ACTIVE',
            feeRequired: true,
            feeAmount: 3000,
          },
          {
            id: 'schedule-other',
            courseId: 'course-other',
            semesterNumber: 1,
            scopeType: 'COURSE',
            effectiveStatus: 'DRAFT',
          },
        ]);
      }
      return queryResult([
        {
          id: 'event-current',
          courseId: 'course-current',
          action: 'UPGRADED',
          fromSemester: 1,
          toSemester: 2,
        },
        {
          id: 'event-other',
          courseId: 'course-other',
          action: 'OTHER_COURSE_EVENT',
        },
      ]);
    });
  });

  it('limits schedule periods, removes the course selector, and scopes rows to the route course', () => {
    render(
      <SemesterLifecyclePanel
        courseId="course-current"
        totalPeriods={2}
        periodLabel="Module"
      />,
    );

    const periodSelect = screen.getByRole('combobox', {
      name: /^module \(1–2\)/i,
    }) as HTMLSelectElement;
    expect([...periodSelect.options].map((option) => option.value)).toEqual(['1', '2']);
    expect(screen.queryByLabelText(/^course$/i)).not.toBeInTheDocument();

    const schedulesTable = screen.getAllByRole('table')[0];
    expect(schedulesTable).toHaveTextContent('Module 2');
    expect(schedulesTable).not.toHaveTextContent('Module 1');
    expect(screen.getByText('UPGRADED')).toBeInTheDocument();
    expect(screen.queryByText('OTHER_COURSE_EVENT')).not.toBeInTheDocument();

    expect(mockUseApi).toHaveBeenCalledWith(
      '/semester-lifecycle/schedules',
      { courseId: 'course-current' },
    );
  });

  it('loads a matching schedule into the form when editing', () => {
    render(<SemesterLifecyclePanel courseId="course-current" totalPeriods={2} />);

    fireEvent.click(screen.getByRole('button', { name: /edit/i }));

    expect((screen.getByLabelText('Start Date') as HTMLInputElement).value).toBe('2026-01-10');
    expect((screen.getByLabelText('End Date / Deadline') as HTMLInputElement).value).toBe('2026-06-10');
    expect((screen.getByLabelText('Semester Fee (INR)') as HTMLInputElement).value).toBe('3000');
    expect(screen.getByText(/clear edit \(semester 2/i)).toBeInTheDocument();
  });
});
