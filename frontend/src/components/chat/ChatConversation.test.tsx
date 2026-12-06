import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ChatMessage, ChatPart, RunSnapshot } from "../../types/api";
import {
  ChatConversation,
  withTurnOutcome,
  type ChatConversationProps,
} from "./ChatConversation";

function snapshot(status: string): RunSnapshot {
  return {
    run_id: "WT-1",
    status,
    parent_run_id: null,
    run_mode: "fixture",
    layer_modes: null,
    created_at: null,
    finished_at: null,
    error: null,
    approval_request: null,
    approval_decision: null,
    final_report: null,
    persisted: true,
  };
}

function renderConversation(overrides: Partial<ChatConversationProps>) {
  return render(
    <MemoryRouter>
      <ChatConversation {...baseProps(overrides)} />
    </MemoryRouter>,
  );
}

function baseProps(overrides: Partial<ChatConversationProps>): ChatConversationProps {
  return {
    runId: "WT-1",
    prompt: "throughput regression",
    snapshot: snapshot("completed"),
    events: [],
    stream: { state: "idle" },
    loading: false,
    error: null,
    malformedCount: 0,
    decisionNotice: null,
    demo: false,
    chatMessages: [],
    onReload: vi.fn(),
    onApprove: vi.fn(),
    onReject: vi.fn(),
    ...overrides,
  };
}

describe("withTurnOutcome", () => {
  const user: ChatMessage = { id: "u1", role: "user", content: "hi" };
  const parts: ChatPart[] = [{ type: "text", text: "half an answer" }];

  it("keeps received parts as a stopped message when nothing was persisted", () => {
    const out = withTurnOutcome([user], {
      phase: "stopped",
      parts,
      priorIds: new Set(["u1"]),
      priorCount: 1,
    });
    expect(out).toHaveLength(2);
    expect(out[1]).toMatchObject({ role: "assistant", status: "stopped", parts });
  });

  it("marks a newly persisted assistant message as failed in place", () => {
    const persisted: ChatMessage = { id: "a1", role: "assistant", parts };
    const out = withTurnOutcome([user, persisted], {
      phase: "failed",
      parts,
      priorIds: new Set(["u1"]),
      priorCount: 1,
    });
    expect(out).toHaveLength(2);
    expect(out[1]).toMatchObject({ id: "a1", status: "error" });
  });

  it("leaves a finished turn untouched", () => {
    const messages = [user];
    expect(
      withTurnOutcome(messages, { phase: "finished", parts, priorIds: new Set(), priorCount: 0 }),
    ).toBe(messages);
  });
});

describe("ChatConversation wiring", () => {
  it("links to the investigation and shows run id and status in the composer", () => {
    renderConversation({ snapshot: snapshot("running"), onSend: vi.fn(), onAbort: vi.fn() });
    expect(screen.getByRole("link", { name: /Open investigation/ })).toHaveAttribute(
      "href",
      "/investigations/WT-1",
    );
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.getByLabelText("Send message")).toBeInTheDocument();
  });

  it("shows Stop while streaming and announces the stop", () => {
    const onAbort = vi.fn();
    const view = renderConversation({
      onSend: vi.fn(),
      onAbort,
      chatStreaming: [{ type: "text", text: "partial" }],
    });
    expect(screen.getByRole("status")).toHaveTextContent("Assistant response started.");
    fireEvent.click(screen.getByLabelText("Stop response"));
    expect(onAbort).toHaveBeenCalledTimes(1);
    view.rerender(
      <MemoryRouter>
        <ChatConversation
          {...baseProps({ onSend: vi.fn(), onAbort, chatStreaming: null })}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Assistant response stopped.");
    expect(screen.getByText("Stopped")).toBeInTheDocument();
    expect(screen.getByText("partial")).toBeInTheDocument();
  });
});

describe("ChatConversation event log", () => {
  it("labels a terminal run with no open stream as archived, not idle", () => {
    renderConversation({ snapshot: snapshot("completed"), stream: { state: "idle" } });
    expect(screen.getByText("Event log archived")).toBeInTheDocument();
    expect(screen.queryByText("Event stream idle")).toBeNull();
    expect(
      screen.getByText(/did not return an archived event log/),
    ).toBeInTheDocument();
  });

  it("still calls a quiet non-terminal run idle", () => {
    renderConversation({ snapshot: snapshot("running"), stream: { state: "idle" } });
    expect(screen.getByText("Event stream idle")).toBeInTheDocument();
    expect(screen.queryByText("Event log archived")).toBeNull();
  });

  it("reports a closed stream as unavailable rather than archived", () => {
    renderConversation({
      snapshot: snapshot("completed"),
      stream: { state: "unavailable", detail: "Event stream closed" },
    });
    expect(screen.getByText("Event stream unavailable")).toBeInTheDocument();
    expect(screen.getByText("Event stream closed")).toBeInTheDocument();
  });
});
