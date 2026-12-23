import { redirect } from 'next/navigation';

export default function AdminBulkImportRedirectPage() {
  redirect('/admin/departments?tab=import');
}
