import { describe, expect, it } from "vitest";
import { backupNotice, checkNotice, checkedText, disputedText, unverifiedReasons, unverifiedText } from "./format";

describe("backupNotice", () => {
  it("asks for the cited page to be checked when the backup model answered (DAR-735)", () => {
    expect(backupNotice({ backup_model: true, refused: false, uncited: false })).toEqual({
      title: "Answered by the backup model.",
      text: "The main model couldn't answer just now; double-check the cited page before relying on it.",
    });
    expect(backupNotice({ backup_model: true, refused: false, uncited: true })?.text).toMatch(/check the answer in the documents/);
  });

  it("says a refusal came from the backup model, which may have missed the answer", () => {
    expect(backupNotice({ backup_model: true, refused: true, uncited: false })?.title).toBe("Checked by the backup model.");
  });

  it("is null for the main model, or an answer saved before the flag existed", () => {
    expect(backupNotice({ backup_model: false, refused: false, uncited: false })).toBeNull();
    expect(backupNotice({ refused: false, uncited: false })).toBeNull();
  });
});

describe("unverifiedText", () => {
  it("names the numbers the cited pages don't contain", () => {
    expect(unverifiedText(["27.5 ft"])).toBe("Unverified number: 27.5 ft.");
    expect(unverifiedText(["27.5 ft", "12 %"])).toBe("Unverified numbers: 27.5 ft, 12 %.");
  });

  it("is null when every number was found, or for an answer saved before the check", () => {
    expect(unverifiedText([])).toBeNull();
    expect(unverifiedText(undefined)).toBeNull();
  });
});

describe("unverifiedReasons", () => {
  it("separates numbers missing from the pages from numbers a second model contradicted", () => {
    expect(unverifiedReasons(["9.5", "31.07 ft"], ["31.07 ft"])).toEqual({ missing: ["9.5"], disputed: ["31.07 ft"] });
  });

  it("treats every number as missing without a second opinion (the setting off, or an older answer)", () => {
    expect(unverifiedReasons(["27.5 ft"], undefined)).toEqual({ missing: ["27.5 ft"], disputed: [] });
    expect(unverifiedReasons(undefined, undefined)).toEqual({ missing: [], disputed: [] });
  });
});

describe("disputedText", () => {
  it("says what the second model read", () => {
    expect(disputedText(["27.42 ft"])).toBe("A second model reading the same pages gave 27.42 ft instead");
    expect(disputedText([])).toBe("A second model reading the same pages gave a different number");
  });
});

describe("checkedText (DAR-673)", () => {
  it("writes the check date the way the page writes dates", () => {
    expect(checkedText("2026-11-20")).toBe("Checked answer, Nov 20, 2026.");
  });

  it("keeps a date it can't read as sent", () => {
    expect(checkedText("last week")).toBe("Checked answer, last week.");
  });
});

describe("checkNotice (DAR-748)", () => {
  const base = { checked: true, flagged: false, notice: null as string | null, reason: "" };
  it("flags an answer the judge could not confirm, with its reason", () => {
    expect(checkNotice({ refused: false, check: { ...base, flagged: true, notice: "Could not confirm.", reason: "45 mph is not cited." } }))
      .toEqual({ kind: "flag", text: "Could not confirm.", reason: "45 mph is not cited." });
  });
  it("says not checked when the check could not run", () => {
    expect(checkNotice({ refused: false, check: { ...base, checked: false, notice: "Not double-checked." } })?.kind).toBe("unchecked");
  });
  it("shows nothing for a confirmed answer, a refusal, or no check", () => {
    expect(checkNotice({ refused: false, check: base })).toBeNull();
    expect(checkNotice({ refused: true, check: { ...base, flagged: true, notice: "x" } })).toBeNull();
    expect(checkNotice({ refused: false })).toBeNull();
  });
});
