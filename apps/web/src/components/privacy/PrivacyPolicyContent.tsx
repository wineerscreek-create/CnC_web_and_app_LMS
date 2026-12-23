'use client';

import * as React from 'react';
import {
  AlertTriangle,
  BookOpen,
  Cookie,
  Database,
  FileText,
  Lock,
  Mail,
  Scale,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react';

export const PRIVACY_POLICY_VERSION = '2026-12-v1';
export const PRIVACY_POLICY_UPDATED = 'December 23, 2026';

export function PrivacyPolicyContent({ compact = false }: { compact?: boolean }) {
  const sectionClass = compact ? 'space-y-1.5 text-xs leading-relaxed' : 'space-y-2.5 text-sm leading-relaxed';
  const h2Class = compact
    ? 'text-sm font-bold text-heading flex items-center gap-1.5 pt-2'
    : 'text-base sm:text-lg font-bold text-heading flex items-center gap-2 pt-2';

  return (
    <div className={compact ? 'space-y-4 text-foreground/90' : 'space-y-7 text-foreground/90'}>
      <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-foreground">
        <p className="font-bold flex items-center gap-1.5">
          <AlertTriangle className="size-3.5 text-amber-600 shrink-0" />
          Notice on Legal Status &amp; Owner Review
        </p>
        <p className="mt-1 text-muted-foreground leading-relaxed">
          This policy reflects SkillSharp / Winners Creek LMS&rsquo;s current technical behavior and references India&rsquo;s{' '}
          <strong>Digital Personal Data Protection (DPDP) Act, 2023</strong>,{' '}
          <strong>DPDP Rules, 2025</strong> (notified 13 November 2025 with phased commencement: Rules 1, 2 &amp; 17–21 immediately; Rule 4 Consent Managers from 13 November 2026; Rules 3, 5–16 &amp; 22–23 from 13 May 2027), and the{' '}
          <strong>Information Technology Act, 2000</strong>. Publication of this page does not itself constitute legal certification. Final Grievance Officer name, statutory retention schedule, and cross-border processor agreements require formal legal review by the platform owner.
        </p>
      </div>

      <section className={sectionClass}>
        <h2 className={h2Class}><BookOpen className="size-4 text-primary shrink-0" /> 1. Introduction &amp; Scope</h2>
        <p>
          This Privacy Policy explains how Winners Creek LMS and SkillSharp (&ldquo;we&rdquo;, &ldquo;our&rdquo;, &ldquo;the platform&rdquo;) handle information when you visit our public website, use our free homepage tools (Course Recommendation and Resume Analyzer), or use a learner, trainer, HOD, or administrator account.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Database className="size-4 text-primary shrink-0" /> 2. Information We Collect</h2>
        <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
          <li><strong>Account &amp; Enrollment Data:</strong> Name, email address, role, institution, department, batch/cohort, and course enrollments when an account is created.</li>
          <li><strong>Learning &amp; Assessment Records:</strong> Lesson progress, attendance, quiz/assessment submissions, simulation attempts, XP, and Employability Evaluation Diagnostic Index (EEDI) scores.</li>
          <li><strong>Technical &amp; Security Metadata:</strong> Authentication session identifiers, audit logs for institutional actions, and keyed HMAC-SHA256 hashes of client IP addresses for anonymous rate limiting.</li>
        </ul>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><UserCheck className="size-4 text-primary shrink-0" /> 3. Information You Voluntarily Provide</h2>
        <p className="text-muted-foreground">
          When you submit contact inquiries, career applications, service requests, feedback/testimonials, or newsletter sign-ups, we collect only the details you enter in those forms. Reviewer emails are never published publicly.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><FileText className="size-4 text-primary shrink-0" /> 4. Resume Analyzer Data Processing (Homepage Tool)</h2>
        <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
          <li><strong>In-memory processing only:</strong> Anonymous resumes uploaded on the homepage (PDF, DOCX, or TXT up to 5 MB) are parsed strictly in server memory and immediately discarded after generating your ATS feedback.</li>
          <li><strong>No permanent storage or public URLs:</strong> Anonymous resume files are never saved to disk, object storage, or our database, and extracted text, phone numbers, and emails are never logged.</li>
          <li><strong>Rate limiting (3 analyses per 24 hours):</strong> Anonymous visitors receive up to <strong>3 successful analyses per 24-hour window</strong>. Usage is tracked in Redis using a keyed HMAC-SHA256 hash of the client IP address—plain-text IP addresses are not stored. Failed uploads and server errors do not consume your quota.</li>
        </ul>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Sparkles className="size-4 text-primary shrink-0" /> 5. Course Recommendation Questionnaire Data</h2>
        <p className="text-muted-foreground">
          The homepage Course Recommendation tool does <strong>not</strong> require login, does not ask for your name, email, or phone number, and does not save your questionnaire answers to our database. Answers are evaluated only in real time against published platform courses and are never used for marketing.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Users className="size-4 text-primary shrink-0" /> 6. Student Account &amp; Profile Information</h2>
        <p className="text-muted-foreground">
          Authenticated learner profiles are isolated within their affiliated institution, department, and cohort. Only authorized faculty, department SPOCs/HODs, and institutional administrators can access scoped learner records.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><FileText className="size-4 text-primary shrink-0" /> 7. Uploaded Documents &amp; Certificates</h2>
        <p className="text-muted-foreground">
          Files submitted inside authenticated workflows (such as job applications, trainer resumes, course materials, or eBooks) are stored in private access-controlled storage rather than public links. Access requires verified role authorization.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Cookie className="size-4 text-primary shrink-0" /> 8. Cookies &amp; Essential Website Storage</h2>
        <p className="text-muted-foreground">
          We use essential browser storage and cookies for authentication sessions, theme preference, sidebar state, User Guide reading progress/bookmarks, and optional offline workspace caching. We do not use hidden pre-checked marketing trackers.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><ShieldCheck className="size-4 text-primary shrink-0" /> 9. Purpose of Processing</h2>
        <p className="text-muted-foreground">
          Information is processed solely to deliver learning programs, evaluate competencies, prevent abuse of free public tools, maintain academic integrity, provide requested support/services, and send communications you explicitly opted into.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Lock className="size-4 text-primary shrink-0" /> 10. Data Storage &amp; Security</h2>
        <p className="text-muted-foreground">
          Production data is stored in TLS-encrypted PostgreSQL (Neon) and Redis infrastructure with role-based access control, JWT authentication, and audit logging. No system is completely immune from risk; we continuously harden access boundaries.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Trash2 className="size-4 text-primary shrink-0" /> 11. Data Retention &amp; Deletion</h2>
        <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
          <li><strong>Anonymous Resume Analyzer:</strong> Discarded immediately after the response is returned; rate-limit IP-hash counters expire automatically after 24 hours.</li>
          <li><strong>Course Recommender answers:</strong> Not stored.</li>
          <li><strong>Account &amp; academic records:</strong> Retained for the duration of institutional enrollment/engagement or as required by applicable law and academic audit requirements. <em>[Owner/Legal review required to finalize exact statutory retention periods.]</em></li>
        </ul>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Database className="size-4 text-primary shrink-0" /> 12. Third-Party Service Providers</h2>
        <p className="text-muted-foreground">
          The platform relies on cloud infrastructure providers for database hosting (Neon PostgreSQL), application/cache hosting (Render / Vercel), private object storage (S3-compatible storage such as Cloudflare R2), email delivery, and configured AI evaluation services.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Users className="size-4 text-primary shrink-0" /> 13. Data Sharing &amp; Disclosure</h2>
        <p className="text-muted-foreground">
          We do not sell personal data. Scoped academic records are shared only with the learner&rsquo;s authorized institution/faculty, service providers operating under instruction, or where legally mandated by competent authorities.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Scale className="size-4 text-primary shrink-0" /> 14. Your Rights &amp; Grievance Handling</h2>
        <p className="text-muted-foreground">
          Under applicable law (including the DPDP Act, 2023 as commenced), you may request access to, correction of, or erasure of your personal data, withdraw optional consent, and raise grievances regarding data processing.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><AlertTriangle className="size-4 text-primary shrink-0" /> 15. Data Breach Handling</h2>
        <p className="text-muted-foreground">
          In the event of a confirmed personal data breach affecting platform users, we will investigate promptly, contain the incident, and issue notifications to affected users and applicable authorities in line with legal timelines (including Rule 7 of the DPDP Rules, 2025 once commenced).
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><ShieldCheck className="size-4 text-primary shrink-0" /> 16. Children&rsquo;s Personal Data (Under 18)</h2>
        <p className="text-muted-foreground">
          Independent use of SkillSharp&rsquo;s public personal-data tools and self-service accounts is intended for individuals aged <strong>18 years and above</strong>. Under the DPDP Act, 2023, anyone below 18 is treated as a child and requires <strong>verifiable parental or lawful guardian consent</strong> before personal data is processed. Because automated parental identity verification is not yet enabled on public self-service tools, users who indicate they are under 18 are blocked from submitting personal data through those flows rather than relying on a simple checkbox.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><FileText className="size-4 text-primary shrink-0" /> 17. Policy Updates</h2>
        <p className="text-muted-foreground">
          We may update this Privacy Policy when features or legal requirements change. The current version identifier (<code>{PRIVACY_POLICY_VERSION}</code>) and last-updated date ({PRIVACY_POLICY_UPDATED}) are shown at the top of this policy.
        </p>
      </section>

      <section className={sectionClass}>
        <h2 className={h2Class}><Mail className="size-4 text-primary shrink-0" /> 18. Contact &amp; Grievance Details</h2>
        <p className="text-muted-foreground">
          Privacy contact: <span className="font-semibold text-primary">privacy@winnerscreek.com</span>.{' '}
          <em>[Note for platform owner: appoint and publish the named Grievance Officer / Data Protection Officer, postal address, and formal response SLA before full DPDP Rules 2025 commencement on 13 May 2027.]</em>
        </p>
      </section>
    </div>
  );
}
