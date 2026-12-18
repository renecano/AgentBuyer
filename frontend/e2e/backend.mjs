// Backend REAL para el E2E (Fase 11): uvicorn con api.main:app sobre una base SQLite nueva
// en un directorio temporal, que se borra al terminar.
//
// Modo desarrollo a propósito (AUTH_DEV_MODE=true): el backend devuelve el código de un
// solo uso en la respuesta (code_demo), así el navegador inicia sesión sin un buzón. El
// recorrido con correo de verdad y en modo producción lo cubre el humo de staging
// (e2e/smoke.spec.ts contra docker compose + Mailpit).
//
// Búsqueda: OFFER_SOURCE=demo. Son ofertas de demostración deterministas y ROTULADAS
// como tales (9A). Nunca se llama a OpenAI: un E2E no gasta ni depende de la red.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const port = process.env.E2E_API_PORT ?? "18100";
const webOrigin = process.env.E2E_WEB_ORIGIN ?? "http://127.0.0.1:4173";
const python = process.env.E2E_PYTHON ?? "python";
const dataDir = mkdtempSync(join(tmpdir(), "agentbuyer-e2e-"));

const env = { ...process.env };
// Nada del entorno de quien lo corre se cuela: ni secretos ni un .env local
// (load_dotenv no pisa variables ya definidas, por eso se fijan todas).
for (const name of Object.keys(env)) {
  if (/^(JWT_|SMTP_|OPENAI_|AGENT_|SERVICE_API_KEY|OFFER_SOURCE|DATABASE_URL|CORS_)/.test(name)) delete env[name];
}
Object.assign(env, {
  AUTH_DEV_MODE: "true",
  DATABASE_URL: `sqlite:///${join(dataDir, "e2e.db").replaceAll("\\", "/")}`,
  OFFER_SOURCE: "demo",
  OPENAI_API_KEY: "",
  SMTP_USER: "",
  SMTP_PASS: "",
  CORS_ALLOWED_ORIGINS: webOrigin,
  // La prueba de dos personas vuelve a iniciar sesión con el mismo correo en menos de un
  // minuto; sin esto habría que esperar 60 s reales (R15). El enfriamiento en sí lo
  // prueban tests/test_auth_email_otp.py y el rate limit sigue activo (5 por hora).
  AUTH_OTP_RESEND_COOLDOWN_SECONDS: "1",
  PYTHONUNBUFFERED: "1",
});

const server = spawn(
  python,
  ["-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", port, "--log-level", "warning"],
  { cwd: root, env, stdio: "inherit" },
);

function cleanup() {
  try {
    rmSync(dataDir, { recursive: true, force: true });
  } catch {
    // Windows puede retener el archivo unos instantes; es un directorio temporal.
  }
}

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    server.kill();
  });
}
server.on("exit", (code) => {
  cleanup();
  process.exit(code ?? 0);
});
