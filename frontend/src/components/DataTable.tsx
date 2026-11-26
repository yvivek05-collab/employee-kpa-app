import { useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  FormControlLabel,
  IconButton,
  Menu,
  MenuItem,
  Skeleton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TablePagination,
  TableRow,
  TextField,
} from "@mui/material";
import { Columns3, RefreshCw, Search, ChevronDown } from "lucide-react";
import type { Page, RecordRow } from "../types";
export interface Column {
  key: string;
  label: string;
  render?: (row: RecordRow) => React.ReactNode;
}
interface Props {
  className?: string;
  toolbarExtra?: React.ReactNode;
  searchPlaceholder?: string;
  rowActionIcon?: React.ReactNode;
  columns: Column[];
  data?: Page<RecordRow>;
  loading: boolean;
  error: string;
  page: number;
  pageSize: number;
  search: string;
  setPage: (n: number) => void;
  setPageSize: (n: number) => void;
  setSearch: (s: string) => void;
  refresh: () => void;
  onRow?: (row: RecordRow) => void;
  rowActions?: (row: RecordRow) => React.ReactNode;
  descending: boolean;
  toggleSort: () => void;
}
export function DataTable(p: Props) {
  const [hidden, setHidden] = useState<string[]>([]),
    [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const columns = p.columns.filter((c) => !hidden.includes(c.key));
  return (
    <section className={`table-panel ${p.className || ""}`}>
      <div className="table-toolbar">
        <TextField
          size="small"
          placeholder={p.searchPlaceholder || "Search records…"}
          aria-label="Search records"
          value={p.search}
          onChange={(e) => {
            p.setSearch(e.target.value);
            p.setPage(0);
          }}
          slotProps={{
            input: {
              startAdornment: <Search size={17} className="search-icon" />,
            },
          }}
        />
        {p.toolbarExtra}
        <div>
          <Button
            size="small"
            onClick={p.toggleSort}
            endIcon={<ChevronDown size={15} />}
          >
            {p.descending ? "Descending" : "Ascending"}
          </Button>
          <IconButton
            aria-label="Choose columns"
            onClick={(e) => setAnchor(e.currentTarget)}
          >
            <Columns3 size={18} />
          </IconButton>
          <IconButton aria-label="Refresh records" onClick={p.refresh}>
            <RefreshCw size={18} />
          </IconButton>
        </div>
      </div>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        {p.columns.map((c) => (
          <MenuItem key={c.key}>
            <FormControlLabel
              label={c.label}
              control={
                <Checkbox
                  checked={!hidden.includes(c.key)}
                  onChange={() =>
                    setHidden(
                      hidden.includes(c.key)
                        ? hidden.filter((k) => k !== c.key)
                        : hidden.length < p.columns.length - 1
                          ? [...hidden, c.key]
                          : hidden,
                    )
                  }
                />
              }
            />
          </MenuItem>
        ))}
      </Menu>
      {p.error && (
        <Alert
          severity="error"
          action={<Button onClick={p.refresh}>Retry</Button>}
        >
          {p.error}
        </Alert>
      )}
      <div className="table-scroll">
        <Table>
          <TableHead>
            <TableRow>
              {columns.map((c) => (
                <TableCell key={c.key}>{c.label}</TableCell>
              ))}
              {p.onRow && <TableCell>Action</TableCell>}
            </TableRow>
          </TableHead>
          <TableBody>
            {p.loading
              ? Array.from({ length: 4 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={columns.length + 1}>
                      <Skeleton height={36} />
                    </TableCell>
                  </TableRow>
                ))
              : p.data?.items.map((row) => (
                  <TableRow key={row.id} hover>
                    {columns.map((c) => (
                      <TableCell key={c.key}>
                        {c.render ? c.render(row) : String(row[c.key] ?? "—")}
                      </TableCell>
                    ))}
                    {p.onRow && (
                      <TableCell>
                        <Button size="small" startIcon={p.rowActionIcon} onClick={() => p.onRow?.(row)}>
                          View / edit
                        </Button>
                        {p.rowActions?.(row)}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
          </TableBody>
        </Table>
      </div>
      {!p.loading && !p.error && !p.data?.items.length && (
        <div className="empty">
          <Search size={28} />
          <h3>No records found</h3>
          <p>Create a record or adjust your search.</p>
        </div>
      )}
      <TablePagination
        component="div"
        count={p.data?.total || 0}
        page={p.page}
        onPageChange={(_, n) => p.setPage(n)}
        rowsPerPage={p.pageSize}
        onRowsPerPageChange={(e) => {
          p.setPageSize(Number(e.target.value));
          p.setPage(0);
        }}
        rowsPerPageOptions={[10, 20, 50]}
      />
    </section>
  );
}
