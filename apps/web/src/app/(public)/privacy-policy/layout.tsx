import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Privacy Policy & Data Protection',
  description:
    'Read the SkillSharp / Winners Creek LMS Privacy Policy covering DPDP Act 2023, DPDP Rules 2025, anonymous Resume Analyzer processing, Course Recommendation, and children’s data.',
  alternates: { canonical: '/privacy-policy' },
  openGraph: {
    title: 'Privacy Policy & Data Protection · SkillSharp',
    description:
      'Transparent data collection, in-memory Resume Analyzer handling, 24h IP-hash rate limits, and parental consent protections.',
  },
};

export default function PrivacyPolicyLayout({ children }: { children: React.ReactNode }) {
  return children;
}
