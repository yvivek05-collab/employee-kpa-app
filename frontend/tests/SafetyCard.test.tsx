// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { SafetyCard } from "../src/modules/monitoring/SafetyCard";

afterEach(() => { cleanup(); vi.useRealTimers(); });

it("calculates days and elapsed safe hours from the server date", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-09-01T00:00:00Z"));
  render(<SafetyCard lastLti="2023-08-04" serverTime="2026-12-17T06:00:00Z" serverReceivedAt={performance.now()} />);
  expect(screen.getByText("1,231")).toBeTruthy();
  expect(screen.getByText("29,544")).toBeTruthy();
  expect(screen.getByText(/AS OF 17 DEC 2026/)).toBeTruthy();
});

it("does not show calculated figures without a verified date", () => {
  render(<SafetyCard serverTime="2026-12-17T06:00:00Z" serverReceivedAt={performance.now()} />);
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain("last LTI date not set");
});
