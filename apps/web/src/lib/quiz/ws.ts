/**
 * WebSocket URL for real-time assessment proctoring and monitoring.
 * See getWsUrl in '@/lib/ws-url' for how the backend address is chosen.
 */
import { getWsUrl } from '@/lib/ws-url';

export function getAssessmentWsUrl(quizId: string): string {
  return getWsUrl(`/assessments/${quizId}/ws`);
}
