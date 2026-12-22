'use client';

import * as React from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { GameRunner } from '@/components/games/GameRunner';

function GamePlayInner() {
  const params = useParams<{ gameId: string }>();
  const searchParams = useSearchParams();
  const gameId = params?.gameId;
  const assignmentId = searchParams?.get('assignmentId') || undefined;

  if (!gameId) {
    return (
      <div className="min-h-[400px] flex items-center justify-center p-8 text-center">
        <p className="text-sm font-semibold text-muted-foreground">Loading game session...</p>
      </div>
    );
  }

  return (
    <div className="w-full min-h-[calc(100vh-5rem)] py-4 sm:py-6 px-2 sm:px-4">
      <GameRunner gameId={gameId} assignmentId={assignmentId} />
    </div>
  );
}

export default function GamePlayPage() {
  return (
    <React.Suspense
      fallback={
        <div className="min-h-[400px] flex items-center justify-center p-8 text-center">
          <p className="text-sm font-semibold text-muted-foreground">Loading game session...</p>
        </div>
      }
    >
      <GamePlayInner />
    </React.Suspense>
  );
}
