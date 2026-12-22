import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  AlertTriangle,
  Award,
  BarChart3,
  Bell,
  BookOpen,
  Briefcase,
  Building2,
  CalendarCheck,
  CalendarDays,
  ClipboardCheck,
  ClipboardList,
  CreditCard,
  FileSpreadsheet,
  FileText,
  Gamepad2,
  GraduationCap,
  HardDrive,
  Layers,
  LayoutGrid,
  Lock,
  MessageSquare,
  Server,
  Settings,
  ShieldCheck,
  Target,
  TrendingUp,
  Upload,
  UserCheck,
  Users,
  Video,
} from 'lucide-react';

import type { Role } from './roleRoutes';
export { ROLE_LABEL } from './roleRoutes';

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  /** Rendered but visibly locked — for restricted scope items. */
  locked?: boolean;
  lockReason?: string;
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
}

/** Student Portal — Standardized 4-group sidebar hierarchy. */
const STUDENT: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { label: 'Overview', href: '/student/dashboard', icon: LayoutGrid },
    ],
  },
  {
    label: 'Learning',
    items: [
      { label: 'Enrolled Courses', href: '/student/learning', icon: BookOpen },
      { label: 'Live Sessions', href: '/student/live-classes', icon: Video },
      { label: 'Resource Library', href: '/student/ebooks', icon: BookOpen },
      { label: 'Offline Workspace', href: '/student/offline', icon: HardDrive },
    ],
  },
  {
    label: 'Practice & Evaluation',
    items: [
      { label: 'Practice Lab', href: '/student/practice', icon: Target },
      { label: 'Skill Simulations', href: '/student/games', icon: Gamepad2 },
      { label: 'Assessments', href: '/student/assessments', icon: ClipboardList },
      { label: 'Competency Index (EEDI)', href: '/student/eedi', icon: ShieldCheck },
      { label: 'Learning Analytics', href: '/student/progress', icon: BarChart3 },
    ],
  },
  {
    label: 'Career & Account',
    items: [
      { label: 'ATS Resume Analyzer', href: '/student/resume-analyzer', icon: FileText },
      { label: 'Credentials & Badges', href: '/student/achievements', icon: Award },
      { label: 'AI Coach & Messaging', href: '/student/chat', icon: MessageSquare },
      { label: 'Billing & Invoices', href: '/student/payments', icon: CreditCard },
      { label: 'Career Profile & Plan', href: '/student/profile', icon: UserCheck },
      { label: 'Account Settings', href: '/student/settings', icon: Settings },
    ],
  },
];

/** Trainer Portal — Standardized 4-group sidebar hierarchy. */
const TRAINER: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { label: 'Overview', href: '/trainer/dashboard', icon: LayoutGrid },
      { label: 'Action Alerts', href: '/trainer/alerts', icon: AlertTriangle },
    ],
  },
  {
    label: 'Teaching',
    items: [
      { label: 'Assigned Cohorts', href: '/trainer/batches', icon: Users },
      { label: 'Learners', href: '/trainer/students', icon: GraduationCap },
      { label: 'Live Sessions & Materials', href: '/trainer/classes', icon: CalendarDays },
      { label: 'Session Attendance', href: '/trainer/attendance', icon: CalendarCheck },
      { label: 'Teaching Invitations', href: '/trainer/invitations', icon: Award },
    ],
  },
  {
    label: 'Evaluation & Content',
    items: [
      { label: 'Assessments', href: '/trainer/assessments', icon: Target },
      { label: 'Assignments', href: '/trainer/assignments', icon: ClipboardList },
      { label: 'Rubric Evaluations', href: '/trainer/evaluations', icon: ClipboardCheck },
      { label: 'Skill Simulations', href: '/trainer/games', icon: Gamepad2 },
      { label: 'Content Library', href: '/trainer/ebooks', icon: BookOpen },
    ],
  },
  {
    label: 'Insights & Communication',
    items: [
      { label: 'Curriculum Progress', href: '/trainer/course-progress', icon: TrendingUp },
      { label: 'Analytics & Exports', href: '/trainer/reports', icon: FileSpreadsheet },
      { label: 'Batch Messaging', href: '/trainer/chat', icon: MessageSquare },
    ],
  },
];

/** HOD / SPOC Portal — Strictly isolated to the user's department. */
const HOD: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { label: 'Department Overview', href: '/hod/dashboard', icon: LayoutGrid },
    ],
  },
  {
    label: 'Operations',
    items: [
      { label: 'Learners', href: '/hod/participants', icon: Users },
      { label: 'Enrollments', href: '/hod/enrollment', icon: ClipboardList },
      { label: 'Faculty Roster', href: '/hod/trainers', icon: GraduationCap },
      { label: 'Attendance Analytics', href: '/hod/attendance', icon: CalendarCheck },
    ],
  },
  {
    label: 'Performance & Governance',
    items: [
      { label: 'Competency Assessments', href: '/hod/assessments', icon: BarChart3 },
      { label: 'Simulation Analytics', href: '/hod/games', icon: Gamepad2 },
      { label: 'Department Reports', href: '/hod/reports', icon: FileSpreadsheet },
      { label: 'Audit Logs', href: '/hod/audit-logs', icon: ShieldCheck },
    ],
  },
];

/** Admin Portal — Standardized 4-group sidebar hierarchy. */
const ADMIN: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { label: 'Institution Overview', href: '/admin/dashboard', icon: LayoutGrid },
    ],
  },
  {
    label: 'Structure & Access',
    items: [
      { label: 'Departments & Cohorts', href: '/admin/departments', icon: Building2 },
      { label: 'Faculty & Permissions', href: '/admin/trainers', icon: GraduationCap },
      { label: 'Users & RBAC', href: '/admin/users', icon: Users },
      { label: 'Data Import (CSV)', href: '/admin/bulk-import', icon: Upload },
    ],
  },
  {
    label: 'Intelligence & Analytics',
    items: [
      { label: 'Competency Index (EEDI)', href: '/admin/eedi', icon: ShieldCheck },
      { label: 'Simulation Analytics', href: '/admin/games', icon: Gamepad2 },
      { label: 'Reports & Exports', href: '/admin/reports', icon: BarChart3 },
    ],
  },
  {
    label: 'Finance & Governance',
    items: [
      { label: 'Billing & Ledger', href: '/admin/payments', icon: CreditCard },
      { label: 'System & AI Usage', href: '/admin/system', icon: Server },
      { label: 'Audit Log', href: '/admin/audit-log', icon: ClipboardList },
    ],
  },
];

/** Super Admin Portal — Standardized 4-group sidebar hierarchy. */
const SUPER_ADMIN: NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { label: 'Platform Overview', href: '/super-admin', icon: LayoutGrid },
    ],
  },
  {
    label: 'Tenants & Catalog',
    items: [
      { label: 'Academic Tenants', href: '/super-admin/colleges', icon: Building2 },
      { label: 'Enterprise Tenants', href: '/super-admin/corporates', icon: Briefcase },
      { label: 'Course Catalog', href: '/super-admin/courses', icon: BookOpen },
      { label: 'Content Moderation', href: '/super-admin/ebooks', icon: BookOpen },
      { label: 'Simulation Engine', href: '/super-admin/games', icon: Gamepad2 },
    ],
  },
  {
    label: 'People & Quality',
    items: [
      { label: 'Users & RBAC', href: '/super-admin/users', icon: Users },
      { label: 'Staff Provisioning', href: '/super-admin/staff-management', icon: ShieldCheck },
      { label: 'Faculty Meetings', href: '/super-admin/meetings', icon: Video },
      { label: 'Assessment Registry', href: '/super-admin/assessments', icon: ClipboardList },
      { label: 'EEDI Benchmarks', href: '/super-admin/eedi', icon: BarChart3 },
      { label: 'Reviews & Testimonials', href: '/super-admin/feedback', icon: MessageSquare },
    ],
  },
  {
    label: 'Business & Platform',
    items: [
      { label: 'Revenue & GST Ledger', href: '/super-admin/payments', icon: CreditCard },
      { label: 'Service Queue', href: '/super-admin/services', icon: Layers },
      { label: 'Recruitment (ATS)', href: '/super-admin/careers', icon: Briefcase },
      { label: 'Infrastructure & Telemetry', href: '/super-admin/system', icon: Server },
    ],
  },
];

const RESERVED: NavGroup[] = [
  { items: [{ label: 'Overview', href: '#', icon: Activity }] },
];

export const NAVIGATION: Record<Role, NavGroup[]> = {
  STUDENT: STUDENT,
  TRAINER: TRAINER,
  HOD: HOD,
  ADMIN: ADMIN,
  SUPER_ADMIN: SUPER_ADMIN,
  PLACEMENT_CELL: RESERVED,
  RECRUITER: RESERVED,
  PARENT: RESERVED,
};

/** Student uses the light chrome; staff portals use the navy/standard sidebar. */
export const SIDEBAR_THEME: Record<Role, 'light' | 'navy'> = {
  STUDENT: 'light',
  TRAINER: 'navy',
  HOD: 'navy',
  ADMIN: 'navy',
  SUPER_ADMIN: 'navy',
  PLACEMENT_CELL: 'navy',
  RECRUITER: 'navy',
  PARENT: 'navy',
};

export const PORTAL_SUBTITLE: Record<Role, string> = {
  STUDENT: 'Learner Portal',
  TRAINER: 'Faculty Portal',
  HOD: 'SPOC / HOD Portal',
  ADMIN: 'Institution Admin',
  SUPER_ADMIN: 'Platform Admin',
  PLACEMENT_CELL: 'Placement Cell',
  RECRUITER: 'Recruiter',
  PARENT: 'Parent',
};

export const PORTAL_BRAND: Partial<Record<Role, string>> = {
  HOD: 'Soft-Skills Program',
};

export const SETTINGS_ITEM: NavItem = {
  label: 'Account Settings',
  href: '/student/settings',
  icon: Settings,
};

export const NOTIFICATION_ICONS: Record<string, LucideIcon> = {
  assignment_due: ClipboardList,
  class_reminder: Video,
  assessment_feedback: BarChart3,
  weak_student: AlertTriangle,
  new_enrollment: UserCheck,
  certificate_eligibility: Award,
  report_ready: FileSpreadsheet,
  report_failed: AlertTriangle,
  security: ShieldCheck,
  attendance_defaulter: CalendarCheck,
  low_assessment_score: TrendingUp,
  account: Users,
  import_complete: Upload,
  assessment_assigned: ClipboardList,
  assessment_starting: Activity,
  assessment_deadline: AlertTriangle,
  assessment_result: BarChart3,
  class_scheduled: CalendarDays,
  class_starting: Video,
  class_live: Video,
  class_cancelled: AlertTriangle,
  assignment_assigned: FileText,
  academic_announcement: Bell,
  default: Bell,
};

export { Lock };
