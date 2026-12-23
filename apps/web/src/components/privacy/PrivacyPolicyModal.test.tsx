import { fireEvent, render, screen } from '@testing-library/react';
import * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { PrivacyPolicyModal } from './PrivacyPolicyModal';

describe('PrivacyPolicyModal', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('keeps acceptance checkbox disabled until scrolled to bottom and does not record consent on close', () => {
    const onAccept = vi.fn();
    const onClose = vi.fn();

    render(<PrivacyPolicyModal open onClose={onClose} onAccept={onAccept} />);

    const checkbox = screen.getByTestId('privacy-accept-checkbox') as HTMLInputElement;
    const marketing = screen.getByTestId('marketing-optin-checkbox') as HTMLInputElement;
    expect(checkbox).toBeDisabled();
    expect(marketing.checked).toBe(false);

    // Close without accepting
    fireEvent.click(screen.getByRole('button', { name: /close without accepting/i }));
    expect(onAccept).not.toHaveBeenCalled();
    expect(localStorage.getItem('skillsharp_privacy_consent')).toBeNull();
  });

  it('blocks acceptance for under-18 users and records versioned consent for adults after scrolling', () => {
    const onAccept = vi.fn();
    const onClose = vi.fn();

    render(<PrivacyPolicyModal open onClose={onClose} onAccept={onAccept} />);

    const scroller = screen.getByTestId('privacy-policy-scroll');
    Object.defineProperty(scroller, 'scrollHeight', { value: 1000, configurable: true });
    Object.defineProperty(scroller, 'clientHeight', { value: 400, configurable: true });
    Object.defineProperty(scroller, 'scrollTop', { value: 600, configurable: true });
    fireEvent.scroll(scroller);

    const checkbox = screen.getByTestId('privacy-accept-checkbox') as HTMLInputElement;
    expect(checkbox).not.toBeDisabled();

    // Minor must be blocked
    fireEvent.click(screen.getByLabelText(/i am under 18/i));
    expect(checkbox).toBeDisabled();
    expect(screen.getByTestId('privacy-confirm-button')).toBeDisabled();

    // Adult can actively accept after scrolling
    fireEvent.click(screen.getByLabelText(/i am 18 years or older/i));
    expect(checkbox).not.toBeDisabled();
    fireEvent.click(checkbox);
    fireEvent.click(screen.getByTestId('privacy-confirm-button'));

    expect(onAccept).toHaveBeenCalledTimes(1);
    const saved = JSON.parse(localStorage.getItem('skillsharp_privacy_consent') || '{}');
    expect(saved.accepted).toBe(true);
    expect(saved.policyVersion).toBe('2026-12-v1');
    expect(saved.marketingOptIn).toBe(false);
    expect(saved.ageConfirmed18Plus).toBe(true);
    expect(saved.acceptedAt).toBeTruthy();
  });
});
