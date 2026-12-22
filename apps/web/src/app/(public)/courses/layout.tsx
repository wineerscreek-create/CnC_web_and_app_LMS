import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Employability & Career-Readiness Courses',
  description: 'Explore structured campus-to-corporate employability courses, soft-skills tracks, and accredited curricula on SkillSharp.',
  alternates: { canonical: '/courses' },
  openGraph: {
    title: 'Employability & Career-Readiness Courses · SkillSharp',
    description: 'Structured soft-skills, communication, leadership, and career-readiness courses.',
  },
};

export default function CoursesLayout({ children }: { children: React.ReactNode }) {
  return children;
}
