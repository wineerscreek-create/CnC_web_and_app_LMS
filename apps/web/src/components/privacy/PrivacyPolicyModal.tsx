'use client';

import * as React from 'react';
import { AlertTriangle, CheckCircle2, ShieldCheck, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  PRIVACY_POLICY_UPDATED,
  PRIVACY_POLICY_VERSION,
  PrivacyPolicyContent,
} from './PrivacyPolicyContent';

export interface PrivacyConsentRecord {
  accepted: true;
  policyVersion: string;
  acceptedAt: string;
  ageConfirmed18Plus: true;
  marketingOptIn: boolean;
}

interface PrivacyPolicyModalProps {
  open: boolean;
  onClose: () => void;
  onAccept?: (record: PrivacyConsentRecord) => void;
  requireConsent?: boolean;
}

export function PrivacyPolicyModal({
  open,
  onClose,
  onAccept,
  requireConsent = true,
}: PrivacyPolicyModalProps) {
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const [scrollPct, setScrollPct] = React.useState(0);
  const [reachedBottom, setReachedBottom] = React.useState(false);
  const [policyChecked, setPolicyChecked] = React.useState(false);
  const [ageStatus, setAgeStatus] = React.useState<'unset' | 'adult' | 'minor'>('unset');
  const [marketingOptIn, setMarketingOptIn] = React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    setScrollPct(0);
    setReachedBottom(false);
    setPolicyChecked(false);
    setAgeStatus('unset');
    setMarketingOptIn(false);

    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const max = el.scrollHeight - el.clientHeight;
    if (max <= 8) {
      setScrollPct(100);
      setReachedBottom(true);
      return;
    }
    const pct = Math.min(100, Math.round((el.scrollTop / max) * 100));
    setScrollPct(pct);
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 16) {
      setReachedBottom(true);
    }
  };

  if (!open) return null;

  const canConfirm =
    requireConsent &&
    reachedBottom &&
    policyChecked &&
    ageStatus === 'adult';

  const handleConfirm = () => {
    if (!canConfirm) return;
    const record: PrivacyConsentRecord = {
      accepted: true,
      policyVersion: PRIVACY_POLICY_VERSION,
      acceptedAt: new Date().toISOString(),
      ageConfirmed18Plus: true,
      marketingOptIn,
    };
    try {
      localStorage.setItem('skillsharp_privacy_consent', JSON.stringify(record));
    } catch {
      // ignore storage failure
    }
    onAccept?.(record);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/60 p-3 sm:p-6 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="privacy-modal-title"
    >
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-3xl border border-border bg-card shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4 sm:px-6">
          <div>
            <div className="inline-flex items-center gap-1.5 text-xs font-bold text-primary">
              <ShieldCheck className="size-4" />
              Privacy Policy &amp; Consent · v{PRIVACY_POLICY_VERSION}
            </div>
            <h2 id="privacy-modal-title" className="mt-1 font-heading text-lg font-bold text-heading">
              Review Privacy Policy
            </h2>
            <p className="text-[11px] text-muted-foreground">
              Last updated {PRIVACY_POLICY_UPDATED}. Please scroll to the bottom to enable the acceptance checkbox.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Privacy Policy modal"
            className="rounded-xl p-2 text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
          >
            <X className="size-4" />
          </button>
        </div>

        {/* Live Reading Progress Bar */}
        <div className="h-1.5 w-full bg-muted" aria-label={`Reading progress: ${scrollPct}%`}>
          <div
            className="h-full bg-primary transition-all duration-150"
            style={{ width: `${scrollPct}%` }}
          />
        </div>

        {/* Scrollable Policy Body */}
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          data-testid="privacy-policy-scroll"
          tabIndex={0}
          className="flex-1 overflow-y-auto px-5 py-4 sm:px-6 scroll-thin focus:outline-none focus:ring-2 focus:ring-inset focus:ring-primary/30"
        >
          <PrivacyPolicyContent compact />
        </div>

        {/* Consent Controls */}
        <div className="space-y-3 border-t border-border bg-muted/30 px-5 py-4 sm:px-6">
          <div className="flex items-center justify-between text-[11px] font-semibold">
            <span className={reachedBottom ? 'text-emerald-600 flex items-center gap-1' : 'text-muted-foreground'}>
              {reachedBottom ? (
                <>
                  <CheckCircle2 className="size-3.5" /> End of policy reached — acceptance enabled
                </>
              ) : (
                `Scroll to the bottom to enable acceptance (${scrollPct}% read)`
              )}
            </span>
          </div>

          {requireConsent && (
            <>
              {/* Age gate (no simple minor bypass) */}
              <div className="rounded-xl border border-border bg-card p-3 space-y-2">
                <p className="text-xs font-bold text-foreground">Age Confirmation (Required under DPDP Act, 2023)</p>
                <div className="flex flex-wrap gap-3 text-xs">
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="age-confirmation"
                      checked={ageStatus === 'adult'}
                      onChange={() => setAgeStatus('adult')}
                    />
                    <span>I am 18 years or older</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="age-confirmation"
                      checked={ageStatus === 'minor'}
                      onChange={() => {
                        setAgeStatus('minor');
                        setPolicyChecked(false);
                      }}
                    />
                    <span>I am under 18</span>
                  </label>
                </div>
                {ageStatus === 'minor' && (
                  <p className="rounded-lg bg-rose-500/10 border border-rose-500/30 p-2 text-[11px] text-rose-700 dark:text-rose-300 flex items-start gap-1.5">
                    <AlertTriangle className="size-3.5 shrink-0 mt-0.5" />
                    <span>
                      Under India&rsquo;s DPDP Act, 2023, users under 18 require verifiable parental or lawful guardian consent. Because automated parental verification is not yet enabled on public tools, personal-data submission is blocked for users under 18.
                    </span>
                  </p>
                )}
              </div>

              {/* Primary Privacy Policy Acknowledgement (disabled until scrolled to bottom) */}
              <label
                className={`flex items-start gap-2.5 text-xs ${
                  reachedBottom && ageStatus !== 'minor' ? 'cursor-pointer text-foreground' : 'cursor-not-allowed text-muted-foreground opacity-70'
                }`}
              >
                <input
                  type="checkbox"
                  disabled={!reachedBottom || ageStatus === 'minor'}
                  checked={policyChecked}
                  onChange={(e) => setPolicyChecked(e.target.checked)}
                  data-testid="privacy-accept-checkbox"
                  className="mt-0.5"
                />
                <span>
                  I have scrolled through and acknowledge the Privacy Policy (version <code>{PRIVACY_POLICY_VERSION}</code>).
                </span>
              </label>

              {/* Separate Optional Marketing Consent (unchecked by default) */}
              <label className="flex items-start gap-2.5 text-xs text-muted-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={marketingOptIn}
                  onChange={(e) => setMarketingOptIn(e.target.checked)}
                  data-testid="marketing-optin-checkbox"
                  className="mt-0.5"
                />
                <span>
                  <em>(Optional)</em> I would like to receive course updates and career tips. This is separate and not required.
                </span>
              </label>
            </>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Close Without Accepting
            </Button>
            {requireConsent && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={!canConfirm}
                onClick={handleConfirm}
                data-testid="privacy-confirm-button"
              >
                Accept &amp; Continue
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
