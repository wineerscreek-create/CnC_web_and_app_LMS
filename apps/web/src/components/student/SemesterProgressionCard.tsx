'use client';

import { AlertTriangle, ArrowUpRight, Calendar, CheckCircle2, CreditCard } from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { ApiError, api } from '@/lib/api';

export function SemesterProgressionCard() {
  const query = useApi<any>('/student/semester-lifecycle');
  const [upgrading, setUpgrading] = React.useState(false);
  const data = query.data;

  if (!data || !data.hasEnrollment) return null;

  const isExpired = Boolean(data.isExpired);
  const cur = data.currentSchedule;

  const handleUpgrade = async () => {
    setUpgrading(true);
    try {
      const res = await api.post<any>('/student/semester-lifecycle/upgrade', {
        enrollmentId: data.enrollmentId,
      });
      const result = res?.data ?? res;
      if (result?.upgraded) {
        toast.success(result.message || `Upgraded to Semester ${result.currentSemester}!`);
        query.refetch();
      } else {
        toast.info(result?.message || 'Payment verification required before upgrading.');
      }
    } catch (err) {
      toast.error((err as ApiError).message || 'Could not upgrade semester.');
    } finally {
      setUpgrading(false);
    }
  };

  return (
    <Card
      className={
        isExpired
          ? 'border-rose-400/60 bg-rose-50/40 dark:bg-rose-950/20'
          : 'border-border bg-card'
      }
    >
      <CardBody className="p-4 sm:p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Calendar className="size-4 text-primary" aria-hidden />
              <span className="font-heading text-sm font-bold text-foreground">
                Semester {data.currentSemester}
              </span>
              <Badge tone={isExpired ? 'danger' : data.effectiveStatus === 'ACTIVE' ? 'success' : 'neutral'}>
                {data.effectiveStatus}
              </Badge>
              {data.feeStatus && data.feeStatus !== 'NOT_APPLICABLE' && (
                <Badge tone={data.feeStatus === 'PAID' || data.feeStatus === 'EXEMPT' ? 'success' : 'amber'}>
                  Fee: {data.feeStatus.replace('_', ' ')}
                </Badge>
              )}
            </div>

            {isExpired && (
              <p className="flex items-center gap-1.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
                <AlertTriangle className="size-3.5 shrink-0" aria-hidden />
                Semester Expired — active learning content for Semester {data.currentSemester} is closed. Your account, login, payment history, and past records remain accessible.
              </p>
            )}

            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>Start: {cur?.startDate || 'Not set'}</span>
              <span>Deadline: {cur?.endDate || 'Not set'}</span>
              {data.remainingDays !== null && data.remainingDays !== undefined && (
                <span>
                  {data.remainingDays >= 0
                    ? `${data.remainingDays} day(s) remaining`
                    : `${Math.abs(data.remainingDays)} day(s) overdue`}
                </span>
              )}
              {data.nextSemester && <span>Next: Semester {data.nextSemester}</span>}
            </div>

            {data.upgradeEligibilityReason && (
              <p className="text-[11px] text-muted-foreground">{data.upgradeEligibilityReason}</p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {data.upgradeEligible && (data.feeStatus === 'PAYMENT_REQUIRED' || data.feeStatus === 'PENDING') && (
              <Button asChild size="sm" variant="secondary">
                <Link href="/student/payments">
                  <CreditCard className="mr-1.5 size-3.5" aria-hidden />
                  {data.feeStatus === 'PENDING' ? 'View Pending Payment' : 'Pay Semester Fee'}
                </Link>
              </Button>
            )}

            {data.upgradeEligible && (
              <Button size="sm" variant="primary" disabled={upgrading} onClick={handleUpgrade}>
                {data.feeStatus === 'PAID' || data.feeStatus === 'EXEMPT' ? (
                  <CheckCircle2 className="mr-1.5 size-3.5" aria-hidden />
                ) : (
                  <ArrowUpRight className="mr-1.5 size-3.5" aria-hidden />
                )}
                {upgrading ? 'Upgrading…' : `Upgrade to Semester ${data.nextSemester}`}
              </Button>
            )}
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
