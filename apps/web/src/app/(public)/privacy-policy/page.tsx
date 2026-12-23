'use client';

import * as React from 'react';
import Link from 'next/link';
import { ArrowLeft, BookOpen, ShieldCheck } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  PRIVACY_POLICY_UPDATED,
  PRIVACY_POLICY_VERSION,
  PrivacyPolicyContent,
} from '@/components/privacy/PrivacyPolicyContent';
import { PrivacyPolicyModal } from '@/components/privacy/PrivacyPolicyModal';

export default function PrivacyPolicyPage() {
  const [modalOpen, setModalOpen] = React.useState(false);

  return (
    <div className="mx-auto max-w-4xl px-6 py-12 sm:py-16">
      <div className="mb-8">
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <Button asChild variant="secondary" size="sm" className="rounded-xl">
            <Link href="/">
              <ArrowLeft className="size-3.5 mr-1" /> Back to Home
            </Link>
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => setModalOpen(true)}
            className="rounded-xl"
          >
            <BookOpen className="size-3.5 mr-1" /> Review &amp; Accept Policy
          </Button>
        </div>

        <div className="inline-flex items-center gap-1.5 rounded-full bg-accent/15 px-3 py-1 text-xs font-bold text-heading border border-accent/30 mb-3">
          <ShieldCheck className="size-3.5 text-accent" /> Privacy &amp; Data Protection · Version {PRIVACY_POLICY_VERSION}
        </div>
        <h1 className="font-heading text-3xl sm:text-4xl font-extrabold text-heading">
          Privacy Policy &amp; Data Protection
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Last updated: {PRIVACY_POLICY_UPDATED} · Winners Creek LMS &amp; SkillSharp
        </p>
      </div>

      <div className="bg-card/85 backdrop-blur-md p-6 sm:p-10 rounded-3xl border border-border shadow-xs">
        <PrivacyPolicyContent />
      </div>

      <PrivacyPolicyModal open={modalOpen} onClose={() => setModalOpen(false)} />
    </div>
  );
}
