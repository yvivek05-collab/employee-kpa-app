import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider, CssBaseline } from "@mui/material";
import App from "./App";
import { makeTheme } from "./theme/appTheme";
import "./styles.css";
import "./design-system.css";
// The default theme; App.tsx applies the signed-in company's colours on top.
const theme = makeTheme();
const client = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 15000, refetchOnWindowFocus: false },
  },
});
ReactDOM.createRoot(document.getElementById("root")!).render(
  <ThemeProvider theme={theme}>
    <CssBaseline />
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </ThemeProvider>,
);
