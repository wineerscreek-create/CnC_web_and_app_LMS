import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Privacy Policy & Data Protection',
  description: 'Review how SkillSharp collects, isolates, stores, and protects learner, faculty, and institutional data.',
  alternates: { canonical: '/privacy' },
  openGraph: {
    title: 'Privacy Policy & Data Protection · SkillSharp',
    description: 'Data protection, privacy controls, and institutional isolation policies.',
  },
};

export default function PrivacyLayout({ children }: { children: React.ReactNode }) {
  return children;
}
