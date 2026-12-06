import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// `restoreMocks` resets spies between tests; the rendered tree also has to go.
afterEach(() => {
  cleanup();
});
