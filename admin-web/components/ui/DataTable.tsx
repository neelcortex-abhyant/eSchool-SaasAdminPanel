"use client";

import { useRef, type ReactNode } from "react";
import { RowView, TableToolbar } from "@/components/ui/TableTools";

export type Column<T> = {
  key: string;
  label: string;
  render: (row: T) => ReactNode;
  /** Set to make the header a sort button. The value is passed to onSort. */
  sortKey?: string;
};

export type SortState = { key: string; order: "asc" | "desc" };

/**
 * Table that turns into stacked cards on narrow screens. Each cell carries its column label
 * in data-label, which the mobile CSS shows next to the value.
 */
export function DataTable<T extends { id: number }>({
  columns,
  rows,
  loading,
  emptyText,
  actions,
  sort,
  onSort,
  exportTitle,
  rowView = true,
  allRows,
}: {
  columns: Column<T>[];
  rows: T[];
  loading: boolean;
  emptyText: string;
  actions?: (row: T) => ReactNode;
  sort?: SortState;
  onSort?: (key: string) => void;
  /** Name for Download/PDF/Share (defaults to the page title). Pass false to hide the export bar. */
  exportTitle?: string | false;
  /** Adds "View" (the record with its own Download/PDF/Share) to each row. */
  rowView?: boolean;
  /** Every row that matches the filters (all pages), so Download/PDF aren't limited to this page. */
  allRows?: T[];
}) {
  const scope = useRef<HTMLDivElement>(null);
  const withView = rowView && exportTitle !== false;
  const hasActions = Boolean(actions) || withView;
  const span = columns.length + (hasActions ? 1 : 0);
  return (
    <div className="table-scope" ref={scope}>
    {exportTitle !== false && rows.length > 0 ? <TableToolbar scope={scope} title={exportTitle || undefined} /> : null}
    <div className="table-wrap">
      <table className="data-table acad-table" aria-busy={loading}>
        <thead>
          <tr>
            {columns.map((column) => {
              const sorted = sort && column.sortKey === sort.key ? sort.order : null;
              return (
                <th key={column.key} scope="col" aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined}>
                  {column.sortKey && onSort ? (
                    <button className="sort-btn" type="button" onClick={() => onSort(column.sortKey as string)}>
                      {column.label}
                      <span aria-hidden className="sort-mark">
                        {sorted === "asc" ? " ▲" : sorted === "desc" ? " ▼" : " ↕"}
                      </span>
                    </button>
                  ) : (
                    column.label
                  )}
                </th>
              );
            })}
            {hasActions ? (
              <th scope="col" data-export-skip>
                <span className="acad-sr">Actions</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {loading && rows.length === 0 ? (
            [0, 1, 2].map((index) => (
              <tr key={`skeleton-${index}`} className="acad-skeleton-row">
                <td colSpan={span}>
                  <div className="skeleton" style={{ height: 18 }} />
                </td>
              </tr>
            ))
          ) : rows.length === 0 ? (
            <tr className="acad-empty-row">
              <td colSpan={span}>
                <div className="empty-state">{emptyText}</div>
              </td>
            </tr>
          ) : (
            rows.map((row) => (
              <tr key={row.id} className={loading ? "is-stale" : undefined}>
                {columns.map((column) => (
                  <td key={column.key} data-label={column.label}>
                    {column.render(row)}
                  </td>
                ))}
                {hasActions ? (
                  <td className="acad-row-actions" data-label="" data-export-skip>
                    {withView ? <RowView /> : null}
                    {actions ? actions(row) : null}
                  </td>
                ) : null}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
    {allRows && allRows.length > rows.length ? (
      <table hidden data-export-source aria-hidden>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key}>{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {allRows.map((row) => (
            <tr key={row.id}>
              {columns.map((column) => (
                <td key={column.key}>{column.render(row)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    ) : null}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  if (total === 0) return null;
  const first = (page - 1) * pageSize + 1;
  const last = Math.min(total, page * pageSize);
  return (
    <nav className="acad-pager" aria-label="Pagination">
      <span className="muted">
        {first}–{last} of {total}
      </span>
      <div className="acad-pager-buttons">
        <button className="btn-pill btn-pill-green-soft" type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </button>
        <span className="muted">
          Page {page} of {lastPage}
        </span>
        <button className="btn-pill btn-pill-green-soft" type="button" disabled={page >= lastPage} onClick={() => onPage(page + 1)}>
          Next
        </button>
      </div>
    </nav>
  );
}
