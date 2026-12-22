import type { Metadata } from 'next';

function apiBase(): string {
  const target = process.env.API_PROXY_TARGET || process.env.NEXT_PUBLIC_API_URL || '';
  if (!target) return '';
  const normalized = target.startsWith('http') ? target : `https://${target}`;
  return normalized.replace(/\/+$/, '');
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ ebookId: string }>;
}): Promise<Metadata> {
  const { ebookId } = await params;
  let title = 'eBook Reader — Read & Preview';
  let description = 'Preview and read curated employability and career-readiness eBooks in the SkillSharp Resource Library.';

  const base = apiBase();
  if (base) {
    try {
      const res = await fetch(`${base}/api/v1/ebooks/${encodeURIComponent(ebookId)}`, {
        next: { revalidate: 300 },
      });
      if (res.ok) {
        const json = await res.json();
        const book = json?.data ?? json;
        if (book?.title) {
          title = `${book.title} — Read & Preview`;
        }
        if (book?.description || book?.summary) {
          description = String(book.description || book.summary).slice(0, 160);
        }
      }
    } catch {
      // Graceful fallback metadata
    }
  }

  return {
    title,
    description,
    alternates: { canonical: `/ebooks/${ebookId}` },
    openGraph: { title: `${title} · SkillSharp`, description },
  };
}

export default function EbookDetailLayout({ children }: { children: React.ReactNode }) {
  return children;
}
