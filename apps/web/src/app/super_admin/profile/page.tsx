import { permanentRedirect } from 'next/navigation';

export default function SuperAdminProfileUnderscoreRedirect() {
  permanentRedirect('/super-admin/profile');
}
