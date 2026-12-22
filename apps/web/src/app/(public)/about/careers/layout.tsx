import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Careers at SkillSharp',
  description: 'Explore open roles across engineering, faculty training, operations, and product at SkillSharp.',
  alternates: { canonical: '/about/careers' },
  openGraph: {
    title: 'Careers at SkillSharp',
    description: 'Join our team building the next-generation campus-to-corporate employability platform.',
  },
};

export default function CareersLayout({ children }: { children: React.ReactNode }) {
  return children;
}
