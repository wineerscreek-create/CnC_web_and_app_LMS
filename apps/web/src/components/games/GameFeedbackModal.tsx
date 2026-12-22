'use client';

import * as React from 'react';
import { CheckCircle2, MessageSquare, Send, Star } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';

interface GameFeedbackModalProps {
  gameId: string;
  attemptId: string;
  className?: string;
}

/**
 * Optional, user-initiated feedback icon + dialog for assigned games.
 * NEVER auto-opens as a popup.
 */
export function GameFeedbackModal({ gameId, attemptId, className }: GameFeedbackModalProps) {
  const [open, setOpen] = React.useState(false);
  const [submitted, setSubmitted] = React.useState(false);
  const [overallRating, setOverallRating] = React.useState(0);
  const [questionQualityRating, setQuestionQualityRating] = React.useState(0);
  const [difficulty, setDifficulty] = React.useState<'Easy' | 'Moderate' | 'Difficult' | ''>('');
  const [timeManagement, setTimeManagement] = React.useState<'Sufficient' | 'Insufficient' | ''>('');
  const [writtenFeedback, setWrittenFeedback] = React.useState('');
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (!gameId || !attemptId) return;
    let cancelled = false;
    api
      .get<any>(`/student/games/${gameId}/feedback`, { attempt_id: attemptId })
      .then((res) => {
        const fb = res?.data;
        if (!cancelled && fb) {
          setSubmitted(true);
          setOverallRating(fb.overallRating || 0);
          setQuestionQualityRating(fb.questionQualityRating || 0);
          setDifficulty(fb.difficulty || '');
          setTimeManagement(fb.timeManagement || '');
          setWrittenFeedback(fb.writtenFeedback || '');
        }
      })
      .catch(() => {
        // Optional feedback lookup failure should never interrupt gameplay
      });
    return () => {
      cancelled = true;
    };
  }, [gameId, attemptId]);

  if (!gameId || !attemptId) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (overallRating < 1 || questionQualityRating < 1 || !difficulty || !timeManagement) {
      toast.error('Please complete the ratings, difficulty, and time management fields.');
      return;
    }
    setSaving(true);
    try {
      await api.post(`/student/games/${gameId}/feedback`, {
        attempt_id: attemptId,
        overall_rating: overallRating,
        question_quality_rating: questionQualityRating,
        difficulty,
        time_management: timeManagement,
        written_feedback: writtenFeedback.trim() || undefined,
      });
      setSubmitted(true);
      setOpen(false);
      toast.success('Thank you! Your optional feedback has been saved.');
    } catch (err: any) {
      toast.error(err?.data?.message || err?.message || 'Could not submit feedback.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={submitted ? 'View or edit your feedback' : 'Optional game feedback'}
        aria-label="Game feedback"
        className={cn(
          'relative inline-flex items-center gap-1.5 rounded-lg border border-border bg-card/90 px-2.5 py-1.5 text-xs font-semibold text-foreground shadow-sm transition-colors hover:border-primary/50 hover:text-primary',
          className
        )}
      >
        <MessageSquare className="size-3.5" />
        <span className="hidden sm:inline">{submitted ? 'Feedback Sent' : 'Feedback'}</span>
        {submitted && (
          <CheckCircle2 className="size-3.5 text-emerald-500" />
        )}
      </button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Optional Game Feedback</DialogTitle>
            <DialogDescription>
              Share your experience for this attempt. Submitting feedback is completely optional.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit} className="space-y-4 pt-2">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Overall Experience *</label>
              <div className="flex items-center gap-1">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setOverallRating(n)}
                    className="p-1 transition-transform hover:scale-110"
                    aria-label={`Rate overall ${n} star${n > 1 ? 's' : ''}`}
                  >
                    <Star
                      className={cn(
                        'size-6',
                        n <= overallRating ? 'fill-amber-400 text-amber-400' : 'text-muted-foreground/40'
                      )}
                    />
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Question Quality *</label>
              <div className="flex items-center gap-1">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setQuestionQualityRating(n)}
                    className="p-1 transition-transform hover:scale-110"
                    aria-label={`Rate quality ${n} star${n > 1 ? 's' : ''}`}
                  >
                    <Star
                      className={cn(
                        'size-6',
                        n <= questionQualityRating ? 'fill-primary text-primary' : 'text-muted-foreground/40'
                      )}
                    />
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground">Difficulty *</label>
                <div className="flex flex-col gap-1.5">
                  {(['Easy', 'Moderate', 'Difficult'] as const).map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => setDifficulty(opt)}
                      className={cn(
                        'rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors',
                        difficulty === opt
                          ? 'border-primary bg-primary/10 text-primary'
                          : 'border-border bg-card text-muted-foreground hover:text-foreground'
                      )}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground">Time Management *</label>
                <div className="flex flex-col gap-1.5">
                  {(['Sufficient', 'Insufficient'] as const).map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => setTimeManagement(opt)}
                      className={cn(
                        'rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors',
                        timeManagement === opt
                          ? 'border-primary bg-primary/10 text-primary'
                          : 'border-border bg-card text-muted-foreground hover:text-foreground'
                      )}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Comments (Optional)</label>
              <textarea
                rows={3}
                maxLength={2000}
                value={writtenFeedback}
                onChange={(e) => setWrittenFeedback(e.target.value)}
                placeholder="Any suggestions or thoughts on this game..."
                className="w-full rounded-lg border border-input bg-card px-3 py-2 text-xs"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-border">
              <Button type="button" variant="secondary" size="sm" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={saving}>
                <Send className="mr-1.5 size-3.5" />
                {saving ? 'Saving...' : submitted ? 'Update Feedback' : 'Submit Feedback'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
