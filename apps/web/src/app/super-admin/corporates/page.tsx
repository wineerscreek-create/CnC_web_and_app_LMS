import { redirect } from 'next/navigation';

export default function SuperAdminCorporatesRedirectPage() {
  redirect('/super-admin/colleges?tab=enterprise');
}
