import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { ChatMessage, ChatPart, TimelineEvent } from "../../types/api";
import { ToolPartCard } from "../genui/ToolPartCard";
import { collapsePoint } from "../ui/CollapsibleText";
import {
  ChatMessages,
  MessageBubble,
  MessageParts,
  RunActivity,
  isAtBottom,
  messageText,
  unownedEvents,
} from "./ChatMessages";

function event(seq: number, node = "profile", runId = "WT-1"): TimelineEvent {
  return { ts: `2026-12-06T05:00:0${seq}+00:00`, run_id: runId, node, message: `step ${seq}`, seq };
}

describe("MessageBubble", () => {
  it("labels each role for screen readers", () => {
    render(
      <MemoryRouter>
        <MessageBubble message={{ role: "user", content: "hello" }} />
        <MessageBubble message={{ role: "assistant", content: "hi there" }} />
      </MemoryRouter>,
    );
    expect(screen.getByText("You said:")).toHaveClass("sr-only");
    expect(screen.getByText("Assistant said:")).toHaveClass("sr-only");
  });

  it("clamps a very long user message behind Show more", async () => {
    const user = userEvent.setup();
    const long = "word ".repeat(600);
    render(
      <MemoryRouter>
        <MessageBubble message={{ role: "user", content: long }} />
      </MemoryRouter>,
    );
    const toggle = screen.getByRole("button", { name: /Show more/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(screen.getByRole("button", { name: "Show less" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("clamps a user message with many short lines", () => {
    const lines = Array.from({ length: 40 }, (_, i) => `line ${i}`).join("\n");
    render(
      <MemoryRouter>
        <MessageBubble message={{ role: "user", content: lines }} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("button", { name: /Show more/ })).toBeInTheDocument();
    expect(screen.queryByText(/line 39/)).toBeNull();
  });

  it("does not clamp a short user message", () => {
    render(
      <MemoryRouter>
        <MessageBubble message={{ role: "user", content: "short" }} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /Show more/ })).toBeNull();
  });
});

describe("collapsePoint", () => {
  it("cuts at the char limit or the line limit, whichever comes first", () => {
    expect(collapsePoint("abc", 10, 2)).toBeNull();
    expect(collapsePoint("a".repeat(20), 10)).toBe(10);
    expect(collapsePoint("a\nb\nc", 100, 2)).toBe(3);
    expect(collapsePoint("a\nb\n", 100, 2)).toBeNull();
  });
});

describe("unownedEvents / RunActivity", () => {
  it("drops events owned by a tool part and artifact events", () => {
    const messages: ChatMessage[] = [
      {
        role: "assistant",
        parts: [
          {
            type: "tool",
            callId: "c1",
            name: "run",
            state: "input-streaming",
            progressSeqs: [1],
            progress: [
              { child_run_id: "WT-1", node: "x", label: "x", seq: 2, payload: {} },
            ],
          },
        ],
      },
    ];
    const result = unownedEvents(
      [event(1), event(2), event(3), event(4, "artifact"), event(2, "profile", "WT-2")],
      messages,
    );
    expect(result.map((e) => `${e.run_id}#${e.seq}`)).toEqual(["WT-1#3", "WT-2#2"]);
  });

  it("renders nothing without unowned events and a collapsed summary otherwise", async () => {
    const user = userEvent.setup();
    const { container, rerender } = render(<RunActivity events={[]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<RunActivity events={[event(1), event(2)]} />);
    expect(screen.getByRole("region", { name: "Run activity" })).toBeInTheDocument();
    expect(screen.getByText("2 events")).toBeInTheDocument();
    const toggle = screen.getByRole("button", { expanded: false });
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });
});

describe("ChatMessages scrolling", () => {
  it("computes atBottom with a 48px threshold", () => {
    expect(isAtBottom({ scrollHeight: 1000, scrollTop: 553, clientHeight: 400 })).toBe(true);
    expect(isAtBottom({ scrollHeight: 1000, scrollTop: 552, clientHeight: 400 })).toBe(false);
  });

  it("shows Jump to latest when scrolled up and hides it after jumping", () => {
    render(
      <MemoryRouter>
        <ChatMessages messages={[{ id: "m1", role: "user", content: "hello" }]} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();
    const scroller = screen.getByTestId("chat-messages-scroll");
    Object.defineProperty(scroller, "scrollHeight", { configurable: true, value: 2000 });
    Object.defineProperty(scroller, "clientHeight", { configurable: true, value: 500 });
    scroller.scrollTop = 100;
    fireEvent.scroll(scroller);
    const jump = screen.getByRole("button", { name: "Jump to latest" });
    fireEvent.click(jump);
    expect(scroller.scrollTop).toBe(2000);
    expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();
  });
});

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
                seq: 0,
                payload: {},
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
