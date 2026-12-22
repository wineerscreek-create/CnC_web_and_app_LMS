import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Learner Success Stories & Institutional Testimonials',
  description: 'Read verified case studies, learner outcomes, and institutional testimonials from SkillSharp and Winners Creek LMS.',
  alternates: { canonical: '/testimonials' },
  openGraph: {
    title: 'Case Studies & Testimonials · SkillSharp',
    description: 'Verified learner success stories and institutional partner feedback.',
  },
};

export default function TestimonialsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
