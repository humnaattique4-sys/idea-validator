import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { LoginProfilePage } from "./pages/LoginProfilePage";

describe("Profile component", () => {
  it("renders login and profile controls", () => {
    Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => null } });
    const html = renderToStaticMarkup(<LoginProfilePage onAuthChange={() => undefined} />);
    expect(html).toContain("Register");
    expect(html).toContain("Save Profile");
  });
});
