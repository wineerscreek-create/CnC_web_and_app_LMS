import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Platform Overview & Brand Introduction',
  description: 'Experience the interactive SkillSharp and Winners Creek LMS brand introduction.',
  alternates: { canonical: '/intro' },
  openGraph: {
    title: 'Platform Overview & Brand Introduction · SkillSharp',
    description: 'Interactive brand introduction for SkillSharp / Winners Creek LMS.',
  },
};

export default function IntroLayout({ children }: { children: React.ReactNode }) {
  return children;
}
