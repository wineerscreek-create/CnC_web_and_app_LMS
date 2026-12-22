import type { MetadataRoute } from 'next';

const SITE_URL = (process.env.NEXT_PUBLIC_APP_URL || 'http://localhost:3000').replace(/\/+$/, '');

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: '*',
        allow: '/',
        disallow: [
          '/api/',
          '/student/',
          '/trainer/',
          '/admin/',
          '/hod/',
          '/super-admin/',
          '/super_admin/',
          '/operations-center/',
          '/parent/',
          '/recruiter/',
          '/live-classes/',
          '/offline',
          '/unauthorized',
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
