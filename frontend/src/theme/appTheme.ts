import { createTheme } from "@mui/material";

// Keep in step with the tokens in design-system.css.
const fontFamily = '"Inter", "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif';
export const DEFAULT_PRIMARY = "#1b4f9c";
export const DEFAULT_ACCENT = "#0f2a4a";

function shade(hex: string, factor: number) {
  const n = parseInt(hex.slice(1), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.max(0, Math.min(255, Math.round(v * factor))));
  return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
}

/** The application theme; a company's own primary / accent colours replace the defaults. */
export function makeTheme(primary?: string | null, accent?: string | null) {
  const main = primary && /^#[0-9a-f]{6}$/i.test(primary) ? primary : DEFAULT_PRIMARY;
  const second = accent && /^#[0-9a-f]{6}$/i.test(accent) ? accent : DEFAULT_ACCENT;
  return createTheme({
    palette: {
      primary: { main, dark: shade(main, 0.8), light: "#e9eff8" },
      secondary: { main: second },
      success: { main: "#1e7145" },
      warning: { main: "#8f5a00" },
      error: { main: "#b3261e" },
      info: { main },
      divider: "#dce1e8",
      background: { default: "#f3f5f8", paper: "#ffffff" },
      text: { primary: "#1a2533", secondary: "#5b6776" },
    },
    typography: { fontFamily, button: { textTransform: "none", fontWeight: 600, letterSpacing: 0 } },
    shape: { borderRadius: 4 },
    components: {
      MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { root: { boxShadow: "none", padding: "9px 17px" } } },
      MuiTextField: { defaultProps: { fullWidth: true, size: "small" } },
      MuiPaper: { styleOverrides: { root: { backgroundImage: "none" } } },
      MuiTab: { styleOverrides: { root: { textTransform: "none", fontWeight: 600 } } },
      MuiChip: { styleOverrides: { root: { borderRadius: 4, fontWeight: 600 } } },
      MuiTooltip: { styleOverrides: { tooltip: { backgroundColor: "#0f2a4a", fontSize: 11, borderRadius: 4 } } },
      MuiLinearProgress: { styleOverrides: { root: { borderRadius: 2, backgroundColor: "#eef1f5" } } },
      MuiTableCell: {
        styleOverrides: {
          head: { background: "#f1f4f8", fontWeight: 600, color: "#0f2a4a", fontSize: 12 },
          root: { borderColor: "#dce1e8", padding: "16px" },
        },
      },
    },
  });
}
