import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Terms of Service & Academic Integrity',
  description: 'Read the SkillSharp Terms of Service governing platform access, academic integrity, assessments, and institutional accounts.',
  alternates: { canonical: '/terms' },
  openGraph: {
    title: 'Terms of Service & Academic Integrity · SkillSharp',
    description: 'Platform usage terms and academic integrity guidelines.',
  },
};

export default function TermsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
