import { describe, expect, it } from "vitest";
import {
  checkDetailLabel,
  checkRuleLabel,
  displayName,
  idleSearchCopy,
  isDemoSource,
  localizedText,
  mandateStatusLabel,
  searchingCopy,
} from "./presentation";

describe("presentation (9A)", () => {
  it("labels the human review check instead of showing the raw rule", () => {
    expect(checkRuleLabel("human_review")).toBe("Your review");
    expect(checkRuleLabel("signature")).toBe("Signature");
  });

  it("never shows a raw snake_case rule for an unknown check", () => {
    expect(checkRuleLabel("some_new_rule")).toBe("Some new rule");
    expect(checkRuleLabel("engine.other_thing")).toBe("Engine other thing");
    expect(checkRuleLabel("___")).toBe("Check");
  });

  it("title-cases only whole ids, never a sentence that starts with one", () => {
    expect(displayName("mch_vuelaya")).toBe("VuelaYa");
    expect(displayName("mch_buen_viaje")).toBe("Buen Viaje");
    expect(checkDetailLabel("merchant_identity", "mch_vuelaya matches the offer's domain.")).toBe(
      "VuelaYa matches the offer's domain.",
    );
    expect(displayName("travel.flights")).toBe("Flights");
    expect(displayName("mnd_abc_1")).toBe("Mandate abc 1");
  });

  it("never presents demo offers as a real search", () => {
    expect(isDemoSource("demo")).toBe(true);
    expect(isDemoSource("web")).toBe(false);
    expect(isDemoSource(undefined)).toBe(false);
    expect(searchingCopy("demo", "flights")).toBe("Preparing demo flights (not a real search)…");
    expect(searchingCopy("demo", "flights")).not.toMatch(/real flights|on the web/);
    expect(searchingCopy("web", "hotels")).toBe("Searching for real hotels on the web…");
    expect(searchingCopy(null, "flights")).not.toMatch(/real|demo/);
    expect(idleSearchCopy("demo", "flights")).toMatch(/demo flights — not a real search/);
    expect(idleSearchCopy("web", "flights")).toMatch(/search for real flights on the web/);
    expect(idleSearchCopy(null, "flights")).not.toMatch(/real|demo/);
  });
});

describe("presentation (7.3)", () => {
  it("labels every live status, including paused and expired (they used to show LOADING)", () => {
    expect(mandateStatusLabel("active")).toBe("ACTIVE");
    expect(mandateStatusLabel("paused")).toBe("PAUSED");
    expect(mandateStatusLabel("revoked")).toBe("REVOKED");
    expect(mandateStatusLabel("expired")).toBe("EXPIRED");
    expect(mandateStatusLabel("loading")).toBe("LOADING");
  });

  it("reads the engine's English check details", () => {
    expect(checkDetailLabel("category", "travel.flights allowed")).toBe("Flights allowed");
    expect(checkDetailLabel("category", "travel.hotels is not in ['travel.flights']")).toBe("Hotels is not an allowed category");
    expect(checkDetailLabel("merchant", "mch_vuelaya allowed")).toBe("VuelaYa authorized");
    expect(checkDetailLabel("merchant", "mch_other is not in ['mch_vuelaya']")).toBe("Other is not an authorized merchant");
  });

  it("passes backend text through untouched, only naming identifiers and verdicts", () => {
    expect(localizedText("Purchase rejected: the mandate is revoked.")).toBe("Purchase rejected: the mandate is revoked.");
    expect(localizedText("Chose a flight from mch_vuelaya")).toBe("Chose a flight from VuelaYa");
  });
});
