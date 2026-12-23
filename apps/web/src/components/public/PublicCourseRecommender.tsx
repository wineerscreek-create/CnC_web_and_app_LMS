'use client';

import * as React from 'react';
import Link from 'next/link';
import { ArrowRight, BookOpen, Clock, Compass, Sparkles } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

const EDUCATION_LEVELS = [
  'High School / Diploma',
  'Undergraduate Student',
  'Graduate / Postgraduate',
  'Working Professional',
];

const INTEREST_FIELDS = [
  'Software Development',
  'Data Science',
  'Artificial Intelligence',
  'Cybersecurity',
  'Cloud Computing',
  'Digital Marketing',
  'Business and Management',
  'Other',
];

const SKILL_LEVELS = ['Beginner', 'Intermediate', 'Advanced'];

const GOALS = [
  'Get a job',
  'Improve existing skills',
  'Prepare for interviews',
  'Change career',
  'Learn for personal interest',
];

const WEEKLY_HOURS = ['2–4 hours', '5–7 hours', '8–10 hours', '10+ hours'];
const LEARNING_FORMATS = ['Self-paced', 'Live sessions', 'Hands-on practice', 'Mixed'];
const DURATIONS = ['Under 2 weeks', '2–4 weeks', '1–2 months', 'Flexible'];

export function PublicCourseRecommender() {
  const [educationLevel, setEducationLevel] = React.useState(EDUCATION_LEVELS[1]);
  const [interestField, setInterestField] = React.useState(INTEREST_FIELDS[0]);
  const [otherInterest, setOtherInterest] = React.useState('');
  const [skillLevel, setSkillLevel] = React.useState(SKILL_LEVELS[0]);
  const [goal, setGoal] = React.useState(GOALS[0]);
  const [weeklyHours, setWeeklyHours] = React.useState(WEEKLY_HOURS[1]);
  const [learningFormat, setLearningFormat] = React.useState(LEARNING_FORMATS[3]);
  const [duration, setDuration] = React.useState(DURATIONS[1]);

  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [submitted, setSubmitted] = React.useState(false);
  const [recommendations, setRecommendations] = React.useState<any[]>([]);
  const [emptyMessage, setEmptyMessage] = React.useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (interestField === 'Other' && !otherInterest.trim()) {
      setError('Please tell us briefly which field interests you.');
      return;
    }

    setLoading(true);
    try {
      const res = await fetch('/api/v1/services/public/course-recommendations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          educationLevel,
          interestField,
          otherInterest: interestField === 'Other' ? otherInterest.trim() : undefined,
          skillLevel,
          goal,
          weeklyHours,
          learningFormat,
          duration,
        }),
      });
      const json = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(json?.error?.message || 'Could not load recommendations right now. Please try again.');
        return;
      }
      setRecommendations(json?.data?.recommendations || []);
      setEmptyMessage(json?.data?.emptyMessage || null);
      setSubmitted(true);
    } catch {
      setError('Network error while generating recommendations.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section id="course-recommendation" className="px-6">
      <div className="mx-auto max-w-[1240px] rounded-3xl border border-border bg-card p-6 sm:p-10 shadow-card">
        <div className="flex flex-wrap items-end justify-between gap-4 pb-6 border-b border-border">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-3 py-1 text-xs font-bold text-primary">
              <Compass className="size-3.5" /> No Login Required · Answers Not Stored
            </div>
            <h2 className="mt-2 font-heading text-2xl sm:text-3xl font-extrabold text-heading">
              Find Your Recommended Courses
            </h2>
            <p className="mt-1.5 text-sm text-muted-foreground">
              Answer a few quick questions to get real platform course recommendations tailored to your goals. We never save your answers or ask for contact details.
            </p>
          </div>
          <Button asChild variant="secondary" size="sm" className="rounded-xl">
            <Link href="/courses">Browse Full Catalog</Link>
          </Button>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>1. Education level</span>
            <select value={educationLevel} onChange={(e) => setEducationLevel(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {EDUCATION_LEVELS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>2. Field of interest</span>
            <select value={interestField} onChange={(e) => setInterestField(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {INTEREST_FIELDS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>3. Current skill level</span>
            <select value={skillLevel} onChange={(e) => setSkillLevel(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {SKILL_LEVELS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>4. Main goal</span>
            <select value={goal} onChange={(e) => setGoal(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {GOALS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          {interestField === 'Other' && (
            <label className="space-y-1 text-xs font-semibold text-foreground sm:col-span-2">
              <span>Please specify your interest</span>
              <input
                type="text"
                value={otherInterest}
                onChange={(e) => setOtherInterest(e.target.value)}
                placeholder="e.g., Public speaking, UX design, Finance"
                className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs"
              />
            </label>
          )}

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>5. Weekly time</span>
            <select value={weeklyHours} onChange={(e) => setWeeklyHours(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {WEEKLY_HOURS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>6. Preferred format</span>
            <select value={learningFormat} onChange={(e) => setLearningFormat(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {LEARNING_FORMATS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <label className="space-y-1 text-xs font-semibold text-foreground">
            <span>7. Preferred duration</span>
            <select value={duration} onChange={(e) => setDuration(e.target.value)} className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs">
              {DURATIONS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>

          <div className="flex items-end">
            <Button type="submit" variant="primary" size="md" loading={loading} className="w-full rounded-xl font-bold">
              <Sparkles className="size-4 mr-1.5" />
              Get Recommendations
            </Button>
          </div>
        </form>

        {error && (
          <p className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </p>
        )}

        {submitted && (
          <div className="mt-6 pt-6 border-t border-border">
            {recommendations.length === 0 ? (
              <div className="rounded-2xl border border-border bg-muted/40 p-6 text-center">
                <BookOpen className="size-8 mx-auto text-muted-foreground mb-2" />
                <p className="text-sm font-semibold text-heading">
                  {emptyMessage || 'No closely matching published courses found right now.'}
                </p>
                <Button asChild variant="secondary" size="sm" className="mt-3 rounded-xl">
                  <Link href="/courses">Explore All Courses</Link>
                </Button>
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {recommendations.map((c) => (
                  <div key={c.id} className="flex flex-col rounded-2xl border border-border bg-muted/20 p-4">
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone="info">Platform Course</Badge>
                      <span className="text-[11px] font-semibold text-muted-foreground">
                        {c.difficulty}
                      </span>
                    </div>
                    <h3 className="mt-3 text-sm font-bold text-heading line-clamp-2">{c.title}</h3>
                    <p className="mt-1.5 text-xs text-muted-foreground line-clamp-2">{c.description}</p>
                    {c.durationHours != null && (
                      <p className="mt-2 text-[11px] text-muted-foreground flex items-center gap-1">
                        <Clock className="size-3" /> {c.durationHours} hours
                      </p>
                    )}
                    <ul className="mt-2.5 space-y-1 text-[11px] text-foreground/80">
                      {(c.reasons || []).slice(0, 2).map((r: string) => (
                        <li key={r}>• {r}</li>
                      ))}
                    </ul>
                    <div className="mt-auto pt-3">
                      <Button asChild variant="secondary" size="sm" className="w-full rounded-xl">
                        <Link href={c.href}>
                          View Course <ArrowRight className="size-3.5 ml-1" />
                        </Link>
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
