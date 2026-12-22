import type { Metadata } from 'next';

function apiBase(): string {
  const target = process.env.API_PROXY_TARGET || process.env.NEXT_PUBLIC_API_URL || '';
  if (!target) return '';
  const normalized = target.startsWith('http') ? target : `https://${target}`;
  return normalized.replace(/\/+$/, '');
}

function humanizeSlug(slug: string): string {
  return decodeURIComponent(slug)
    .replace(/[-_]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const fallbackTitle = humanizeSlug(slug) || 'Course Details';
  let title = `${fallbackTitle} — Curriculum, Syllabus & Outcomes`;
  let description = `Explore ${fallbackTitle} on SkillSharp: curriculum, modules, duration, and employability outcomes.`;

  const base = apiBase();
  if (base) {
    try {
      const res = await fetch(`${base}/api/v1/home/courses/${encodeURIComponent(slug)}`, {
        next: { revalidate: 300 },
      });
      if (res.ok) {
        const json = await res.json();
        const data = json?.data ?? json;
        if (data?.title) {
          title = `${data.title} — Curriculum, Syllabus & Outcomes`;
        }
        if (data?.description) {
          description = String(data.description).slice(0, 160);
        }
      }
    } catch {
      // Graceful fallback metadata when API is unreachable during static/build checks
    }
  }

  return {
    title,
    description,
    alternates: { canonical: `/courses/${slug}` },
    openGraph: { title: `${title} · SkillSharp`, description },
  };
}

export default function CourseDetailLayout({ children }: { children: React.ReactNode }) {
  return children;
}
