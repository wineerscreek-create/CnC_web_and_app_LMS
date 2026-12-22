import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Certified Trainers & Industry Faculty',
  description: 'Meet SkillSharp certified trainers, corporate coaches, and industry faculty delivering employability and soft-skills programs.',
  alternates: { canonical: '/trainers' },
  openGraph: {
    title: 'Certified Trainers & Industry Faculty · SkillSharp',
    description: 'Experienced faculty mentoring learners from campus to corporate.',
  },
};

export default function TrainersLayout({ children }: { children: React.ReactNode }) {
  return children;
}
