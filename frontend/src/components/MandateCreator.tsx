import { FormEvent, useCallback, useMemo, useState, useEffect, useRef } from "react";
import { AnimatePresence, motion } from "framer-motion";
import Saturday, { type SaturdayExpression } from "./Saturday";
import { ApiError } from "../lib/api";
import { useLatest } from "../lib/useLatest";
import { LoginRateLimitedError, type AccessToken, type EmailLoginStart } from "../lib/authApi";
import { useAuth } from "../lib/AuthProvider";
import DeviceKeyCard, { type DeviceKeyStatus } from "./DeviceKeyCard";
import { beginEnrollment, completeEnrollment } from "../lib/enrollment";
import {
  DeviceKeyNotReadyError,
  MandateFieldError,
  SigningKeyRejectedError,
  createSignedMandate,
  describeExpiry,
  endOfLocalDay,
  type MandateDraft,
} from "../lib/signedMandate";

type MandateCreatorProps = {
  onCreated: (mandateId: string) => void;
  /** P-17: arrancar la demo guiada al montar (viene de "START DEMO" en Mission Control). */
  autoStartDemo?: boolean;
  onAutoStartDemoConsumed?: () => void;
  /** Continúa el relato automático en Mission Control después de emitir el mandato. */
  onDemoCreated?: (mandateId: string) => void;
};

type VerificationStatus = "pending" | "processing" | "complete";

function verificationStatus(complete: boolean, processing: boolean): VerificationStatus {
  return complete ? "complete" : processing ? "processing" : "pending";
}

const verificationStatusLabel: Record<VerificationStatus, string> = {
  pending: "PENDING",
  processing: "IN PROGRESS",
  complete: "COMPLETED",
};

const categories = [
  { value: "travel.flights", label: "Flights" },
  { value: "travel.hotels", label: "Hotels" },
];

const merchants = [
  { value: "mch_vuelaya", label: "VuelaYa" },
  { value: "mch_despegar", label: "Despegar" },
  { value: "mch_kayak", label: "Kayak" },
  { value: "mch_expedia", label: "Expedia" },
];

// Suma noches a una fecha YYYY-MM-DD (check-out del hotel).
function addDays(value: string, days: number) {
  const date = dateFromKey(value);
  date.setDate(date.getDate() + days);
  return dateKey(date);
}

function endOfMonth() {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth() + 1, 0).toISOString().slice(0, 10);
}

// Fecha cercana (~2 semanas) para que la búsqueda web real devuelva resultados
// de forma confiable — las fechas muy lejanas suelen no tener tarifas publicadas.
function nearTermDate() {
  const d = new Date();
  d.setDate(d.getDate() + 14);
  return d.toISOString().slice(0, 10);
}

function safeId(value: string, prefix: string) {
  const readable = value.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "persona";
  return `${prefix}_${readable}_${Date.now().toString(36)}`;
}

function dateKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function dateFromKey(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function readableDate(value: string) {
  return new Intl.DateTimeFormat("en-US", { day: "numeric", month: "short", year: "numeric" })
    .format(dateFromKey(value))
    .replace(".", "");
}

type CalendarDatePickerProps = {
  value: string;
  onChange: (value: string) => void;
  ariaLabel?: string;
};

function CalendarDatePicker({ value, onChange, ariaLabel = "Pick a date" }: CalendarDatePickerProps) {
  const today = useMemo(() => {
    const current = new Date();
    current.setHours(0, 0, 0, 0);
    return current;
  }, []);
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    function closeOnOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) setIsOpen(false);
    }
    document.addEventListener("mousedown", closeOnOutsideClick);
    return () => document.removeEventListener("mousedown", closeOnOutsideClick);
  }, [isOpen]);
  const [visibleMonth, setVisibleMonth] = useState(() => {
    const selected = value ? dateFromKey(value) : today;
    return new Date(selected.getFullYear(), selected.getMonth(), 1);
  });
  const monthStart = new Date(visibleMonth.getFullYear(), visibleMonth.getMonth(), 1);
  const gridStart = new Date(visibleMonth.getFullYear(), visibleMonth.getMonth(), 1 - monthStart.getDay());
  const days = Array.from({ length: 42 }, (_, index) => {
    const day = new Date(gridStart);
    day.setDate(gridStart.getDate() + index);
    return day;
  });
  const monthLabel = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(visibleMonth);
  const earliestMonth = new Date(today.getFullYear(), today.getMonth(), 1);

  function togglePicker() {
    if (!isOpen) {
      const selected = value ? dateFromKey(value) : today;
      setVisibleMonth(new Date(selected.getFullYear(), selected.getMonth(), 1));
    }
    setIsOpen((open) => !open);
  }

  return (
    <div className="date-picker" ref={containerRef}>
      <button className={`date-picker-trigger ${value ? "has-value" : ""}`} type="button" onClick={togglePicker} aria-haspopup="dialog" aria-expanded={isOpen}>
        <span>{value ? readableDate(value) : "Pick a date"}</span><b aria-hidden="true">⌄</b>
      </button>
      {isOpen && <div className="calendar-popover" role="dialog" aria-label={ariaLabel}>
        <div className="calendar-heading">
          <button type="button" onClick={() => setVisibleMonth(new Date(visibleMonth.getFullYear(), visibleMonth.getMonth() - 1, 1))} disabled={visibleMonth <= earliestMonth} aria-label="Previous month">‹</button>
          <strong>{monthLabel}</strong>
          <button type="button" onClick={() => setVisibleMonth(new Date(visibleMonth.getFullYear(), visibleMonth.getMonth() + 1, 1))} aria-label="Next month">›</button>
        </div>
        <div className="calendar-weekdays">{["S", "M", "T", "W", "T", "F", "S"].map((day, index) => <span key={`${day}-${index}`}>{day}</span>)}</div>
        <div className="calendar-days">
          {days.map((day) => {
            const key = dateKey(day);
            const isPast = day < today;
            const outsideMonth = day.getMonth() !== visibleMonth.getMonth();
            return <button className={`${outsideMonth ? "outside-month" : ""} ${key === value ? "is-selected" : ""}`} type="button" disabled={isPast} key={key} onClick={() => { onChange(key); setIsOpen(false); }}>{day.getDate()}</button>;
          })}
        </div>
      </div>}
    </div>
  );
}

type WizardStep = 1 | 2 | 3;
const WIZARD_STEPS = 3;

type WizardDemoStage = "idle" | "preparing" | "signin" | "awaiting_code" | "enrolling" | "awaiting_device" | "limits" | "authorizing" | "paused" | "error";

// Datos de la demo: neutros y claramente ficticios.
const DEMO_MARTA = {
  name: "Marta",
  document: "DEMO-ID-000000",
  phone: "+00 000 000 0000",
  email: "marta@example.com",
  amount: "150",
  uses: "3",
  price: "150",
  origin: "BUE",
  destination: "COR",
};

const WIZARD_DEMO_LABELS: Record<Exclude<WizardDemoStage, "idle" | "paused" | "error">, string> = {
  preparing: "Marta starts a new permission",
  signin: "Signing in with a one-time email code…",
  awaiting_code: "Enter the code sent to your email to continue the demo.",
  enrolling: "Registering this device's signing key…",
  awaiting_device: "Register this device (code sent to your email) to continue the demo.",
  limits: "Setting verifiable limits…",
  authorizing: "Issuing the mandate…",
};

const EMAIL_PATTERN = /^\S+@\S+\.\S+$/;

class DemoCancelledError extends Error {}

/** Campo de la spec (o del 422 del servidor) → cómo lo llama el formulario. */
const FIELD_LABELS: Record<string, string> = {
  "constraints.max_amount_per_purchase": "Maximum per purchase",
  "constraints.conditions.price_below": "Price condition",
  "constraints.max_uses": "Maximum purchases",
  "constraints.allowed_categories": "Category",
  "constraints.allowed_merchants": "Merchant",
  "constraints.currency": "Currency",
  "constraints.monthly_budget": "Monthly budget",
  expires_at: "Valid until",
  mandate_id: "Your name",
};

function fieldErrorMessage(error: MandateFieldError): string {
  const label = FIELD_LABELS[error.field] ?? (error.field.startsWith("search_fields") ? "Search details" : null);
  // El mensaje de la spec trae "campo: motivo"; se muestra solo el motivo con la etiqueta.
  const reason = error.message.replace(/^[a-z_][a-z0-9_.]*:\s*/i, "");
  return label ? `${label}: ${reason}` : reason;
}

function withTimeout<T>(promise: Promise<T>, milliseconds = 8000): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("The request took too long. You can continue manually.")), milliseconds);
    promise.then((value) => { window.clearTimeout(timer); resolve(value); }, (reason: unknown) => { window.clearTimeout(timer); reject(reason instanceof Error ? reason : new Error(String(reason))); });
  });
}

type Outcome<T> = { ok: true; value: T } | { ok: false; message: string };

export default function MandateCreator({ onCreated, onDemoCreated, autoStartDemo, onAutoStartDemoConsumed }: MandateCreatorProps) {
  const { session, isAuthenticated, sessionNotice, startEmailLogin, verifyEmailLogin, logout } = useAuth();

  // Límites prellenados con valores de demo (no son datos personales).
  const [humanName, setHumanName] = useState("Marta");
  const [maxAmount, setMaxAmount] = useState("150");
  const [category, setCategory] = useState("travel.flights");
  const [merchant, setMerchant] = useState("mch_vuelaya");
  const [maxUses, setMaxUses] = useState("3");
  const [priceBelow, setPriceBelow] = useState("150");
  // 8.3 (P-18): presupuesto mensual firmado y OPCIONAL (vacío = sin presupuesto).
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [validUntil, setValidUntil] = useState(endOfMonth());
  // Consentimiento firmado (D-16): sin él, cada compra espera la aprobación de la persona.
  const [offSessionConsent, setOffSessionConsent] = useState(true);
  // Estos datos viajan con el permiso para que Saturday pueda buscar la ruta real.
  // Ruta por defecto BUE→COR con fecha cercana: combinación confirmada que
  // la búsqueda web real devuelve de forma confiable para la demo.
  const [flightOrigin, setFlightOrigin] = useState("BUE");
  const [flightDestination, setFlightDestination] = useState("COR");
  const [departureDate, setDepartureDate] = useState(nearTermDate());
  // Campos de hotel: dónde, check-in y cuántas noches (check-out se calcula).
  const [hotelDestination, setHotelDestination] = useState("Cordoba, Argentina");
  const [hotelCheckIn, setHotelCheckIn] = useState(nearTermDate());
  const [hotelNights, setHotelNights] = useState("3");
  const [currentStep, setCurrentStep] = useState<WizardStep>(1);

  // Datos de contacto: los escribe la persona (sin valores precargados).
  const [userIdDoc, setUserIdDoc] = useState("");
  const [userPhone, setUserPhone] = useState("");
  // El email es la identidad: se verifica con un código de un solo uso.
  const [userEmail, setUserEmail] = useState(session?.email ?? "");

  // Login por código (OTP) de email.
  const [codeSent, setCodeSent] = useState(false);
  const [emailHint, setEmailHint] = useState("");
  const [codeDemo, setCodeDemo] = useState<string | null>(null);
  const [loginCode, setLoginCode] = useState("");
  const [sendingCode, setSendingCode] = useState(false);
  const [verifyingCode, setVerifyingCode] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [cooldownUntil, setCooldownUntil] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const [sensitiveFieldFocused, setSensitiveFieldFocused] = useState(false);
  const [editingIdentity, setEditingIdentity] = useState(false);
  const [microExpression, setMicroExpression] = useState<SaturdayExpression | null>(null);
  const expressionTimer = useRef<number | null>(null);
  const demoPauseResolver = useRef<(() => void) | null>(null);
  const demoPauseTimer = useRef<number | null>(null);
  const demoLogin = useRef<{ resolve: (token: AccessToken) => void; reject: (reason: Error) => void } | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  // Llave del dispositivo (DeviceKeyCard): sin "registered" no se puede firmar ni autorizar.
  const [deviceKey, setDeviceKey] = useState<DeviceKeyStatus>({ status: "loading" });
  const [keyRefresh, setKeyRefresh] = useState(0);
  const deviceKeyWaiter = useRef<((status: DeviceKeyStatus) => void) | null>(null);
  const onDeviceKeyStatus = useCallback((status: DeviceKeyStatus) => {
    setDeviceKey(status);
    deviceKeyWaiter.current?.(status);
  }, []);
  const [wizardDemoStage, setWizardDemoStage] = useState<WizardDemoStage>("idle");
  const [showWizardDemoLabel, setShowWizardDemoLabel] = useState(false);

  const selectedCategory = categories.find((item) => item.value === category)?.label ?? category;
  const selectedMerchant = merchants.find((item) => item.value === merchant)?.label ?? merchant;
  // Un teléfono real: al menos 10 dígitos (ignorando espacios, guiones, etc.).
  const phoneDigits = userPhone.replace(/\D/g, "");
  const phoneComplete = phoneDigits.length >= 10;
  const identityComplete = Boolean(userIdDoc.trim() && phoneComplete);
  const identityCollapsed = identityComplete && !editingIdentity;
  const deviceReady = isAuthenticated && deviceKey.status === "registered";
  const stepOneReady = identityComplete && isAuthenticated && deviceReady;
  const completedVerificationCount = Number(identityComplete) + Number(isAuthenticated) + Number(deviceReady);
  const identityStatus = verificationStatus(identityComplete, Boolean(userIdDoc.trim() || userPhone.trim()));
  const signInStatus = verificationStatus(isAuthenticated, codeSent || sendingCode || verifyingCode);
  const cooldownSeconds = cooldownUntil !== null ? Math.max(0, Math.ceil((cooldownUntil - now) / 1000)) : 0;
  const saturdayExpression: SaturdayExpression | undefined = sensitiveFieldFocused
    ? "covering"
    : microExpression ?? (stepOneReady ? "ready" : undefined);
  // D-19: "válido hasta" = final de ese día en la zona del navegador, con fecha, hora y zona.
  const expiryText = useMemo(() => {
    try {
      return validUntil ? describeExpiry(endOfLocalDay(validUntil)) : null;
    } catch {
      return null;
    }
  }, [validUntil]);
  const summary = useMemo(
    () => `Saturday will be able to buy ${selectedCategory.toLowerCase()} at ${selectedMerchant}, up to $${maxAmount || "—"} per purchase, at most ${maxUses || "—"} times, only if the price drops below $${priceBelow || "—"}${monthlyBudget.trim() ? `, spending at most $${monthlyBudget.trim()} per calendar month (UTC)` : ", with no monthly budget"}${expiryText ? `, valid until ${expiryText}.` : "."} ${offSessionConsent ? "It can buy within these limits without asking you first." : "Every purchase will wait for your approval."}${session ? ` Authorized by ${session.email}.` : ""}`,
    [maxAmount, maxUses, priceBelow, monthlyBudget, selectedCategory, selectedMerchant, expiryText, offSessionConsent, session],
  );

  // Si la sesión se cae (expiró o el backend devolvió 401), el wizard vuelve al
  // paso de login con el estado del código limpio: quedarse en "Confirmar" con
  // un botón que ya no puede autorizar sería exactamente la sorpresa a evitar.
  // 8.2: se ajusta durante el render al detectar la caída (no en un efecto, que
  // pintaría un frame con el paso viejo y dispararía un segundo render en cascada).
  const sessionDrop = !isAuthenticated ? sessionNotice : null;
  const [handledSessionDrop, setHandledSessionDrop] = useState<string | null>(null);
  if (handledSessionDrop !== sessionDrop) {
    setHandledSessionDrop(sessionDrop);
    if (sessionDrop !== null) {
      setCurrentStep(1);
      setCodeSent(false);
      setCodeDemo(null);
      setLoginCode("");
      setLoginError(null);
    }
  }

  // Cuenta regresiva del cooldown del 429 (Retry-After).
  useEffect(() => {
    if (cooldownUntil === null) return undefined;
    const interval = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= cooldownUntil) setCooldownUntil(null);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [cooldownUntil]);

  function showMicroExpression(expression: SaturdayExpression) {
    if (expressionTimer.current !== null) window.clearTimeout(expressionTimer.current);
    setMicroExpression(expression);
    expressionTimer.current = window.setTimeout(() => setMicroExpression(null), 850);
  }

  async function sendLoginCode(emailOverride?: string): Promise<Outcome<EmailLoginStart>> {
    const email = (emailOverride ?? userEmail).trim();
    if (!EMAIL_PATTERN.test(email)) {
      const message = "Enter a valid email (name@domain.com) to receive your sign-in code.";
      setLoginError(message);
      return { ok: false, message };
    }
    setSendingCode(true);
    setLoginError(null);
    try {
      const started = await startEmailLogin(email);
      setCodeSent(true);
      setEmailHint(started.emailHint);
      setCodeDemo(started.codeDemo);
      setLoginCode("");
      return { ok: true, value: started };
    } catch (caught) {
      let message = caught instanceof Error ? caught.message : "We couldn't send the sign-in code.";
      if (caught instanceof LoginRateLimitedError) {
        message = "Too many code requests for this email.";
        if (caught.retryAfterSeconds !== null) {
          setNow(Date.now());
          setCooldownUntil(Date.now() + caught.retryAfterSeconds * 1000);
        }
      }
      setLoginError(message);
      return { ok: false, message };
    } finally {
      setSendingCode(false);
    }
  }

  async function verifyLoginCode(emailOverride?: string, codeOverride?: string): Promise<Outcome<AccessToken>> {
    const email = (emailOverride ?? userEmail).trim();
    const code = (codeOverride ?? loginCode).trim();
    if (!/^\d{6}$/.test(code)) {
      const message = "The code must be exactly 6 digits.";
      setLoginError(message);
      return { ok: false, message };
    }
    setVerifyingCode(true);
    setLoginError(null);
    try {
      const token = await verifyEmailLogin(email, code);
      setUserEmail(token.email);
      setCodeSent(false);
      setCodeDemo(null);
      setLoginCode("");
      showMicroExpression("happy");
      demoLogin.current?.resolve(token);
      demoLogin.current = null;
      return { ok: true, value: token };
    } catch (caught) {
      let message = caught instanceof Error ? caught.message : "We couldn't verify the code.";
      if (caught instanceof ApiError && caught.status === 429) {
        // Se agotaron los intentos: el código quedó invalidado, hay que pedir otro.
        message = "Too many failed attempts. Request a new code.";
        setCodeSent(false);
        setCodeDemo(null);
      } else if (caught instanceof ApiError && caught.status === 401) {
        message = "Incorrect or expired code.";
      }
      setLoginError(message);
      return { ok: false, message };
    } finally {
      setVerifyingCode(false);
    }
  }

  function signOut() {
    logout();
    setCodeSent(false);
    setCodeDemo(null);
    setLoginCode("");
    setLoginError(null);
  }

  async function submitMandate(demo = false, verifiedEmail: string | null = isAuthenticated && session ? session.email : null): Promise<boolean> {
    setError(null);
    if (!verifiedEmail) {
      setError("Sign in with the code sent to your email before authorizing Saturday.");
      setCurrentStep(1);
      return false;
    }
    // La demo puede arrancar con el wizard vacío: el payload se construye con
    // los mismos valores que se muestran, sin depender de un re-render previo.
    const demoValues = demo ? {
      name: humanName || DEMO_MARTA.name,
      document: userIdDoc || DEMO_MARTA.document,
      phone: userPhone || DEMO_MARTA.phone,
      amount: maxAmount || DEMO_MARTA.amount,
      uses: maxUses || DEMO_MARTA.uses,
      price: priceBelow || DEMO_MARTA.price,
      origin: flightOrigin || DEMO_MARTA.origin,
      destination: flightDestination || DEMO_MARTA.destination,
      date: departureDate || nearTermDate(),
    } : { name: humanName, document: userIdDoc, phone: userPhone, amount: maxAmount, uses: maxUses, price: priceBelow, origin: flightOrigin, destination: flightDestination, date: departureDate };
    const amount = Number(demoValues.amount);
    const uses = Number(demoValues.uses);
    const price = Number(demoValues.price);
    // Si falta algo del paso de límites, regresamos ahí para que el error sea accionable.
    if (!demoValues.name.trim() || !Number.isFinite(amount) || amount <= 0 || !Number.isInteger(uses) || uses <= 0 || !Number.isFinite(price) || price <= 0) {
      setError("Fill in your name and the limits with valid numbers greater than zero.");
      setCurrentStep(2);
      return false;
    }
    // Presupuesto mensual (opcional): vacío = sin presupuesto; si se escribe, debe ser > 0.
    // El formato exacto (2 decimales como máximo) lo valida la spec al firmar.
    const budgetText = monthlyBudget.trim();
    if (budgetText && !(Number(budgetText) > 0)) {
      setError("The monthly budget must be a number greater than zero, or empty for no monthly budget.");
      setCurrentStep(2);
      return false;
    }

    if (category === "travel.flights" && (!demoValues.origin.trim() || !demoValues.destination.trim() || !demoValues.date)) {
      setError("Fill in origin, destination, and departure date to search for flights.");
      setCurrentStep(2);
      return false;
    }
    const nights = Number(hotelNights);
    if (category === "travel.hotels" && (!hotelDestination.trim() || !hotelCheckIn || !Number.isInteger(nights) || nights <= 0)) {
      setError("Fill in the destination, check-in date, and a valid number of nights to search for hotels.");
      setCurrentStep(2);
      return false;
    }
    if (!category || !merchant) {
      setError("Choose a category and a merchant for the permission.");
      setCurrentStep(2);
      return false;
    }

    const mandateId = safeId(demoValues.name, "mnd");
    // Borrador con lo que la persona eligió. La firma se calcula AHORA, al autorizar,
    // con la llave de este dispositivo (lib/signedMandate): cambiar un límite y volver
    // a autorizar produce otra firma. El servidor genera el payment_token después.
    const draft: MandateDraft = {
      mandateId,
      human: {
        id: safeId(demoValues.name, "hum"),
        display_name: demoValues.name.trim(),
        id_document: demoValues.document,
        phone: demoValues.phone,
        // Email verificado por OTP: destino del recibo de compra (core/notifications).
        email: verifiedEmail,
      },
      agent: { id: "agt_saturday", display_name: "Saturday" },
      searchFields: category === "travel.flights" ? {
        origin: demoValues.origin.trim(),
        destination: demoValues.destination.trim(),
        departure_date: demoValues.date,
      } : category === "travel.hotels" ? {
        destination: hotelDestination.trim(),
        check_in: hotelCheckIn,
        check_out: addDays(hotelCheckIn, nights),
        nights,
      } : null,
      constraints: {
        // El texto que tecleó la persona: la spec lo pasa a centavos sin float.
        max_amount_per_purchase: demoValues.amount.trim(),
        currency: "USD",
        allowed_categories: [category],
        // Solo el comercio que la persona eligió: si la mejor oferta real viene
        // de otro sitio, el mandato NO se cumple al 100% y el guardián escala
        // a la persona (human-in-the-loop) en vez de comprar en silencio.
        allowed_merchants: [merchant],
        max_uses: uses,
        conditions: [{ type: "price_below", value: demoValues.price.trim() }],
        off_session_consent: offSessionConsent,
        // Solo si la persona lo eligió: sin presupuesto, la clave no viaja ni se firma.
        ...(budgetText ? { monthly_budget: budgetText } : {}),
      },
      validUntil,
    };

    setCreating(true);
    try {
      // La respuesta no se usa: se navega con el mandate_id generado aquí.
      await createSignedMandate(draft, verifiedEmail);
      if (demo) onDemoCreated?.(mandateId);
      else onCreated(mandateId);
      return true;
    } catch (caught) {
      if (caught instanceof DeviceKeyNotReadyError) {
        setError(caught.message);
        setCurrentStep(1);
      } else if (caught instanceof SigningKeyRejectedError) {
        // La llave ya no vale en el servidor (revocada, borrada…): se relee su estado.
        setError(caught.message);
        setKeyRefresh((value) => value + 1);
        setCurrentStep(1);
      } else if (caught instanceof MandateFieldError) {
        setError(fieldErrorMessage(caught));
        setCurrentStep(2);
      } else {
        const reason = caught instanceof ApiError ? `The system responded ${caught.status}.` : caught instanceof Error ? caught.message : null;
        setError(reason !== null ? `We couldn't create your permission: ${reason}` : "We couldn't create your permission. Check the connection to the system.");
      }
      return false;
    } finally {
      setCreating(false);
    }
  }

  async function createMandate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitMandate();
  }

  function loadMartaDemoValues() {
    setHumanName((value) => value || DEMO_MARTA.name);
    setUserIdDoc((value) => value || DEMO_MARTA.document);
    setUserPhone((value) => value || DEMO_MARTA.phone);
    setUserEmail((value) => value || DEMO_MARTA.email);
    setMaxAmount((value) => value || DEMO_MARTA.amount);
    setMaxUses((value) => value || DEMO_MARTA.uses);
    setPriceBelow((value) => value || DEMO_MARTA.price);
    setCategory("travel.flights");
    setMerchant("mch_vuelaya");
    setFlightOrigin((value) => value || DEMO_MARTA.origin);
    setFlightDestination((value) => value || DEMO_MARTA.destination);
    setDepartureDate((value) => value || nearTermDate());
  }

  function clearWizardDemoPause() {
    if (demoPauseTimer.current !== null) window.clearTimeout(demoPauseTimer.current);
    demoPauseTimer.current = null;
    demoPauseResolver.current = null;
  }

  function waitForNarration(): Promise<void> {
    setWizardDemoStage("paused");
    return new Promise((resolve) => {
      const done = () => {
        clearWizardDemoPause();
        resolve();
      };
      demoPauseResolver.current = done;
      // El control es manual; este respaldo largo evita dejar una demo abandonada.
      demoPauseTimer.current = window.setTimeout(done, 15000);
    });
  }

  function advanceWizardDemo() {
    demoPauseResolver.current?.();
  }

  function cancelWizardDemo() {
    demoLogin.current?.reject(new DemoCancelledError("Demo cancelled."));
    demoLogin.current = null;
  }

  /** Espera a que la tarjeta del dispositivo informe "registered" (demo sin AUTH_DEV_MODE). */
  function waitForDeviceRegistration(): Promise<void> {
    return new Promise((resolve) => {
      deviceKeyWaiter.current = (status) => {
        if (status.status !== "registered") return;
        deviceKeyWaiter.current = null;
        resolve();
      };
    });
  }

  /** La demo registra el dispositivo sola con AUTH_DEV_MODE (code_demo del step-up). */
  async function ensureDemoDeviceKey(email: string): Promise<void> {
    if (deviceKey.status === "registered") return;
    setWizardDemoStage("enrolling");
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const start = await beginEnrollment(email);
      if (start.kind === "already_registered") break;
      if (start.kind === "limit_reached") {
        throw new Error("This account already has the maximum number of registered devices. Revoke one in the device card and try again.");
      }
      if (!start.stepUp.codeDemo) {
        // Sin modo desarrollo el código llega por correo: la persona usa la tarjeta.
        setWizardDemoStage("awaiting_device");
        setKeyRefresh((value) => value + 1);
        await waitForDeviceRegistration();
        return;
      }
      const result = await completeEnrollment(email, start.stepUp.codeDemo);
      if (result.kind === "registered") break;
      if (result.kind === "limit_reached") {
        throw new Error("This account already has the maximum number of registered devices. Revoke one in the device card and try again.");
      }
      // key_replaced: la llave anterior estaba revocada; se registra la nueva.
    }
    setKeyRefresh((value) => value + 1);
  }

  /** Espera a que la persona verifique el código a mano (demo sin AUTH_DEV_MODE). */
  function waitForManualSignIn(): Promise<AccessToken> {
    return new Promise((resolve, reject) => {
      demoLogin.current = { resolve, reject };
    });
  }

  async function runWizardDemo() {
    if (wizardDemoStage !== "idle" && wizardDemoStage !== "error") return;
    setError(null);
    setWizardDemoStage("preparing");

    try {
      // Ya no se borra el ledger al empezar (P-05: es append-only y su reset solo
      // existe como utilidad de desarrollo para admin): el historial se conserva.
      loadMartaDemoValues();
      setCurrentStep(1);
      await waitForNarration();

      let verifiedEmail = isAuthenticated && session ? session.email : null;
      if (!verifiedEmail) {
        setWizardDemoStage("signin");
        const email = userEmail.trim() || DEMO_MARTA.email;
        setUserEmail(email);
        const started = await sendLoginCode(email);
        if (!started.ok) throw new Error(started.message);

        let token: AccessToken;
        if (started.value.codeDemo) {
          // AUTH_DEV_MODE=true: el backend devuelve el código y la demo lo usa sola.
          setLoginCode(started.value.codeDemo);
          const verified = await verifyLoginCode(email, started.value.codeDemo);
          if (!verified.ok) throw new Error(verified.message);
          token = verified.value;
        } else {
          // Sin modo desarrollo el código solo llega por correo: la persona lo ingresa.
          setWizardDemoStage("awaiting_code");
          token = await waitForManualSignIn();
        }
        verifiedEmail = token.email;
        await waitForNarration();
      }

      // Firmar exige un dispositivo registrado (3.4).
      await ensureDemoDeviceKey(verifiedEmail);

      setCurrentStep(2);
      setWizardDemoStage("limits");
      await waitForNarration();

      setCurrentStep(3);
      setWizardDemoStage("authorizing");
      const created = await withTimeout(submitMandate(true, verifiedEmail));
      if (!created) throw new Error("The demonstration mandate could not be created.");
    } catch (caught) {
      clearWizardDemoPause();
      if (caught instanceof DemoCancelledError) {
        setWizardDemoStage("idle");
        return;
      }
      setWizardDemoStage("error");
      setError(caught instanceof Error ? caught.message : "The demo could not complete.");
    }
  }

  // P-17: "START DEMO" desde Mission Control vuelve aquí para que el acto 1 emita y
  // firme un mandato NUEVO (ya no hay "reset" de un mandato usado). Arranca una vez.
  const autoStartedDemo = useRef(false);
  const latestRunWizardDemo = useLatest(runWizardDemo);
  const latestOnAutoStartConsumed = useLatest(onAutoStartDemoConsumed);
  useEffect(() => {
    if (!autoStartDemo || autoStartedDemo.current) return;
    autoStartedDemo.current = true;
    latestOnAutoStartConsumed.current?.();
    void latestRunWizardDemo.current();
  }, [autoStartDemo, latestOnAutoStartConsumed, latestRunWizardDemo]);

  // 7.3: el listener usa la versión más reciente del handler (ref), no la de su registro.
  const advanceWizardDemoRef = useLatest(advanceWizardDemo);
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (wizardDemoStage === "paused" && (event.key === " " || event.key === "ArrowRight")) {
        event.preventDefault();
        advanceWizardDemoRef.current();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [wizardDemoStage, advanceWizardDemoRef]);

  // La etiqueta de la demo aparece en cada cambio de etapa (ajuste durante el render)
  // y se oculta sola a los 4,5 s (el efecto solo programa el temporizador).
  const [labelStage, setLabelStage] = useState(wizardDemoStage);
  if (labelStage !== wizardDemoStage) {
    setLabelStage(wizardDemoStage);
    setShowWizardDemoLabel(wizardDemoStage !== "idle" && wizardDemoStage !== "error");
  }
  useEffect(() => {
    if (!showWizardDemoLabel) return undefined;
    // Esperar el código es una acción de la persona: la etiqueta no se oculta.
    if (wizardDemoStage === "awaiting_code" || wizardDemoStage === "awaiting_device") return undefined;
    const timer = window.setTimeout(() => setShowWizardDemoLabel(false), 4500);
    return () => window.clearTimeout(timer);
  }, [showWizardDemoLabel, wizardDemoStage]);

  useEffect(() => () => {
    clearWizardDemoPause();
    demoLogin.current = null;
    deviceKeyWaiter.current = null;
  }, []);

  const demoButton = wizardDemoStage === "paused"
    ? { label: "Continue demo →", onClick: advanceWizardDemo, disabled: false }
    : wizardDemoStage === "awaiting_code"
      ? { label: "Cancel demo", onClick: cancelWizardDemo, disabled: false }
      : { label: "▶ Start demo", onClick: () => void runWizardDemo(), disabled: wizardDemoStage !== "idle" && wizardDemoStage !== "error" };

  return (
    <main className="authorization-shell">
      <div className="starfield" aria-hidden="true" />
      <button className="wizard-demo-launch" type="button" onClick={demoButton.onClick} disabled={demoButton.disabled}>
        {demoButton.label}
      </button>
      <AnimatePresence>
        {showWizardDemoLabel && wizardDemoStage !== "idle" && wizardDemoStage !== "error" && (
          <motion.aside className="wizard-demo-action-label" key={wizardDemoStage} initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }} transition={{ duration: 0.22 }} aria-live="polite">
            <span>GUIDED DEMO · ACT 1</span><strong>{wizardDemoStage === "paused" ? "Presenter pause — press Space or → to continue." : WIZARD_DEMO_LABELS[wizardDemoStage]}</strong>
          </motion.aside>
        )}
      </AnimatePresence>

      <section className="authorization-layout">
        <div className="authorization-intro">
          <p className="mission-kicker">AGENTBUYER / YOUR PERMISSION, YOUR LIMITS</p>
          <h1>Authorize <span>Saturday</span></h1>
          <p>Your agent can help you buy, but you define every limit. Nothing happens outside this permission.</p>
          <div className="creator-saturday"><Saturday state="idle" expression={saturdayExpression} /></div>
          <div className="trust-note"><b>Your control comes first.</b><span>You can revoke this permission anytime.</span></div>
        </div>

        {/* noValidate: hay inputs required en pasos ocultos (display:none); la
            validación nativa bloqueaba el submit sin poder mostrar su burbuja.
            La validación real vive en createMandate, con errores visibles. */}
        <form className="mandate-form" onSubmit={(event) => void createMandate(event)} noValidate>
          <div className="form-heading"><p className="panel-eyebrow">NEW PERMISSION</p><h2>Give Saturday clear instructions</h2></div>
          <div className="wizard-progress" aria-label={`Step ${currentStep} of ${WIZARD_STEPS}`}>
            <span className={currentStep === 1 ? "is-current" : currentStep > 1 ? "is-complete" : ""}>1. Verify it's you</span>
            <span className={currentStep === 2 ? "is-current" : currentStep > 2 ? "is-complete" : ""}>2. Set the limits</span>
            <span className={currentStep === 3 ? "is-current" : ""}>3. Confirm</span>
          </div>

          <div className="wizard-step" style={{ display: currentStep === 2 ? "grid" : "none" }}>
            <h3>Set the limits</h3>
            <label>Who's authorizing?<input value={humanName} onChange={(event) => setHumanName(event.target.value)} placeholder="Your name" required /></label>
            <label>How much can it spend at most per purchase?<div className="money-field"><span>USD $</span><input value={maxAmount} onChange={(event) => setMaxAmount(event.target.value)} inputMode="decimal" placeholder="150" required /></div></label>
            <div className="form-pair">
              <label>What can it spend on?<select value={category} onChange={(event) => setCategory(event.target.value)}><option value="" disabled>Choose a category…</option>{categories.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
              <label>At which merchants?<select value={merchant} onChange={(event) => setMerchant(event.target.value)}><option value="" disabled>Choose a merchant…</option>{merchants.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>{category.startsWith("travel.") && <small className="field-hint">Saturday searches real travel sites. If the best offer comes from a merchant outside your permission, it will ask you before buying — never silently.</small>}</label>
            </div>
            <div className="form-pair">
              <label>How many purchases at most?<input value={maxUses} onChange={(event) => setMaxUses(event.target.value)} inputMode="numeric" placeholder="3" required /></label>
              <label>Until when is this permission valid?<CalendarDatePicker value={validUntil} onChange={setValidUntil} ariaLabel="Pick how long the permission is valid" /></label>
            </div>
            <label>Any price condition?<div className="price-condition"><span>Only if the price drops below USD $</span><input value={priceBelow} onChange={(event) => setPriceBelow(event.target.value)} inputMode="decimal" placeholder="150" required /></div></label>
            <label>Monthly budget (optional)<div className="money-field"><span>USD $</span><input value={monthlyBudget} onChange={(event) => setMonthlyBudget(event.target.value)} inputMode="decimal" placeholder="No monthly budget" aria-label="Monthly budget in USD (optional)" /></div><small className="field-hint">The most Saturday can spend per calendar month (UTC). A purchase that would go over it waits for your approval. Leave it empty for no monthly budget.</small></label>
            <label className="consent-option">
              <input type="checkbox" checked={offSessionConsent} onChange={(event) => setOffSessionConsent(event.target.checked)} />
              <span>Saturday can buy within these limits without asking me first.<small className="field-hint">{offSessionConsent ? "Purchases that meet every limit go through on their own." : "Every purchase will wait for your approval, even within the limits."}</small></span>
            </label>
          </div>

          {category === "travel.flights" && currentStep === 2 && <div className="wizard-step flight-search-step">
            <div className="form-pair">
              <label>Origin<input value={flightOrigin} onChange={(event) => setFlightOrigin(event.target.value)} placeholder="BUE or Buenos Aires" required /></label>
              <label>Destination<input value={flightDestination} onChange={(event) => setFlightDestination(event.target.value)} placeholder="COR or Mexico City" required /></label>
            </div>
            <label>Departure date<CalendarDatePicker value={departureDate} onChange={setDepartureDate} ariaLabel="Pick the departure date" /></label>
          </div>}

          {category === "travel.hotels" && currentStep === 2 && <div className="wizard-step flight-search-step">
            <div className="form-pair">
              <label>Where will you stay?<input value={hotelDestination} onChange={(event) => setHotelDestination(event.target.value)} placeholder="Cordoba, Argentina" required /></label>
              <label>How many nights?<input value={hotelNights} onChange={(event) => setHotelNights(event.target.value)} inputMode="numeric" placeholder="3" required /></label>
            </div>
            <label>Check-in date<CalendarDatePicker value={hotelCheckIn} onChange={setHotelCheckIn} ariaLabel="Pick the check-in date" /></label>
            {hotelCheckIn && Number(hotelNights) > 0 && <small className="field-hint">Check-out: {readableDate(addDays(hotelCheckIn, Number(hotelNights)))} ({hotelNights} {Number(hotelNights) === 1 ? "night" : "nights"}).</small>}
          </div>}

          {currentStep === 1 && <div className="wizard-step wizard-security-step" style={{ background: "rgba(30, 41, 59, 0.6)", padding: "14px", borderRadius: "10px", border: "1px solid rgba(77, 124, 255, 0.35)", marginTop: "4px" }}>
            <h3>Verify it's you</h3>
            <p className="verify-subtitle">Add your contact details, sign in with a one-time code sent to your email, and register this device to sign your permission.</p>
            <div className="verify-progress" role="status">
              <span>{completedVerificationCount} of 3 completed</span>
              <div className="verify-progress-bar" aria-hidden="true"><i style={{ width: `${Math.round((completedVerificationCount / 3) * 100)}%` }} /></div>
            </div>

            {/* a) Datos de contacto (no se verifican; viajan con el permiso) */}
            <section className={`verify-item is-${identityStatus}`}>
              <header className="verify-item-heading">
                <span className="verify-item-number" aria-hidden="true">{identityComplete ? "✓" : "1"}</span>
                <div className="verify-item-title"><b>Contact details</b><small>{identityComplete ? "Document and phone captured" : "Enter your ID document and phone"}</small></div>
                <em className={`verify-chip is-${identityStatus}`}>{verificationStatusLabel[identityStatus]}</em>
                {identityComplete && <button className="verify-edit" type="button" onClick={() => setEditingIdentity((editing) => !editing)}>{editingIdentity ? "Done" : "Edit"}</button>}
              </header>
              {!identityCollapsed && <div className="verify-item-body">
                <div className="form-pair">
                  <label>
                    ID document (ID / passport)
                    <input value={userIdDoc} onChange={(e) => setUserIdDoc(e.target.value)} onFocus={() => setSensitiveFieldFocused(true)} onBlur={() => setSensitiveFieldFocused(false)} placeholder="ID or passport number" />
                  </label>
                  <label>
                    Contact phone
                    <input value={userPhone} onChange={(e) => setUserPhone(e.target.value)} inputMode="tel" placeholder="+00 000 000 0000" />
                  </label>
                </div>
                {userPhone.trim() !== "" && !phoneComplete && (
                  <p className="verify-hint verify-hint-warn">Enter a complete phone number (at least 10 digits).</p>
                )}
              </div>}
            </section>

            {/* b) Inicio de sesión real: código de un solo uso por email */}
            <section className={`verify-item is-${signInStatus}`}>
              <header className="verify-item-heading">
                <span className="verify-item-number" aria-hidden="true">{isAuthenticated ? "✓" : "2"}</span>
                <div className="verify-item-title"><b>Email sign-in</b><small>{isAuthenticated && session ? `Signed in as ${session.email}` : codeSent ? `Code sent to ${emailHint || userEmail}` : "We'll email you a one-time code"}</small></div>
                <em className={`verify-chip is-${signInStatus}`}>{verificationStatusLabel[signInStatus]}</em>
                {isAuthenticated && <button className="verify-edit" type="button" onClick={signOut}>Use another email</button>}
              </header>
              {!isAuthenticated && <div className="verify-item-body">
                {/* El banner global puede cerrarse; aquí el aviso queda donde se actúa. */}
                {sessionNotice && <p className="verify-hint verify-hint-warn">{sessionNotice}</p>}
                <label>
                  Email (your receipt will be sent here)
                  <input value={userEmail} onChange={(e) => { setUserEmail(e.target.value); setCodeSent(false); setCodeDemo(null); }} onFocus={() => setSensitiveFieldFocused(true)} onBlur={() => setSensitiveFieldFocused(false)} type="email" inputMode="email" placeholder="you@example.com" disabled={sendingCode || verifyingCode} />
                </label>
                <button className="verify-action" type="button" onClick={() => void sendLoginCode()} disabled={sendingCode || verifyingCode || cooldownSeconds > 0 || !EMAIL_PATTERN.test(userEmail.trim())}>
                  {sendingCode ? "Sending…" : cooldownSeconds > 0 ? `Try again in ${cooldownSeconds}s` : codeSent ? "Send a new code" : "Send sign-in code"}
                </button>
                {codeSent && <>
                  <div className="otp-code-controls">
                    <input value={loginCode} onChange={(e) => setLoginCode(e.target.value.replace(/\D/g, "").slice(0, 6))} onFocus={() => setSensitiveFieldFocused(true)} onBlur={() => setSensitiveFieldFocused(false)} inputMode="numeric" autoComplete="one-time-code" placeholder="6-digit code" aria-label="Sign-in code" />
                    <button className="verify-action verify-action-confirm" type="button" onClick={() => void verifyLoginCode()} disabled={verifyingCode || loginCode.length !== 6}>
                      {verifyingCode ? "Verifying…" : "Verify code"}
                    </button>
                  </div>
                  {codeDemo && (
                    <p className="verify-hint verify-hint-tip">
                      Development mode (AUTH_DEV_MODE): your code is <b>{codeDemo}</b>.{" "}
                      <button className="verify-edit" type="button" onClick={() => setLoginCode(codeDemo)}>Use it</button>
                    </p>
                  )}
                </>}
                {cooldownSeconds > 0 && <p className="verify-hint verify-hint-warn">Too many code requests. You can request a new code in {cooldownSeconds}s.</p>}
                {loginError && !(cooldownSeconds > 0 && loginError.startsWith("Too many code requests")) && <p className="verify-hint verify-hint-warn" role="alert">{loginError}</p>}
              </div>}
            </section>

            {/* c) Llave de firma de este dispositivo: el permiso se firma con ella (3.4). */}
            {isAuthenticated && session && <DeviceKeyCard key={session.email} email={session.email} onStatusChange={onDeviceKeyStatus} refreshSignal={keyRefresh} />}
          </div>}

          <div className="wizard-step" style={{ display: currentStep === 3 ? "grid" : "none" }}>
            <h3>Confirm and authorize</h3>
            <div className="permission-summary"><span>THIS IS WHAT YOUR PERMISSION WILL LOOK LIKE</span><p>{summary}</p></div>
            {expiryText && <p className="verify-hint">Valid until <b>{expiryText}</b>.</p>}
            <p className="verify-hint">{deviceKey.status === "registered"
              ? <>It will be signed on this device with key <b>{deviceKey.keyId.slice(0, 12)}…</b> when you authorize. If you change a limit, the new version is signed again.</>
              : "Register this device in step 1: your permission is signed with its key."}</p>
          </div>

          {error && <div className="form-error" role="alert">{error}</div>}

          {currentStep === 1 && !stepOneReady && <p className="wizard-notice">{isAuthenticated && identityComplete && !deviceReady
            ? "To continue, register this device: your permission is signed with its key."
            : "To continue, add your contact details, sign in with the code sent to your email, and register this device."}</p>}

          <div className="wizard-navigation">
            {currentStep > 1 && <button className="wizard-back" type="button" onClick={() => setCurrentStep((currentStep - 1) as WizardStep)}>← Back</button>}
            {currentStep === 1 && <button className="wizard-next" type="button" disabled={!stepOneReady} onClick={() => setCurrentStep(2)}>Next →</button>}
            {currentStep === 2 && <button className="wizard-next" type="button" onClick={() => setCurrentStep(3)}>Next →</button>}
            {currentStep === 3 && <button className="authorize-button" disabled={creating || !isAuthenticated || !deviceReady} type="submit">{creating ? "SIGNING YOUR PERMISSION…" : !isAuthenticated ? "⚠ SIGN IN REQUIRED" : !deviceReady ? "⚠ REGISTER THIS DEVICE FIRST" : "SIGN & AUTHORIZE SATURDAY"}</button>}
          </div>
        </form>
      </section>
    </main>
  );
}
