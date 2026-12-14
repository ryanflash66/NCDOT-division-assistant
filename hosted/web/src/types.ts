// The shapes the server sends (hosted/index.py). They are the contract between the
// runtime adapter (DAR-631), which stores each answer's payload in its message
// metadata, and the panels (DAR-632), which read it.

export type DivisionDocument = {
  file: string;
  title: string;
  url: string;
  passages: number;
};

export type Division = {
  id: string;
  name: string;
  unit: string;
  documents: DivisionDocument[];
  examples: string[];
  passages: number;
};

/** GET /api/divisions */
export type DivisionsReply = {
  divisions: Division[];
  max_question_chars: number;
};

export type Source = {
  n: number;
  division: string;
  title: string;
  page: number | null;
  page_end: number | null;
  section: string | null;
  url: string;
  excerpt: string;
  /**
   * The number printed on the page (DAR-654), when the index knows it; `page` stays the PDF
   * index the link opens. Optional only because answers saved before this field existed
   * (sessionStorage) have none; the server always sends both.
   */
  printed_page?: string | null;
  printed_page_end?: string | null;
  /** Site-relative URL of the cited page's image (/pages/...), when it was rendered (DAR-654). */
  image: string | null;
  /**
   * The document's row in the register (hosted/divrag/register.json, DAR-674): its level
   * ("federal", shown as `level_label` "Federal"), issuer, rule or guidance, and edition.
   * Absent in answers saved before it.
   */
  level?: string | null;
  level_label?: string | null;
  issuer?: string | null;
  binding?: string | null;
  edition?: string | null;
  /**
   * The image readings of the cited pages whose OCR text and image reading disagree (DAR-739):
   * the page's text as OpenAI read it from the page image, and the differences ("X vs Y").
   * Absent in answers saved before it, and empty when the page's two readings agree.
   */
  readings?: PageReading[];
};

export type PageReading = {
  page: number;
  agreement: "disagree" | "image_only" | string;
  image: string;
  /** [OCR text, image reading] snippets around each differing number. */
  differences: [string, string][];
  /** Why the page was read: "scan", "rotated", "picture" (a drawing), "figure". Absent in older answers. */
  reasons?: string[];
};

export type StepEvent = {
  id: "read" | "search" | "rerank" | "write" | "check" | "retry" | "suggest" | string;
  label?: string;
  /** "pending": listed at the start of the stream, not started yet (DAR-636). */
  status: "pending" | "start" | "done";
  ms?: number;
};

/** POST /api/ask's reply, and the stream's `done` event. */
export type AnswerPayload = {
  answer: string;
  refused: boolean;
  uncited: boolean;
  /** Numbers the answer states that its cited passages don't contain (DAR-659); absent in answers saved before it. */
  unverified?: string[];
  /**
   * The number agreement check (NUMBER_AGREEMENT, DAR-663), when a second model answered with numbers:
   * `disagreed` are the answer's numbers it contradicts (also in `unverified`), `instead` its own numbers
   * that contradict them, `numbers` every number it gave.
   */
  second_opinion?: {
    model: string;
    agreed: boolean;
    numbers: string[];
    disagreed: string[];
    instead?: string[];
  } | null;
  /**
   * The documents behind the answer give different values (DAR-674). The answer text already
   * ends with each value, its level and citation, and the recommendation; `by` says whether the
   * recommendation is the model's judgment or the configured document precedence.
   */
  conflict?: {
    values: { value: string; title: string; level: string | null; level_label: string | null }[];
    recommendation: string;
    by: "model" | "precedence";
    model: string | null;
  } | null;
  sources: Source[];
  model: string | null;
  first_model: string | null;
  /**
   * A free model wrote this reply in place of OpenAI, which couldn't answer (DAR-735); the
   * server decides it from the client that answered. Absent in answers saved before it.
   */
  backup_model?: boolean;
  /**
   * One warning per cited page whose two readings differ (DAR-739): a low-quality scan (or a drawing or figure), the two
   * readings, and "check the page". Absent in answers saved before it.
   */
  notices?: string[];
  /**
   * The answer check (DAR-748, ANSWER_JUDGE): a judge model read the answer with the passages it
   * cites. `flagged` means it could not confirm the answer with enough confidence; `checked` false
   * means the check could not run. Null when the setting is off or for a refusal; absent in answers
   * saved before it.
   */
  check?: {
    checked: boolean;
    verdict: "supported" | "partially_supported" | "not_supported" | null;
    confidence: number | null;
    reason: string;
    unsupported_claims: string[];
    flagged: boolean;
    notice: string | null;
    model: string | null;
    skipped: string | null;
  } | null;
  retried: boolean;
  suggest: { id: string; name: string }[];
  asker: { id: string; name: string };
  target: { id: string; name: string };
  steps: { id: string; label: string; ms: number }[];
  timing_ms: Record<string, number>;
  /** Null for a checked answer, which searched nothing (DAR-673). */
  searched: { documents: number; passages: number } | null;
  /**
   * A checked answer to a frequent question, served from the store instead of the full pipeline
   * (DAR-673): its entry, the date a person checked it, and how close the question was. Null (or
   * absent in answers saved before it) for every other answer.
   */
  checked_answer?: { id: string; checked_on: string; similarity: number } | null;
};

/** What an assistant message carries in metadata.custom (written by the adapter, DAR-631). */
export type AnswerMetadata = {
  payload?: AnswerPayload;
  steps?: StepEvent[];
  targetId?: string;
  /** The asker's division when the question was sent, for "for a colleague in …". */
  askerId?: string;
};
