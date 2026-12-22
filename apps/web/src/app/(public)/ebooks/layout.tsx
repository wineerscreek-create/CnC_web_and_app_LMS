import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Digital Learning Resources & Career eBooks',
  description: 'Browse the SkillSharp Resource Library of digital learning guides, communication handbooks, and career eBooks.',
  alternates: { canonical: '/ebooks' },
  openGraph: {
    title: 'Resource Library · SkillSharp',
    description: 'Curated eBooks and digital guides for employability and career growth.',
  },
};

export default function EbooksLayout({ children }: { children: React.ReactNode }) {
  return children;
}
