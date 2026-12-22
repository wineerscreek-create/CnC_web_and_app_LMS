import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Frequently Asked Questions & Platform Support',
  description: 'Find answers about SkillSharp enrollment, assessments, EEDI scoring, certificates, billing, and technical support.',
  alternates: { canonical: '/faq' },
  openGraph: {
    title: 'Help Center & FAQs · SkillSharp',
    description: 'Frequently asked questions and platform support guidance.',
  },
};

export default function FaqLayout({ children }: { children: React.ReactNode }) {
  return children;
}
