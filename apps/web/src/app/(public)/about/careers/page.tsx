'use client';

import * as React from 'react';
import { Briefcase, Calendar, MapPin, Search, Send, Upload } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api, ApiError } from '@/lib/api';

export default function CareersPage() {
  const jobsQuery = useApi<any[]>('/careers/jobs');
  const [selectedJob, setSelectedJob] = React.useState<any>(null);

  const [candidateName, setCandidateName] = React.useState('');
  const [candidateEmail, setCandidateEmail] = React.useState('');
  const [phone, setPhone] = React.useState('');
  const [portfolioUrl, setPortfolioUrl] = React.useState('');
  const [experienceYears, setExperienceYears] = React.useState('0');
  const [coverLetter, setCoverLetter] = React.useState('');
  const [resumeFile, setResumeFile] = React.useState<File | null>(null);
  const [applying, setApplying] = React.useState(false);
  const [trackingResult, setTrackingResult] = React.useState<string | null>(null);

  const [trackCode, setTrackCode] = React.useState('');
  const [trackEmail, setTrackEmail] = React.useState('');
  const [trackedApp, setTrackedApp] = React.useState<any>(null);

  async function handleApply(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedJob || !resumeFile) {
      toast.error('Please attach your resume (PDF, DOC, or DOCX).');
      return;
    }
    setApplying(true);
    try {
      const form = new FormData();
      form.append('candidateName', candidateName);
      form.append('candidateEmail', candidateEmail);
      if (phone) form.append('phone', phone);
      if (portfolioUrl) form.append('portfolioUrl', portfolioUrl);
      if (coverLetter) form.append('coverLetter', coverLetter);
      form.append('experienceYears', experienceYears || '0');
      form.append('resume', resumeFile);

      const res = await api.upload<any>(`/careers/jobs/${selectedJob.id}/apply`, form);
      const code = res?.data?.trackingCode;
      setTrackingResult(code || null);
      toast.success(`Application submitted${code ? ` (${code})` : ''}`);
      setSelectedJob(null);
      setResumeFile(null);
      setCoverLetter('');
    } catch (err) {
      toast.error((err as ApiError).message || 'Application submission failed.');
    } finally {
      setApplying(false);
    }
  }

  async function handleTrack(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await api.get<any>('/careers/applications/track', {
        trackingCode: trackCode,
        email: trackEmail,
      });
      setTrackedApp(res?.data ?? res);
    } catch (err) {
      setTrackedApp(null);
      toast.error((err as ApiError).message || 'Application not found.');
    }
  }

  const jobs = Array.isArray(jobsQuery.data) ? jobsQuery.data : [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-12 space-y-8">
      <div>
        <span className="text-xs font-bold uppercase tracking-wider text-primary">About Us · Careers</span>
        <h1 className="mt-1 font-heading text-3xl sm:text-4xl font-bold text-heading">
          Join the SkillSharp Team
        </h1>
        <p className="mt-2 text-sm text-muted-foreground max-w-2xl">
          Explore open positions across engineering, employability training, curriculum design, and operations.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-4">
          {jobsQuery.loading ? (
            <Card className="p-6 text-sm text-muted-foreground">Loading open positions...</Card>
          ) : jobs.length === 0 ? (
            <Card className="p-8 text-center text-sm text-muted-foreground">
              No open positions are currently listed. Check back soon for new opportunities.
            </Card>
          ) : (
            jobs.map((job) => (
              <Card key={job.id} className="border-border bg-card shadow-card">
                <CardHeader className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
                  <div>
                    <CardTitle className="text-lg">{job.title}</CardTitle>
                    <CardSubtitle className="mt-1 flex flex-wrap items-center gap-3 text-xs">
                      <span className="inline-flex items-center gap-1">
                        <Briefcase className="size-3.5" /> {job.department} · {job.employment_type}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="size-3.5" /> {job.location}
                      </span>
                      {job.application_deadline && (
                        <span className="inline-flex items-center gap-1">
                          <Calendar className="size-3.5" /> Apply by {job.application_deadline}
                        </span>
                      )}
                    </CardSubtitle>
                  </div>
                  <Button size="sm" onClick={() => setSelectedJob(job)}>
                    Apply Now
                  </Button>
                </CardHeader>
                <CardBody className="space-y-3 text-sm">
                  <p className="text-muted-foreground whitespace-pre-line">{job.description}</p>
                  {job.eligibility_criteria && (
                    <p className="text-xs text-foreground">
                      <strong>Eligibility:</strong> {job.eligibility_criteria}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    {(job.required_skills || []).map((skill: string) => (
                      <span
                        key={skill}
                        className="rounded-md border border-border bg-muted/40 px-2 py-0.5 text-[11px] font-medium"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                </CardBody>
              </Card>
            ))
          )}

          {trackingResult && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs">
              Application received! Save your tracking code: <strong className="font-mono">{trackingResult}</strong>
            </div>
          )}

          {selectedJob && (
            <Card className="border-primary/40 bg-card shadow-card">
              <CardHeader className="flex flex-row items-center justify-between">
                <div>
                  <CardTitle>Apply for {selectedJob.title}</CardTitle>
                  <CardSubtitle>{selectedJob.department} · {selectedJob.location}</CardSubtitle>
                </div>
                <Button variant="ghost" size="sm" onClick={() => setSelectedJob(null)}>
                  Cancel
                </Button>
              </CardHeader>
              <CardBody>
                <form onSubmit={handleApply} className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <input
                      required
                      placeholder="Full Name *"
                      value={candidateName}
                      onChange={(e) => setCandidateName(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                    />
                    <input
                      required
                      type="email"
                      placeholder="Email Address *"
                      value={candidateEmail}
                      onChange={(e) => setCandidateEmail(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                    />
                    <input
                      placeholder="Phone"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                    />
                    <input
                      type="number"
                      step="0.5"
                      min="0"
                      placeholder="Experience (Years)"
                      value={experienceYears}
                      onChange={(e) => setExperienceYears(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                    />
                  </div>
                  <input
                    placeholder="Portfolio / LinkedIn URL"
                    value={portfolioUrl}
                    onChange={(e) => setPortfolioUrl(e.target.value)}
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                  <textarea
                    rows={3}
                    placeholder="Cover Letter / Statement of Purpose"
                    value={coverLetter}
                    onChange={(e) => setCoverLetter(e.target.value)}
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-border p-3 text-xs">
                    <Upload className="size-4 text-primary" />
                    <span>{resumeFile ? resumeFile.name : 'Upload Resume (PDF, DOC, DOCX — max 10 MB) *'}</span>
                    <input
                      type="file"
                      accept=".pdf,.doc,.docx"
                      className="hidden"
                      onChange={(e) => setResumeFile(e.target.files?.[0] || null)}
                    />
                  </label>
                  <Button type="submit" disabled={applying}>
                    <Send className="mr-1.5 size-3.5" />
                    {applying ? 'Submitting...' : 'Submit Application'}
                  </Button>
                </form>
              </CardBody>
            </Card>
          )}
        </div>

        <Card className="h-fit border-border bg-card shadow-card">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Search className="size-4 text-primary" />
              Track Application
            </CardTitle>
            <CardSubtitle>Check your recruitment stage &amp; interviews</CardSubtitle>
          </CardHeader>
          <CardBody className="space-y-4">
            <form onSubmit={handleTrack} className="space-y-3">
              <input
                required
                placeholder="Tracking Code (APP-...)"
                value={trackCode}
                onChange={(e) => setTrackCode(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
              />
              <input
                required
                type="email"
                placeholder="Candidate Email"
                value={trackEmail}
                onChange={(e) => setTrackEmail(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
              />
              <Button type="submit" variant="secondary" className="w-full">
                Check Status
              </Button>
            </form>

            {trackedApp && (
              <div className="rounded-lg border border-border bg-muted/30 p-3 text-xs space-y-1.5">
                <p className="font-bold text-heading">{trackedApp.job_title}</p>
                <p>Stage: <strong className="font-mono text-primary">{trackedApp.current_stage}</strong></p>
                {trackedApp.offer_status && <p>Offer: <strong>{trackedApp.offer_status}</strong></p>}
                {trackedApp.onboarding_status && <p>Onboarding: <strong>{trackedApp.onboarding_status}</strong></p>}
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
