import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'About SkillSharp & Winners Creek LMS',
  description: 'Learn how SkillSharp and Winners Creek LMS measure employability readiness across 8 pillars and 102 standardized EEDI parameters.',
  alternates: { canonical: '/about' },
  openGraph: {
    title: 'About SkillSharp & Winners Creek LMS',
    description: 'Structured campus-to-corporate employability measured across 8 pillars and 102 parameters.',
  },
};

export default function AboutLayout({ children }: { children: React.ReactNode }) {
  return children;
}
