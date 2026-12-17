import { describe, expect, it } from "vitest";
import { canOpenPage, companyNavigation, COMPANY_PATHS } from "../src/navigation";
import type { User } from "../src/types";

describe("Digital Display navigation", () => {
  const group = companyNavigation.find(g => g.title === "Digital Display")!;
  const live = group.pages.find(p => p.label === "Live Display")!;
  const management = group.pages.find(p => p.label === "Display Management")!;
  const noAdmin = () => false;
  it("groups both pages and preserves the existing Live Display URL", () => {
    expect(live.to).toBe("/display-unit");
    expect(COMPANY_PATHS.has(management.to)).toBe(true);
  });
  it("limits both pages to nominated users, with the TV account limited to Live Display", () => {
    const nominated = {display_unit:true, hidden_pages:[], grants:[]} as unknown as User;
    expect(canOpenPage(live, noAdmin, [], nominated)).toBe(true);
    expect(canOpenPage(management, noAdmin, [], nominated)).toBe(true);
    expect(canOpenPage(management, noAdmin, [], {...nominated, display_unit:false})).toBe(false);
    expect(canOpenPage(live, noAdmin, [], {...nominated, tv_only:true})).toBe(true);
    expect(canOpenPage(management, noAdmin, [], {...nominated, tv_only:true})).toBe(false);
    expect(canOpenPage(management, noAdmin, [], {...nominated, hidden_pages:["/display-unit"]})).toBe(false);
  });
});
