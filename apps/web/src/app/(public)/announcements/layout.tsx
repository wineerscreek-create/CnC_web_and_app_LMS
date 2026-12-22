import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Platform Announcements & Program Notices',
  description: 'Stay up to date with official SkillSharp LMS announcements, cohort schedules, and platform notices.',
  alternates: { canonical: '/announcements' },
  openGraph: {
    title: 'Notices & Announcements · SkillSharp',
    description: 'Official announcements and program updates from SkillSharp.',
  },
};

export default function AnnouncementsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
