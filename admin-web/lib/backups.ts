/**
 * Platform backups (super admin): GET/POST /super-admin/backups,
 * GET /super-admin/backups/{id}/download, and
 * POST /super-admin/backups/{id}/restore {confirmation: "RESTORE"}.
 * A completed backup is a pg_dump file. Restore records the request; the live
 * database is replaced only by an operator using the downloaded dump.
 */
export type Backup = {
  id: number;
  status: string;
  size_bytes: number | null;
  checksum: string | null;
  error_message: string | null;
  expires_at: string | null;
  created_at: string | null;
};

const STATUS: Record<string, { label: string; tone: string }> = {
  pending: { label: "In progress", tone: "pending" },
  metadata_only: { label: "Record only, not a database copy", tone: "pending" },
  completed: { label: "Database copy ready", tone: "paid" },
  failed: { label: "Failed", tone: "failed" },
  restored_requested: { label: "Restore requested", tone: "pending" },
};

export function backupStatus(status: string): { label: string; tone: string } {
  return STATUS[status] ?? { label: status || "Unknown", tone: "pending" };
}
