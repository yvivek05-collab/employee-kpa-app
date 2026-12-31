// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { GreetingCutout } from "../src/modules/monitoring/GreetingCutout";

afterEach(cleanup);

it.each(["engineer", "robot", "elephant", "engineer-woman", "lion"])("shows an editable greeting and decorative shower for %s", id => {
  const {container} = render(<GreetingCutout character={{id,name:id,image:`/${id}.png`}} greeting="Happy Diwali!"/>);
  expect(screen.getByAltText(id).getAttribute("src")).toBe(`/${id}.png`);
  expect(screen.getByText("Happy Diwali!")).toBeTruthy();
  expect(container.querySelectorAll(".tv-greeting-confetti i")).toHaveLength(12);
  expect(container.querySelector(".tv-greeting-confetti")?.getAttribute("aria-hidden")).toBe("true");
});
