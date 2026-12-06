import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { ChatPart } from "../../types/api";
import { ToolPartCard } from "../genui/ToolPartCard";
import { MessageParts, messageText } from "./ChatMessages";

function renderParts(props: { parts?: ChatPart[]; content?: string }) {
  return render(
    <MemoryRouter>
      <MessageParts {...props} />
    </MemoryRouter>,
  );
}

describe("MessageParts", () => {
  it("renders legacy content as markdown", () => {
    renderParts({ content: "Legacy **markdown** answer." });
    expect(screen.getByText("markdown").tagName).toBe("STRONG");
  });

  it("renders structured text parts", () => {
    renderParts({ parts: [{ type: "text", text: "Throughput `fell`." }] });
    expect(screen.getByText("fell").tagName).toBe("CODE");
  });

  it("renders a fenced code block without an HTML execution path", () => {
    const { container } = renderParts({
      parts: [{ type: "text", text: "```python\nprint('hi')\n```" }],
    });
    const code = container.querySelector("pre code");
    expect(code?.textContent).toContain("print('hi')");
    expect(container.querySelector("script")).toBeNull();
  });

  it("escapes raw HTML instead of executing it", () => {
    const { container } = renderParts({
      parts: [
        {
          type: "text",
          text: '<img src=x onerror="window.__pwned = 1"><script>window.__pwned = 2</script>',
        },
      ],
    });
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    // The markup is shown as text, not silently dropped.
    expect(screen.getByText(/onerror/)).toBeInTheDocument();
  });

  it("keeps an unknown part inspectable", () => {
    renderParts({
      parts: [
        { type: "reasoning", summary: "internal note" } as unknown as ChatPart,
      ],
    });
    expect(screen.getByText("reasoning")).toBeInTheDocument();
    expect(screen.getByText(/does not have a renderer/)).toBeInTheDocument();
    expect(screen.getByText(/internal note/)).toBeInTheDocument();
  });

  it("states an empty message rather than rendering nothing", () => {
    renderParts({ parts: [] });
    expect(screen.getByText("Empty message.")).toBeInTheDocument();
  });

  it("joins text parts for the plain-text view", () => {
    expect(
      messageText({
        role: "assistant",
        parts: [
          { type: "text", text: "one " },
          { type: "tool", callId: "t", name: "n", state: "output-available" },
          { type: "text", text: "two" },
        ],
      }),
    ).toBe("one two");
    expect(messageText({ role: "assistant", content: "legacy" })).toBe("legacy");
  });
});

describe("ToolPartCard", () => {
  it("shows live child-run stages while running", () => {
    render(
      <MemoryRouter>
        <ToolPartCard
          part={{
            type: "tool",
            callId: "t1",
            name: "run_live_diagnosis_and_optimization",
            label: "Live diagnosis and optimisation",
            state: "input-streaming",
            progress: [
              {
                child_run_id: "WT-777",
                node: "run_experiment",
                label: "Experiment executed",
                message: "benchmark_config_override -> ok",
                ts: "2026-12-06T05:01:00+00:00",
              },
            ],
          }}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText("Live diagnosis and optimisation")).toBeInTheDocument();
    expect(screen.getByText("running")).toBeInTheDocument();
    expect(screen.getByText("Experiment executed")).toBeInTheDocument();
    expect(screen.getByText("Run Experiment")).toBeInTheDocument();
  });

  it("collapses to a summary once complete and exposes the payload on demand", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ToolPartCard
          part={{
            type: "tool",
            callId: "t1",
            name: "run_live_diagnosis_and_optimization",
            label: "Live diagnosis and optimisation",
            state: "output-available",
            summary: "worktree path measured",
            spawnedRunId: "WT-777",
          }}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText("complete")).toBeInTheDocument();
    expect(screen.getByText("worktree path measured")).toBeInTheDocument();
    expect(screen.queryByText(/Invocation/)).toBeNull();

    const button = screen.getByRole("button", { expanded: false });
    await user.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Invocation/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open spawned run WT-777/ })).toHaveAttribute(
      "href",
      "/chat/WT-777",
    );
  });

  it("marks a failed tool call", () => {
    render(
      <MemoryRouter>
        <ToolPartCard
          part={{
            type: "tool",
            callId: "t1",
            name: "run_live",
            state: "error",
            summary: "tool crashed",
          }}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText("failed")).toBeInTheDocument();
    expect(screen.getByText("tool crashed")).toBeInTheDocument();
  });
});
