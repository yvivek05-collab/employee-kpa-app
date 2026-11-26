import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { DataTable, type Column } from "./DataTable";
import type { RecordRow } from "../types";

// When onPage / onPageSize are omitted the table pages the given rows itself.
export function EnterpriseTable({
  columns,
  rows,
  total,
  page,
  pageSize,
  onPage,
  onPageSize,
  onRow,
}: {
  columns: Column[];
  rows: RecordRow[];
  total?: number;
  page?: number;
  pageSize?: number;
  onPage?: (p: number) => void;
  onPageSize?: (p: number) => void;
  onRow?: (r: RecordRow) => void;
}) {
  const cache = useQueryClient();
  const [search, setSearch] = useState(""),
    [descending, setDescending] = useState(false),
    [localPage, setLocalPage] = useState(0),
    [localSize, setLocalSize] = useState(20);
  const clientPaging = !onPage;
  const filtered = rows.filter(
    (r) =>
      !search ||
      Object.values(r).some((v) =>
        String(v ?? "")
          .toLowerCase()
          .includes(search.toLowerCase()),
      ),
  );
  const ordered = descending ? [...filtered].reverse() : filtered;
  const currentPage = clientPaging ? Math.min(localPage, Math.max(0, Math.ceil(ordered.length / localSize) - 1)) : page ?? 0;
  const currentSize = clientPaging ? localSize : pageSize ?? 20;
  return (
    <DataTable
      columns={columns}
      data={{
        items: clientPaging ? ordered.slice(currentPage * currentSize, (currentPage + 1) * currentSize) : ordered,
        total: clientPaging ? ordered.length : total ?? ordered.length,
        page: currentPage + 1,
        page_size: currentSize,
      }}
      loading={false}
      error=""
      page={currentPage}
      pageSize={currentSize}
      search={search}
      setSearch={(value) => { setSearch(value); setLocalPage(0); }}
      setPage={clientPaging ? setLocalPage : onPage!}
      setPageSize={clientPaging ? (size) => { setLocalSize(size); setLocalPage(0); } : onPageSize ?? (() => {})}
      refresh={() => { setSearch(""); void cache.invalidateQueries(); }}
      descending={descending}
      toggleSort={() => setDescending((v) => !v)}
      onRow={onRow}
    />
  );
}
