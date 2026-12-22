import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'AI Career Tools, Document Studio & Professional Services',
  description: 'Use the ATS Resume Analyzer, document converters, AI career tools, and request institutional or custom training services.',
  alternates: { canonical: '/services' },
  openGraph: {
    title: 'Platform Suite · SkillSharp',
    description: 'AI career tools, document studio, and institutional service requests.',
  },
};

export default function ServicesLayout({ children }: { children: React.ReactNode }) {
  return children;
}
