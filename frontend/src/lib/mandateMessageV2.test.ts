/**
 * Mensaje firmado del mandato v2 (paso 8.3, P-18) contra shared/mandate_signing_vectors_v2.json:
 * el MISMO archivo que verifica tests/test_mandate_message_v2.py. v2 = v1 +
 * constraints.monthly_budget (opcional) firmado como monthly_budget_cents.
 *
 * La llave del RFC 8032 se importa solo aquí, como llave de prueba.
 */
import { describe, expect, it } from "vitest";
import v1 from "../../../shared/mandate_signing_vectors.json";
import v2 from "../../../shared/mandate_signing_vectors_v2.json";
import { canonicalBytes } from "./canonical";
import {
  MANDATE_PURPOSE,
  MANDATE_PURPOSE_V2,
  MANDATE_PURPOSES,
  MandateMessageError,
  mandateSigningMessage,
  mandateSigningPayload,
  type MandateMessageInput,
} from "./mandateMessage";
import { signCanonical } from "./signing";

const toHex = (bytes: Uint8Array) => Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
const fromHex = (hex: string) => new Uint8Array(hex.match(/../g)!.map((pair) => parseInt(pair, 16)));
const clone = <T,>(value: T): T => structuredClone(value);
const decode = (bytes: Uint8Array) => new TextDecoder().decode(bytes);
const PKCS8_ED25519_PREFIX = "302e020100300506032b657004220420";
const asInput = (value: unknown) => clone(value) as MandateMessageInput;

async function rfcPrivateKey(): Promise<CryptoKey> {
  return crypto.subtle.importKey("pkcs8", fromHex(PKCS8_ED25519_PREFIX + v2.rfc8032_test1.secret_key_hex), { name: "Ed25519" }, false, ["sign"]);
}

async function verifies(message: Uint8Array<ArrayBuffer>, signatureHex: string): Promise<boolean> {
  const publicKey = await crypto.subtle.importKey("raw", fromHex(v2.rfc8032_test1.public_key_hex), { name: "Ed25519" }, false, ["verify"]);
  return crypto.subtle.verify({ name: "Ed25519" }, publicKey, fromHex(signatureHex), message);
}

const byName = <T extends { name: string }>(entries: T[], name: string): T => entries.find((entry) => entry.name === name)!;

it("los purposes son los de la spec y la llave de prueba es la de v1", () => {
  expect(MANDATE_PURPOSE_V2).toBe(v2.purpose);
  expect(MANDATE_PURPOSE).toBe(v2.v1_purpose);
  expect(MANDATE_PURPOSE).toBe(v1.purpose);
  expect(MANDATE_PURPOSES).toEqual([MANDATE_PURPOSE, MANDATE_PURPOSE_V2]);
  expect(v2.rfc8032_test1).toEqual(v1.rfc8032_test1);
});

describe("vectores v2: bytes y firma exactos (los mismos que verifica Python)", () => {
  it.each(v2.vectors.map((vector) => [vector.name, vector] as const))("%s", async (_name, vector) => {
    const message = mandateSigningMessage(asInput(vector.inputs));
    expect(decode(message)).toBe(vector.expected_message);
    expect(toHex(message)).toBe(vector.expected_message_utf8_hex);

    const payload = mandateSigningPayload(asInput(vector.inputs));
    expect(payload.purpose).toBe(MANDATE_PURPOSE_V2);
    const signature = await signCanonical(await rfcPrivateKey(), payload);
    expect(signature).toBe(vector.expected_signature_hex);
    expect(await verifies(message, signature)).toBe(true);
  });
});

describe("inválidos v2: fallan en el mismo campo que en Python", () => {
  it.each(v2.invalid.map((entry) => [entry.name, entry] as const))("%s", (_name, entry) => {
    let failure: unknown = null;
    try {
      mandateSigningMessage(asInput(entry.inputs));
    } catch (caught) {
      failure = caught;
    }
    expect(failure).toBeInstanceOf(MandateMessageError);
    expect((failure as MandateMessageError).field).toBe(entry.error_field);
  });

  it.each([[undefined], [null], [""], ["agentbuyer:mandate:V2"], ["agentbuyer:mandate:v2 "], [2]])(
    "un purpose fuera de la lista (%j) se rechaza",
    (purpose) => {
      const input = { ...asInput(v1.vectors[0].inputs), purpose } as unknown as MandateMessageInput;
      expect(() => mandateSigningMessage(input)).toThrow(MandateMessageError);
      try {
        mandateSigningMessage(input);
      } catch (caught) {
        expect((caught as MandateMessageError).field).toBe("purpose");
      }
    },
  );
});

describe("presupuesto y versiones", () => {
  it("el presupuesto se firma en centavos enteros", () => {
    const payload = mandateSigningPayload(asInput(byName(v2.vectors, "presupuesto_texto_decimal").inputs));
    expect(payload.constraints.monthly_budget_cents).toBe(120050);
  });

  it("sin presupuesto la clave no aparece y solo cambia el purpose respecto de v1", () => {
    const vector = byName(v2.vectors, "v2_sin_presupuesto");
    const payload = mandateSigningPayload(asInput(vector.inputs));
    expect("monthly_budget_cents" in payload.constraints).toBe(false);
    const { purpose, ...rest } = vector.inputs as Record<string, unknown>;
    expect(purpose).toBe(MANDATE_PURPOSE_V2);
    expect(rest).toEqual(v1.vectors[0].inputs);
    expect(vector.expected_message).toBe(v1.vectors[0].expected_message.replace(MANDATE_PURPOSE, MANDATE_PURPOSE_V2));
  });

  it("sin purpose la spec es v1", () => {
    expect(decode(mandateSigningMessage(asInput(v1.vectors[0].inputs)))).toBe(v1.vectors[0].expected_message);
  });

  it("una firma v1 no verifica como v2 ni al revés", async () => {
    const key = await rfcPrivateKey();
    const v1Payload = mandateSigningPayload({ ...asInput(v1.vectors[0].inputs), purpose: MANDATE_PURPOSE });
    const v2Payload = mandateSigningPayload({ ...asInput(v1.vectors[0].inputs), purpose: MANDATE_PURPOSE_V2 });
    const v1Signature = await signCanonical(key, v1Payload);
    const v2Signature = await signCanonical(key, v2Payload);
    expect(await verifies(canonicalBytes(v1Payload), v1Signature)).toBe(true);
    expect(await verifies(canonicalBytes(v2Payload), v2Signature)).toBe(true);
    expect(await verifies(canonicalBytes(v2Payload), v1Signature)).toBe(false);
    expect(await verifies(canonicalBytes(v1Payload), v2Signature)).toBe(false);
  });

  it("las firmas fijadas de v1 y v2 no se cruzan", async () => {
    const v1Vector = v1.vectors[0];
    const v2Vector = byName(v2.vectors, "v2_sin_presupuesto");
    const encode = (text: string) => new TextEncoder().encode(text);
    expect(await verifies(encode(v2Vector.expected_message), v1Vector.expected_signature_hex)).toBe(false);
    expect(await verifies(encode(v1Vector.expected_message), v2Vector.expected_signature_hex)).toBe(false);
  });
});
