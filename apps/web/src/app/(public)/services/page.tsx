'use client';

import * as React from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  Bot,
  Compass,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Layers,
  Presentation,
  Search,
  Send,
  Sparkles,
  Upload,
} from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { api, ApiError } from '@/lib/api';

const CONVERTERS = [
  { id: 'pdf-to-word', label: 'PDF to Word', accept: '.pdf', ext: 'docx', icon: FileText },
  { id: 'pdf-to-excel', label: 'PDF to Excel', accept: '.pdf', ext: 'xlsx', icon: FileSpreadsheet },
  { id: 'pdf-to-ppt', label: 'PDF to PowerPoint', accept: '.pdf', ext: 'pptx', icon: Presentation },
  { id: 'pdf-to-image', label: 'PDF to Image', accept: '.pdf', ext: 'png / zip', icon: ImageIcon },
  { id: 'word-to-pdf', label: 'Word to PDF', accept: '.docx', ext: 'pdf', icon: FileText },
  { id: 'excel-to-pdf', label: 'Excel to PDF', accept: '.xlsx', ext: 'pdf', icon: FileSpreadsheet },
  { id: 'ppt-to-pdf', label: 'PowerPoint to PDF', accept: '.pptx', ext: 'pdf', icon: Presentation },
  { id: 'image-to-pdf', label: 'Image to PDF', accept: 'image/*', ext: 'pdf', icon: ImageIcon },
];

const SERVICE_CATEGORIES = [
  { value: 'TRAINING', label: 'Training Services' },
  { value: 'CUSTOM_SOFTWARE', label: 'Custom Software Development' },
  { value: 'WEB_MOBILE', label: 'Web & Mobile Applications' },
  { value: 'AI_ML', label: 'AI / ML Development' },
  { value: 'AUTOMATION', label: 'Automation' },
  { value: 'IT_CONSULTING', label: 'IT Consulting' },
  { value: 'OTHER', label: 'Other Technical Services' },
];

export default function ServicesPage() {
  const [activeTab, setActiveTab] = React.useState<'ai' | 'request'>('ai');
  const [convertingId, setConvertingId] = React.useState<string | null>(null);

  // Request a Service state
  const [reqName, setReqName] = React.useState('');
  const [reqEmail, setReqEmail] = React.useState('');
  const [reqOrg, setReqOrg] = React.useState('');
  const [reqPhone, setReqPhone] = React.useState('');
  const [reqCategory, setReqCategory] = React.useState('TRAINING');
  const [reqTitle, setReqTitle] = React.useState('');
  const [reqDesc, setReqDesc] = React.useState('');
  const [reqTimeline, setReqTimeline] = React.useState('');
  const [submittingReq, setSubmittingReq] = React.useState(false);
  const [submittedCode, setSubmittedCode] = React.useState<string | null>(null);

  // Track request state
  const [trackCode, setTrackCode] = React.useState('');
  const [trackEmail, setTrackEmail] = React.useState('');
  const [trackedReq, setTrackedReq] = React.useState<any>(null);
  const [trackingLoading, setTrackingLoading] = React.useState(false);

  async function handleConvert(convId: string, file: File | undefined) {
    if (!file) return;
    setConvertingId(convId);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await fetch(`/api/v1/services/convert/${convId}`, {
        method: 'POST',
        body: form,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.message || err.detail || 'Conversion failed');
      }
      const blob = await res.blob();
      const disp = res.headers.get('Content-Disposition') || '';
      const match = disp.match(/filename="([^"]+)"/);
      const outName = match?.[1] || `converted_${convId}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = outName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(`Converted successfully: ${outName}`);
    } catch (err: any) {
      toast.error(err?.message || 'Document conversion failed.');
    } finally {
      setConvertingId(null);
    }
  }

  async function handleSubmitRequest(e: React.FormEvent) {
    e.preventDefault();
    setSubmittingReq(true);
    try {
      const res = await api.post<any>('/services/requests', {
        requesterName: reqName,
        requesterEmail: reqEmail,
        organization: reqOrg || undefined,
        phone: reqPhone || undefined,
        serviceCategory: reqCategory,
        title: reqTitle,
        description: reqDesc,
        timeline: reqTimeline || undefined,
      });
      const code = res?.data?.tracking_code;
      setSubmittedCode(code || null);
      toast.success(`Service request submitted${code ? ` (${code})` : ''}.`);
      setReqTitle('');
      setReqDesc('');
    } catch (err) {
      toast.error((err as ApiError).message || 'Could not submit service request.');
    } finally {
      setSubmittingReq(false);
    }
  }

  async function handleTrack(e: React.FormEvent) {
    e.preventDefault();
    setTrackingLoading(true);
    try {
      const res = await api.get<any>('/services/requests/track', {
        trackingCode: trackCode,
        email: trackEmail,
      });
      setTrackedReq(res?.data ?? res);
    } catch (err) {
      setTrackedReq(null);
      toast.error((err as ApiError).message || 'Service request not found.');
    } finally {
      setTrackingLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-12 space-y-8">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <span className="text-xs font-bold uppercase tracking-wider text-primary">SkillSharp Services</span>
          <h1 className="mt-1 font-heading text-3xl sm:text-4xl font-bold text-heading">
            AI Career Tools, Document Studio &amp; Professional Services
          </h1>
          <p className="mt-2 text-sm text-muted-foreground max-w-2xl">
            Access SkillSharp&apos;s integrated AI career tools, instant document converters, or request custom training, software, and AI engineering services.
          </p>
        </div>
        <div className="inline-flex rounded-xl border border-border bg-card p-1">
          <button
            type="button"
            onClick={() => setActiveTab('ai')}
            className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${
              activeTab === 'ai' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            AI Tools &amp; Converters
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('request')}
            className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors ${
              activeTab === 'request' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            Request a Service
          </button>
        </div>
      </div>

      {activeTab === 'ai' ? (
        <div className="space-y-8">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="border-border bg-card shadow-card">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <FileText className="size-4 text-primary" />
                  ATS Resume Analyzer
                </CardTitle>
                <CardSubtitle>Role-matched keyword &amp; EEDI gap scoring</CardSubtitle>
              </CardHeader>
              <CardBody>
                <Button asChild size="sm" variant="primary" className="w-full">
                  <Link href="/student/resume-analyzer">
                    Open Resume Analyzer <ArrowRight className="ml-1.5 size-3.5" />
                  </Link>
                </Button>
              </CardBody>
            </Card>

            <Card className="border-border bg-card shadow-card">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Compass className="size-4 text-primary" />
                  Course Recommender
                </CardTitle>
                <CardSubtitle>Personalized skill-gap learning pathways</CardSubtitle>
              </CardHeader>
              <CardBody>
                <Button asChild size="sm" variant="primary" className="w-full">
                  <Link href="/student/learning">
                    Open Recommendations <ArrowRight className="ml-1.5 size-3.5" />
                  </Link>
                </Button>
              </CardBody>
            </Card>

            <Card className="border-border bg-card shadow-card">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Bot className="size-4 text-primary" />
                  AI Academic Coach
                </CardTitle>
                <CardSubtitle>Evidence-grounded mentor &amp; Q&amp;A assistant</CardSubtitle>
              </CardHeader>
              <CardBody>
                <Button asChild size="sm" variant="primary" className="w-full">
                  <Link href="/student/chat">
                    Launch AI Coach <ArrowRight className="ml-1.5 size-3.5" />
                  </Link>
                </Button>
              </CardBody>
            </Card>

            <Card className="border-border bg-card shadow-card">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Sparkles className="size-4 text-primary" />
                  Presentation Coach
                </CardTitle>
                <CardSubtitle>Speech pacing, fluency &amp; camera rehearsal</CardSubtitle>
              </CardHeader>
              <CardBody>
                <Button asChild size="sm" variant="primary" className="w-full">
                  <Link href="/student/practice/presentation-coach">
                    Open Coach <ArrowRight className="ml-1.5 size-3.5" />
                  </Link>
                </Button>
              </CardBody>
            </Card>
          </div>

          <div>
            <h2 className="font-heading text-xl font-bold text-heading mb-4">
              Document Converters
            </h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {CONVERTERS.map((conv) => {
                const Icon = conv.icon;
                const isBusy = convertingId === conv.id;
                return (
                  <Card key={conv.id} className="border-border bg-card shadow-card">
                    <CardBody className="p-5 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                          <Icon className="size-4" />
                        </span>
                        <span className="rounded bg-muted px-2 py-0.5 text-[10px] font-mono uppercase text-muted-foreground">
                          .{conv.ext}
                        </span>
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-heading">{conv.label}</h3>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          Upload {conv.accept} (max 15 MB)
                        </p>
                      </div>
                      <label className="flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs font-semibold text-heading hover:bg-muted transition-colors">
                        <Upload className="size-3.5" />
                        <span>{isBusy ? 'Converting...' : 'Select & Convert'}</span>
                        <input
                          type="file"
                          accept={conv.accept}
                          disabled={Boolean(convertingId)}
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            void handleConvert(conv.id, f);
                            e.currentTarget.value = '';
                          }}
                        />
                      </label>
                    </CardBody>
                  </Card>
                );
              })}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2 border-border bg-card shadow-card">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Layers className="size-4 text-primary" />
                Request a Technical or Training Service
              </CardTitle>
              <CardSubtitle>
                Submit requirements for campus training, custom software, web/mobile apps, AI/ML, or automation.
              </CardSubtitle>
            </CardHeader>
            <CardBody>
              <form onSubmit={handleSubmitRequest} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <input
                    required
                    placeholder="Full Name *"
                    value={reqName}
                    onChange={(e) => setReqName(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                  <input
                    required
                    type="email"
                    placeholder="Email Address *"
                    value={reqEmail}
                    onChange={(e) => setReqEmail(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                  <input
                    placeholder="Organization / Institution"
                    value={reqOrg}
                    onChange={(e) => setReqOrg(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                  <input
                    placeholder="Phone Number"
                    value={reqPhone}
                    onChange={(e) => setReqPhone(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <select
                    value={reqCategory}
                    onChange={(e) => setReqCategory(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  >
                    {SERVICE_CATEGORIES.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                  <input
                    placeholder="Target Timeline (e.g. 4 weeks)"
                    value={reqTimeline}
                    onChange={(e) => setReqTimeline(e.target.value)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  />
                </div>

                <input
                  required
                  placeholder="Project / Service Title *"
                  value={reqTitle}
                  onChange={(e) => setReqTitle(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                />

                <textarea
                  required
                  minLength={10}
                  rows={4}
                  placeholder="Describe your requirements, scope, and expected outcomes *"
                  value={reqDesc}
                  onChange={(e) => setReqDesc(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                />

                <Button type="submit" disabled={submittingReq}>
                  <Send className="mr-1.5 size-3.5" />
                  {submittingReq ? 'Submitting...' : 'Submit Service Request'}
                </Button>

                {submittedCode && (
                  <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs">
                    Request submitted! Save your tracking code: <strong className="font-mono">{submittedCode}</strong>
                  </div>
                )}
              </form>
            </CardBody>
          </Card>

          <Card className="border-border bg-card shadow-card">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Search className="size-4 text-primary" />
                Track Request Status
              </CardTitle>
              <CardSubtitle>Check live progress &amp; team responses</CardSubtitle>
            </CardHeader>
            <CardBody className="space-y-4">
              <form onSubmit={handleTrack} className="space-y-3">
                <input
                  required
                  placeholder="Tracking Code (e.g. SRV-...)"
                  value={trackCode}
                  onChange={(e) => setTrackCode(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                />
                <input
                  required
                  type="email"
                  placeholder="Requester Email"
                  value={trackEmail}
                  onChange={(e) => setTrackEmail(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                />
                <Button type="submit" variant="secondary" className="w-full" disabled={trackingLoading}>
                  {trackingLoading ? 'Checking...' : 'Track Request'}
                </Button>
              </form>

              {trackedReq && (
                <div className="rounded-lg border border-border bg-muted/30 p-3 text-xs space-y-1.5">
                  <p className="font-bold text-heading">{trackedReq.title}</p>
                  <p>
                    Status: <span className="font-mono font-bold text-primary">{trackedReq.status}</span>
                  </p>
                  {trackedReq.admin_response && (
                    <p className="text-muted-foreground">
                      <strong>Response:</strong> {trackedReq.admin_response}
                    </p>
                  )}
                </div>
              )}
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}
