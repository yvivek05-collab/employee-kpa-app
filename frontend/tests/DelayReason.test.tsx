// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DelayReasonDisplay, DelayReasonEditor, reasonText } from "../src/modules/monitoring/DelayReason";

afterEach(cleanup);

it("preserves basic formatting while removing unsafe copied content", () => {
  const value = '[formatted-reason]<p><strong>Late delivery</strong><br>Second line</p><script>alert(1)</script><img src=x onerror=alert(1)>';
  const {container} = render(<DelayReasonDisplay value={value}/>);
  expect(container.querySelector("strong")?.textContent).toBe("Late delivery");
  expect(container.querySelector("br")).toBeTruthy();
  expect(container.querySelector("script, img")).toBeNull();
  expect(reasonText(value)).toContain("Late delivery\nSecond line");
});

it("allows a long formatted reason and retains paragraph breaks", () => {
  const onChange = vi.fn();
  render(<DelayReasonEditor value="" onChange={onChange} required/>);
  const editor = screen.getByRole("textbox", {name:/Reason for delay/});
  editor.innerHTML = `<p><b>${"a".repeat(1200)}</b></p><p>Second paragraph</p>`;
  fireEvent.input(editor);
  expect(onChange.mock.lastCall?.[0]).toContain("a".repeat(1200));
  expect(reasonText(onChange.mock.lastCall?.[0])).toContain("Second paragraph");
});
