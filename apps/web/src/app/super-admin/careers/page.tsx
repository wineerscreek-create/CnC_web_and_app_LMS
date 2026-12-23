'use client';

import * as React from 'react';
import { Briefcase, CalendarClock, FileText, Plus, Users, X } from 'lucide-react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api, ApiError } from '@/lib/api';

const STAGES = ['APPLIED', 'SCREENING', 'INTERVIEWING', 'SELECTED', 'OFFERED', 'HIRED', 'REJECTED'];
const OFFER_STATUSES = ['', 'PENDING', 'SENT', 'ACCEPTED', 'DECLINED'];
const ONBOARDING_STATUSES = ['', 'NOT_STARTED', 'IN_PROGRESS', 'COMPLETED'];
const INTERVIEW_STATUSES = ['SCHEDULED', 'COMPLETED', 'CANCELLED', 'NO_SHOW'];
const RECOMMENDATIONS = ['', 'STRONG_HIRE', 'HIRE', 'HOLD', 'NO_HIRE'];

export default function SuperAdminCareersPage() {
  const jobsQuery = useApi<any[]>('/careers/admin/jobs');
  const appsQuery = useApi<any[]>('/careers/admin/applications');
  const analyticsQuery = useApi<any>('/careers/admin/analytics');
  const cvReadinessQuery = useApi<{ items?: any[]; summary?: any }>('/super-admin/excel-assessments', {
    page: 1,
    pageSize: 25,
  });

  const [tab, setTab] = React.useState<'jobs' | 'applications' | 'cv'>('jobs');
  const [title, setTitle] = React.useState('');
  const [dept, setDept] = React.useState('Engineering');
  const [loc, setLoc] = React.useState('Jaipur / Remote');
  const [empType, setEmpType] = React.useState('Full-Time');
  const [expLevel, setExpLevel] = React.useState('1-3 Years');
  const [desc, setDesc] = React.useState('');
  const [skillsText, setSkillsText] = React.useState('Python, FastAPI, PostgreSQL');
  const [creating, setCreating] = React.useState(false);

  // Candidate management modal state
  const [selectedApp, setSelectedApp] = React.useState<any | null>(null);
  const [interviews, setInterviews] = React.useState<any[]>([]);
  const [loadingInterviews, setLoadingInterviews] = React.useState(false);
  const [offerStatus, setOfferStatus] = React.useState('');
  const [onboardingStatus, setOnboardingStatus] = React.useState('');
  const [reviewerNotes, setReviewerNotes] = React.useState('');
  const [savingCandidate, setSavingCandidate] = React.useState(false);

  // Schedule interview form
  const [roundNumber, setRoundNumber] = React.useState(1);
  const [roundName, setRoundName] = React.useState('Technical Round');
  const [interviewerName, setInterviewerName] = React.useState('');
  const [interviewerEmail, setInterviewerEmail] = React.useState('');
  const [scheduledAt, setScheduledAt] = React.useState('');
  const [meetingLink, setMeetingLink] = React.useState('');
  const [mode, setMode] = React.useState('ONLINE');
  const [scheduling, setScheduling] = React.useState(false);

  // Feedback edit per interview round
  const [roundEdits, setRoundEdits] = React.useState<Record<string, { status: string; score: string; feedback: string; recommendation: string }>>({});

  async function openManageModal(app: any) {
    setSelectedApp(app);
    setOfferStatus(app.offer_status || '');
    setOnboardingStatus(app.onboarding_status || '');
    setReviewerNotes(app.reviewer_notes || '');
    setLoadingInterviews(true);
    try {
      const res = await api.get<any[]>(`/careers/admin/applications/${app.id}/interviews`);
      const list = Array.isArray(res) ? res : [];
      setInterviews(list);
      setRoundNumber(list.length + 1);
      const map: Record<string, { status: string; score: string; feedback: string; recommendation: string }> = {};
      for (const r of list) {
        map[r.id] = {
          status: r.status || 'SCHEDULED',
          score: r.score !== null && r.score !== undefined ? String(r.score) : '',
          feedback: r.feedback || '',
          recommendation: r.recommendation || '',
        };
      }
      setRoundEdits(map);
    } catch {
      setInterviews([]);
    } finally {
      setLoadingInterviews(false);
    }
  }

  async function handleSaveCandidateWorkflow(nextStage?: string) {
    if (!selectedApp) return;
    setSavingCandidate(true);
    try {
      const res = await api.patch<any>(`/careers/admin/applications/${selectedApp.id}`, {
        currentStage: nextStage || selectedApp.current_stage,
        offerStatus: offerStatus || null,
        onboardingStatus: onboardingStatus || null,
        reviewerNotes,
      });
      toast.success('Candidate workflow updated.');
      setSelectedApp({ ...selectedApp, ...res });
      appsQuery.refetch();
      analyticsQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to update candidate.');
    } finally {
      setSavingCandidate(false);
    }
  }

  async function handleScheduleInterview(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedApp) return;
    setScheduling(true);
    try {
      await api.post(`/careers/admin/applications/${selectedApp.id}/interviews`, {
        roundNumber,
        roundName,
        interviewerName,
        interviewerEmail: interviewerEmail || null,
        scheduledAt: scheduledAt ? new Date(scheduledAt).toISOString() : null,
        meetingLink: meetingLink || null,
        mode,
      });
      toast.success('Interview round scheduled.');
      setInterviewerName('');
      setInterviewerEmail('');
      setMeetingLink('');
      await openManageModal({ ...selectedApp, current_stage: selectedApp.current_stage === 'APPLIED' || selectedApp.current_stage === 'SCREENING' ? 'INTERVIEWING' : selectedApp.current_stage });
      appsQuery.refetch();
      analyticsQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to schedule interview.');
    } finally {
      setScheduling(false);
    }
  }

  async function handleUpdateInterviewRound(roundId: string) {
    const edit = roundEdits[roundId];
    if (!edit || !selectedApp) return;
    try {
      await api.patch(`/careers/admin/interviews/${roundId}`, {
        status: edit.status,
        score: edit.score ? Number(edit.score) : null,
        feedback: edit.feedback || null,
        recommendation: edit.recommendation || null,
      });
      toast.success('Interview feedback saved.');
      await openManageModal(selectedApp);
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to update interview round.');
    }
  }

  async function handleCreateJob(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    try {
      await api.post('/careers/admin/jobs', {
        title,
        department: dept,
        location: loc,
        employmentType: empType,
        experienceLevel: expLevel,
        description: desc,
        requiredSkills: skillsText.split(',').map((s) => s.trim()).filter(Boolean),
        status: 'OPEN',
      });
      toast.success('Job opening created & published.');
      setTitle('');
      setDesc('');
      jobsQuery.refetch();
      analyticsQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to create job.');
    } finally {
      setCreating(false);
    }
  }

  async function handleJobStatus(jobId: string, status: string) {
    try {
      await api.patch(`/careers/admin/jobs/${jobId}`, { status });
      toast.success(`Job status updated to ${status}`);
      jobsQuery.refetch();
      analyticsQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Update failed.');
    }
  }

  async function handleStageUpdate(appId: string, currentStage: string) {
    try {
      await api.patch(`/careers/admin/applications/${appId}`, { currentStage });
      toast.success(`Candidate stage moved to ${currentStage}`);
      appsQuery.refetch();
      analyticsQuery.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Stage update failed.');
    }
  }

  const jobs = Array.isArray(jobsQuery.data) ? jobsQuery.data : [];
  const apps = Array.isArray(appsQuery.data) ? appsQuery.data : [];
  const cvRecords = Array.isArray(cvReadinessQuery.data?.items)
    ? cvReadinessQuery.data!.items.filter((r) => Boolean(r.cvStatus))
    : [];
  const analytics = analyticsQuery.data || { openJobs: 0, totalApplications: 0, byStage: {} };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Career Building"
        description="Manage job openings, candidate pipeline, CV submissions, and career roadmap readiness across the platform."
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="p-4 border-border bg-card">
          <p className="text-xs text-muted-foreground uppercase font-bold">Open Positions</p>
          <p className="text-2xl font-bold font-mono mt-1">{analytics.openJobs ?? 0}</p>
        </Card>
        <Card className="p-4 border-border bg-card">
          <p className="text-xs text-muted-foreground uppercase font-bold">Total Applications</p>
          <p className="text-2xl font-bold font-mono mt-1">{analytics.totalApplications ?? 0}</p>
        </Card>
        <Card className="p-4 border-border bg-card">
          <p className="text-xs text-muted-foreground uppercase font-bold">Hired / Selected</p>
          <p className="text-2xl font-bold font-mono mt-1">
            {(analytics.byStage?.HIRED ?? 0) + (analytics.byStage?.SELECTED ?? 0)}
          </p>
        </Card>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant={tab === 'jobs' ? 'primary' : 'secondary'} onClick={() => setTab('jobs')}>
          <Briefcase className="mr-1.5 size-3.5" /> Job Openings ({jobs.length})
        </Button>
        <Button size="sm" variant={tab === 'applications' ? 'primary' : 'secondary'} onClick={() => setTab('applications')}>
          <Users className="mr-1.5 size-3.5" /> Candidate Pipeline ({apps.length})
        </Button>
        <Button size="sm" variant={tab === 'cv' ? 'primary' : 'secondary'} onClick={() => setTab('cv')}>
          <FileText className="mr-1.5 size-3.5" /> CV &amp; Career Roadmap ({apps.length + cvRecords.length})
        </Button>
      </div>

      {tab === 'jobs' ? (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="border-border bg-card">
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <Plus className="size-4 text-primary" /> New Job Opening
              </CardTitle>
            </CardHeader>
            <CardBody>
              <form onSubmit={handleCreateJob} className="space-y-3">
                <input required placeholder="Job Title *" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                <input required placeholder="Department *" value={dept} onChange={(e) => setDept(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                <input required placeholder="Location *" value={loc} onChange={(e) => setLoc(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                <div className="grid grid-cols-2 gap-2">
                  <input required placeholder="Type" value={empType} onChange={(e) => setEmpType(e.target.value)} className="rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                  <input required placeholder="Experience" value={expLevel} onChange={(e) => setExpLevel(e.target.value)} className="rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                </div>
                <input placeholder="Comma-separated skills" value={skillsText} onChange={(e) => setSkillsText(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                <textarea required minLength={10} rows={3} placeholder="Job description & eligibility *" value={desc} onChange={(e) => setDesc(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
                <Button type="submit" size="sm" disabled={creating}>
                  {creating ? 'Publishing...' : 'Publish Opening'}
                </Button>
              </form>
            </CardBody>
          </Card>

          <div className="lg:col-span-2 space-y-3">
            {jobs.map((j) => (
              <Card key={j.id} className="border-border bg-card">
                <CardBody className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <p className="font-bold text-sm text-heading">{j.title}</p>
                      <Badge tone={j.status === 'OPEN' ? 'mustard' : 'neutral'}>{j.status}</Badge>
                    </div>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      {j.department} · {j.location} · {j.application_count ?? 0} applicants
                    </p>
                  </div>
                  <div className="flex gap-2">
                    {j.status !== 'OPEN' && (
                      <Button size="sm" variant="secondary" onClick={() => void handleJobStatus(j.id, 'OPEN')}>
                        Publish
                      </Button>
                    )}
                    {j.status === 'OPEN' && (
                      <Button size="sm" variant="secondary" onClick={() => void handleJobStatus(j.id, 'CLOSED')}>
                        Close
                      </Button>
                    )}
                    {j.status !== 'ARCHIVED' && (
                      <Button size="sm" variant="ghost" onClick={() => void handleJobStatus(j.id, 'ARCHIVED')}>
                        Archive
                      </Button>
                    )}
                  </div>
                </CardBody>
              </Card>
            ))}
          </div>
        </div>
      ) : tab === 'cv' ? (
        <div className="space-y-5">
          <Card className="border-border bg-card">
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <FileText className="size-4 text-primary" /> Candidate CVs &amp; Resumes
              </CardTitle>
            </CardHeader>
            <CardBody className="space-y-2.5">
              {apps.length === 0 ? (
                <p className="text-xs text-muted-foreground">No candidate CVs uploaded yet.</p>
              ) : (
                apps.map((a) => (
                  <div key={a.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border p-3 text-xs">
                    <div>
                      <p className="font-semibold text-foreground">{a.candidate_name} · {a.job_title}</p>
                      <p className="text-muted-foreground mt-0.5">{a.resume_filename || 'resume.pdf'} · Stage: {a.current_stage}</p>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void api.download(`/careers/admin/applications/${a.id}/resume`, a.resume_filename || 'resume.pdf')}
                    >
                      Download CV
                    </Button>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <Card className="border-border bg-card">
            <CardHeader>
              <CardTitle className="text-base">Student CV Readiness &amp; Career Roadmap (from Assessment Registry)</CardTitle>
            </CardHeader>
            <CardBody className="p-0 overflow-x-auto">
              {cvRecords.length === 0 ? (
                <p className="p-5 text-xs text-muted-foreground">
                  No imported CV readiness records found yet. Imported Excel `cv_status` values automatically populate here from Assessment Registry.
                </p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[10px] tracking-wider font-semibold">
                    <tr>
                      <th className="px-4 py-2.5">Student</th>
                      <th className="px-4 py-2.5">Roll Number</th>
                      <th className="px-4 py-2.5">Institution</th>
                      <th className="px-4 py-2.5">CV Status</th>
                      <th className="px-4 py-2.5">Source Sheet</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {cvRecords.map((r) => (
                      <tr key={r.id}>
                        <td className="px-4 py-2.5 font-medium text-foreground">{r.studentName}</td>
                        <td className="px-4 py-2.5 font-mono text-muted-foreground">{r.rollNumber}</td>
                        <td className="px-4 py-2.5 text-muted-foreground">{r.institutionName || '—'}</td>
                        <td className="px-4 py-2.5">
                          <Badge tone={String(r.cvStatus).toLowerCase().includes('industrial') ? 'success' : 'amber'}>
                            {r.cvStatus}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 text-muted-foreground">{r.sourceSheet || 'EXCEL_IMPORT'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardBody>
          </Card>
        </div>
      ) : (
        <div className="space-y-3">
          {apps.length === 0 ? (
            <Card className="p-8 text-center text-sm text-muted-foreground">No candidate applications yet.</Card>
          ) : (
            apps.map((a) => (
              <Card key={a.id} className="border-border bg-card">
                <CardBody className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-primary">{a.tracking_code}</span>
                      <p className="font-bold text-sm text-heading">{a.candidate_name}</p>
                      <Badge tone="neutral">{a.current_stage}</Badge>
                      {a.offer_status && <Badge tone="mustard">Offer: {a.offer_status}</Badge>}
                      {a.onboarding_status && <Badge tone="neutral">Onboarding: {a.onboarding_status}</Badge>}
                    </div>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      {a.job_title} · {a.candidate_email} · {a.experience_years} yrs exp
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label={`Stage for ${a.candidate_name}`}
                      value={a.current_stage}
                      onChange={(e) => void handleStageUpdate(a.id, e.target.value)}
                      className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
                    >
                      {STAGES.map((s) => (
                        <option key={s} value={s}>{s}</option>
                      ))}
                    </select>
                    <Button size="sm" variant="primary" onClick={() => void openManageModal(a)}>
                      <CalendarClock className="mr-1.5 size-3.5" /> Manage
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void api.download(`/careers/admin/applications/${a.id}/resume`, a.resume_filename || 'resume.pdf')}
                    >
                      Resume
                    </Button>
                  </div>
                </CardBody>
              </Card>
            ))
          )}
        </div>
      )}

      {selectedApp && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-2xl space-y-6">
            <div className="flex items-start justify-between gap-4 border-b border-border pb-4">
              <div>
                <p className="font-mono text-xs font-bold text-primary">{selectedApp.tracking_code}</p>
                <h2 className="text-lg font-bold text-heading">{selectedApp.candidate_name}</h2>
                <p className="text-xs text-muted-foreground">{selectedApp.job_title} · {selectedApp.candidate_email}</p>
              </div>
              <Button size="sm" variant="ghost" onClick={() => setSelectedApp(null)} aria-label="Close modal">
                <X className="size-4" />
              </Button>
            </div>

            {/* Candidate Selection, Offer & Onboarding */}
            <div className="space-y-3 rounded-xl border border-border p-4 bg-background/40">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-bold text-heading">Selection, Offer & Onboarding</h3>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" disabled={savingCandidate} onClick={() => void handleSaveCandidateWorkflow('SELECTED')}>
                    Select Candidate
                  </Button>
                  <Button size="sm" variant="ghost" disabled={savingCandidate} onClick={() => void handleSaveCandidateWorkflow('REJECTED')}>
                    Reject Candidate
                  </Button>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Offer Status</label>
                  <select
                    value={offerStatus}
                    onChange={(e) => setOfferStatus(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
                  >
                    {OFFER_STATUSES.map((s) => (
                      <option key={s || 'none'} value={s}>{s || 'Not Issued'}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Onboarding Status</label>
                  <select
                    value={onboardingStatus}
                    onChange={(e) => setOnboardingStatus(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
                  >
                    {ONBOARDING_STATUSES.map((s) => (
                      <option key={s || 'none'} value={s}>{s || 'Not Started'}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Reviewer Notes</label>
                <textarea
                  rows={2}
                  value={reviewerNotes}
                  onChange={(e) => setReviewerNotes(e.target.value)}
                  placeholder="Evaluation notes, offer terms, or onboarding checklist remarks..."
                  className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
                />
              </div>
              <Button size="sm" disabled={savingCandidate} onClick={() => void handleSaveCandidateWorkflow()}>
                {savingCandidate ? 'Saving...' : 'Save Offer & Onboarding'}
              </Button>
            </div>

            {/* Schedule Interview Round */}
            <form onSubmit={handleScheduleInterview} className="space-y-3 rounded-xl border border-border p-4 bg-background/40">
              <h3 className="text-sm font-bold text-heading">Schedule Interview Round</h3>
              <div className="grid gap-3 sm:grid-cols-3">
                <input type="number" min={1} max={10} required value={roundNumber} onChange={(e) => setRoundNumber(Number(e.target.value))} placeholder="Round #" className="rounded-lg border border-border bg-background px-3 py-2 text-xs" />
                <input required value={roundName} onChange={(e) => setRoundName(e.target.value)} placeholder="Round Name *" className="rounded-lg border border-border bg-background px-3 py-2 text-xs sm:col-span-2" />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <input required value={interviewerName} onChange={(e) => setInterviewerName(e.target.value)} placeholder="Interviewer Name *" className="rounded-lg border border-border bg-background px-3 py-2 text-xs" />
                <input type="email" value={interviewerEmail} onChange={(e) => setInterviewerEmail(e.target.value)} placeholder="Interviewer Email" className="rounded-lg border border-border bg-background px-3 py-2 text-xs" />
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <input type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} className="rounded-lg border border-border bg-background px-3 py-2 text-xs" />
                <select value={mode} onChange={(e) => setMode(e.target.value)} className="rounded-lg border border-border bg-background px-3 py-2 text-xs">
                  <option value="ONLINE">ONLINE</option>
                  <option value="IN_PERSON">IN_PERSON</option>
                  <option value="PHONE">PHONE</option>
                </select>
                <input value={meetingLink} onChange={(e) => setMeetingLink(e.target.value)} placeholder="Meeting Link / Room" className="rounded-lg border border-border bg-background px-3 py-2 text-xs" />
              </div>
              <Button type="submit" size="sm" disabled={scheduling}>
                {scheduling ? 'Scheduling...' : 'Schedule Interview'}
              </Button>
            </form>

            {/* Existing Interview Rounds & Feedback */}
            <div className="space-y-3">
              <h3 className="text-sm font-bold text-heading">Interview Rounds & Feedback</h3>
              {loadingInterviews ? (
                <p className="text-xs text-muted-foreground">Loading interview rounds...</p>
              ) : interviews.length === 0 ? (
                <p className="text-xs text-muted-foreground">No interview rounds scheduled yet.</p>
              ) : (
                interviews.map((r) => {
                  const edit = roundEdits[r.id] || { status: r.status || 'SCHEDULED', score: '', feedback: '', recommendation: '' };
                  return (
                    <div key={r.id} className="rounded-xl border border-border p-3 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-xs font-bold text-heading">
                          Round {r.round_number}: {r.round_name} · {r.interviewer_name} ({r.mode})
                        </p>
                        <Badge tone="neutral">{r.status}</Badge>
                      </div>
                      <div className="grid gap-2 sm:grid-cols-3">
                        <select
                          value={edit.status}
                          onChange={(e) => setRoundEdits({ ...roundEdits, [r.id]: { ...edit, status: e.target.value } })}
                          className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
                        >
                          {INTERVIEW_STATUSES.map((s) => (
                            <option key={s} value={s}>{s}</option>
                          ))}
                        </select>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          step="0.5"
                          placeholder="Score (0-100)"
                          value={edit.score}
                          onChange={(e) => setRoundEdits({ ...roundEdits, [r.id]: { ...edit, score: e.target.value } })}
                          className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
                        />
                        <select
                          value={edit.recommendation}
                          onChange={(e) => setRoundEdits({ ...roundEdits, [r.id]: { ...edit, recommendation: e.target.value } })}
                          className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
                        >
                          {RECOMMENDATIONS.map((rec) => (
                            <option key={rec || 'none'} value={rec}>{rec || 'Recommendation...'}</option>
                          ))}
                        </select>
                      </div>
                      <textarea
                        rows={2}
                        placeholder="Interview feedback..."
                        value={edit.feedback}
                        onChange={(e) => setRoundEdits({ ...roundEdits, [r.id]: { ...edit, feedback: e.target.value } })}
                        className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
                      />
                      <Button size="sm" variant="secondary" onClick={() => void handleUpdateInterviewRound(r.id)}>
                        Save Round Feedback
                      </Button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
