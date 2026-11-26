/**
 * Chart colours for the corporate theme. Keep in step with design-system.css.
 * Status colours carry meaning and are the same on every dashboard.
 */
export type KpaStatus = "On Target" | "At Risk" | "Delayed" | "Not Started";

export const statusColors: Record<KpaStatus, string> = {
  "On Target": "#2e7d4f",
  "At Risk": "#c58a0a",
  Delayed: "#b3261e",
  "Not Started": "#98a2b3",
};

/** Main data series (e.g. achievement). */
export const seriesPrimary = "#1b4f9c";
/** Comparison series shown beside the primary one (e.g. target, submission). */
export const seriesSecondary = "#9db4d3";
/** Connector and grid strokes in diagrams. */
export const diagramStroke = "#8f9bab";

/** Categorical palette for series without a status meaning. */
export const categoricalColors = [
  "#1b4f9c",
  "#0b7a75",
  "#c58a0a",
  "#7a5195",
  "#b3261e",
  "#98a2b3",
];
