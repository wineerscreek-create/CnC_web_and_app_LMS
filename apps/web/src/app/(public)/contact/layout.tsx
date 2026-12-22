import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Contact Support & Institutional Sales',
  description: 'Contact SkillSharp for learner support, corporate training inquiries, faculty onboarding, or institutional partnerships.',
  alternates: { canonical: '/contact' },
  openGraph: {
    title: 'Contact Support & Institutional Sales · SkillSharp',
    description: 'Reach SkillSharp support, academic partnerships, and enterprise sales.',
  },
};

export default function ContactLayout({ children }: { children: React.ReactNode }) {
  return children;
}
