'use client';

import {
  Activity,
  Building2,
  Clock,
  GraduationCap,
  Layers,
  Radio,
  Users,
} from 'lucide-react';

import { BarCompare, ChartCard, LineTrend } from '@/components/charts';
import { HeroBanner } from '@/components/dashboard/HeroBanner';
import { StatCard } from '@/components/shared/stat-card';
import { AsyncSection } from '@/components/shared/state';
import { StatusBadge } from '@/components/shared/status-badge';
import { Card, CardBody, CardHeader, CardSubtitle, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { formatTime, num } from '@/lib/format';

export default function AdminDashboardPage() {
  const query = useApi<any>('/admin/dashboard');

  return (
    <div className="space-y-6">
      <AsyncSection query={query} skeleton="kpis">
        {(rawData) => {
          const data = {
            institution: rawData?.institution ?? { name: 'Institution', code: '' },
            quickActions: Array.isArray(rawData?.quickActions) ? rawData.quickActions : [],
            kpis: {
              totalStudents: rawData?.kpis?.totalStudents ?? 0,
              totalTrainers: rawData?.kpis?.totalTrainers ?? 0,
              departments: rawData?.kpis?.departments ?? 0,
              activeBatches: rawData?.kpis?.activeBatches ?? 0,
              averageInstitutionalEediScore: rawData?.kpis?.averageInstitutionalEediScore ?? null,
              averageScoreHasData: Boolean(rawData?.kpis?.averageScoreHasData),
            },
            attendanceTrend: Array.isArray(rawData?.attendanceTrend) ? rawData.attendanceTrend : [],
            studentsPerDepartment: Array.isArray(rawData?.studentsPerDepartment) ? rawData.studentsPerDepartment : [],
            classMonitoring: {
              sessionsToday: rawData?.classMonitoring?.sessionsToday ?? 0,
              liveNow: rawData?.classMonitoring?.liveNow ?? 0,
              sessions: Array.isArray(rawData?.classMonitoring?.sessions) ? rawData.classMonitoring.sessions : [],
            },
            enrollments: rawData?.enrollments ?? {},
            systemAndAiUsage: rawData?.systemAndAiUsage ?? {
              aiCalls24h: 0,
              averageLatencyMs: 0,
              failures24h: 0,
              queue: { active: 0, queued: 0 },
              providers: {},
            },
          };
          return (
            <div className="space-y-6">
              {/* Customizable Hero Banner (P0) */}
              <HeroBanner
                userName={data.institution.name}
                userRole="Institution Admin"
                roleSubtitle={`Institution Code: ${data.institution.code || 'Active Node'}`}
                statLabel="Total Cohort"
                statValue={num(data.kpis.totalStudents)}
                statSubtext={`${num(data.kpis.departments)} Departments · ${num(data.kpis.activeBatches)} Batches`}
                primaryAction={{
                  label: 'Departments & Batches',
                  href: '/admin/departments',
                  icon: <Building2 className="size-4" />,
                }}
                secondaryAction={{
                  label: 'Trainers & Access',
                  href: '/admin/trainers',
                  icon: <GraduationCap className="size-4" />,
                }}
              />

              {/* 5 KPI Stat Cards */}
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
                <StatCard
                  label="Total Participants"
                  value={num(data.kpis.totalStudents)}
                  icon={<Users className="text-foreground" />}
                  tone="charcoal"
                />
                <StatCard
                  label="Faculty Trainers"
                  value={num(data.kpis.totalTrainers)}
                  icon={<GraduationCap className="text-foreground" />}
                  tone="mustard"
                />
                <StatCard
                  label="Departments"
                  value={num(data.kpis.departments)}
                  icon={<Building2 className="text-foreground" />}
                  tone="charcoal"
                />
                <StatCard
                  label="Active Batches"
                  value={num(data.kpis.activeBatches)}
                  icon={<Layers className="text-foreground" />}
                  tone="charcoal"
                />
                <StatCard
                  label="Average Readiness"
                  value={num(data.kpis.averageInstitutionalEediScore, 1)}
                  outOf={100}
                  icon={<Activity className="text-foreground" />}
                  tone="mustard"
                  hasData={data.kpis.averageScoreHasData}
                />
              </div>

              {/* Charts Grid */}
              <div className="grid gap-6 xl:grid-cols-2">
                <ChartCard
                  title="Campus Attendance Velocity"
                  subtitle="Institution-wide aggregate across the last eight weeks"
                  description={data.attendanceTrend
                    .map((week: any) => `${week.label}: ${week.percentage}%`)
                    .join('; ')}
                  isEmpty={!data.attendanceTrend.some((week: any) => week.hasSession)}
                  height={220}
                >
                  <LineTrend
                    data={data.attendanceTrend}
                    xKey="label"
                    series={[{ key: 'percentage', label: 'Attendance %' }]}
                    unit="%"
                  />
                </ChartCard>

                <ChartCard
                  title="Enrollment Distribution by Department"
                  subtitle="Participant allocation across academic streams"
                  description={data.studentsPerDepartment
                    .map((row: any) => `${row.code}: ${row.students}`)
                    .join('; ')}
                  isEmpty={data.studentsPerDepartment.length === 0}
                  height={220}
                >
                  <BarCompare
                    data={data.studentsPerDepartment}
                    xKey="code"
                    valueKey="students"
                    domain={[0, Math.max(...data.studentsPerDepartment.map((r: any) => r.students), 10)]}
                  />
                </ChartCard>
              </div>

              {/* Class Monitoring & Infrastructure Telemetry */}
              <div className="grid gap-5 xl:grid-cols-[1.3fr_1fr]">
                <Card className="border-border bg-card shadow-xs">
                  <CardHeader className="pb-2.5 border-b border-border flex flex-row items-center justify-between">
                    <div>
                      <CardTitle className="text-sm font-semibold font-heading text-foreground">Live Class Operations</CardTitle>
                      <CardSubtitle className="text-xs text-muted-foreground">
                        {num(data.classMonitoring.sessionsToday)} session(s) today ·{' '}
                        {num(data.classMonitoring.liveNow)} currently live
                      </CardSubtitle>
                    </div>
                    <Radio
                      className={
                        data.classMonitoring.liveNow > 0
                          ? 'size-4 text-emerald-500 animate-pulse'
                          : 'size-4 text-muted-foreground'
                      }
                      aria-hidden
                    />
                  </CardHeader>
                  <CardBody className="pt-3">
                    {data.classMonitoring.sessions.length === 0 ? (
                      <p className="py-6 text-center text-xs text-muted-foreground">
                        No training sessions scheduled today across departments.
                      </p>
                    ) : (
                      <ul className="divide-y divide-border">
                        {data.classMonitoring.sessions.map((session: any) => (
                          <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 transition-colors hover:bg-muted/40 rounded-lg px-2">
                            <div className="min-w-[180px] flex-1">
                              <p className="text-xs font-semibold text-foreground">{session.topic}</p>
                              <p className="mt-0.5 text-[11px] text-muted-foreground">
                                {session.batchName} · {session.trainerName}
                              </p>
                            </div>
                            <p className="tnum flex items-center gap-1.5 text-xs font-mono text-muted-foreground">
                              <Clock className="size-3 text-muted-foreground" aria-hidden />
                              {formatTime(session.date)} – {formatTime(session.endsAt)}
                            </p>
                            <StatusBadge status={session.status} />
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardBody>
                </Card>

                <Card className="border-border bg-card shadow-xs">
                  <CardHeader className="pb-2.5 border-b border-border">
                    <CardTitle className="text-sm font-semibold font-heading text-foreground">Enrollment Status Breakdown</CardTitle>
                    <CardSubtitle className="text-xs text-muted-foreground">Student status tally across the college</CardSubtitle>
                  </CardHeader>
                  <CardBody className="pt-3">
                    <ul className="space-y-2">
                      {Object.entries(data.enrollments).map(([status, count]) => (
                        <li key={status} className="flex items-center justify-between p-2 rounded-lg bg-muted/30 border border-border">
                          <StatusBadge status={status} />
                          <span className="tnum text-xs font-semibold font-mono text-foreground">{num(count as number)}</span>
                        </li>
                      ))}
                    </ul>
                  </CardBody>
                </Card>
              </div>
            </div>
          );
        }}
      </AsyncSection>
    </div>
  );
}
