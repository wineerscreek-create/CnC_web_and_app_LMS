'use client';

import * as React from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Lock,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  PrivacyPolicyModal,
  type PrivacyConsentRecord,
} from '@/components/privacy/PrivacyPolicyModal';

interface QuotaInfo {
  authenticated: boolean;
  limit: number | null;
  used: number;
  remaining: number | null;
  requiresLogin: boolean;
  resetWindowSeconds: number;
}

const TARGET_ROLES = [
  { key: 'senior-python-backend', label: 'Backend Python Engineer' },
  { key: 'fullstack-web', label: 'Full-Stack Web Developer' },
  { key: 'frontend-react', label: 'Frontend React Engineer' },
  { key: 'data-science-ai', label: 'Data Scientist / AI Engineer' },
  { key: 'devops-cloud', label: 'Cloud & DevOps Engineer' },
  { key: 'cyber-security', label: 'Cybersecurity Analyst' },
];

export function PublicResumeAnalyzer() {
  const [file, setFile] = React.useState<File | null>(null);
  const [targetRole, setTargetRole] = React.useState('senior-python-backend');
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [requiresLogin, setRequiresLogin] = React.useState(false);
  const [analysis, setAnalysis] = React.useState<any>(null);
  const [quota, setQuota] = React.useState<QuotaInfo | null>(null);
  const [privacyOpen, setPrivacyOpen] = React.useState(false);
  const [consent, setConsent] = React.useState<PrivacyConsentRecord | null>(null);

  React.useEffect(() => {
    fetch('/api/v1/services/public/resume-quota')
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        if (j?.data) {
          setQuota(j.data);
          setRequiresLogin(Boolean(j.data.requiresLogin));
        }
      })
      .catch(() => {});
  }, []);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!file) {
      setError('Please choose a PDF, DOCX, or TXT resume file.');
      return;
    }
    if (requiresLogin) return;

    setLoading(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(
        `/api/v1/services/public/resume-analyze?targetRole=${encodeURIComponent(targetRole)}`,
        { method: 'POST', body: fd },
      );
      const json = await res.json().catch(() => ({}));
      if (res.status === 429) {
        setRequiresLogin(true);
        setQuota((prev) => ({
          authenticated: false,
          limit: 3,
          used: 3,
          remaining: 0,
          requiresLogin: true,
          resetWindowSeconds: prev?.resetWindowSeconds ?? 86400,
        }));
        setError(json?.error?.message || 'You have used all 3 free resume analyses. Please log in to continue.');
        return;
      }
      if (!res.ok) {
        setError(json?.error?.message || 'Could not analyze this resume file. Please check the file format and try again.');
        return;
      }
      setAnalysis(json?.data?.analysis ?? null);
      if (json?.data?.quota) {
        setQuota(json.data.quota);
        setRequiresLogin(Boolean(json.data.quota.requiresLogin));
      }
    } catch {
      setError('Network error while analyzing your resume. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section id="resume-analyzer" className="px-6">
      <div className="mx-auto max-w-[1240px] rounded-3xl border border-border bg-card p-6 sm:p-10 shadow-card">
        <div className="grid gap-8 lg:grid-cols-[1.05fr_0.95fr]">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-accent/15 border border-accent/30 px-3 py-1 text-xs font-bold text-heading">
              <Sparkles className="size-3.5 text-accent" /> Free Public Tool · No Login Needed
            </div>
            <h2 className="font-heading text-2xl sm:text-3xl font-extrabold text-heading">
              ATS Resume Analyzer
            </h2>
            <p className="text-sm text-muted-foreground leading-relaxed">
              Upload your resume to get instant keyword match feedback, missing sections, and role-grounded improvement tips. Files are processed strictly in memory and discarded immediately after analysis.
            </p>

            {/* Quota Badge */}
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {quota?.authenticated ? (
                <Badge tone="success">Signed in · Unlimited analyses</Badge>
              ) : (
                <Badge tone={requiresLogin ? 'danger' : 'info'}>
                  {quota?.remaining != null
                    ? `${quota.remaining} of ${quota.limit ?? 3} free analyses left (24h window)`
                    : 'Up to 3 free analyses per 24 hours'}
                </Badge>
              )}
              <button
                type="button"
                onClick={() => setPrivacyOpen(true)}
                className="inline-flex items-center gap-1 font-semibold text-primary hover:underline cursor-pointer"
              >
                <ShieldCheck className="size-3.5" />
                {consent ? 'Privacy Policy Reviewed' : 'Read Privacy Policy'}
              </button>
            </div>

            <form onSubmit={handleAnalyze} className="space-y-4 pt-2">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold text-foreground">
                  <span>Target Role</span>
                  <select
                    value={targetRole}
                    onChange={(e) => setTargetRole(e.target.value)}
                    className="w-full rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground"
                  >
                    {TARGET_ROLES.map((r) => (
                      <option key={r.key} value={r.key}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="space-y-1 text-xs font-semibold text-foreground">
                  <span>Resume File (PDF, DOCX, TXT · max 5 MB)</span>
                  <input
                    type="file"
                    accept=".pdf,.docx,.txt"
                    onChange={(e) => {
                      setFile(e.target.files?.[0] || null);
                      setError(null);
                    }}
                    className="w-full rounded-xl border border-border bg-background px-3 py-1.5 text-xs text-foreground file:mr-2 file:rounded-lg file:border-0 file:bg-muted file:px-2.5 file:py-1 file:text-xs file:font-semibold"
                  />
                </label>
              </div>

              {error && (
                <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300 flex items-start gap-2">
                  <AlertTriangle className="size-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              {requiresLogin ? (
                <div className="rounded-2xl border border-accent/40 bg-accent/10 p-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-foreground">
                    <p className="font-bold flex items-center gap-1.5">
                      <Lock className="size-3.5 text-accent" /> Login required for additional analyses
                    </p>
                    <p className="text-muted-foreground mt-0.5">
                      You have used all 3 free anonymous analyses in this 24-hour window.
                    </p>
                  </div>
                  <Button asChild variant="primary" size="sm" className="rounded-xl">
                    <Link href="/login?next=/#resume-analyzer">Sign In to Continue</Link>
                  </Button>
                </div>
              ) : (
                <Button
                  type="submit"
                  variant="primary"
                  size="md"
                  loading={loading}
                  className="rounded-xl font-bold"
                >
                  <Upload className="size-4 mr-1.5" />
                  Analyze Resume Free
                </Button>
              )}
            </form>
          </div>

          {/* Analysis Result Card */}
          <div className="rounded-2xl border border-border bg-muted/30 p-5 flex flex-col justify-center">
            {!analysis ? (
              <div className="text-center py-8 space-y-2">
                <FileText className="size-10 mx-auto text-muted-foreground/60" />
                <p className="text-sm font-bold text-heading">Instant ATS Feedback</p>
                <p className="text-xs text-muted-foreground max-w-xs mx-auto">
                  Upload a resume on the left to inspect your match score, detected sections, matched skills, and missing keywords.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                      {analysis.targetRoleTitle || 'ATS Match Score'}
                    </p>
                    <p className="text-3xl font-extrabold font-mono text-heading">
                      {analysis.overallScore ?? 0}
                      <span className="text-sm font-medium text-muted-foreground"> / 100</span>
                    </p>
                  </div>
                  <Badge tone={analysis.overallScore >= 70 ? 'success' : analysis.overallScore >= 45 ? 'amber' : 'danger'}>
                    {analysis.matchLevel || 'Reviewed'}
                  </Badge>
                </div>

                {Array.isArray(analysis.matchedSkills) && analysis.matchedSkills.length > 0 && (
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-1.5">
                      Matched Skills
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {analysis.matchedSkills.slice(0, 12).map((s: string) => (
                        <span key={s} className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                          <CheckCircle2 className="size-3" /> {s}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {Array.isArray(analysis.missingSkills) && analysis.missingSkills.length > 0 && (
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-1.5">
                      Missing / Recommended Keywords
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {analysis.missingSkills.slice(0, 10).map((s: string) => (
                        <span key={s} className="rounded-lg bg-amber-500/10 border border-amber-500/20 px-2 py-0.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                          {s}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {analysis.critique && (
                  <p className="text-xs text-muted-foreground leading-relaxed">{analysis.critique}</p>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      <PrivacyPolicyModal
        open={privacyOpen}
        onClose={() => setPrivacyOpen(false)}
        onAccept={(rec) => setConsent(rec)}
      />
    </section>
  );
}
