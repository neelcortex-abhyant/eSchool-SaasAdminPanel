"use client";

import { Children, Fragment, isValidElement, useEffect, useRef, useState, type ReactNode } from "react";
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
                    <RowActions view={withView}>{actions ? actions(row) : null}</RowActions>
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

/** Most actions a row shows inline; the rest go in a "More" menu. */
const INLINE_ACTIONS = 3;

function flatten(node: ReactNode): ReactNode[] {
  return Children.toArray(node).flatMap((child) => (isValidElement<{ children?: ReactNode }>(child) && child.type === Fragment ? flatten(child.props.children) : [child]));
}

/**
 * A row's actions. Up to three stay inline; with more, the rest (and View) move into a
 * "More" menu. Menu items stay mounted while it's closed, so a dialog an item opened keeps
 * working after the menu closes.
 */
function RowActions({ view, children }: { view: boolean; children: ReactNode }) {
  const items = flatten(children);
  const [place, setPlace] = useState<{ top: number; right: number } | null>(null);
  const open = place !== null;
  const setOpen = (value: boolean | ((current: boolean) => boolean)) => {
    const next = typeof value === "function" ? value(open) : value;
    const rect = ref.current?.getBoundingClientRect();
    // Fixed to the viewport so a scrolling table can't clip the menu.
    setPlace(next && rect ? { top: rect.bottom + 6, right: Math.max(8, window.innerWidth - rect.right) } : null);
  };
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : event.type === "mousedown" ? !ref.current?.contains(event.target as Node) : !(event.target instanceof Node && ref.current?.contains(event.target))) setPlace(null);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [open]);
  if (items.length <= INLINE_ACTIONS) {
    return (
      <>
        {view ? <RowView /> : null}
        {items}
      </>
    );
  }
  return (
    <>
      {items.slice(0, INLINE_ACTIONS)}
      <span className="row-more" ref={ref}>
        <button type="button" className="link-btn row-more-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
          More <span aria-hidden="true">▾</span>
        </button>
        <span
          className={`row-more-list${open ? " is-open" : ""}`}
          role="menu"
          style={place ? { top: place.top, right: place.right } : undefined}
          onClick={(event) => {
            // Picking an item closes the menu; clicks inside a dialog it opened don't.
            if ((event.target as HTMLElement).closest(".modal-backdrop")) return;
            if ((event.target as HTMLElement).closest("button, a")) setOpen(false);
          }}
        >
          {items.slice(INLINE_ACTIONS)}
          {view ? <RowView /> : null}
        </span>
      </span>
    </>
  );
}
