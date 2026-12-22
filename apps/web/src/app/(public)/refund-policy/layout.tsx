import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Refund & Billing Policy',
  description: 'Understand SkillSharp billing rules, payment verification, course access, and refund eligibility.',
  alternates: { canonical: '/refund-policy' },
  openGraph: {
    title: 'Refund & Billing Policy · SkillSharp',
    description: 'Billing terms and refund eligibility for SkillSharp courses and services.',
  },
};

export default function RefundPolicyLayout({ children }: { children: React.ReactNode }) {
  return children;
}
