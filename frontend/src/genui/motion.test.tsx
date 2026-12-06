import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useGenUIMotion } from "./motion";

const state = vi.hoisted(() => ({ reduced: true }));

vi.mock("framer-motion", () => ({
  useReducedMotion: () => state.reduced,
}));

function Probe() {
  const preset = useGenUIMotion();
  return (
    <div>
      <span data-testid="reduced">{String(preset.reduced)}</span>
      <span data-testid="message">{JSON.stringify(preset.message.visible)}</span>
      <span data-testid="card-hidden">{JSON.stringify(preset.card.hidden)}</span>
      <span data-testid="transition">{JSON.stringify(preset.messageTransition)}</span>
    </div>
  );
}

describe("useGenUIMotion", () => {
  it("collapses transforms to opacity when reduced motion is requested", () => {
    state.reduced = true;
    render(<Probe />);
    expect(screen.getByTestId("reduced")).toHaveTextContent("true");
    expect(screen.getByTestId("message").textContent).toBe('{"opacity":1}');
    expect(screen.getByTestId("card-hidden").textContent).toBe('{"opacity":0}');
    expect(screen.getByTestId("transition").textContent).toContain('"duration":0.14');
  });

  it("keeps positional motion when the user allows it", () => {
    state.reduced = false;
    render(<Probe />);
    expect(screen.getByTestId("reduced")).toHaveTextContent("false");
    expect(screen.getByTestId("message").textContent).toContain('"y":0');
    expect(screen.getByTestId("card-hidden").textContent).toContain('"scale":0.994');
  });
});
