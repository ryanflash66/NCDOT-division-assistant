import { cleanup, render, screen } from "@testing-library/react";
import { AssistantRuntimeProvider, ThreadPrimitive, useLocalRuntime, type ThreadMessageLike } from "@assistant-ui/react";
import { afterEach, describe, expect, it } from "vitest";
import { AnswerCheck, AnswerFooter } from "@/components/assistant-ui/elements/answer";
import { answer, payload, question, source } from "@/panels/fixtures";
import type { AnswerPayload } from "@/types";

// The footer under each answer, read from the message's metadata in a real local runtime.
function Harness({ messages }: { messages: ThreadMessageLike[] }) {
  const runtime = useLocalRuntime({ run: async function* () {} }, { initialMessages: messages });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Messages>{() => <AnswerFooter />}</ThreadPrimitive.Messages>
    </AssistantRuntimeProvider>
  );
}

const ask = question("q1", "Who pays for a detour?");

afterEach(cleanup);

describe("AnswerFooter backup notice (DAR-735)", () => {
  it("shows the notice when the backup model wrote the answer", () => {
    render(<Harness messages={[ask, answer("a1", payload([source(1)], { backup_model: true }))]} />);
    expect(screen.getByText("Answered by the backup model.")).toBeTruthy();
    expect(screen.getByText(/double-check the cited page/)).toBeTruthy();
  });

  it("shows nothing when the main model answered, or for an answer saved before the flag", () => {
    render(
      <Harness
        messages={[
          ask,
          answer("a1", payload([source(1)], { backup_model: false })),
          question("q2", "And for a lane closure?"),
          answer("a2", payload([source(1)])),
        ]}
      />,
    );
    expect(screen.queryByText(/backup model/)).toBeNull();
  });

  it("says a refusal came from the backup model", () => {
    render(<Harness messages={[ask, answer("a1", payload([], { backup_model: true }))]} />);
    expect(screen.getByText("Checked by the backup model.")).toBeTruthy();
    expect(screen.queryByText(/double-check the cited page/)).toBeNull();
  });
});

describe("AnswerFooter low-quality scan notice (DAR-739)", () => {
  const notice =
    "Doc, PDF page 278 is from a low-quality scan; the two readings differ (“0.5 in” in the text vs “1.5 in” in the image). Check the page before relying on this value.";

  it("shows each notice the server sent", () => {
    render(<Harness messages={[ask, answer("a1", payload([source(1)], { notices: [notice] }))]} />);
    expect(screen.getByText("Two readings of the page differ.")).toBeTruthy();
    expect(screen.getByText(/“0.5 in” in the text vs “1.5 in” in the image/)).toBeTruthy();
  });

  it("shows none for a refusal or an answer saved before the field", () => {
    render(
      <Harness
        messages={[
          ask,
          answer("a1", payload([], { notices: [notice] })),
          question("q2", "And for a lane closure?"),
          answer("a2", payload([source(1)])),
        ]}
      />,
    );
    expect(screen.queryByText(/Two readings/)).toBeNull();
  });
});

describe("AnswerFooter checked answer (DAR-673)", () => {
  it("says when a person checked a stored answer, instead of what was searched", () => {
    render(
      <Harness
        messages={[
          ask,
          answer(
            "a1",
            payload([source(1)], {
              checked_answer: { id: "utilities-detour", checked_on: "2026-11-20", similarity: 0.97 },
              searched: null,
            }),
          ),
        ]}
      />,
    );
    expect(screen.getByText(/Checked answer, Nov 20, 2026\./)).toBeTruthy();
    expect(screen.queryByText(/^Searched /)).toBeNull();
  });

  it("shows no checked line for a full-pipeline answer", () => {
    render(<Harness messages={[ask, answer("a1", payload([source(1)], { checked_answer: null }))]} />);
    expect(screen.queryByText(/Checked answer/)).toBeNull();
  });
});

function CheckHarness({ messages }: { messages: ThreadMessageLike[] }) {
  const runtime = useLocalRuntime({ run: async function* () {} }, { initialMessages: messages });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Messages>{() => <AnswerCheck />}</ThreadPrimitive.Messages>
    </AssistantRuntimeProvider>
  );
}

const FLAG =
  "This answer could not be fully confirmed against the cited pages. Please check the source before relying on it.";
const check = (over: Record<string, unknown>): AnswerPayload["check"] => ({
  checked: true,
  verdict: "supported",
  confidence: 0.95,
  reason: "Every claim is in passage 1.",
  unsupported_claims: [],
  flagged: false,
  notice: null,
  model: "gpt-6.1-terra",
  skipped: null,
  ...over,
}) as AnswerPayload["check"];

describe("AnswerCheck (DAR-748)", () => {
  it("shows the flag and the judge's reason above a flagged answer", () => {
    const flagged = check({ verdict: "partially_supported", flagged: true, notice: FLAG, reason: "The 45 mph limit is not in the passages." });
    render(<CheckHarness messages={[ask, answer("a1", payload([source(1)], { check: flagged }))]} />);
    expect(screen.getByText("Please verify against the manual.")).toBeTruthy();
    expect(screen.getByText(/could not be fully confirmed/)).toBeTruthy();
    expect(screen.getByText(/The 45 mph limit is not in the passages/)).toBeTruthy();
  });

  it("shows nothing for a confirmed answer, an answer saved before the field, or a refusal", () => {
    render(
      <CheckHarness
        messages={[
          ask,
          answer("a1", payload([source(1)], { check: check({}) })),
          question("q2", "And for a lane closure?"),
          answer("a2", payload([source(1)])),
          question("q3", "And a bridge?"),
          answer("a3", payload([], { refused: true, check: check({ flagged: true, notice: FLAG }) })),
        ]}
      />,
    );
    expect(screen.queryByText(/verify against the manual/)).toBeNull();
    expect(screen.queryByText(/double-checked/)).toBeNull();
  });

  it("says when the check could not run", () => {
    const skipped = check({ checked: false, verdict: null, confidence: null, skipped: "budget",
      notice: "This answer was not double-checked against the cited pages. Please check the source." });
    render(<CheckHarness messages={[ask, answer("a1", payload([source(1)], { check: skipped }))]} />);
    expect(screen.getByText(/not double-checked/)).toBeTruthy();
    expect(screen.queryByText(/verify against the manual/)).toBeNull();
  });
});
