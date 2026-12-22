import { render, screen } from '@testing-library/react';
import * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockUseApi = vi.fn();

vi.mock('@/hooks/useApi', () => ({
  useApi: (...args: any[]) => mockUseApi(...args),
}));

vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: any) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

import GamesPage from './page';

describe('Student Games Page', () => {
  beforeEach(() => {
    mockUseApi.mockReset();
  });

  it('shows empty state and "Not ranked yet" when no games are assigned or ranked', () => {
    mockUseApi.mockReturnValue({
      data: {
        games: [],
        categories: [],
        totalPlayed: 0,
        xp: { total: 0, level: 1, levelFloor: 0, levelCeiling: 500 },
        streak: { days: 0 },
        weeklyQuest: { earned: 0, target: 500, percent: 0, endsAt: '2026-12-28T00:00:00Z' },
        badges: [],
        rankings: {
          metricLabel: 'Assigned Game XP',
          batch: { rank: null, xp: null, bestScore: null, available: false },
          college: { rank: null, xp: null, bestScore: null, available: false },
          global: { rank: null, xp: null, bestScore: null, available: false },
        },
        leaderboard: [],
      },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });

    render(<GamesPage />);

    expect(
      screen.getByText('No games have been assigned to your batch yet.'),
    ).toBeInTheDocument();

    expect(screen.getByTestId('ranking-card-batch')).toHaveTextContent('Batch Rank');
    expect(screen.getByTestId('ranking-card-college')).toHaveTextContent('College Rank');
    expect(screen.getByTestId('ranking-card-global')).toHaveTextContent('Global Rank');
    expect(screen.getAllByText('Not ranked yet')).toHaveLength(3);
    expect(screen.queryByText('Cohort Standings')).not.toBeInTheDocument();
  });

  it('renders only assigned games with status states and student own rankings without peer leaderboard', () => {
    mockUseApi.mockReturnValue({
      data: {
        games: [
          {
            id: 'g1',
            assignmentId: 'asgn-1',
            code: 'email-escape',
            title: 'Email Escape',
            description: 'Active game',
            category: 'Cyber',
            assignmentStatus: 'ACTIVE',
            canPlay: true,
            hasInProgress: false,
            attemptsRemaining: 2,
            attempts: 1,
            bestScore: 85,
            xpReward: 150,
            durationMinutes: 10,
            skills: ['COM01'],
            assignment: {
              id: 'asgn-1',
              status: 'ACTIVE',
              startDate: '2026-12-20T00:00:00Z',
              deadline: '2026-12-30T00:00:00Z',
              maxAttempts: 3,
            },
          },
          {
            id: 'g2',
            assignmentId: 'asgn-2',
            code: 'read-escape',
            title: 'Read Escape',
            description: 'Upcoming game',
            category: 'Reading',
            assignmentStatus: 'SCHEDULED',
            canPlay: false,
            hasInProgress: false,
            attemptsRemaining: 3,
            attempts: 0,
            bestScore: null,
            xpReward: 120,
            durationMinutes: 10,
            skills: ['COM04'],
            assignment: {
              id: 'asgn-2',
              status: 'SCHEDULED',
              startDate: '2027-01-05T00:00:00Z',
              deadline: '2027-01-15T00:00:00Z',
              maxAttempts: 3,
            },
          },
          {
            id: 'g3',
            assignmentId: 'asgn-3',
            code: 'inbox-rescue',
            title: 'Inbox Rescue',
            description: 'Ended game',
            category: 'Support',
            assignmentStatus: 'ENDED',
            canPlay: false,
            hasInProgress: false,
            attemptsRemaining: 0,
            attempts: 1,
            bestScore: 92,
            xpReward: 100,
            durationMinutes: 10,
            skills: ['PRB01'],
            assignment: {
              id: 'asgn-3',
              status: 'ENDED',
              startDate: '2026-12-01T00:00:00Z',
              deadline: '2026-12-10T00:00:00Z',
              maxAttempts: 3,
            },
          },
        ],
        categories: ['Cyber', 'Reading', 'Support'],
        totalPlayed: 2,
        xp: { total: 450, level: 1, levelFloor: 0, levelCeiling: 500 },
        streak: { days: 3 },
        weeklyQuest: { earned: 200, target: 500, percent: 40, endsAt: '2026-12-28T00:00:00Z' },
        badges: [],
        rankings: {
          metricLabel: 'Assigned Game XP',
          batch: { rank: 5, xp: 450, bestScore: 92, available: true },
          college: { rank: 28, xp: 450, bestScore: 92, available: true },
          global: { rank: 142, xp: 450, bestScore: 92, available: true },
        },
        leaderboard: [],
      },
      loading: false,
      error: null,
      refetch: vi.fn(),
    });

    render(<GamesPage />);

    // Three separate ranking cards
    expect(screen.getByTestId('ranking-card-batch')).toHaveTextContent('#5');
    expect(screen.getByTestId('ranking-card-college')).toHaveTextContent('#28');
    expect(screen.getByTestId('ranking-card-global')).toHaveTextContent('#142');
    expect(screen.queryByText('Cohort Standings')).not.toBeInTheDocument();

    // Active game links with assignmentId
    const launchLink = screen.getByRole('link', { name: /Launch Game/i });
    expect(launchLink).toHaveAttribute('href', '/student/games/email-escape/play?assignmentId=asgn-1');

    // Scheduled & Ended games are disabled
    expect(screen.getByRole('button', { name: /Upcoming/i })).toBeDisabled();
    expect(screen.getByRole('button', { name: /Assignment Ended/i })).toBeDisabled();

    // Historical score on Ended game is preserved
    expect(screen.getByText('92')).toBeInTheDocument();
  });
});
