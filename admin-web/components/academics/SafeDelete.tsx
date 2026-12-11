"use client";

import { useState } from "react";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toasts";
import { errorMessage } from "@/lib/academics";

/**
 * Confirm, check linked records, then delete (IE-006).
 * The server's delete doesn't check whether anything still uses the record, so `check` looks
 * first and returns a message saying what's in the way, or null when it's safe.
 */
export function SafeDelete({
  name,
  noun,
  body,
  check,
  remove,
  onClose,
  onDeleted,
}: {
  name: string;
  noun: string;
  body?: string;
  check: () => Promise<string | null>;
  remove: () => Promise<void>;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const toast = useToast();
  const [pending, setPending] = useState(false);
  return (
    <ConfirmDialog
      title={`Delete ${name}?`}
      body={body ?? `${name} will be removed. This can't be undone from here.`}
      confirmLabel={`Delete ${noun}`}
      tone="danger"
      pending={pending}
      onCancel={onClose}
      onConfirm={async () => {
        setPending(true);
        try {
          const blocked = await check();
          if (blocked) {
            toast("error", blocked);
            onClose();
            return;
          }
          await remove();
          toast("success", `${name} deleted.`);
          onDeleted();
        } catch (caught) {
          toast("error", errorMessage(caught, `Unable to delete the ${noun}.`));
          onClose();
        } finally {
          setPending(false);
        }
      }}
    />
  );
}

export function countText(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}
