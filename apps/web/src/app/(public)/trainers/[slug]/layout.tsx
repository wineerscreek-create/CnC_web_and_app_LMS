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
  const fallbackName = humanizeSlug(slug) || 'Faculty Profile';
  let title = `${fallbackName} — Profile, Expertise & Credentials`;
  let description = `View ${fallbackName}'s trainer profile, expertise, certifications, and coaching experience on SkillSharp.`;

  const base = apiBase();
  if (base) {
    try {
      const res = await fetch(`${base}/api/v1/public/trainers/${encodeURIComponent(slug)}`, {
        next: { revalidate: 300 },
      });
      if (res.ok) {
        const json = await res.json();
        const t = json?.data ?? json;
        if (t?.displayName) {
          title = `${t.displayName} — Profile, Expertise & Credentials`;
        }
        if (t?.bio || t?.headline) {
          description = String(t.bio || t.headline).slice(0, 160);
        }
      }
    } catch {
      // Graceful fallback metadata
    }
  }

  return {
    title,
    description,
    alternates: { canonical: `/trainers/${slug}` },
    openGraph: { title: `${title} · SkillSharp`, description },
  };
}

export default function TrainerDetailLayout({ children }: { children: React.ReactNode }) {
  return children;
}
