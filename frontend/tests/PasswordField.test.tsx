import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { PasswordField, passwordValid } from "../src/components/PasswordField";
afterEach(cleanup);

test("eye button shows and hides the password", () => {
  render(<PasswordField label="New password" showRules />);
  const input = screen.getByLabelText("New password") as HTMLInputElement;
  expect(input.type).toBe("password");
  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(input.type).toBe("text");
  fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(input.type).toBe("password");
});

test("checklist matches the server password rule", () => {
  render(<PasswordField label="New password" showRules />);
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "short" } });
  expect(screen.getByText("At least 12 characters")).toBeInTheDocument();
  expect(passwordValid("Projects@2026")).toBe(true);
  expect(passwordValid("projects@2026")).toBe(false);
  expect(passwordValid("Projects2026x")).toBe(false);
  expect(passwordValid("Pr@1")).toBe(false);
});
