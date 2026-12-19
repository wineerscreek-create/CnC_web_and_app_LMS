'use client';

import * as React from 'react';
import { Layers } from 'lucide-react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/shared/page-header';
import { AsyncSection } from '@/components/shared/state';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { useApi } from '@/hooks/useApi';
import { api, ApiError } from '@/lib/api';

const STATUSES = ['SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'IN_PROGRESS', 'COMPLETED'];

export default function SuperAdminServicesPage() {
  const query = useApi<any[]>('/services/admin/requests');
  const [selected, setSelected] = React.useState<any>(null);
  const [statusVal, setStatusVal] = React.useState('UNDER_REVIEW');
  const [notes, setNotes] = React.useState('');
  const [responseText, setResponseText] = React.useState('');
  const [saving, setSaving] = React.useState(false);

  async function handleUpdate(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setSaving(true);
    try {
      await api.patch(`/services/admin/requests/${selected.id}`, {
        status: statusVal,
        adminNotes: notes || undefined,
        adminResponse: responseText || undefined,
      });
      toast.success('Service request updated.');
      setSelected(null);
      query.refetch();
    } catch (err) {
      toast.error((err as ApiError).message || 'Failed to update request.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Service Requests Management"
        description="Review, assign, update status, and respond to training, software, and AI service requests."
      />

      <AsyncSection query={query} skeleton="cards">
        {(rows) => {
          const list = Array.isArray(rows) ? rows : [];
          return (
            <div className="grid gap-6 lg:grid-cols-3">
              <div className="lg:col-span-2 space-y-3">
                {list.length === 0 ? (
                  <Card className="p-8 text-center text-sm text-muted-foreground">
                    No service requests submitted yet.
                  </Card>
                ) : (
                  list.map((r) => (
                    <Card key={r.id} className="border-border bg-card shadow-card">
                      <CardBody className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-primary font-bold">{r.tracking_code}</span>
                            <Badge tone="neutral">{r.service_category}</Badge>
                            <Badge tone={r.status === 'COMPLETED' ? 'mustard' : 'neutral'}>{r.status}</Badge>
                          </div>
                          <p className="text-sm font-bold text-heading truncate">{r.title}</p>
                          <p className="text-xs text-muted-foreground">
                            {r.requester_name} ({r.requester_email}) {r.organization ? `· ${r.organization}` : ''}
                          </p>
                        </div>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            setSelected(r);
                            setStatusVal(r.status);
                            setNotes(r.admin_notes || '');
                            setResponseText(r.admin_response || '');
                          }}
                        >
                          Manage
                        </Button>
                      </CardBody>
                    </Card>
                  ))
                )}
              </div>

              {selected && (
                <Card className="h-fit border-primary/40 bg-card shadow-card">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Layers className="size-4 text-primary" />
                      {selected.tracking_code}
                    </CardTitle>
                  </CardHeader>
                  <CardBody>
                    <form onSubmit={handleUpdate} className="space-y-3 text-sm">
                      <p className="text-xs text-muted-foreground whitespace-pre-line">{selected.description}</p>
                      <select
                        value={statusVal}
                        onChange={(e) => setStatusVal(e.target.value)}
                        className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                      >
                        {STATUSES.map((s) => (
                          <option key={s} value={s}>{s}</option>
                        ))}
                      </select>
                      <textarea
                        rows={3}
                        placeholder="Internal admin notes"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                      />
                      <textarea
                        rows={3}
                        placeholder="Visible response to requester"
                        value={responseText}
                        onChange={(e) => setResponseText(e.target.value)}
                        className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                      />
                      <div className="flex gap-2">
                        <Button type="submit" size="sm" disabled={saving}>
                          {saving ? 'Saving...' : 'Save Update'}
                        </Button>
                        <Button type="button" size="sm" variant="ghost" onClick={() => setSelected(null)}>
                          Close
                        </Button>
                      </div>
                    </form>
                  </CardBody>
                </Card>
              )}
            </div>
          );
        }}
      </AsyncSection>
    </div>
  );
}
